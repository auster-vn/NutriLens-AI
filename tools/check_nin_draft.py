"""Build a local-only RAG draft and run the existing release gate on a staged NIN table."""

import argparse
import asyncio
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


async def evaluate():
    from app.core.models import Base
    from app.rag.release_control import KnowledgeReleaseControl
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            control = KnowledgeReleaseControl(session)
            draft = await control.build_draft()
            gate = await control.evaluate(draft.id)
            return {
                "status": draft.status, "documents": draft.document_count, "chunks": draft.chunk_count,
                "rejected_documents": len(draft.metrics_json["rejections"]),
                "passed": gate.passed, "failures": gate.failures,
                "correct": gate.metrics["cases_correct"], "cases": gate.metrics["case_count"],
            }
    finally:
        await engine.dispose()


def check(candidate):
    data = (candidate / "nin.csv").read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    manifest = json.loads((candidate / "nin.manifest.json").read_bytes())
    if digest != manifest["csv_sha256"]:
        raise ValueError("Candidate checksum mismatch")
    with TemporaryDirectory() as temp:
        root = Path(temp)
        for folder in ["apps/api/app", "apps/api/data", "tests/evaluation"]:
            shutil.copytree(folder, root / folder, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        (root / "apps/api/data/food_tables/nin.csv").write_bytes(data)
        # The API reads its table at import time, so do this in a fresh process.
        sys.path.insert(0, str(root / "apps/api"))
        os.environ["NUTRILENS_DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
        os.environ["NUTRILENS_RAG_EMBEDDING_PROVIDER"] = "feature_hash"
        return {**asyncio.run(evaluate()), "csv_sha256": digest}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    result = check(args.candidate)
    print(json.dumps(result, sort_keys=True))
    if not result["passed"] or result["rejected_documents"] or result["status"] != "draft":
        sys.exit(1)
