from collections.abc import AsyncIterator

import pytest
from app.core.database import get_session
from app.core.models import Base
from app.main import app
from app.products.label_extraction import LabelExtractionResult, OcrResult, parse_label_text
from app.products.label_ocr.contracts import OcrWord, PreprocessingMetadata
from app.products.router import MAX_LABEL_IMAGE_BYTES
from app.products.service import get_or_fetch_product
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


def test_parse_vietnamese_label_extracts_structured_fields():
    result = parse_label_text(
        """THÀNH PHẦN: Sữa bò 65%, đường, bột whey, chất ổn định E407, E 412.
DINH DƯỠNG trên 100 g
Năng lượng 120 kcal
Chất đạm 4,2 g
Carbohydrate 18 g
Đường 12,5 g
Chất béo 3,1 g
Chất béo bão hòa 1,8 g
Natri 75 mg
Bảo quản nơi khô ráo""",
        0.9,
    )

    assert result.ingredients_text == "Sữa bò 65%, đường, bột whey, chất ổn định E407, E 412"
    assert result.additives == ["E407", "E412"]
    assert "milk" in result.allergens
    assert result.nutriments["proteins_100g"] == 4.2
    assert result.nutriments["sodium_100g"] == 0.075
    assert result.nutriments["energy-kcal_100g"] == 120
    assert result.confidence > 0.7


def test_parse_label_reports_impossible_nutrition_values():
    result = parse_label_text(
        "Ingredients: water, sugar\nNutrition per 100 g\nCarbohydrate 10 g\nSugars 20 g\nFat 4 g\nSaturated fat 8 g",
    )

    assert "Đường lớn hơn tổng carbohydrate." in result.validation_issues
    assert "Chất béo bão hòa lớn hơn tổng chất béo." in result.validation_issues


@pytest.mark.parametrize(("label", "present", "possible"), [
    ("Thành phần: nước\nCó chứa sữa", ["milk"], []),
    ("Thành phần: nước\nCó thể chứa sữa", [], ["milk"]),
    ("Thành phần: nước", [], []),
    ("Ingredients: oats. May contain milk.", [], ["milk"]),
    ("Contains peanuts. May contain milk.", ["peanut"], ["milk"]),
])
def test_allergen_statements_keep_their_certainty(label, present, possible):
    result = parse_label_text(label)
    assert result.allergens == present
    assert result.traces == possible


@pytest.fixture
async def api_client() -> AsyncIterator[AsyncClient]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async def override_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        yield client
    app.dependency_overrides.clear()
    await engine.dispose()


async def test_label_extraction_and_confirmation_flow(api_client: AsyncClient, monkeypatch: pytest.MonkeyPatch):
    async def fake_extract(_: bytes):
        return (
            OcrResult(
                "Ingredients: oats, milk",
                0.94,
                words=[OcrWord("Ingredients", 0.95, (10, 20, 120, 42), "tesseract", 1, 1)],
                provider_runs=[{"provider": "tesseract", "status": "succeeded"}],
                preprocessing=PreprocessingMetadata(
                    1000,
                    800,
                    1000,
                    800,
                    120,
                    130,
                    55,
                    0.02,
                    0,
                    0.9,
                    transforms=["clahe", "adaptive_threshold"],
                ),
            ),
            LabelExtractionResult("oats, milk", ["milk"], [], {"proteins_100g": 4.0}, 0.9, []),
        )

    monkeypatch.setattr("app.products.router.extract_label", fake_extract)
    extraction_response = await api_client.post(
        "/api/products/label-extractions",
        data={"barcode": "4006381333931"},
        files={"image": ("label.png", b"fake-image", "image/png")},
    )
    assert extraction_response.status_code == 201
    extraction = extraction_response.json()
    assert extraction["ingredients_text"] == "oats, milk"
    assert extraction["status"] == "needs_review"
    assert extraction["words"][0]["bbox"] == [10, 20, 120, 42]
    assert extraction["preprocessing"]["quality_score"] == 0.9
    assert extraction["provider_runs"][0]["provider"] == "tesseract"

    confirmation_response = await api_client.post(
        f"/api/products/label-extractions/{extraction['id']}/confirm",
        json={
            "name": "Oat Drink",
            "brand": "Test Brand",
            "ingredients_text": extraction["ingredients_text"],
            "allergens": extraction["allergens"],
            "nutriments": extraction["nutriments"],
        },
    )
    assert confirmation_response.status_code == 200
    product = confirmation_response.json()
    assert product["source"] == "package_ocr_private"
    assert product["name"] == "Oat Drink"
    barcode = product["barcode"]
    version = product["version_id"]
    assert (await api_client.get(f"/api/products/{barcode}")).json()["version_id"] == version
    chat = await api_client.post("/api/chat/stream", json={"barcode": barcode, "version": version, "question": "Đạm bao nhiêu?"})
    assert chat.status_code == 200 and "4 g/100 g" in chat.json()["answer"]
    assert chat.json()["product_evidence"]["version"] == version
    confirm_path = f"/api/products/label-extractions/{extraction['id']}/confirm"
    import json
    initial = json.loads(confirmation_response.request.content)
    assert (await api_client.post(confirm_path, json=initial)).json()["version_id"] == version
    assert (await api_client.post(confirm_path, json={**initial, "name": "Khác"})).status_code == 409

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as other:
        assert (await other.get(f"/api/products/{barcode}", params={"version": version})).status_code == 409
        assert (await other.post(confirm_path, json=initial)).status_code == 403
        admin = {"X-Admin-Key": "dev-admin-key"}
        rows = (await other.get("/api/admin/label-proposals", headers=admin)).json()
        assert len(rows) == 1 and rows[0]["current_version"] is None
        review = {"approve": True, "reason": "Đối chiếu bao bì", "current_version": None}
        review_path = "/api/admin/label-proposals/" + rows[0]["id"]
        assert (await other.post(review_path, headers=admin, json={**review, "current_version": "a"*64})).status_code == 409
        assert (await other.post(review_path, headers=admin, json=review)).json()["status"] == "approved"
        assert (await other.post(review_path, headers=admin, json=review)).json()["status"] == "approved"
        approved = (await other.get(f"/api/products/{barcode}")).json()
        assert approved["source"] == "package_ocr_reviewed"
        assert approved["version_id"] != version
        assert (await other.get(f"/api/products/{barcode}/summary", params={"version": version})).status_code == 409
        own_view = (await api_client.get(f"/api/products/{barcode}/summary", params={"version": version})).json()
        assert own_view["product"]["version_id"] == version
        comparison = await api_client.post("/api/products/compare", json={
            "barcode_a": barcode, "version_a": version, "barcode_b": barcode, "version_b": approved["version_id"],
        })
        assert comparison.json()["product_a"]["product"]["version_id"] == version
        assert comparison.json()["product_b"]["product"]["version_id"] == approved["version_id"]



