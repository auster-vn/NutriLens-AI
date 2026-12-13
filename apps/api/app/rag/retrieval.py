from collections import Counter
from math import log

from app.rag.contracts import IndexedChunk, RetrievalHit
from app.rag.embeddings import EmbeddingProvider, cosine_similarity
from app.rag.food_lookup import food_lookup
from app.rag.ranking_model import RANK_WEIGHTS
from app.rag.text import fold_vietnamese, lexical_tokens, question_key


class HybridRetriever:
    def __init__(
        self,
        chunks: list[IndexedChunk],
        embedding_provider: EmbeddingProvider,
        *,
        rrf_k: int = 60,
        lexical_weight: float = 1.0,
        semantic_weight: float = 0.8,
    ) -> None:
        self.chunks = chunks
        self.embedding_provider = embedding_provider
        self.rrf_k = rrf_k
        self.lexical_weight = lexical_weight
        self.semantic_weight = semantic_weight
        self._tokens = [
            [
                fold_vietnamese(token)
                for token in lexical_tokens(
                    " ".join(
                        (
                            chunk.source_title,
                            chunk.source_title,
                            chunk.source_title,
                            *chunk.metadata.get("domains", []),
                            *chunk.heading_path,
                            *chunk.heading_path,
                            chunk.content,
                        )
                    ),
                    remove_stop_words=True,
                )
            ]
            for chunk in chunks
        ]
        self._title_terms = [
            set(fold_vietnamese(t) for t in lexical_tokens(c.source_title, expand_aliases=True)) for c in chunks
        ]
        self._counts = [Counter(tokens) for tokens in self._tokens]
        self._document_frequency = self._build_document_frequency()
        self._average_length = sum(map(len, self._tokens)) / len(self._tokens) if self._tokens else 0.0

    def search(self, query: str, limit: int = 5, query_embedding: list[float] | None = None) -> list[RetrievalHit]:
        if not self.chunks or limit <= 0:
            return []
        query_tokens = [fold_vietnamese(t) for t in lexical_tokens(query, remove_stop_words=True, expand_aliases=True)]
        lookup = food_lookup(query)
        query_tokens.extend(sorted(lookup.keys))
        if query_embedding is None:
            query_embedding = self.embedding_provider.embed([query])[0]
        lexical_scores = [
            self._bm25(query_tokens, index) if lookup.accepts(chunk.metadata) else 0.0
            for index, chunk in enumerate(self.chunks)
        ]
        semantic_scores = [cosine_similarity(query_embedding, chunk.embedding) if score > 0 else 0.0
                           for chunk, score in zip(self.chunks, lexical_scores, strict=True)]
        lexical_order = sorted(range(len(self.chunks)), key=lambda index: lexical_scores[index], reverse=True)
        # Semantic similarity refines grounded lexical candidates. Feature-hash
        # collisions must not introduce unrelated chunks as evidence.
        semantic_order = sorted(
            (index for index, score in enumerate(lexical_scores) if score > 0),
            key=lambda index: semantic_scores[index],
            reverse=True,
        )
        lexical_ranks = {index: rank for rank, index in enumerate(lexical_order, start=1) if lexical_scores[index] > 0}
        semantic_ranks = {
            index: rank for rank, index in enumerate(semantic_order, start=1) if semantic_scores[index] > 0
        }
        nutrients = set(query_tokens) & {
            "sugar",
            "sodium",
            "salt",
            "fiber",
            "protein",
            "allergen",
            "saturated",
            "fish", "coffee", "breakfast", "yogurt", "oats", "storage", "additives", "addedsugars",
            "seafood",
            "egg",
            "label",
        }
        if nutrients - {"label"}:
            nutrients.discard("label")
        if "addedsugars" in nutrients:
            nutrients.discard("sugar")
        strongest_lexical = max(lexical_scores, default=0.0)
        hits: list[RetrievalHit] = []
        for index, chunk in enumerate(self.chunks):
            lexical_rank = lexical_ranks.get(index)
            semantic_rank = semantic_ranks.get(index)
            if lexical_rank is None and semantic_rank is None:
                continue
            fused = 0.0
            if lexical_rank is not None:
                fused += self.lexical_weight / (self.rrf_k + lexical_rank)
            if semantic_rank is not None:
                fused += self.semantic_weight / (self.rrf_k + semantic_rank)
            features = (
                lexical_scores[index] / strongest_lexical,
                max(0.0, semantic_scores[index]),
                float(bool(nutrients & self._title_terms[index])),
                float(bool(nutrients.intersection(chunk.metadata.get("domains", [])))),
                fused * (1 + self.rrf_k) / max(0.001, self.lexical_weight + self.semantic_weight),
            )
            fused = sum(weight * feature for weight, feature in zip(RANK_WEIGHTS, features, strict=True))
            hits.append(
                RetrievalHit(
                    chunk=chunk,
                    fused_score=fused,
                    lexical_score=lexical_scores[index],
                    semantic_score=semantic_scores[index],
                    lexical_rank=lexical_rank,
                    semantic_rank=semantic_rank,
                    debug={"query_tokens": query_tokens, "rank_features": list(features)},
                )
            )
        key = question_key(query)
        hits.sort(key=lambda hit: (
            bool(lookup.keys and lookup.view is None and hit.chunk.metadata.get("food_view") == "identity"),
            bool(key and any(question_key(h) == key for h in hit.chunk.heading_path)),
            hit.fused_score, hit.lexical_score, hit.semantic_score,
        ), reverse=True)
        return hits[:limit]

    def _build_document_frequency(self) -> Counter[str]:
        frequency: Counter[str] = Counter()
        for tokens in self._tokens:
            frequency.update(set(tokens))
        return frequency

    def _bm25(self, query_tokens: list[str], document_index: int, k1: float = 1.5, b: float = 0.75) -> float:
        tokens = self._tokens[document_index]
        if not tokens or not self._average_length:
            return 0.0
        counts = self._counts[document_index]
        total_documents = len(self._tokens)
        score = 0.0
        for token in set(query_tokens):
            term_frequency = counts[token]
            if not term_frequency:
                continue
            document_frequency = self._document_frequency[token]
            inverse_frequency = log(1 + (total_documents - document_frequency + 0.5) / (document_frequency + 0.5))
            denominator = term_frequency + k1 * (1 - b + b * len(tokens) / self._average_length)
            score += inverse_frequency * (term_frequency * (k1 + 1)) / denominator
        return score
