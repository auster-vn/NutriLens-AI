from __future__ import annotations

import asyncio
import json
from hashlib import sha256
from math import isclose
from pathlib import Path

from app.core.config import get_settings
from app.core.models import LabelOcrEvaluationRun, ProductLabelExtraction
from app.products.label_extraction import LabelImageError, OcrUnavailableError, extract_label, parse_label_text
from app.products.label_ocr.preprocessing import preprocess_image
from app.products.label_ocr.providers import PaddleOcrProvider, TesseractProvider
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

DEFAULT_DATASET = Path(__file__).resolve().parents[5] / "data" / "benchmarks" / "label_ocr_v2.json"


def load_benchmark(path: Path = DEFAULT_DATASET) -> tuple[dict, str]:
    raw = path.read_bytes()
    dataset = json.loads(raw)
    digest = sha256(raw)
    for case in sorted(dataset.get("cases", []), key=lambda item: item["id"]):
        image_path = case.get("image_path")
        if image_path:
            digest.update((path.parent / image_path).read_bytes())
    return dataset, digest.hexdigest()


async def evaluate_label_pipeline(session: AsyncSession, path: Path = DEFAULT_DATASET) -> LabelOcrEvaluationRun:
    dataset, dataset_hash = load_benchmark(path)
    case_results = []
    for case in dataset["cases"]:
        result = _evaluate_case(case)
        result["runtime_ocr"] = await _evaluate_runtime_providers(case, path.parent)
        if case.get("image_path"):
            result["image_pipeline"] = await evaluate_image(case, path.parent)
        case_results.append(result)
    confirmed = list(
        (
            await session.execute(select(ProductLabelExtraction).where(ProductLabelExtraction.status == "approved"))
        ).scalars()
    )
    seen = set()
    manifest = []
    for extraction in sorted(confirmed, key=lambda e: (e.barcode, e.image_sha256, e.id)):
        data = extraction.extracted_json or {}
        if not data.get("confirmation_request", {}).get("consent_evaluation") or extraction.image_sha256 in seen:
            continue
        seen.add(extraction.image_sha256)
        manifest.append(
            [
                extraction.barcode,
                extraction.image_sha256,
                extraction.extractor_version,
                data.get("confirmed"),
                data.get("nutriments"),
                data.get("allergens"),
            ]
        )
        case_results.append(_evaluate_confirmed_extraction(extraction))
    if manifest:
        dataset_hash = sha256((dataset_hash + json.dumps(manifest, sort_keys=True)).encode()).hexdigest()
    metrics = _aggregate(case_results)
    metrics["runtime_provider_cer"] = _aggregate_runtime_cer(case_results)
    images = [row["image_pipeline"] for row in case_results if "image_pipeline" in row]
    metrics["image_pipeline"] = image_metrics(images)
    settings = get_settings()
    readiness = {
        "layoutlm_or_ner_ready": len(case_results) >= settings.label_ocr_benchmark_min_cases_for_layoutlm
        and metrics["field_f1"] >= settings.label_ocr_benchmark_min_field_f1,
        "labeled_case_count": len(case_results),
        "required_case_count": settings.label_ocr_benchmark_min_cases_for_layoutlm,
        "field_f1": metrics["field_f1"],
        "required_field_f1": settings.label_ocr_benchmark_min_field_f1,
        "recommendation": "Collect and review more real package labels before training LayoutLMv3/NER.",
    }
    run = LabelOcrEvaluationRun(
        dataset_name=dataset["name"],
        dataset_hash=dataset_hash,
        providers=["tesseract", "paddleocr", "ensemble"],
        metrics_json=metrics,
        case_results=case_results,
        readiness_json=readiness,
    )
    session.add(run)
    await session.commit()
    await session.refresh(run)
    return run


def image_metrics(images: list[dict]) -> dict:
    correct = sum(row["correct_count"] for row in images)
    expected = sum(row["expected_count"] for row in images)
    detected = sum(len(set(row["actual_fields"]) & set(row["expected_fields"])) for row in images)
    predicted = sum(len(row["actual_fields"]) for row in images)
    reported = sum(row["reported_count"] for row in images)
    return {
        "image_count": len(images),
        "succeeded": sum(row["status"] == "succeeded" for row in images),
        "unavailable": sum(row["status"] == "unavailable" for row in images),
        "failed": sum(row["status"] == "failed" for row in images),
        "fields_correct": correct,
        "fields_expected": expected,
        "field_accuracy": round(correct / expected, 4) if expected else None,
        "fields_detected": detected,
        "fields_predicted": predicted,
        "field_f1": round(2 * detected / (predicted + expected), 4) if predicted + expected else None,
        "wrong_prefills": sum(row["wrong_prefills"] for row in images),
        "normalized_fields_reported": reported,
        "needs_review": sum(bool(row.get("validation_issues")) or row["status"] != "succeeded" for row in images),
        "unexpected_normalizations": sum(len(row["unexpected_normalizations"]) for row in images),
        "missed_allergens": sum(len(row["missed_allergens"]) for row in images),
        "unexpected_allergens": sum(len(row["unexpected_allergens"]) for row in images),
        "trace_errors": sum(len(row["trace_errors"] or []) for row in images),
    }


