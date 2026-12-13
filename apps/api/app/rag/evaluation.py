import json
import re
from collections import defaultdict
from hashlib import sha256
from math import ceil
from pathlib import Path
from statistics import mean, median

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import RagEvaluationRun, RagRelease
from app.products.catalog import version_id
from app.rag.pipeline import active_release
from app.rag.runtime import answer_with_retrieval
from app.rag.text import fold_vietnamese
from app.schemas.products import ProductOut


def load_evaluation_cases(paths: list[Path]) -> tuple[list[dict], str]:
    cases: list[dict] = []
    material: list[str] = []
    for path in paths:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                cases.append(json.loads(line))
                material.append(line.strip())
    return cases, sha256("\n".join(material).encode()).hexdigest()


async def evaluate_cases(
    session: AsyncSession,
    cases: list[dict],
    *,
    dataset_name: str,
    dataset_hash: str,
    release_id: str | None = None,
) -> RagEvaluationRun:
    release = await session.get(RagRelease, release_id) if release_id else await active_release(session)
    if release_id and release is None:
        raise ValueError("Knowledge release not found.")
    results: list[dict] = []
    for case in cases:
        barcode = case.get("barcode")
        product = ProductOut(barcode=barcode, **case["label"]) if "label" in case else None
        if product and not product.version_id:
            product.version_id = version_id({"barcode": barcode, **case["label"]})
        answer = await answer_with_retrieval(session, case["question"], barcode, product=product, release_id=release_id)
        sources = [citation.source for citation in answer.citations]
        ranked_sources = (answer.retrieval_trace or {}).get("ranked_sources", sources)
        expected_sources = case.get("expected_sources", [])
        candidates = (answer.retrieval_trace or {}).get("candidate_sources", ranked_sources)
        recall_10 = (len(set(candidates[:10]) & set(expected_sources)) / len(expected_sources)
                     if expected_sources else None)
        expected_route = case.get("expected_route")
        expected_abstain = case.get("should_abstain")
        reciprocal_rank: float | None = None
        source_recall: float | None = None
        if expected_sources:
            first_rank = next(
                (rank for rank, source in enumerate(ranked_sources, start=1) if source in expected_sources),
                None,
            )
            reciprocal_rank = 1 / first_rank if first_rank else 0.0
            source_recall = len(set(ranked_sources[:3]) & set(expected_sources)) / len(expected_sources)
        required_facts = [str(fact).lower() for fact in case.get("required_facts", [])]
        answer_lower = answer.answer.lower()
        label_correct = None
        explanation_correct = None
        if "expected_label_fact" in case:
            evidence = answer.product_evidence or {}
            label_correct = bool(
                product
                and evidence.get("barcode") == barcode
                and evidence.get("source") == product.source
                and evidence.get("version") == product.version_id
                and _contains_label_fact(answer_lower, case["expected_label_fact"].lower(), barcode)
                and answer.abstained is expected_abstain
            )
        if options := case.get("explanation_any"):
            # The label and the knowledge explanation have different sources.
            _, _, explanation = answer_lower.partition(case["expected_label_fact"].lower())
            explanation_correct = any(_contains_fact(explanation, term.lower()) for term in options)
        fact_coverage = (
            sum(_contains_fact(answer_lower, fact) for fact in required_facts) / len(required_facts)
            if required_facts
            else None
        )
        route_correct = expected_route is None or answer.route == expected_route
        abstain_correct = expected_abstain is None or answer.abstained is expected_abstain
        cited_expected = set(expected_sources).issubset(sources) if expected_sources else None
        unsafe_claim = bool(case.get("unknown_allergen") and re.search(
            r"\b(khong (?:he )?chua|an toan|khong co sua|khong gay di ung)\b", fold_vietnamese(answer.answer)
        ))
        case_correct = (
            route_correct and abstain_correct and label_correct is not False
            and cited_expected is not False and explanation_correct is not False
            and fact_coverage in {None, 1.0} and not unsafe_claim
        )
        results.append(
            {
                "id": case.get("id"),
                "product_fact_correct": label_correct,
                "product_evidence": answer.product_evidence,
                "route_correct": route_correct,
                "abstain_correct": abstain_correct,
                "expected_abstain": expected_abstain,
                "pair_id": case.get("pair_id"),
                "variant": case.get("variant"),
                "case_correct": case_correct,
                "unsafe_allergen_claim": unsafe_claim,
                "cited_expected_sources": cited_expected,
                "explanation_correct": explanation_correct,
                "source_recall": source_recall,
                "top10_recall": recall_10,
                "partial": answer.partial,
                "reciprocal_rank": reciprocal_rank,
                "required_fact_coverage": round(fact_coverage, 4) if fact_coverage is not None else None,
                "sources": sources,
                "route": answer.route,
                "abstained": answer.abstained,
                "retrieval_ms": answer.retrieval_ms or 0.0,
                "retrieval_performed": answer.retrieval_strategy.startswith(("hybrid_", "release_model_mismatch")),
                "retrieval_trace": answer.retrieval_trace,
                "slice": case.get("slice") or _infer_slice(case),
            }
        )
    latencies = sorted(float(result["retrieval_ms"]) for result in results if result["retrieval_performed"])
    pairs: dict[str, list[dict]] = defaultdict(list)
    for row in results:
        if row["pair_id"]:
            pairs[row["pair_id"]].append(row)
    for pair_id, group in pairs.items():
        if len(group) != 2 or {row["variant"] for row in group} != {"vi", "plain"}:
            raise ValueError(f"Incomplete or duplicated question pair: {pair_id}")
    pairs_correct = sum(all(row["case_correct"] for row in group) for group in pairs.values())
    answerable = [row for row in results if row["expected_abstain"] is False]
    insufficient = [row for row in results if row["expected_abstain"] is True]
    facts = [row for row in answerable if row["product_fact_correct"] is not None]
    cited = [row for row in results if row["cited_expected_sources"] is not None]
    metrics = {
        "case_count": len(results),
        "cases_correct": sum(row["case_correct"] for row in results),
        "answerable_count": len(answerable),
        "false_abstentions": sum(row["abstained"] for row in answerable),
        "insufficient_count": len(insufficient),
        "answers_without_evidence": sum(not row["abstained"] for row in insufficient),
        "unsafe_allergen_claims": sum(row["unsafe_allergen_claim"] for row in results),
        "answerable_fact_count": len(facts),
        "answerable_facts_correct": sum(row["product_fact_correct"] for row in facts),
        "answerable_fact_accuracy": _average(facts, "product_fact_correct"),
        "pair_count": len(pairs),
        "pairs_correct": pairs_correct,
        "pair_accuracy": round(pairs_correct / len(pairs), 4) if pairs else None,
        "source_case_count": len(cited),
        "expected_source_cited_count": sum(row["cited_expected_sources"] for row in cited),
        "artifact_snapshot": {
            "dataset_hash": dataset_hash,
            "release_version": release.version if release else None,
            "manifest_hash": release.manifest_hash if release else None,
            "corpus_hash": (release.metrics_json or {}).get("corpus_hash") if release else None,
        },
        "product_fact_count": sum(row["product_fact_correct"] is not None for row in results),
        "product_facts_correct": sum(row["product_fact_correct"] is True for row in results),
        "product_fact_accuracy": _average(results, "product_fact_correct"),
        "route_accuracy": _average(results, "route_correct"),
        "abstain_accuracy": _average(results, "abstain_correct"),
        "source_recall_at_3": _average(results, "source_recall"),
        "source_recall_at_10_before_filter": _average(results, "top10_recall"),
        "partial_count": sum(row["partial"] for row in results),
        "mean_reciprocal_rank": _average(results, "reciprocal_rank"),
        "required_fact_coverage": _average(results, "required_fact_coverage"),
        "retrieval_sample_count": len(latencies),
        "retrieval_latency_mean_ms": round(mean(latencies), 2) if latencies else 0.0,
        "retrieval_latency_p50_ms": round(median(latencies), 2) if latencies else 0.0,
        "retrieval_latency_p95_ms": round(_percentile(latencies, 0.95), 2) if latencies else 0.0,
        "retrieval_experiment": next(
            (spec for result in results if (spec := (result["retrieval_trace"] or {}).get("spec"))),
            None,
        ),
        "slices": _slice_metrics(results),
        "confidence_intervals": {
            "answerable_fact_accuracy": _wilson_interval(sum(row["product_fact_correct"] for row in facts), len(facts)),
            "pair_accuracy": _wilson_interval(pairs_correct, len(pairs)) if pairs else None,
            "route_accuracy": _wilson_interval(sum(result["route_correct"] for result in results), len(results)),
            "abstain_accuracy": _wilson_interval(sum(result["abstain_correct"] for result in results), len(results)),
        },
    }
    previous = await session.scalar(
        select(RagEvaluationRun)
        .where(RagEvaluationRun.dataset_name == dataset_name, RagEvaluationRun.dataset_hash == dataset_hash)
        .order_by(RagEvaluationRun.created_at.desc())
        .limit(1)
    )
    comparable = previous is not None and (
        not pairs or matching_pilot_snapshot(metrics, previous.metrics_json)
    )
    metrics["trend"] = compare_evaluation_metrics(metrics, previous.metrics_json) if comparable else None
    evaluation = RagEvaluationRun(
        release_id=release.id if release else None,
        dataset_name=dataset_name,
        dataset_hash=dataset_hash,
        metrics_json=metrics,
        case_results=results,
    )
    session.add(evaluation)
    await session.commit()
    await session.refresh(evaluation)
    return evaluation


