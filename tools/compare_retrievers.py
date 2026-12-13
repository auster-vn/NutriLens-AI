"""Offline CPU experiment. No weights downloaded or written by the application."""
import argparse
import hashlib
import json
from dataclasses import replace
from pathlib import Path
from statistics import mean
from time import perf_counter
from unittest.mock import patch

import numpy as np
from app.rag.benchmark import load_pilot_benchmark
from app.rag.contracts import SourceDocument
from app.rag.retrieval import HybridRetriever
from app.rag.runtime import snapshot_retriever
from app.rag.service import load_documents, split_explanation

# intfloat/multilingual-e5-small revision 614241f622f53c4eeff9890bdc4f31cfecc418b3,
# onnx/model_qint8_avx512_vnni.onnx (saved as model.onnx) and onnx/tokenizer.json.
HASHES = {
    "model.onnx": "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88",
    "tokenizer.json": "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
}


class OfflineE5:
    def __init__(self, folder):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        for name, expected in HASHES.items():
            with (folder / name).open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise ValueError(f"Unexpected artifact {name}")
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=512)
        config = ort.SessionOptions()
        config.intra_op_num_threads = 1
        self.model = ort.InferenceSession(str(folder / "model.onnx"), config, providers=["CPUExecutionProvider"])

    def vector(self, text):
        ids = np.array([self.tokenizer.encode(text).ids], dtype=np.int64)
        values = self.model.run(None, {"input_ids": ids, "attention_mask": np.ones_like(ids),
                                       "token_type_ids": np.zeros_like(ids)})[0][0].mean(axis=0)
        return (values / np.linalg.norm(values)).tolist()


def run(folder: Path, candidate: list[float]):
    sources = [SourceDocument(d.filename, d.title, d.body, d.metadata)
               for d in load_documents() if not d.metadata.get("food_key")]
    index, version = snapshot_retriever(sources)
    e5 = OfflineE5(folder)
    passages = [replace(c, embedding=tuple(e5.vector("passage: " + c.content)), embedding_model="e5-384-int8")
                for c in index.chunks]
    dense = HybridRetriever(passages, index.embedding_provider)
    results = {}
    for split in ("dev", "holdout"):
        cases, digest = load_pilot_benchmark(split)
        expected = {s.filename for s in sources}
        scores = {"bm25": [], "hybrid": [], "hard_negatives": [], "hybrid_e5": []}
        durations = []
        for case in cases:
            targets = set(case.get("expected_sources", []))
            if not targets or not targets <= expected or case.get("should_abstain"):
                continue
            _, explain = split_explanation(case["question"])
            q = explain if case.get("barcode") and explain else case["question"]
            base = index.search(q, limit=len(passages))
            with patch("app.rag.retrieval.RANK_WEIGHTS", tuple(candidate)):
                revised = index.search(q, limit=len(passages))
            started = perf_counter()
            vector = e5.vector("query: " + q)
            durations.append(1000 * (perf_counter() - started))
            ranks = {"bm25": sorted(base, key=lambda h: -h.lexical_score), "hybrid": base, "hard_negatives": revised,
                     "hybrid_e5": dense.search(q, limit=len(passages), query_embedding=vector)}
            for strategy, hits in ranks.items():
                names = [h.chunk.source_filename for h in hits]
                hits_at = [pos for pos, name in enumerate(names, 1) if name in targets]
                scores[strategy].append((len(targets.intersection(names[:3])) / len(targets),
                                         1 / hits_at[0] if hits_at else 0))
        results[split] = {"cases": len(durations), "dataset_hash": digest,
                          "mean_e5_query_ms": round(mean(durations), 2), "rankers": {
                              name: {"recall_3": round(mean(rec for rec, _ in seq), 4),
                                     "mrr": round(mean(rr for _, rr in seq), 4)}
                              for name, seq in scores.items()}}
    print(json.dumps({"snapshot": version, "candidate": candidate, "results": results}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--candidate", nargs=5, type=float, required=True)
    args = parser.parse_args()
    run(args.folder, args.candidate)
