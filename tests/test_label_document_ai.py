import io
import sys
from types import SimpleNamespace

import pytest
from app.core.models import Base
from app.products.label_extraction import extract_label, parse_document, parse_label_text
from app.products.label_ocr.benchmark import evaluate_label_pipeline, load_benchmark
from app.products.label_ocr.contracts import OcrDocument, OcrWord
from app.products.label_ocr.ingredients import canonicalize_ingredient, parse_ingredient_list
from app.products.label_ocr.preprocessing import preprocess_image
from app.products.label_ocr.providers import PaddleOcrProvider, reconcile_documents
from PIL import Image, ImageDraw
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


def _document(words: list[OcrWord], provider: str = "tesseract") -> OcrDocument:
    return OcrDocument("", words, 0.9, provider, 900, 500)


def test_tesseract_line_numbers_restart_in_each_paragraph(monkeypatch):
    import pytesseract
    from app.products.label_ocr.providers import TesseractProvider

    # TSV line 1 of the second paragraph is a nutrient row below the basis heading.
    words = ["Nutrition", "per", "100", "ml", "Sugars", "6", "g"]
    monkeypatch.setattr(pytesseract, "image_to_data", lambda *args, **kwargs: {
        "text": words, "conf": [95] * 7, "block_num": [1] * 7, "line_num": [1] * 7,
        "par_num": [1] * 4 + [2] * 3, "left": [0, 100, 140, 195, 0, 140, 195],
        "top": [0] * 4 + [50] * 3, "width": [40] * 7, "height": [20] * 7,
    })
    document = TesseractProvider().recognize(Image.new("RGB", (250, 90)), "enhanced")
    reconciled, agreement = reconcile_documents([document])
    assert parse_document(reconciled, agreement).nutriments == {"sugars_100ml": 6}


def test_bbox_nutrition_parser_pairs_value_with_adjacent_unit():
    words = [
        OcrWord("Nutrition 100g", 0.95, (10, 10, 100, 30), "tesseract", 1, 1),
        OcrWord("Sodium", 0.94, (10, 60, 90, 82), "tesseract", 1, 2),
        OcrWord("75", 0.91, (400, 60, 430, 82), "tesseract", 1, 2),
        OcrWord("mg", 0.93, (438, 60, 470, 82), "tesseract", 1, 2),
    ]

    result = parse_document(_document(words))

    assert result.nutriments["sodium_100g"] == 0.075
    assert result.fields["sodium_100g"]["source_bbox"] == (400, 60, 430, 82)
    assert result.fields["sodium_100g"]["parser"] == "bbox-nutrition-v4"


def test_bbox_nutrition_parser_selects_per_100g_column_over_serving_and_dv():
    words = [
        OcrWord("Nutrition", 0.95, (10, 10, 100, 30), "tesseract", 1, 1),
        OcrWord("Serving", 0.95, (260, 40, 330, 60), "tesseract", 1, 2),
        OcrWord("100", 0.95, (470, 40, 510, 60), "tesseract", 1, 2),
        OcrWord("g", 0.95, (515, 40, 530, 60), "tesseract", 1, 2),
        OcrWord("%DV", 0.95, (700, 40, 750, 60), "tesseract", 1, 2),
        OcrWord("Protein", 0.94, (10, 90, 90, 112), "tesseract", 1, 3),
        OcrWord("3", 0.92, (280, 90, 300, 112), "tesseract", 1, 3),
        OcrWord("g", 0.92, (305, 90, 320, 112), "tesseract", 1, 3),
        OcrWord("8", 0.93, (480, 90, 500, 112), "tesseract", 1, 3),
        OcrWord("g", 0.93, (505, 90, 520, 112), "tesseract", 1, 3),
        OcrWord("16%", 0.9, (700, 90, 740, 112), "tesseract", 1, 3),
    ]

    result = parse_document(_document(words))

    assert result.nutriments["proteins_100g"] == 8
    assert result.fields["proteins_100g"]["source_bbox"] == (480, 90, 500, 112)

    without_hundred = [w for w in words if not (w.line_id == 3 and 470 <= w.bbox[0] <= 510)]
    assert parse_document(_document(without_hundred)).nutriments == {}
    limited_serving = [OcrWord("<3", w.confidence, w.bbox, w.provider, w.block_id, w.line_id)
                       if w.text == "3" else w for w in without_hundred]
    assert "proteins_100g" not in parse_document(_document(limited_serving)).fields
    assert parse_label_text("Serving 100 g %DV\nProtein 3 g 16%").nutriments == {}