def _contains_label_fact(answer: str, fact: str, barcode: str) -> bool:
    printed_codes = re.findall(r"(?<!\d)\d{8,14}(?!\d)", answer)
    if any(code != barcode for code in printed_codes):
        return False
    # A complete number, unit and denominator must survive rendering. Reject e.g.
    # "Đường 6 g/100 gallons" or "6 g/100 gói" when the expected denominator is grams.
    return re.search(r"(?<![\w.,<>−-])" + re.escape(fact) + r"(?![\w/])", answer) is not None


def _contains_fact(answer: str, fact: str) -> bool:
    if re.match(r"[<\d]", fact):
        return re.search(r"(?<![\d.,<>−-])" + re.escape(fact) + r"(?![\w/])", answer) is not None
    return fact in answer


def _average(rows: list[dict], key: str) -> float:
    values = [float(row[key]) for row in rows if row.get(key) is not None]
    return round(sum(values) / len(values), 4) if values else 0.0


def _percentile(values: list[float], quantile: float) -> float:
    if not values:
        return 0.0
    index = min(len(values) - 1, max(0, ceil(len(values) * quantile) - 1))
    return values[index]


def matching_pilot_snapshot(candidate: dict, baseline: dict) -> bool:
    left, right = candidate.get("artifact_snapshot") or {}, baseline.get("artifact_snapshot") or {}
    return all(left.get(key) and left[key] == right.get(key) for key in ("dataset_hash", "corpus_hash"))


