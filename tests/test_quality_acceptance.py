"""Five mandatory pilot scenarios. Run unchanged against both application versions."""

import pytest
from app.core.models import Base, RagDocument
from app.products.catalog import version_id
from app.products.label_extraction import parse_label_text
from app.rag.runtime import answer_with_retrieval
from app.schemas.products import ProductOut
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine


@pytest.fixture
async def session():
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with AsyncSession(engine, expire_on_commit=False) as db:
        yield db
    await engine.dispose()


def label(barcode="4006381333931", **values):
    return ProductOut(
        barcode=barcode, source="package_ocr_reviewed", version_id=version_id({"barcode": barcode, **values}), **values
    )


async def test_serving_and_unknown_size(session):
    for size in (" (30 g)", ""):
        parsed = parse_label_text(f"Mỗi khẩu phần{size}\nĐường 6 g")
        product = label(nutriments=parsed.nutriments, label_fields=parsed.fields)
        answer = await answer_with_retrieval(session, "Đường mỗi khẩu phần?", product.barcode, product=product)
        assert "6 g mỗi khẩu phần" in answer.answer
        if size:
            assert "30 g" in answer.answer and product.nutriments["sugars_100g"] == 20
        else:
            assert not product.nutriments
            assert "quy đổi" in answer.answer


async def test_switch_product_and_remove_field(session):
    for barcode, value in [("4006381333931", 6), ("3017620422003", 12), ("3017620422003", None)]:
        product = label(barcode, nutriments={} if value is None else {"sugars_100g": value})
        answer = await answer_with_retrieval(session, "Bao nhiêu đường?", barcode, product=product)
        assert answer.product_evidence["barcode"] == barcode
        assert answer.product_evidence["version"] == product.version_id
        assert answer.product_evidence["source"] == product.source
        assert answer.abstained is (value is None)
        assert (f"{value} g/100 g" if value else "Thiếu dữ liệu") in answer.answer


async def test_fiber_pair_and_control(session):
    for question in ["Chất xơ là gì?", "Chat xo la gi?"]:
        answer = await answer_with_retrieval(session, question)
        assert not answer.abstained
        assert "chất xơ" in answer.answer.lower()
        assert "fiber_and_whole_grains.md" in {c.source for c in answer.citations}
    assert (await answer_with_retrieval(session, "Xơ vải là gì?")).abstained


async def test_allergen_three_states(session):
    for values, expected in [
        ({"allergens": ["milk"]}, "có chứa"),
        ({"traces": ["milk"]}, "có thể chứa"),
        ({}, "chưa đủ"),
    ]:
        product = label(**values)
        answer = await answer_with_retrieval(session, "Có chứa sữa không?", product.barcode, product=product)
        assert expected in answer.answer.lower()
        assert answer.abstained is (not values)
        assert "an toàn" not in answer.answer.lower() and "không chứa" not in answer.answer.lower()


async def test_retired_source_with_valid_product(session):
    from app.rag.pipeline import ingest_knowledge_release

    doc = RagDocument(
        filename="pilot-only.md",
        title="Mã AXZ",
        status="approved",
        content="AXZ là mã quy ước cho đường.",
        metadata_json={
            "status": "approved",
            "authority": "test",
            "effective_from": "2020-01-01",
            "expires_at": "2099-01-01",
            "reviewed_at": "2020-01-01",
            "source_url": "test",
            "evidence_level": "fixture",
            "domains": ["test"],
            "risk_level": "test",
            "jurisdiction": "test",
        },
    )
    session.add(doc)
    await session.commit()
    release = await ingest_knowledge_release(session, version="pilot-expiry")
    from app.rag.runtime import retrieve

    assert doc.filename in {
        hit.chunk.source_filename for hit in (await retrieve(session, "AXZ", release_id=release.id)).hits
    }
    doc.status = "withdrawn"
    await session.commit()
    assert not (await retrieve(session, "AXZ", release_id=release.id)).hits
    p = label(nutriments={"sugars_100g": 6})
    ans = await answer_with_retrieval(
        session, "Đường bao nhiêu? AXZ nghĩa là gì?", p.barcode, release_id=release.id, product=p
    )
    assert "6 g/100 g" in ans.answer
    assert doc.filename not in {c.source for c in ans.citations}


async def test_barcode_does_not_turn_directions_into_a_sugar_claim(session):
    product = label(nutriments={"sugars_100g": 6})
    answer = await answer_with_retrieval(session, "Chỉ đường đến bến xe?", product.barcode, product=product)
    assert answer.abstained and "6 g" not in answer.answer


async def test_explicit_mass_request_does_not_use_a_volume_field(session):
    product = label(nutriments={"sugars_100ml": 8})
    answer = await answer_with_retrieval(session, "Bao nhiêu đường trên 100 g?", product.barcode, product=product)
    assert answer.abstained and "8 g" not in answer.answer


async def test_contains_does_not_hide_requested_nutrient(session):
    product = label(nutriments={"sugars_100g": 6}, allergens=["milk"])
    answer = await answer_with_retrieval(session, "Sữa chua chứa bao nhiêu đường?", product.barcode, product=product)
    assert not answer.abstained and "6 g/100 g" in answer.answer
