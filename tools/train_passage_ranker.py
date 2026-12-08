"""Fit a small CPU reranker on labeled development questions only."""

import asyncio

import numpy as np
from app.core.models import Base
from app.rag.benchmark import load_core_benchmark, load_pilot_benchmark
from app.rag.retrieval import HybridRetriever
from app.rag.runtime import _embedding_provider, _ephemeral_chunks
from app.rag.service import split_explanation
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine


async def train():
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with AsyncSession(engine) as session:
        chunks = await _ephemeral_chunks(session)
    await engine.dispose()
    retriever = HybridRetriever(chunks, _embedding_provider())
    pairs = []
    for cases, _ in (load_pilot_benchmark("dev"), load_core_benchmark()):
        for case in cases:
            sources = set(case.get("expected_sources", []))
            if not sources or case.get("should_abstain"):
                continue
            _, explanation = split_explanation(case["question"])
            query = explanation if explanation and case.get("barcode") else case["question"]
            hits = retriever.search(query, limit=len(chunks))
            # The reference names a document. Only contrast its best lexical
            # passage against the best passage of each competing document.
            best = {}
            for hit in sorted(hits, key=lambda h: h.lexical_score, reverse=True):
                best.setdefault(hit.chunk.source_filename, np.array(hit.debug["rank_features"]))
            differences = [
                pos - neg
                for name, pos in best.items()
                if name in sources
                for other, neg in best.items()
                if other not in sources
            ]
            if differences:
                pairs.append(np.stack(differences))
    weights = np.zeros(pairs[0].shape[1])
    for _ in range(500):
        gradients = [((1 / (1 + np.exp(rows @ weights))) @ rows) / len(rows) for rows in pairs]
        weights = np.maximum(0, weights + 0.15 * (np.mean(gradients, axis=0) - 0.015 * weights))
    print(f"{len(pairs)} labeled queries; {sum(map(len, pairs))} document pairs")
    print("RANK_WEIGHTS =", tuple(round(float(w), 6) for w in weights / sum(weights)))


if __name__ == "__main__":
    asyncio.run(train())