@pytest.mark.parametrize(("line", "qualifier", "raw"), [
    ("Chất đạm 5,3 – 9,8 g", "range", "5,3 – 9,8 g"),
    ("Protein 5.3g to 9.8g", "range", "5.3g to 9.8g"),
    ("Protein (g) ≥ 6", "≥", "≥6 g"),
    ("Protein ≈4g", "≈", "≈4 g"),
    ("Protein 3 đến 5 g trên 100 g", "range", "3 đến 5 g"),
])
def test_printed_nutrition_bounds_require_review(line, qualifier, raw):
    result = parse_label_text("Dinh dưỡng trong 100 g\n" + line)
    field = result.fields["proteins_100g"]
    assert result.nutriments == {} and field["value"] is None
    assert field["raw_value"] == raw and field["qualifier"] == qualifier
    assert field["basis"] == "100g" and field["source_bbox"]


def test_answer_preserves_printed_range_and_requires_its_unit():
    from app.products.evidence import product_answer
    from app.schemas.products import ProductOut

    label = ProductOut(barcode="0201708011123", label_fields={
        "proteins_100g": {"basis": "100g", "qualifier": "range", "raw_value": "5,3–9,8g"},
    })
    answer, abstained = product_answer("Có bao nhiêu đạm?", label)
    assert not abstained and "5,3–9,8g/100 g" in answer
    label.label_fields["proteins_100g"]["raw_value"] = "5,3–9,8"
    assert product_answer("Có bao nhiêu đạm?", label)[1]


def test_parenthetical_nutrient_unit_belongs_to_number_on_same_row():
    parsed = parse_label_text("Dinh dưỡng trong 100 ml\nChất đạm (g) 2,5\nNatri (mg) 25")
    assert parsed.nutriments == {"proteins_100ml": 2.5, "sodium_100ml": 0.025}
    assert parse_label_text("Nutrition per 100 g\nProtein (g) 3 6").nutriments == {}


def test_vietnamese_plain_serving_header_uses_declared_volume():
    parsed = parse_label_text("Khau phan: 180 ml\nNăng lượng 130 kcal\nHydrat cacbon 25 g\nNatri 88,9 mg")
    assert parsed.nutriments == {"energy-kcal_100ml": 72.2222, "carbohydrates_100ml": 13.8889, "sodium_100ml": 0.0494}
    assert parsed.fields["sodium_100ml"]["serving_size"] == 180


def test_nested_ingredient_parser_preserves_children_and_percentages():
    entities = parse_ingredient_list("chocolate (đường, cacao, sữa 12%), bột mì")

    assert entities[0].raw_name == "chocolate"
    assert [child.canonical_id for child in entities[0].children] == ["sugar", "cocoa", "milk"]
    assert entities[0].children[2].percentage == 12
    assert entities[1].canonical_id == "wheat_flour"


def test_ingredient_ontology_tolerates_small_ocr_errors():
    canonical, score = canonicalize_ingredient("bot whev")

    assert canonical == "whey_powder"
    assert score >= 0.78


def test_ocr_ensemble_records_cross_provider_agreement():
    left = _document([OcrWord("Protein", 0.8, (10, 10, 90, 30), "tesseract", 1, 1)])
    right = _document([OcrWord("Protein", 0.95, (12, 10, 92, 30), "paddleocr", 1, 1)], "paddleocr")

    ensemble, agreement = reconcile_documents([left, right])

    assert ensemble.provider == "ensemble"
    assert ensemble.words[0].provider == "ensemble"
    assert agreement[0] == 1
    assert ensemble.words[0].confidence == pytest.approx(0.95)


def test_paddle_adapter_preserves_word_bbox_and_confidence(monkeypatch: pytest.MonkeyPatch):
    class FakePaddleEngine:
        def __init__(self, **_: object) -> None:
            pass

        def predict(self, _: object):
            return [
                {
                    "rec_texts": ["Protein", "8", "g"],
                    "rec_scores": [0.98, 0.96, 0.95],
                    "rec_boxes": [[10, 20, 110, 48], [420, 20, 445, 48], [452, 20, 470, 48]],
                }
            ]

    monkeypatch.setitem(sys.modules, "paddleocr", SimpleNamespace(PaddleOCR=FakePaddleEngine))
    provider = PaddleOcrProvider()

    document = provider.recognize(Image.new("RGB", (600, 200), "white"), "enhanced")

    assert document.provider == "paddleocr"
    assert document.words[0].text == "Protein"
    assert document.words[0].bbox == (10, 20, 110, 48)
    assert document.words[0].confidence == pytest.approx(0.98)


