from decimal import Decimal

import pytest
from app.admin.router import withdraw_document
from app.rag.food_lookup import food_lookup
from app.rag.food_tables import TABLES, UNITS
from app.rag.pipeline import _activate_release, ingest_knowledge_release, source_rejection
from app.rag.runtime import answer_with_retrieval
from app.rag.service import classify_route
from app.rag.text import question_key


def test_all_table_records_have_valid_units_identity_and_basis():
    assert len({doc.filename for doc in TABLES}) == len(TABLES) >= 1200
    for doc in TABLES:
        meta = doc.metadata
        assert source_rejection(doc) is None
        assert meta["basis"] in {"100g", "portion"}
        assert "energy" in meta["values"] and meta["values"].keys() <= UNITS.keys()
        assert all(Decimal(v).is_finite() and Decimal(v) > 0 for v in meta["values"].values())
        query = ("100g " if meta["basis"] == "100g" else "") + meta["food_name"]
        for q in (query, question_key(query)):
            match = food_lookup(q)
            if q in ("100g thit bo kho", "thit bo kho"):
                assert match.view == "ambiguous" and not match.accepts(meta), q
            else:
                assert match.view == "composition" and meta["food_key"] in match.keys, q
            assert classify_route(q) == "rag", q


EXAMPLES = {
    "Một tô phở bò bao nhiêu calo?": ("291 kcal", "276 kcal", "phần mẫu"),
    "pho bo tai chin": ("503,6 kcal",),
    "100 g phở bò chín": ("73 kcal", "100 g phần ăn được"),
    "150g ức gà bao nhiêu protein?": ("34,29 g đạm", "150 g", "100 g"),
    "0,15kg cơm trắng bao nhiêu calo?": ("195 kcal", "150 g"),
    "Một chén cơm trắng bao nhiêu calo?": ("189 kcal", "258 kcal"),
    "100g rau muống luộc": ("27 kcal", "3,27 g đạm"),
    "1 tô bún bò Huế bao nhiêu natri?": ("686,9 mg natri",),
    "250g khoai lang luộc có bao nhiêu chất xơ?": ("3,18 g chất xơ",),
    "100 g đậu hũ có bao nhiêu canxi?": ("24 mg canxi",),
    "So sánh đạm giữa cá hồi và ức gà": ("22 g đạm", "22,86 g đạm", "0,86 g đạm"),
    "bún chả": ("518 kcal", "1162 mg natri"),
    "cach chia bua an can doi": ("nửa đĩa", "một phần tư"),
    "Buổi sáng nên ăn gì?": ("yến mạch",),
    "Nguồn đạm thực vật": ("đậu phụ",),
    "Cách tăng hấp thu sắt": ("Vitamin C",),
    "Nguồn canxi ngoài sữa": ("cá mòi",),
    "Thực phẩm giàu vitamin D": ("cá hồi",),
    "Ăn chay bổ sung B12 thế nào?": ("B12",),
    "Mỗi ngày nên ăn bao nhiêu rau?": ("400 g", "25 g"),
    "Người lớn ăn bao nhiêu muối một ngày?": ("2.000 mg", "5 g"),
    "Đường tự do là gì?": ("10%", "nước ép"),
    "Chọn chất béo tốt": ("không bão hòa",),
    "Ăn gì giàu chất xơ?": ("ngũ cốc nguyên hạt",),
}
UNSUPPORTED = (
    "100 g ức gà luộc", "bún chả bao nhiêu đường", "100g phở bò tái bao nhiêu natri",
    "150 g ức gà và 75 g đậu phụ", "1 quả chuối", "100 ml sữa đậu nành", "2 tô phở bò",
    "100 g bún bò Huế", "Nửa tô bún chả", "1.000g cá hồi", "0g cá hồi", "phở bò không bánh",
    "Ăn đậu phụ chữa bệnh thận?", "Phở bò có giảm cân không?", "sinh tố chuối", "cơm tấm sườn bì",
    "100g cơm gạo lứt", "Nước ép rau má", "100g ức gà nướng", "phở bò chay",
)


@pytest.mark.parametrize("published", [False, True])
async def test_table_and_guidance_answers(rag_session, published):
    if published:
        await _activate_release(rag_session, (await ingest_knowledge_release(rag_session)).id)
    for query, facts in EXAMPLES.items():
        result = await answer_with_retrieval(rag_session, query)
        assert not result.abstained and result.route == "rag", query
        assert all(value in result.answer for value in facts), (query, result.answer)
        assert result.citations and all(c.source_url.startswith("https://") for c in result.citations)
        assert all(f"[{i}]" in result.answer for i in range(1, len(result.citations) + 1))
    for query in UNSUPPORTED:
        result = await answer_with_retrieval(rag_session, query)
        assert result.abstained and not result.citations and result.route == "rag", (query, result.answer)
    label = await answer_with_retrieval(rag_session, "Gói phở bò này có bao nhiêu natri?")
    assert label.route == "product" and label.abstained and not label.citations
    answer = await answer_with_retrieval(rag_session, "150g ức gà có bao nhiêu đạm?")
    assert "22,86 g đạm" in answer.citations[0].snippet and "34,29" not in answer.citations[0].snippet
    await withdraw_document("bundled-nin_7089.md", session=rag_session)
    missing = await answer_with_retrieval(rag_session, "150g ức gà có bao nhiêu đạm?")
    assert missing.abstained and not missing.citations


async def test_food_names_do_not_override_methods_or_additive_verbs(rag_session):
    for question, source in [
        ("Chat tao ngot la phu gia gi?", "food_additives.md"),
        ("Trứng luộc và trứng chiên khác nhau thế nào?", "eggs_and_health.md"),
        ("100g tao tay bao nhieu calo?", "nin_5051.md"),
        ("Trứng luộc có bao nhiêu đạm?", "nin_vpf_000377.md"),
    ]:
        answer = await answer_with_retrieval(rag_session, question)
        assert source in {c.source for c in answer.citations}, (question, answer.answer)


async def test_readings_keep_the_reference_observation_separate_from_a_scaled_answer(rag_session):
    from app.rag.food_tables import table_answer
    from app.rag.runtime import retrieve

    query = "150 g ức gà bao nhiêu đạm?"
    answer = await answer_with_retrieval(rag_session, query)
    reading = answer.nutrition
    assert reading.basis == "150 g phần ăn được"
    item, = reading.items
    fact, = item.facts
    assert item.citation == 1 and item.name in answer.citations[0].snippet
    assert fact.label == "Đạm" and fact.amount == "34,29 g"
    assert fact.calculation == "22,86 g × 150 ÷ 100 ≈ 34,29 g"
    changed = answer.citations[0].model_copy(update={"snippet": "Số liệu khác."})
    hits = (await retrieve(rag_session, query)).hits
    assert table_answer(hits, [changed], frozenset({"protein"}), Decimal(150)) is None

    dishes = await answer_with_retrieval(rag_session, "Một tô phở bò bao nhiêu calo?")
    comparison = dishes.nutrition
    assert len(comparison.items) == 2 and "15 kcal" in comparison.comparison
    for i, dish in enumerate(comparison.items):
        assert dish.citation == i + 1 and dish.name in dishes.citations[i].title
        assert dish.name.lower() in comparison.comparison.lower() and not dish.facts[0].calculation
    unsupported = await answer_with_retrieval(rag_session, "bún chả bao nhiêu đường")
    assert unsupported.nutrition is None and unsupported.abstained and "carbohydrate" in unsupported.answer