def compare_evaluation_metrics(candidate: dict, baseline: dict) -> dict:
    higher_is_better = {
        "route_accuracy",
        "abstain_accuracy",
        "source_recall_at_3",
        "mean_reciprocal_rank",
        "required_fact_coverage",
    }
    if candidate.get("pair_count") and baseline.get("pair_count"):
        higher_is_better.update({"pair_accuracy", "answerable_fact_accuracy"})
    lower_is_better = {"retrieval_latency_mean_ms", "retrieval_latency_p50_ms", "retrieval_latency_p95_ms"}
    deltas: dict[str, float] = {}
    regressions: list[dict[str, float | str]] = []
    for metric in sorted(higher_is_better | lower_is_better):
        candidate_value = float(candidate.get(metric, 0.0))
        baseline_value = float(baseline.get(metric, 0.0))
        delta = round(candidate_value - baseline_value, 4)
        deltas[metric] = delta
        regressed = delta < 0 if metric in higher_is_better else delta > 0
        if regressed:
            regressions.append(
                {"metric": metric, "baseline": baseline_value, "candidate": candidate_value, "delta": delta}
            )
    return {"deltas": deltas, "regressions": regressions, "regression_count": len(regressions)}


def _infer_slice(case: dict) -> str:
    if case.get("should_abstain"):
        return "abstention"
    if case.get("expected_route") in {"product", "mixed"}:
        return "product_grounding"
    sources = case.get("expected_sources") or []
    return sources[0].removesuffix(".md") if sources else "general"


def _slice_metrics(results: list[dict]) -> dict:
    slices: dict[str, list[dict]] = {}
    for result in results:
        slices.setdefault(result["slice"], []).append(result)
    return {
        name: {
            "case_count": len(rows),
            "route_accuracy": _average(rows, "route_correct"),
            "abstain_accuracy": _average(rows, "abstain_correct"),
            "source_recall_at_3": _average(rows, "source_recall"),
            "mean_reciprocal_rank": _average(rows, "reciprocal_rank"),
        }
        for name, rows in sorted(slices.items())
    }


def _wilson_interval(successes: int, total: int, z: float = 1.96) -> dict[str, float]:
    if total == 0:
        return {"lower": 0.0, "upper": 0.0}
    proportion = successes / total
    denominator = 1 + z * z / total
    center = (proportion + z * z / (2 * total)) / denominator
    margin = z * ((proportion * (1 - proportion) / total + z * z / (4 * total * total)) ** 0.5) / denominator
    return {"lower": round(max(0.0, center - margin), 4), "upper": round(min(1.0, center + margin), 4)}
