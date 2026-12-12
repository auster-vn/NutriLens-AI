from dataclasses import replace

import pytest
from app.rag.benchmark import EVALUATION_DIR
from app.rag.evaluation import load_evaluation_cases
from app.rag.pipeline import _activate_release, ingest_knowledge_release
from app.rag.runtime import answer_with_retrieval, retrieve
from app.rag.service import load_documents
from app.rag.text import lexical_tokens
from app.schemas.products import ProductOut


@pytest.mark.parametrize("published", [False, True])
async def test_named_foods_match_only_their_evidence(rag_session, published):
    if published:
        await _activate_release(rag_session, (await ingest_knowledge_release(rag_session)).id)
    cases, _ = load_evaluation_cases([EVALUATION_DIR / "vietnamese_food_names.jsonl"])
    for case in cases:
        result = await answer_with_retrieval(rag_session, case["question"])
        assert (result.route, result.abstained) == (case["expected_route"], case["should_abstain"]), case["id"]
        assert set(case["expected_sources"]) <= {c.source for c in result.citations}, case["id"]
        assert all(f.casefold() in result.answer.casefold() for f in case["required_facts"]), case["id"]
        if result.abstained:
            assert not result.citations
    hits = await retrieve(rag_session, "rau diep ca")
    assert hits.hits and {h.chunk.metadata["food_key"] for h in hits.hits} == {"diep_ca"}
    assert "fish" not in lexical_tokens("rau diếp cá", expand_aliases=True)
    assert "fish" in lexical_tokens("ăn cá", expand_aliases=True)


@pytest.mark.parametrize("published", [False, True])
async def test_expired_food_never_falls_back_to_fish(rag_session, published, monkeypatch):
    docs = [replace(d, metadata={**d.metadata, "expires_at": "2000-01-01"})
            if d.metadata.get("food_key") == "diep_ca" else d for d in load_documents()]
    monkeypatch.setattr("app.rag.pipeline.load_documents", lambda: docs)
    if published:
        await _activate_release(rag_session, (await ingest_knowledge_release(rag_session)).id)
    result = await answer_with_retrieval(rag_session, "rau diếp cá")
    assert result.abstained and not result.citations
    assert not (await retrieve(rag_session, "rau diep ca")).hits


async def test_selected_label_keeps_its_own_numbers_and_ingredient_list(rag_session):
    product = ProductOut(barcode="4006381333931", version_id="a" * 64, nutriments={"sugars_100ml": 6},
                         allergens=["fish"], ingredients_text="Nước, đường, diếp cá.")
    for question, term in [
        ("Chai nước diếp cá này có bao nhiêu đường?", "6 g/100 ml"),
        ("Có chứa rau diếp cá không?", "Nước, đường, diếp cá."),
    ]:
        result = await answer_with_retrieval(rag_session, question, product.barcode, product=product)
        assert result.product_evidence["version"] == product.version_id and not result.citations
        assert term in result.answer and not result.abstained
    product.ingredients_text = None
    result = await answer_with_retrieval(rag_session, "Có chứa diếp cá không?", product.barcode, product=product)
    assert result.abstained and not result.citations and "fish" not in result.answer


async def test_vegetable_facts_retain_units_and_direct_citations(rag_session):
    answer = await answer_with_retrieval(rag_session, "rau diếp cá")
    assert "Houttuynia cordata" in answer.nutrition.introduction
    item, = answer.nutrition.items
    assert answer.citations[item.citation - 1].source == "diep_ca_composition.md"
    assert [(f.label, f.amount) for f in item.facts] == [
        ("Năng lượng", "22 kcal"), ("Đạm", "2,9 g"), ("Glucid", "2,7 g"),
        ("Xơ (celluloza)", "1,8 g"), ("Vitamin C", "68 mg"),
    ]
    for doc in load_documents():
        if not doc.filename.endswith("_composition.md"):
            continue
        query = "100 g " + doc.metadata["domains"][0]
        result = await answer_with_retrieval(rag_session, query)
        assert result.nutrition and result.nutrition.basis == "100 g phần ăn được", query
        for food in result.nutrition.items:
            assert all(f.amount in result.citations[food.citation - 1].snippet for f in food.facts), query
