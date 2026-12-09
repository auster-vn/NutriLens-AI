"""Exercise the Render image against the isolated PostgreSQL CI smoke database."""

import asyncio
import json
import sys
from io import BytesIO

from app.core.database import SessionLocal
from app.products.label_extraction import extract_label
from app.rag.benchmark import load_pilot_benchmark
from app.rag.gate import evaluate_release_gate
from app.rag.pipeline import active_release
from PIL import Image, ImageDraw, ImageFont


def reference_label() -> bytes:
    image = Image.new("RGB", (900, 650), "#918a75")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=48)
    draw.rectangle((55, 42, 845, 595), fill="#e6dfcc", outline="#302c25", width=6)
    draw.rectangle((62, 50, 838, 156), fill="#393830")
    draw.text((86, 72), "Nutrition per 100 g", font=font, fill="#fffdf4")
    for i, row in enumerate(("Protein    8 g", "Sugars    7.5 g", "Sodium    90 mg")):
        y = 200 + i * 116
        draw.text((92, y), row, font=font, fill="#191813")
        draw.line((86, y + 68, 814, y + 68), fill="#625f56", width=4)
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


async def check():
    document, result = await extract_label(reference_label())
    observed = {k: v.get("suggested_value") for k, v in result.fields.items() if v.get("requires_review")}
    ocr_ok = (document.provider == "rapidocr-latin" and not result.nutriments
              and observed.get("proteins_100g") == 8 and observed.get("sodium_100g") == 0.09)
    suites = {}
    async with SessionLocal() as session:
        release = await active_release(session)
        if release is None or release.version != "smoke-a":
            raise RuntimeError("Expected the isolated CI release after its rollback exercise")
        for split in ("dev", "holdout"):
            cases, digest = load_pilot_benchmark(split)
            decision = await evaluate_release_gate(
                session, release.id, cases, dataset_name=f"pilot-{split}", dataset_hash=digest,
            )
            suites[split] = decision.as_dict()
    print(json.dumps({"ocr": {"passed": ocr_ok, "provider": document.provider, "suggestions": observed},
                      "suites": suites}, ensure_ascii=False, indent=2))
    return ocr_ok and all(report["passed"] for report in suites.values())


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(check()) else 1)
