"""Replay new Vietnamese label questions on the public, annotated OFF test split.

A readable 100 g header is required. Reject mixed mass/volume headers and
ambiguous duplicate quantities. Only label-to-answer correctness is scored.
"""

import argparse
import asyncio
import hashlib
import json
import re

from app.core.models import Base
from app.products.catalog import version_id
from app.rag.runtime import answer_with_retrieval
from app.rag.text import fold_vietnamese
from app.schemas.products import ProductOut
from calibrate_label_reader import REVISION, annotated_spans, quantity, source_rows
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

TOPICS = {
    "PROTEINS": ("proteins", "đạm"),
    "SUGARS": ("sugars", "đường"),
    "SODIUM": ("sodium", "natri"),
    "FIBER": ("fiber", "chất xơ"),
    "FAT": ("fat", "chất béo"),
    "CARBOHYDRATES": ("carbohydrates", "chất bột đường"),
}


async def check(args):
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    totals = {"labels": 0, "facts": 0, "correct": 0, "missing_queries": 0, "missing_refused": 0}
    async with AsyncSession(engine) as session:
        for row, tags in source_rows(args):
            text = " ".join(t.strip() for t in row["tokens"]).lower()
            if not re.search(r"\b100\s*g\b", text) or re.search(r"\b100\s*(?:ml|cl)\b", text):
                continue
            facts = {}
            for name, tokens, _ in annotated_spans(row, tags):
                topic = name.removesuffix("_100G")
                amount = quantity("".join(tokens))
                if topic in TOPICS and topic != name and amount and amount[1] in {"g", "mg"}:
                    facts.setdefault(topic, set()).add(amount[0] / (1000 if amount[1] == "mg" else 1))
            values = {k: next(iter(v)) for k, v in facts.items() if len(v) == 1}
            if not values:
                continue
            gtin = row["meta"]["barcode"]
            payload = {
                "barcode": gtin,
                "name": "Nhãn " + gtin,
                "source": row["meta"]["image_url"],
                "nutriments": {TOPICS[k][0] + "_100g": v for k, v in values.items()},
            }
            product = ProductOut(**payload, version_id=version_id(payload))
            topic = sorted(values)[int(hashlib.sha256(gtin.encode()).hexdigest()[:8], 16) % len(values)]
            question = f"Mình muốn biết {TOPICS[topic][1]} tính trên 100 g của gói này."
            for q in (question, fold_vietnamese(question)):
                answer = await answer_with_retrieval(session, q, gtin, product=product)
                evidence = answer.product_evidence or {}
                hit = re.search(r"(?<![\d.,<>−-])" + re.escape(f"{values[topic]:g} g/100 g") + r"(?!\w)", answer.answer)
                totals["facts"] += 1
                totals["correct"] += int(
                    bool(
                        hit
                        and not answer.abstained
                        and evidence.get("barcode") == gtin
                        and evidence.get("version") == product.version_id
                        and evidence.get("source") == product.source
                    )
                )
            totals["labels"] += 1
            missing = next((k for k in TOPICS if k not in values), None)
            if missing:
                question = f"Nhãn này ghi bao nhiêu {TOPICS[missing][1]} trong 100 g?"
                answer = await answer_with_retrieval(session, question, gtin, product=product)
                totals["missing_queries"] += 1
                totals["missing_refused"] += int(answer.abstained and "Thiếu dữ liệu" in answer.answer)
    await engine.dispose()
    return {"source_revision": REVISION, **totals}


if __name__ == "__main__":
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", required=True, type=Path)
    parser.set_defaults(action="test")
    print(json.dumps(asyncio.run(check(parser.parse_args()))))
