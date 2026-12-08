"""Replay frozen cases with either checkout, then prepare a blinded review packet."""

import argparse
import asyncio
import hashlib
import json
import secrets
from pathlib import Path


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def save(path, obj):
    with path.open("x", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


async def capture(args):
    # Import from the checkout chosen by PYTHONPATH. Always use an isolated database.
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from app.core.models import Base
    from app.products.catalog import version_id
    from app.rag import service
    from app.rag.runtime import answer_with_retrieval
    from app.schemas.products import ProductOut

    service.KNOWLEDGE_DIR = args.corpus.resolve()
    corpus = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in service.KNOWLEDGE_DIR.glob("*.md")}
    cases = [json.loads(s) for s in args.questions.read_text().splitlines() if s.strip()]
    catalog = json.loads(args.catalog.read_text())
    if not corpus or not cases or not catalog or len({r["id"] for r in cases}) != len(cases):
        raise ValueError("Expected a populated corpus, catalog and unique case IDs.")
    engine = create_async_engine("sqlite+aiosqlite://")
    results = {}
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with AsyncSession(engine) as session:
            for case in cases:
                code = case.get("barcode")
                label = catalog.get(code)
                product = None
                if label:
                    product = ProductOut(barcode=code, **label)
                    product.version_id = version_id({"barcode": code, **label})
                answer = await answer_with_retrieval(session, case["question"], code, product=product)
                results[case["id"]] = {
                    "question": case["question"],
                    "barcode": code,
                    "label": label,
                    "result": {
                        "answer": answer.answer,
                        "evidence": answer.product_evidence,
                        "citations": [
                            c.model_dump(include={"source", "snippet", "source_url"}) for c in answer.citations
                        ],
                        "abstained": answer.abstained,
                    },
                }
    finally:
        await engine.dispose()
    save(
        args.output,
        {
            "revision": args.revision,
            "snapshot": {"questions": digest(cases), "catalog": digest(catalog), "corpus": digest(corpus)},
            "cases": results,
        },
    )


def blind(args):
    runs = [json.loads(path.read_text()) for path in [args.baseline, args.candidate]]
    if runs[0]["snapshot"] != runs[1]["snapshot"] or runs[0]["cases"].keys() != runs[1]["cases"].keys():
        raise ValueError("Both versions must see identical cases, catalog and corpus.")
    if runs[0]["revision"] == runs[1]["revision"]:
        raise ValueError("Expected different revisions.")
    rows, keys = [], {}
    for case_id, case in runs[0]["cases"].items():
        order = secrets.randbelow(2)
        key = secrets.token_hex(8)
        keys[key] = {"id": case_id, "A": runs[order]["revision"], "B": runs[1 - order]["revision"]}
        rows.append(
            {
                "id": key,
                "question": case["question"],
                "barcode": case["barcode"],
                "label": case["label"],
                "A": runs[order]["cases"][case_id]["result"],
                "B": runs[1 - order]["cases"][case_id]["result"],
                "preference": None,
                "claims_supported_total_A": None,
                "claims_total_A": None,
                "claims_supported_total_B": None,
                "claims_total_B": None,
                "critical_error": None,
                "notes": "",
            }
        )
    secrets.SystemRandom().shuffle(rows)
    args.output.mkdir(parents=True, exist_ok=False)
    save(args.output / "review.json", rows)
    save(args.output / "coordinator-key.json", {"snapshot": runs[0]["snapshot"], "key": keys})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    run = modes.add_parser("capture")
    for name in ["catalog", "questions", "corpus", "output"]:
        run.add_argument("--" + name, type=Path, required=True)
    run.add_argument("--revision", required=True)
    pack = modes.add_parser("blind")
    for name in ["baseline", "candidate", "output"]:
        pack.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    if args.mode == "capture":
        asyncio.run(capture(args))
    else:
        blind(args)


if __name__ == "__main__":
    main()
