"""Exercise the packaged API using an empty, disposable PostgreSQL database."""

import asyncio
import json
import os
from math import ceil
from time import perf_counter

from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text

from app.core.config import get_settings
from app.core.database import SessionLocal, engine
from app.core.models import RagRelease
from app.core.schema import initialize_schema
from app.main import app
from app.products.label_ocr.benchmark import DEFAULT_DATASET, evaluate_label_pipeline
from app.products.label_worker import process_next
from app.rag.pipeline import active_release, rollback_release
from app.rag.release_control import KnowledgeReleaseControl
from app.rag.runtime import answer_with_retrieval, retrieve


async def smoke():
    settings = get_settings()
    if engine.dialect.name != "postgresql" or engine.url.database != "nutrilens_ci":
        raise RuntimeError("The image smoke test requires the disposable nutrilens_ci PostgreSQL database.")
    await initialize_schema(engine, settings.database_url)
    async with SessionLocal() as session:
        if await session.scalar(select(func.count()).select_from(RagRelease)):
            raise RuntimeError("The smoke database must be empty.")
        vector = await session.scalar(text("select extversion from pg_extension where extname = 'vector'"))
        if not vector:
            raise RuntimeError("pgvector was not initialized")
        control = KnowledgeReleaseControl(session)
        reports = []
        for version in ("smoke-a", "smoke-b"):
            outcome = await control.build(version=version)
            if not outcome.gate or not outcome.gate.passed:
                raise RuntimeError(f"Release blocked: {outcome.gate}")
            reports.append(
                {
                    "version": version,
                    "metrics": outcome.gate.metrics,
                    "timings": outcome.timings_ms,
                    "manifest_hash": outcome.release.manifest_hash,
                }
            )
        reverted = await rollback_release(session)
        if reverted.version != "smoke-a" or (await active_release(session)).id != reverted.id:
            raise RuntimeError("Rollback did not restore the original release")
        ctx = await retrieve(session, "Đường trong thực phẩm là gì?")
        if not ctx.hits or ctx.strategy != "hybrid_release:postgres_pgvector":
            raise RuntimeError("No grounded pgvector retrieval after rollback")
        serving = await answer_with_retrieval(session, "150g ức gà có bao nhiêu đạm?")
        if "34,29 g đạm" not in serving.answer or not serving.citations:
            raise RuntimeError("The packaged food table failed the post-rollback portion check")
        start = perf_counter()
        evaluation = await evaluate_label_pipeline(session)
        runtime = [c["runtime_ocr"]["tesseract"] for c in evaluation.case_results if c.get("runtime_ocr")]
        if not runtime or any(r["status"] != "succeeded" for r in runtime):
            raise RuntimeError("Packaged Tesseract failed to read the benchmark images")
        images = evaluation.metrics_json["image_pipeline"]
        if (
            images["succeeded"] != images["image_count"]
            or images["unexpected_normalizations"]
            or images["missed_allergens"]
        ):
            raise RuntimeError(f"Image pipeline requires review: {images}")
        ocr_seconds = round(perf_counter() - start, 2)
        return {
            "git_sha": os.getenv("GITHUB_SHA"),
            "pgvector": vector,
            "releases": reports,
            "restored": reverted.version,
            "ocr_dataset": evaluation.dataset_hash,
            "ocr": evaluation.metrics_json,
            "ocr_seconds": ocr_seconds,
            "http": await exercise_http(),
        }


async def exercise_http() -> dict:
    code = "4006381333931"
    photo = DEFAULT_DATASET.parent / "images" / "en_mg_004.png"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        start = perf_counter()
        uploaded = await client.post(
            "/api/products/label-jobs",
            data={"barcode": code},
            files={"image": (photo.name, photo.read_bytes(), "image/png")},
        )
        uploaded.raise_for_status()
        upload_ms = round(1000 * (perf_counter() - start), 2)
        await process_next()
        state = (await client.get("/api/products/label-jobs/" + uploaded.json()["id"])).raise_for_status().json()
        if state["status"] != "succeeded":
            raise RuntimeError("OCR worker did not produce a reviewable label.")
        result_ms = round(1000 * (perf_counter() - start), 2)
        extraction = state["result"]
        # A reviewer transcribes the sodium row of the fixed label: 400 mg per 100 g.
        confirmed = await client.post(
            f"/api/products/label-extractions/{extraction['id']}/confirm",
            json={"name": "Smoke fixture", "nutriments": {"sodium_100g": 0.4}},
        )
        confirmed.raise_for_status()
        review = await client.post(
            "/api/admin/label-proposals/" + extraction["id"],
            json={"approve": True, "current_version": None, "reason": "Fixture label verified"},
            headers={"X-Admin-Key": get_settings().admin_key},
        )
        review.raise_for_status()
        timings = {"scan": [], "chat": []}
        for _ in range(8):
            response = await client.post("/api/products/scan", json={"barcode": code})
            product = response.raise_for_status().json()["product"]
            timings["scan"].append(response.elapsed.total_seconds() * 1000)
            response = await client.post(
                "/api/chat/stream",
                json={
                    "barcode": code,
                    "version": product["version_id"],
                    "question": "Natri bao nhiêu?",
                },
            )
            answer = response.raise_for_status().json()
            timings["chat"].append(response.elapsed.total_seconds() * 1000)
            if answer["product_evidence"]["version"] != product["version_id"] or "0.4 g/100 g" not in answer["answer"]:
                raise RuntimeError("Scan and chat disagree on the reviewed label.")
    return {
        "samples_per_route": 8,
        "concurrency": 1,
        "job_count": 1,
        "job_ack_ms": upload_ms,
        "job_result_ms": result_ms,
        "p95_ms": {
            route: round(sorted(samples)[ceil(len(samples) * 0.95) - 1], 2) for route, samples in timings.items()
        },
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(smoke()), indent=2, ensure_ascii=False))