def _evaluate_case(case: dict) -> dict:
    provider_cer = {
        provider: _cer(case["ground_truth_text"], hypothesis)
        for provider, hypothesis in case.get("ocr_text_by_provider", {}).items()
    }
    text = case["ground_truth_text"]
    parsed = parse_label_text(text if "\n" in text else _restore_lines(text))
    return {
        "id": case["id"],
        "language": case["language"],
        "difficulty": case["difficulty"],
        "provider_cer": provider_cer,
        "best_provider": "reference_transcript",
        **_field_scores(case["expected"], parsed.nutriments, parsed.fields, parsed.allergens, parsed.traces),
    }


def _field_scores(
    expected: dict, nutrients: dict, fields: dict, allergens: list[str], traces: list[str] | None = None
) -> dict:
    reference = expected.get("nutriments", {})
    observations = expected.get("observations", {})
    expected_keys = set(observations or reference)
    actual_keys = {key for key in fields if key.endswith(("_100g", "_100ml"))} if observations else set(nutrients)
    shared = expected_keys & actual_keys
    correct = 0
    correctly_reported = 0
    for key in shared:
        target_value = reference.get(key)
        predicted = nutrients.get(key)
        if target_value is None:
            value_correct = predicted is None
        else:
            value_correct = _is_number(predicted) and isclose(
                float(predicted), float(target_value), rel_tol=0.005, abs_tol=0.0001
            )
        observed = fields.get(key, {})
        matches_observation = all(
            str(observed.get(attr)).casefold().replace(",", ".") == str(value).casefold().replace(",", ".")
            for attr, value in observations.get(key, {}).items()
            if attr != "serving_size"
        )
        if "serving_size" in observations.get(key, {}):
            matches_observation &= observed.get("serving_size") == observations[key]["serving_size"]
        correct += value_correct and matches_observation
        correctly_reported += key in nutrients and value_correct and matches_observation
    expected_allergens = set(expected.get("allergens", []))
    missed = expected_allergens - set(allergens)
    return {
        "field_precision": round(len(shared) / max(1, len(actual_keys)), 4),
        "field_recall": round(len(shared) / max(1, len(expected_keys)), 4),
        "field_f1": round(2 * len(shared) / max(1, len(actual_keys) + len(expected_keys)), 4),
        "numeric_accuracy": round(correct / max(1, len(expected_keys)), 4),
        "correct_count": correct,
        "reported_count": len(nutrients),
        "wrong_prefills": len(nutrients) - correctly_reported,
        "expected_count": len(expected_keys),
        "expected_fields": sorted(expected_keys),
        "actual_fields": sorted(actual_keys),
        "unexpected_normalizations": sorted(set(nutrients) - set(reference)),
        "missed_allergens": sorted(missed),
        "unexpected_allergens": sorted(set(allergens) - expected_allergens),
        "trace_errors": sorted(set(expected["traces"]) ^ set(traces or [])) if "traces" in expected else None,
        "allergen_recall": round(1 - len(missed) / len(expected_allergens), 4) if expected_allergens else None,
    }


async def evaluate_image(case: dict, directory: Path) -> dict:
    try:
        document, parsed = await extract_label((directory / case["image_path"]).read_bytes())
    except (OcrUnavailableError, LabelImageError, RuntimeError, ValueError, TimeoutError) as exc:
        return {
            "status": "unavailable" if isinstance(exc, OcrUnavailableError) else "failed",
            "error": str(exc),
            **_field_scores(case["expected"], {}, {}, []),
        }
    return {
        "status": "succeeded",
        "provider": document.provider,
        "cer": _cer(case["ground_truth_text"], document.text) if case.get("ground_truth_text") else None,
        "validation_issues": parsed.validation_issues,
        "provider_runs": document.provider_runs,
        **_field_scores(case["expected"], parsed.nutriments, parsed.fields, parsed.allergens, parsed.traces),
    }


