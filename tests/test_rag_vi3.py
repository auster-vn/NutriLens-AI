"""Guard unit parsing, traceability and publication for the Vietnamese pipeline."""
import hashlib
import json
from dataclasses import replace
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest
from app.data.freshness import review_due
from app.rag.benchmark import load_core_benchmark, load_release_benchmark
from app.rag.food_tables import TABLES
from app.rag.pipeline import ingest_knowledge_release
from app.rag.runtime import answer_with_retrieval, follow_up_query
from app.rag.service import load_documents
from app.schemas.products import ProductOut


def test_technical_review_is_pinned_and_unknowns_do_not_turn_into_zero():
    path = Path("apps/api/data/food_tables/nin.csv")
    report = json.loads(path.with_suffix(".manifest.json").read_text())
    assert hashlib.sha256(path.read_bytes()).hexdigest() == report["csv_sha256"]
    foods = {s.metadata["food_code"]: s.metadata for s in TABLES}
    assert set(report["rejected"]).isdisjoint(foods)
    included = {k for k, state in report["sugar"].items() if state == "technical_check"}
    assert len(included) == 77 and len(report["verify_zeros"]) == 52
    assert {k for k, v in foods.items() if "sugar" in v["values"]} == included | {"us20045"}
    for code in included:
        obs = foods[code]
        assert obs["basis"] == "100g"
        assert 0 < Decimal(obs["values"]["sugar"]) <= Decimal(obs["values"]["carbohydrate"])
    assert len(load_release_benchmark()[0]) == len(load_core_benchmark()[0]) + 120


async def test_reference_slice_including_unspaced_grams(rag_session):
    for doc in [s for s in TABLES if s.metadata["basis"] == "100g"][::21]:
        meta = doc.metadata
        energy = (Decimal(meta["values"]["energy"]) * 2).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
        expected = format(energy.normalize(), "f").replace(".", ",") + " kcal"
        for amount in ("200g", "200gr", "200 gr", "200 grams", "0,2 kg"):
            q = f"{amount} {meta['food_name']} bao nhiêu calo?"
            a = await answer_with_retrieval(rag_session, q)
            assert a.nutrition and a.nutrition.basis == "200 g phần ăn được", q
            assert doc.filename in {c.source for c in a.citations}
            assert expected in {v.amount for f in a.nutrition.items for v in f.facts}


@pytest.mark.parametrize("mass", ["-200gr", "0gr", "100-200gr", "1/2gr", "200-250 grams", "1.000gr",
                                  "200ml", "50gr + 120gr", "7500gr", "200mg", "15oz", "1 kg + 200g"])
async def test_invalid_mass_never_defaults_to_reference(rag_session, mass):
    answer = await answer_with_retrieval(rag_session, f"{mass} ức gà bao nhiêu đạm?")
    assert answer.abstained and not answer.citations and not answer.nutrition


@pytest.mark.parametrize("published", [False, True])
async def test_identity_partial_follow_up_and_meal(rag_session, published):
    release = (await ingest_knowledge_release(rag_session)).id if published else None

    async def ask(q):
        return await answer_with_retrieval(rag_session, q, release_id=release)

    for q in ("100g táo tàu", "cá hồi hun khói", "ức gà áp chảo", "bò kho 100g", "100g táo Mỹ",
              "100 g ức gà air fryer", "1/2gr cá hồi", "200mg ức gà", "100g táo tây có bao nhiêu đường bổ sung"):
        a = await ask(q)
        assert a.abstained and not a.citations, (q, a.answer)
    assert "hay" in (await ask("bo kho bao nhieu dam")).answer
    assert (await ask("thịt bò khô bao nhiêu đạm")).citations[0].source == "nin_vpf_000447.md"
    assert (await ask("thịt bò kho bao nhiêu đạm")).citations[0].source == "nin_vpf_000053.md"
    assert "10,39 g đường tổng số" in (await ask("100g táo tây có bao nhiêu đường")).answer
    partial = await ask("150gr ức gà có bao nhiêu đạm và đường?")
    assert partial.partial and not partial.abstained and "34,29 g đạm" in partial.answer
    assert "đường tổng số" in partial.nutrition.note
    ctx = partial.follow_up.model_dump()
    assert "45,72 g đạm" in (await ask(follow_up_query("Còn 200g thì sao?", **ctx))).answer
    assert follow_up_query("200g cá hồi", **ctx) is None
    assert follow_up_query("200g", "arbitrary", []) is None
    total = await ask("Tính tổng calo 100g cơm trắng và 150g ức gà")
    assert "331 kcal" in total.nutrition.comparison and not total.follow_up
    assert len(total.citations) == 2
    assert "10,14 g đạm" in (await ask("So sánh đạm 150g cá hồi và 100g ức gà")).nutrition.comparison


def test_review_windows_do_not_renew_sources():
    today = date(2027, 1, 1)
    rows = [(str(n), {"expires_at": str(today + timedelta(days=n))}) for n in (-1, 0, 7, 8, 14, 15, 30, 31)]
    assert review_due(rows, today)["by_window"] == {"expired": 2, "7": 1, "14": 2, "30": 2}
    assert review_due([("invalid", {})], today)["by_window"] == {"invalid": 1}


async def test_loss_of_editorial_source_cannot_redirect_a_definition(rag_session, monkeypatch):
    q = "Nutri-Score là gì và dùng để so sánh thế nào?"
    assert (await answer_with_retrieval(rag_session, q)).citations[0].source == "nutriscore_explained.md"
    docs = [d if d.filename != "nutriscore_explained.md" else replace(
        d, metadata={**d.metadata, "expires_at": "2026-01-01"}) for d in load_documents()]
    monkeypatch.setattr("app.rag.pipeline.load_documents", lambda: docs)
    for release_id in [None, (await ingest_knowledge_release(rag_session)).id]:
        a = await answer_with_retrieval(rag_session, q, release_id=release_id)
        assert a.abstained and not a.citations
        product = ProductOut(barcode="0200000000011", nutriments={"sugars_100g": 6})
        b = await answer_with_retrieval(rag_session, "Đường bao nhiêu và Nutri-Score là gì?",
                                        product.barcode, product=product, release_id=release_id)
        assert b.partial and not b.citations and "6 g/100 g" in b.answer


async def test_old_review_batch_removal_keeps_only_independent_label_evidence(rag_session, monkeypatch):
    reviewed = {d.filename for d in load_documents() if d.metadata.get("review_method") == "ai-source-cross-check"}
    assert len(reviewed) == 10
    questions = [c for c in load_core_benchmark()[0] if reviewed.intersection(c.get("expected_sources", []))]
    docs = [d for d in load_documents() if d.filename not in reviewed]
    monkeypatch.setattr("app.rag.pipeline.load_documents", lambda: docs)
    assert len(questions) == 13
    for c in questions:
        code = c.get("barcode")
        product = ProductOut(barcode=code, **c["label"]) if code else None
        a = await answer_with_retrieval(rag_session, c["question"], code, product=product)
        assert not a.citations and (a.partial if product else a.abstained), c["id"]
