import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.analytics.marts import _product_quality
from app.core.config import normalize_database_url
from app.core.database import get_session
from app.core.models import AdminOperationAudit, Base, LabelJob, LabelProposal, ProductCache, ProductVersion
from app.main import app
from app.products.catalog import resolve_product
from app.products.label_extraction import OcrResult, parse_label_text
from app.products.label_worker import process_next
from app.products.service import get_or_fetch_product, product_to_schema, upsert_product


@pytest.fixture
async def db(tmp_path):
    postgres = os.getenv("NUTRILENS_TEST_POSTGRES_URL")
    schema = "test_" + uuid4().hex
    engine = (
        create_async_engine(normalize_database_url(postgres), connect_args={"server_settings": {"search_path": schema}})
        if postgres
        else create_async_engine("sqlite+aiosqlite:///" + str(tmp_path / "test.db"))
    )
    try:
        async with engine.begin() as conn:
            if postgres:
                await conn.execute(text(f"CREATE SCHEMA {schema}"))
            await conn.run_sync(Base.metadata.create_all)
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        if postgres:
            async with engine.begin() as conn:
                await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await engine.dispose()


async def test_quality_percentage_boundaries(db):
    async with db() as session:
        session.add_all(
            [ProductCache(barcode=str(i), completeness_score=p) for i, p in enumerate([0, 8.3, 79.9, 80, 100])]
        )
        await session.commit()
        result = await _product_quality(session)
        assert result["high_completeness_count"] == 2


async def test_worker_recovers_expired_lease_and_purges_invalid_image(db):
    async with db() as session:
        job = LabelJob(
            owner="guest:test",
            barcode="4006381333931",
            mime="image/png",
            image=b"invalid",
            status="running",
            attempts=1,
            lease_until=datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=1),
        )
        session.add(job)
        await session.commit()
        job_id = job.id
    assert await process_next(db)
    assert not await process_next(db)
    async with db() as session:
        saved = await session.get(LabelJob, job_id)
        assert saved.status == "failed" and saved.attempts == 2 and saved.image is None
        assert saved.result_id is None


async def test_concurrent_refresh_reuses_fetch_and_preserves_prior_version(db, monkeypatch):
    code = "4006381333931"
    calls = []

    async def fetch(barcode):
        calls.append(barcode)
        await asyncio.sleep(0.02)
        return {"barcode": code, "name": "Shared", "nutriments": {"sugars_100g": 3}}

    monkeypatch.setattr("app.products.service.fetch_product", fetch)

    async def scan():
        async with db() as session:
            return product_to_schema(await get_or_fetch_product(session, code))

    first, second = await asyncio.gather(scan(), scan())
    assert first.version_id == second.version_id and calls == [code]
    async with db() as session:
        await upsert_product(session, {"barcode": code, "name": "New", "nutriments": {"sugars_100g": 5}})
        old = await resolve_product(session, code, "guest:test", first.version_id)
        assert old.nutriments["sugars_100g"] == 3


