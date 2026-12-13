import json
from hashlib import sha256
from pathlib import Path

from app.products.catalog import version_id
from app.rag.evaluation import load_evaluation_cases

REPO_ROOT = Path(__file__).resolve().parents[4]
EVALUATION_DIR = REPO_ROOT / "tests" / "evaluation"
CORE_BENCHMARK_FILES = (
    "nutrition_rag_questions.jsonl",
    "mixed_product_rag_questions.jsonl",
    "abstain_cases.jsonl",
    "rag_benchmark_v2.jsonl",
    "everyday_food_questions.jsonl",
    "vietnamese_food_names.jsonl",
)


def load_core_benchmark() -> tuple[list[dict], str]:
    return load_evaluation_cases([EVALUATION_DIR / filename for filename in CORE_BENCHMARK_FILES])


def load_release_benchmark() -> tuple[list[dict], str]:
    return load_evaluation_cases([EVALUATION_DIR / name for name in (*CORE_BENCHMARK_FILES, "vi3_dev.jsonl")])


def load_pilot_benchmark(split: str) -> tuple[list[dict], str]:
    """Load only the requested split; inputs and reference labels are pinned offline."""
    if split not in {"dev", "holdout"}:
        raise ValueError("Expected dev or holdout.")
    cases, questions_hash = load_evaluation_cases([EVALUATION_DIR / f"pilot_vi_{split}.jsonl"])
    catalog_bytes = (EVALUATION_DIR / "pilot_vi_catalog.json").read_bytes()
    catalog = json.loads(catalog_bytes)
    for case in cases:
        if barcode := case.get("barcode"):
            label = catalog[barcode]
            case["label"] = {**label, "version_id": version_id({"barcode": barcode, **label})}
    digest = sha256(f"pilot-vi-v1:{questions_hash}:".encode() + catalog_bytes).hexdigest()
    return cases, digest