def test_preprocessing_produces_quality_and_transform_metadata():
    image = Image.new("RGB", (900, 600), "white")
    draw = ImageDraw.Draw(image)
    draw.text((80, 120), "Ingredients: oats, milk", fill="black")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")

    result = preprocess_image(buffer.getvalue())

    assert set(result.variants) == {"enhanced", "adaptive"}
    assert result.metadata.original_width == 900
    assert result.metadata.output_width > 0
    assert 0 <= result.metadata.quality_score <= 1
    assert result.metadata.transforms


def test_preprocessing_corrects_perspective_and_skew():
    perspective = Image.new("RGB", (1000, 700), "white")
    draw = ImageDraw.Draw(perspective)
    draw.polygon([(150, 100), (850, 160), (800, 600), (100, 550)], fill="#eeeeee", outline="black", width=8)
    for row in range(8):
        draw.text((200, 180 + row * 40), "Ingredients milk sugar protein", fill="black")
    perspective_buffer = io.BytesIO()
    perspective.save(perspective_buffer, format="PNG")

    perspective_result = preprocess_image(perspective_buffer.getvalue())

    assert perspective_result.metadata.perspective_corrected is True
    assert "perspective_warp" in perspective_result.metadata.transforms

    base = Image.new("L", (900, 500), "white")
    draw = ImageDraw.Draw(base)
    for row in range(8):
        draw.text((80, 50 + row * 50), "Ingredients milk sugar protein nutrition 100 g", fill="black")
    skewed = base.rotate(7, expand=False, fillcolor="white").convert("RGB")
    skewed_buffer = io.BytesIO()
    skewed.save(skewed_buffer, format="PNG")

    skewed_result = preprocess_image(skewed_buffer.getvalue())

    assert skewed_result.metadata.skew_angle == pytest.approx(-7, abs=1)
    assert "deskew" in skewed_result.metadata.transforms


@pytest.mark.asyncio
async def test_quality_gate_rejects_unreadable_image_before_ocr():
    image = Image.new("RGB", (120, 120), "black")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")

    with pytest.raises(ValueError, match="quality is too low"):
        await extract_label(buffer.getvalue())


@pytest.mark.asyncio
async def test_label_benchmark_is_versioned_and_blocks_premature_model_training(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("app.products.label_ocr.benchmark.TesseractProvider.available", lambda _: False)
    monkeypatch.setattr("app.products.label_ocr.benchmark.PaddleOcrProvider.available", lambda _: False)
    dataset, dataset_hash = load_benchmark()
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        run = await evaluate_label_pipeline(session)

    assert run.dataset_name == dataset["name"]
    assert run.dataset_hash == dataset_hash
    assert run.metrics_json["case_count"] == len(dataset["cases"])
    assert "tesseract" in run.metrics_json["provider_cer"]
    assert run.readiness_json["layoutlm_or_ner_ready"] is False
    await engine.dispose()

@pytest.mark.parametrize(("text", "key", "basis", "size", "normalized"), [
    ("Đường 6 g mỗi khẩu phần 30 g", "sugars_100g", "serving", 30, 20),
    ("Đường 6 g mỗi khẩu phần", "sugars_100g", "serving", None, None),
    ("Sugars 6g per serving (30 ml)", "sugars_100ml", "serving", 30, 20),
    ("Đường 6 g/100 ml", "sugars_100ml", "100ml", None, 6),
    ("Natri <5 mg trên 100 g", "sodium_100g", "100g", None, None),
])
def test_nutrient_with_inline_denominator(text, key, basis, size, normalized):
    result = parse_label_text(text)
    observation = result.fields[key]
    assert observation["basis"] == basis and observation["serving_size"] == size
    assert observation["raw_value"] == ("<5 mg" if key.startswith("sodium") else "6 g")
    assert result.nutriments == ({} if normalized is None else {key: normalized})


def test_imported_labels_keep_totals_separate_from_subrows():
    from app.products.label_extraction import parse_label_text

    parsed = parse_label_text(
        "Valeurs moyennes pour 100 g\nÉnergie 418 kJ (100 kcal)\nGlucides 12 g\n"
        "dont sucres 4 g\nAcides gras insaturés 3 g\nSel 0,5 g"
    )
    assert parsed.nutriments == {
        "energy-kcal_100g": 100, "carbohydrates_100g": 12, "sugars_100g": 4, "salt_100g": 0.5
    }
    ambiguous = parse_label_text("Nutrition per 100 g\nPolyunsaturated fat 3 g\nAdded sugars 2 g")
    assert ambiguous.nutriments == {}


def test_accentless_table_header_does_not_turn_into_sugar():
    from app.products.label_extraction import parse_label_text

    parsed = parse_label_text("Dinh duong tren 100 g\nChat bot duong 12 g\nDuong 3 g\nChat beo 4 g")
    assert parsed.nutriments == {"carbohydrates_100g": 12, "sugars_100g": 3, "fat_100g": 4}