def _evaluate_confirmed_extraction(extraction: ProductLabelExtraction) -> dict:
    predicted = extraction.extracted_json or {}
    return {
        "id": f"confirmed-{extraction.id}",
        "language": "unknown",
        "difficulty": "production_correction",
        "provider_cer": {},
        "runtime_ocr": {},
        "best_provider": extraction.ocr_provider,
        **_field_scores(
            predicted.get("confirmed") or {},
            predicted.get("nutriments") or {},
            predicted.get("fields") or {},
            predicted.get("allergens") or [],
        ),
    }


def _aggregate(cases: list[dict]) -> dict:
    providers = sorted({provider for case in cases for provider in case["provider_cer"]})
    provider_cer = {
        provider: round(
            sum(case["provider_cer"][provider] for case in cases if provider in case["provider_cer"])
            / max(1, sum(provider in case["provider_cer"] for case in cases)),
            4,
        )
        for provider in providers
    }

    def mean(key: str) -> float:
        values = [case[key] for case in cases if case[key] is not None]
        return round(sum(values) / max(1, len(values)), 4)

    return {
        "case_count": len(cases),
        "provider_cer": provider_cer,
        "field_precision": mean("field_precision"),
        "field_recall": mean("field_recall"),
        "field_f1": mean("field_f1"),
        "numeric_accuracy": mean("numeric_accuracy"),
        "allergen_recall": mean("allergen_recall"),
    }


async def _evaluate_runtime_providers(case: dict, dataset_directory: Path) -> dict:
    image_path = case.get("image_path")
    if not image_path:
        return {}
    image_bytes = (dataset_directory / image_path).read_bytes()
    try:
        preprocessed = preprocess_image(image_bytes)
    except (LabelImageError, ValueError) as exc:
        return {p.name: {"status": "failed", "error": str(exc)} for p in (TesseractProvider(), PaddleOcrProvider())}
    image = preprocessed.variants["enhanced"]
    results = {}
    for provider in (TesseractProvider(), PaddleOcrProvider()):
        if not provider.available():
            results[provider.name] = {"status": "unavailable"}
            continue
        try:
            document = await asyncio.wait_for(
                asyncio.to_thread(provider.recognize, image, "enhanced"),
                timeout=20,
            )
        except Exception as exc:  # noqa: BLE001
            results[provider.name] = {"status": "failed", "error": str(exc)}
        else:
            results[provider.name] = {
                "status": "succeeded",
                "cer": _cer(case["ground_truth_text"], document.text),
                "confidence": document.confidence,
                "word_count": len(document.words),
            }
    return results


def _aggregate_runtime_cer(cases: list[dict]) -> dict:
    providers = {
        provider
        for case in cases
        for provider, result in case.get("runtime_ocr", {}).items()
        if result.get("status") == "succeeded"
    }
    return {
        provider: round(
            sum(
                case["runtime_ocr"][provider]["cer"]
                for case in cases
                if case.get("runtime_ocr", {}).get(provider, {}).get("status") == "succeeded"
            )
            / sum(case.get("runtime_ocr", {}).get(provider, {}).get("status") == "succeeded" for case in cases),
            4,
        )
        for provider in sorted(providers)
    }


def _cer(reference: str, hypothesis: str) -> float:
    reference, hypothesis = reference.casefold(), hypothesis.casefold()
    previous = list(range(len(hypothesis) + 1))
    for row, ref_char in enumerate(reference, start=1):
        current = [row]
        for column, hyp_char in enumerate(hypothesis, start=1):
            current.append(min(current[-1] + 1, previous[column] + 1, previous[column - 1] + (ref_char != hyp_char)))
        previous = current
    return round(previous[-1] / max(1, len(reference)), 4)


def _restore_lines(text: str) -> str:
    headings = (
        "Thành phần",
        "THÀNH PHẦN",
        "Ingredients",
        "DINH DƯỠNG",
        "Dinh dưỡng",
        "Nutrition",
        "Energy",
        "Năng lượng",
        "Protein",
        "Chất đạm",
        "Fat",
        "Chất béo",
        "Carbohydrate",
        "Sugars",
        "Đường",
        "Sodium",
        "Natri",
    )
    restored = text
    for heading in headings:
        restored = restored.replace(f" {heading}", f"\n{heading}")
    return restored


def _is_number(value: object) -> bool:
    try:
        float(value)
    except (TypeError, ValueError):
        return False
    return True