async def test_label_upload_rejects_oversized_files(api_client: AsyncClient):
    response = await api_client.post(
        "/api/products/label-extractions",
        data={"barcode": "4006381333931"},
        files={"image": ("label.png", b"x" * (MAX_LABEL_IMAGE_BYTES + 1), "image/png")},
    )

    assert response.status_code == 413


async def test_admin_exposes_label_ocr_dashboard(api_client: AsyncClient):
    response = await api_client.get("/api/admin/label-ocr/dashboard", headers={"X-Admin-Key": "dev-admin-key"})

    assert response.status_code == 200
    assert response.json()["production"]["extraction_count"] == 0


async def test_confirmed_ocr_product_is_not_refetched_from_open_food_facts(
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.core.models import ProductCache

    session_override = app.dependency_overrides[get_session]
    session_iterator = session_override()
    session = await anext(session_iterator)
    session.add(ProductCache(barcode="96385074", name="Verified label", source="package_ocr_reviewed"))
    await session.commit()

    async def fail_fetch(_: str):
        raise AssertionError("confirmed OCR products must not be refetched")

    monkeypatch.setattr("app.products.service.fetch_product", fail_fetch)
    product = await get_or_fetch_product(session, "96385074")
    assert product.name == "Verified label"
    await session_iterator.aclose()


@pytest.mark.parametrize(("heading", "line", "expected"), [
    ("Per serving (30 g)", "Sugars 6 g", {"sugars_100g": 20}),
    ("Per serving", "Sugars 6 g", {}),
    ("Per serving (0 g)", "Sugars 6 g", {}),
    ("Per 100 ml", "Sugars 6 g", {"sugars_100ml": 6}),
    ("Nutrition", "Sugars 6 g", {}),
    ("Per 100 g", "Sugars <0,5 g", {}),
    ("Per 100 g", "Sugars 0 g", {"sugars_100g": 0}),
])
def test_label_basis_controls_quantitative_comparison(heading, line, expected):
    parsed = parse_label_text(heading + "\n" + line)
    assert parsed.nutriments == expected
    field = next(iter(parsed.fields.values()))
    assert field["raw_value"] and field["basis"]


@pytest.mark.parametrize("accept", [False, True])
async def test_package_review_never_inherits_unchecked_serving_evidence(api_client, monkeypatch, accept):
    from collections import defaultdict, deque
    monkeypatch.setattr("app.core.rate_limit._buckets", defaultdict(deque))
    field = {"basis": "serving", "raw_value": "6 g", "serving_size": 30, "serving_unit": "g",
             "value": None, "requires_review": True, "suggested_value": 20}

    async def read(_):
        return OcrResult("Đường 6 g mỗi khẩu phần 30 g", 0.98, "rapidocr-latin"), LabelExtractionResult(
            None, [], [], {}, 0.98, [], fields={"sugars_100g": field})

    monkeypatch.setattr("app.products.router.extract_label", read)
    row = (await api_client.post("/api/products/label-extractions", data={"barcode": "4006381333931"},
                                 files={"image": ("label.png", b"photo", "image/png")})).raise_for_status().json()
    assert row["nutriments"] == {} and row["fields"]["sugars_100g"]["requires_review"]
    request = {"name": "Fixture", "reviewed_fields": ["sugars_100g"] if accept else [],
               "nutriments": {"sugars_100g": 20} if accept else {}}
    product = (await api_client.post(f"/api/products/label-extractions/{row['id']}/confirm",
                                     json=request)).raise_for_status().json()
    assert ("sugars_100g" in product["label_fields"]) is accept
    assert product["nutriments"] == request["nutriments"]
