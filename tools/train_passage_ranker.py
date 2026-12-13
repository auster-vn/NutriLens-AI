"""Fit a CPU reranker on development questions, checkpointing examples and optimizer state."""

import argparse
import asyncio
import hashlib
import json

import numpy as np
from app.core.models import Base
from app.rag.benchmark import load_pilot_benchmark, load_release_benchmark
from app.rag.pipeline import collect_approved_sources
from app.rag.runtime import snapshot_retriever
from app.rag.service import split_explanation
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from training_session import ROOT, add_session_argument, file_hash, open_session

STEPS = 500


def contrasts(case, retriever, count):
    sources = set(case.get("expected_sources", []))
    if not sources or case.get("should_abstain"):
        return []
    _, explanation = split_explanation(case["question"])
    query = explanation if explanation and case.get("barcode") else case["question"]
    hits = retriever.search(query, limit=count)
    best = {}
    for hit in sorted(hits, key=lambda h: h.lexical_score, reverse=True):
        best.setdefault(hit.chunk.source_filename, np.array(hit.debug["rank_features"]))
    # Mine the highest-scoring distractors. Do not train on the acceptance split.
    negatives = list(dict.fromkeys(h.chunk.source_filename for h in hits if h.chunk.source_filename not in sources))[:4]
    return [
        (pos - best[other]).tolist()
        for name, pos in best.items()
        if name in sources
        for other in negatives
    ]


async def train(path=None):
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with AsyncSession(engine) as session:
            retriever, _ = snapshot_retriever(await collect_approved_sources(session))
    finally:
        await engine.dispose()
    provider = retriever.embedding_provider
    chunks = retriever.chunks
    splits = [load_pilot_benchmark("dev"), load_release_benchmark()]
    corpus = [[c.source_filename, c.heading_path, c.content, c.embedding] for c in chunks]
    inputs = {
        "splits": [digest for _, digest in splits],
        "corpus": hashlib.sha256(json.dumps(corpus, ensure_ascii=False).encode()).hexdigest(),
        "embedding": provider.model_name,
        "numpy": np.__version__,
        "steps": STEPS,
        "hard_negatives": 4,
        "code": {
            p.name: file_hash(p)
            for p in [ROOT / "tools/train_passage_ranker.py", *sorted((ROOT / "apps/api/app/rag").glob("*.py"))]
        },
    }
    with open_session("passage-ranker", path, inputs) as journal:
        pairs = []
        for split, (cases, _) in enumerate(splits):
            for index, case in enumerate(cases):
                key = f"example/{split}/{index}"
                rows = journal.get(key)
                if rows is None:
                    rows = contrasts(case, retriever, len(chunks))
                    journal.put(key, rows)
                if rows:
                    pairs.append(np.array(rows))
        state = journal.get("optimizer") or {"step": 0, "weights": np.zeros(pairs[0].shape[1]).tolist()}
        weights = np.array(state["weights"])
        for step in range(state["step"] + 1, STEPS + 1):
            gradients = [((1 / (1 + np.exp(rows @ weights))) @ rows) / len(rows) for rows in pairs]
            weights = np.maximum(0, weights + 0.15 * (np.mean(gradients, axis=0) - 0.015 * weights))
            if step % 25 == 0 or step == STEPS:
                journal.put("optimizer", {"step": step, "weights": weights.tolist()})
        result = {
            "queries": len(pairs),
            "pairs": sum(map(len, pairs)),
            "weights": [round(float(w), 6) for w in weights / sum(weights)],
        }
        journal.put("result", result)
    print(f"{result['queries']} labeled queries; {result['pairs']} document pairs")
    print("RANK_WEIGHTS =", tuple(result["weights"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    add_session_argument(parser)
    asyncio.run(train(parser.parse_args().session))
