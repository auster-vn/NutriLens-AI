from collections import Counter, defaultdict

from app.rag.benchmark import load_pilot_benchmark
from app.rag.evaluation import _contains_label_fact
from app.rag.text import fold_vietnamese


def test_pilot_splits_keep_intents_and_pairs_together():
    dev, dev_hash = load_pilot_benchmark("dev")
    holdout, holdout_hash = load_pilot_benchmark("holdout")
    assert (len(dev), len(holdout)) == (80, 40)
    assert dev_hash != holdout_hash
    assert Counter(row["slice"] for row in dev + holdout) == {
        "label": 40, "mixed": 30, "knowledge": 30, "insufficient": 20,
    }
    for key in ("id", "pair_id", "intent_group", "barcode"):
        assert {r[key] for r in dev if key in r}.isdisjoint(r[key] for r in holdout if key in r)
    for cases in (dev, holdout):
        assert len({row["id"] for row in cases}) == len(cases)
        pairs = defaultdict(list)
        for row in cases:
            pairs[row["pair_id"]].append(row)
            if "barcode" in row:
                assert len(row["label"]["version_id"]) == 64
            if row["slice"] == "mixed":
                assert row["explanation_any"] and row["expected_sources"] and row["expected_label_fact"]
        for members in pairs.values():
            assert len(members) == 2 and {r["variant"] for r in members} == {"plain", "vi"}
            assert len({fold_vietnamese(r["question"]) for r in members}) == 1


def test_label_score_requires_exact_value_unit_basis_and_visible_identity():
    gtin = "0200000000015"
    assert _contains_label_fact(f"Mẫu ({gtin}). đường 6 g/100 g.", "đường 6 g/100 g", gtin)
    for text in (
        "0200000000022. đường 6 g/100 g.", "đường 16 g/100 g.", "đường <6 g/100 g.",
        "đường 6 g/100 ml.", "đường 6 mg/100 g.", "đường 6 g/100 gói.",
    ):
        assert not _contains_label_fact(text, "đường 6 g/100 g", gtin)


def test_pilot_comparison_requires_pinned_catalog_questions_and_corpus():
    from app.rag.evaluation import matching_pilot_snapshot

    baseline = {"artifact_snapshot": {"dataset_hash": "questions+catalog", "corpus_hash": "corpus-1"}}
    assert matching_pilot_snapshot(baseline, baseline)
    assert not matching_pilot_snapshot(baseline, {"artifact_snapshot": {"dataset_hash": "questions+catalog"}})
    for key in ("dataset_hash", "corpus_hash"):
        changed = {"artifact_snapshot": {**baseline["artifact_snapshot"], key: "changed"}}
        assert not matching_pilot_snapshot(changed, baseline)
