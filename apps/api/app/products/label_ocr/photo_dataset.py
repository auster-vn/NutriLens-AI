"""Replay the licensed package-photo sample separately from developer OCR fixtures."""

import argparse
import asyncio
import hashlib
import json
import re
import tempfile
from collections import Counter
from math import sqrt
from pathlib import Path
from urllib.request import Request, urlopen

from app.products.label_extraction import LabelImageError, OcrUnavailableError, extract_label
from app.products.label_ocr.benchmark import DEFAULT_DATASET, evaluate_image, image_metrics

MANIFEST = DEFAULT_DATASET.with_name("pilot_label_photos.json")
SPLITS = ("development", "holdout")


def validate_index(rows: list[dict]) -> None:
    counts = Counter(row["split"] for row in rows)
    if counts != {"development": 50, "holdout": 30}:
        raise ValueError(f"Expected a 50/30 photo split, found {counts}")
    for key in ("gtin", "sha256"):
        if len({row[key] for row in rows}) != len(rows):
            raise ValueError(f"Duplicate {key}")
    groups: dict[str, str] = {}
    for row in rows:
        if groups.setdefault(row["group"], row["split"]) != row["split"]:
            raise ValueError(f"Group occurs in both splits: {row['group']}")
        if not re.fullmatch(r"\d{13}", row["gtin"]) or not re.fullmatch(r"[0-9a-f]{64}", row["sha256"]):
            raise ValueError("Invalid photograph identifier")
        if not row["url"].startswith("https://images.openfoodfacts.org/images/products/"):
            raise ValueError("Unexpected photograph source")


def cached_image(row: dict, cache: Path, *, fetch: bool) -> Path:
    target = cache / (row["gtin"] + ".jpg")
    if not target.is_file() and fetch:
        target.parent.mkdir(parents=True, exist_ok=True)
        request = Request(row["url"], headers={"User-Agent": "NutriLens-pilot/1 (github.com/auster-vn/NutriLens-AI)"})
        with urlopen(request, timeout=45) as response:
            data = response.read(24_000_001)
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError(f"Upstream file changed: {row['gtin']}")
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as tmp:
            tmp.write(data)
        Path(tmp.name).replace(target)
    if hashlib.sha256(target.read_bytes()).hexdigest() != row["sha256"]:
        raise ValueError(f"Cache checksum mismatch: {row['gtin']}")
    return target


def validate_reviews(rows: list[dict], reviews: list[dict]) -> dict[str, dict]:
    by_id = {review["gtin"]: review for review in reviews}
    if len(by_id) != len(reviews) or set(by_id) != {row["gtin"] for row in rows}:
        raise ValueError("Each photo in the requested split needs exactly one reviewed annotation")
    double_reviews = 0
    for row in rows:
        gtin = row["gtin"]
        review = by_id[gtin]
        if review.get("image_sha256") != row["sha256"] or not review.get("reviewer"):
            raise ValueError(f"Missing reviewer or mismatched image: {gtin}")
        double = bool(review.get("second_reviewer") and review["second_reviewer"] != review["reviewer"])
        double_reviews += double
        if not review.get("packaging_group_checked") or not review.get("language") or not review.get("difficulty"):
            raise ValueError(f"Missing packaging, language or difficulty review: {gtin}")
        if review.get("disputed") and not (double and review.get("resolution")):
            raise ValueError(f"Unresolved disagreement: {gtin}")
        if review.get("allergen_line") not in {"readable", "absent", "unreadable"}:
            raise ValueError(f"Missing allergen line status: {gtin}")
        if not isinstance(review.get("unreadable_fields"), list):
            raise ValueError(f"Missing unreadable field annotation: {gtin}")
        expected = review["expected"]
        if not isinstance(expected.get("observations"), dict) or not isinstance(expected.get("nutriments"), dict):
            raise ValueError(f"Missing field annotations: {gtin}")
        if not set(expected["nutriments"]).issubset(expected["observations"]):
            raise ValueError(f"Normalized value without label evidence: {gtin}")
        for key, obs in expected["observations"].items():
            box = review.get("field_boxes", {}).get(key)
            if (
                not isinstance(box, list)
                or len(box) != 4
                or not (0 <= box[0] < box[2] <= row["width"] and 0 <= box[1] < box[3] <= row["height"])
            ):
                raise ValueError(f"Missing or invalid source box: {gtin}/{key}")
            if not obs.get("raw_value") or obs.get("basis") not in {"unknown", "serving", "100g", "100ml"}:
                raise ValueError(f"Missing raw value or denominator: {gtin}/{key}")
        if not all(isinstance(expected.get(key), list) for key in ("allergens", "traces")):
            raise ValueError(f"Annotate explicit and possible allergen statements: {gtin}")
    if double_reviews * 5 < len(rows):
        raise ValueError("Each split requires independent second review of at least 20% of photos")
    return by_id