async def test_two_contributors_and_simultaneous_reviews_publish_one_snapshot(db, monkeypatch):
    # This test exercises simultaneous submissions from two contributors in isolation.
    from collections import defaultdict, deque

    monkeypatch.setattr("app.core.rate_limit._buckets", defaultdict(deque))
    code = "4006381333931"

    async def session_dependency():
        async with db() as session:
            yield session

    async def recognize(data):
        label = "Per 100 g\nSugars " + data.decode() + " g"
        return OcrResult(label, 1.0), parse_label_text(label)

    monkeypatch.setitem(app.dependency_overrides, get_session, session_dependency)
    monkeypatch.setattr("app.products.router.extract_label", recognize)
    transport = ASGITransport(app=app)
    async with (
        AsyncClient(transport=transport, base_url="http://test") as alice,
        AsyncClient(transport=transport, base_url="http://test") as bob,
    ):

        async def propose(client, amount):
            uploaded = await client.post(
                "/api/products/label-extractions",
                data={"barcode": code},
                files={"image": ("label.png", str(amount).encode(), "image/png")},
            )
            assert uploaded.status_code == 201
            extraction = uploaded.json()["id"]
            path = f"/api/products/label-extractions/{extraction}/confirm"
            payload = {"name": "Mẫu", "nutriments": {"sugars_100g": amount}}
            responses = await asyncio.gather(client.post(path, json=payload), client.post(path, json=payload))
            assert [item.status_code for item in responses] == [200, 200]
            assert responses[0].json()["version_id"] == responses[1].json()["version_id"]
            return extraction

        first, second = await asyncio.gather(propose(alice, 6), propose(bob, 12))
        assert (await alice.get(f"/api/products/{code}")).json()["nutriments"]["sugars_100g"] == 6
        assert (await bob.get(f"/api/products/{code}")).json()["nutriments"]["sugars_100g"] == 12
        review = {"approve": True, "current_version": None, "reason": "Đã đối chiếu ảnh"}
        headers = {"X-Admin-Key": "dev-admin-key"}
        paths = [f"/api/admin/label-proposals/{item}" for item in (first, second)]
        attempts = await asyncio.gather(*(alice.post(path, json=review, headers=headers) for path in paths))
        codes = [response.status_code for response in attempts]
        assert sorted(codes) == [200, 409]
        winner = codes.index(200)
        assert (await alice.post(paths[winner], json=review, headers=headers)).status_code == 200
        pending = (await alice.get("/api/admin/label-proposals", headers=headers)).json()
        assert len(pending) == 1 and pending[0]["current_version"] and pending[0]["base_version"] is None
        old_version = pending[0]["current_version"]
        review["current_version"] = old_version
        assert (await alice.post(paths[1 - winner], json=review, headers=headers)).status_code == 200
        old = (await alice.get(f"/api/products/{code}", params={"version": old_version})).json()
        assert old["nutriments"]["sugars_100g"] == (6, 12)[winner]

    async with db() as session:
        assert await session.scalar(select(func.count()).select_from(ProductCache)) == 1
        for table in (ProductVersion, LabelProposal, AdminOperationAudit):
            assert await session.scalar(select(func.count()).select_from(table)) == 2


async def test_legacy_confirmation_retains_original_values_for_review(db):
    from app.core.models import ProductLabelExtraction
    from app.products.catalog import migrate_confirmed_labels, private_product

    code = "4006381333931"
    async with db() as session:
        row = ProductLabelExtraction(
            barcode=code,
            image_sha256="a" * 64,
            image_mime="image/png",
            ocr_provider="tesseract",
            extractor_version="old",
            status="confirmed",
            raw_text="Per serving (30 g)\nSugars 6 g",
            extracted_json={
                "_owner": "guest:original",
                "confirmed": {"name": "Nhãn cũ", "nutriments": {"sugars_100g": 6}},
            },
        )
        session.add(row)
        await session.commit()
        await migrate_confirmed_labels(session)
        await migrate_confirmed_labels(session)
        product = await private_product(session, code, "guest:original")
        assert product.nutriments == {}
        assert product.raw_summary["legacy_nutriments"] == {"sugars_100g": 6}
        assert product.raw_summary["fields"]["sugars_100g"]["basis"] == "serving"
        assert await private_product(session, code, "guest:other") is None
        assert await session.scalar(select(func.count()).select_from(LabelProposal)) == 1


async def test_pilot_counts_valid_misses_and_distinguishes_zero_from_missing(db, monkeypatch):
    from app.analytics.marts import _scan_outcomes
    from app.products.openfoodfacts import ProductNotFoundError, ProductUpstreamError

    async def fetch(barcode):
        if barcode == "96385074":
            raise ProductNotFoundError("Missing")
        if barcode == "737628064502":
            raise ProductUpstreamError("Offline")
        values = {"sugars_100g": 0} if barcode == "4006381333931" else {}
        return {"barcode": barcode, "name": "Fixture", "nutriments": values}

    async def session_dependency():
        async with db() as session:
            yield session

    monkeypatch.setattr("app.products.service.fetch_product", fetch)
    monkeypatch.setitem(app.dependency_overrides, get_session, session_dependency)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        for gtin, status in [("4006381333931", 200), ("3017620422003", 200), ("96385074", 404),
                             ("737628064502", 502), ("invalid", 422)]:
            result = await client.post("/api/products/scan", json={"barcode": gtin})
            assert result.status_code == status
    async with db() as session:
        row, = await _scan_outcomes(session)
        assert (row["useful_scans"], row["valid_scans"], row["not_found"], row["useful_rate"]) == (1, 4, 1, 0.25)