def wilson(correct: int, total: int) -> list[float] | None:
    if not total:
        return None
    p, z = correct / total, 1.96
    scale = 1 + z * z / total
    center = (p + z * z / (2 * total)) / scale
    radius = z / scale * sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    return [round(max(0, center - radius), 4), round(min(1, center + radius), 4)]


async def score(rows: list[dict], reviews: dict[str, dict], cache: Path) -> dict:
    results = []
    for row in rows:
        image = cached_image(row, cache, fetch=False)
        review = reviews[row["gtin"]]
        result = await evaluate_image(dict(review, image_path=image.name), cache)
        results.append(dict(result, gtin=row["gtin"], language=review["language"], difficulty=review["difficulty"]))
    totals = image_metrics(results)
    totals["field_accuracy_wilson95"] = wilson(totals["fields_correct"], totals["fields_expected"])
    return {
        "metrics": totals,
        "by_difficulty": {
            k: image_metrics([r for r in results if r["difficulty"] == k])
            for k in sorted({r["difficulty"] for r in results})
        },
        "language_counts": dict(Counter(r["language"] for r in results)),
        "cases": results,
    }


async def probe_development(rows: list[dict], cache: Path) -> dict:
    # This path uses no expected values; recognition does not imply a correct reading.
    results = []
    for row in rows:
        path = cached_image(row, cache, fetch=False)
        try:
            document, parsed = await extract_label(path.read_bytes())
        except (LabelImageError, OcrUnavailableError, ValueError, RuntimeError, TimeoutError) as exc:
            results.append({"gtin": row["gtin"], "status": type(exc).__name__})
        else:
            results.append(
                {
                    "gtin": row["gtin"],
                    "status": "succeeded",
                    "provider": document.provider,
                    "normalized_fields": len(parsed.nutriments),
                    "validation_issues": len(parsed.validation_issues),
                }
            )
    return {"outcomes": dict(Counter(r["status"] for r in results)), "cases": results}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("fetch", "template", "probe", "score"))
    parser.add_argument("--split", required=True, choices=SPLITS)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--reviews", type=Path, help="Approved annotation JSON array for exactly this split")
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    args = parser.parse_args()
    manifest = args.manifest.read_bytes()
    rows = json.loads(manifest)["photos"]
    validate_index(rows)
    rows = [r for r in rows if r["split"] == args.split]
    report = {"split": args.split, "manifest_sha256": hashlib.sha256(manifest).hexdigest(), "photo_count": len(rows)}
    if args.action == "template":
        template = [
            {
                "gtin": r["gtin"],
                "image_sha256": r["sha256"],
                "image_url": r["url"],
                "source_product": r["source_product"],
                "reviewer": "",
                "second_reviewer": "",
                "language": "",
                "difficulty": "",
                "packaging_group_checked": False,
                "ground_truth_text": "",
                "field_boxes": {},
                "unreadable_fields": [],
                "allergen_line": "",
                "expected": {"observations": {}, "nutriments": {}, "allergens": [], "traces": []},
            }
            for r in rows
        ]
        print(json.dumps(template, indent=2, ensure_ascii=False))
        return
    if not args.cache:
        parser.error("This action requires --cache")
    if args.action == "fetch":
        for row in rows:
            cached_image(row, args.cache, fetch=True)
    elif args.action == "probe":
        if args.split != "development":
            parser.error("unscored exploratory runs use the development split")
        report.update(asyncio.run(probe_development(rows, args.cache)))
    else:
        if not args.reviews:
            parser.error("score requires --reviews")
        gold = args.reviews.read_bytes()
        reviews = validate_reviews(rows, json.loads(gold))
        report["reviews_sha256"] = hashlib.sha256(gold).hexdigest()
        report.update(asyncio.run(score(rows, reviews, args.cache)))
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
