import json
import re
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from time import perf_counter

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.models import RagRelease
from app.products.evidence import product_answer
from app.products.scoring import DISCLAIMER
from app.rag.chunking import chunk_document
from app.rag.contracts import IndexedChunk, RetrievalHit, SourceDocument
from app.rag.embeddings import EmbeddingProvider, create_embedding_provider
from app.rag.experiment import RetrievalExperiment
from app.rag.pipeline import current_knowledge
from app.rag.retrieval import HybridRetriever
from app.rag.service import (
    classify_route,
    is_nutrition_question,
    needs_explanation,
    refers_to_label,
    source_is_current,
    split_explanation,
)
from app.schemas.products import ProductOut
from app.schemas.rag import ChatResponse, Citation, CitationPassage


@dataclass(frozen=True)
class RetrievalContext:
    hits: list[RetrievalHit]
    strategy: str
    release_id: str | None
    release_version: str | None
    retrieval_ms: float
    trace: dict


async def retrieve(
    session: AsyncSession,
    question: str,
    limit: int = 5,
    *,
    release_id: str | None = None,
) -> RetrievalContext:
    started = perf_counter()
    settings = get_settings()
    if release_id:
        release = await session.get(RagRelease, release_id)
        if release is None:
            raise ValueError("Knowledge release not found.")
        release_version = release.version
        sources = []
    else:
        release_id, release_version, sources = await current_knowledge(session)
    if release_id:
        experiment = RetrievalExperiment(settings, _embedding_provider())
        try:
            result = await experiment.run(session, release_id, question, limit)
        except ValueError:
            return RetrievalContext(
                [], "release_model_mismatch", release_id, release_version,
                round((perf_counter() - started) * 1000, 2), {"error": "embedding_model_mismatch"},
            )
        strategy = f"hybrid_release:{experiment.store.backend_name}"
        hits = result.hits
        trace = result.trace
    else:
        retriever, corpus_version = snapshot_retriever(sources)
        hits = retriever.search(question, limit=max(limit * 3, 10))
        strategy = "hybrid_snapshot"
        trace = {
            "candidate_count": len(retriever.chunks), "returned_count": len(hits), "corpus_version": corpus_version,
        }
    # Feature hashing adds recall but lexical evidence remains the safety gate.
    hits = [hit for hit in hits if hit.lexical_score > 0]
    if hits:
        relative_floor = hits[0].fused_score * 0.72
        hits = [hit for hit in hits if hit.fused_score >= relative_floor]
    return RetrievalContext(
        hits=hits[:limit],
        strategy=strategy,
        release_id=release_id,
        release_version=release_version,
        retrieval_ms=round((perf_counter() - started) * 1000, 2),
        trace={**trace, "ranked_sources": [hit.chunk.source_filename for hit in hits[:limit]]},
    )


async def answer_with_retrieval(
    session: AsyncSession, question: str, barcode: str | None = None, *,
    release_id: str | None = None, product: ProductOut | None = None,
) -> ChatResponse:
    route = classify_route(question, barcode)
    if route == "rag" and barcode:
        return await _knowledge_answer(session, question, route, release_id=release_id)
    matching_product = product is not None and (not barcode or product.barcode == barcode)
    if not matching_product and (barcode or refers_to_label(question)):
        message = ("Chưa lấy được nhãn của mã vạch này để trả lời về sản phẩm." if barcode
                   else "Bạn gửi mã vạch hoặc quét nhãn để mình xem đúng sản phẩm nhé.")
        return _direct_answer(route, message, "missing_label")
    if matching_product:
        label, incomplete = product_answer(question, product)
        evidence = {
            "barcode": product.barcode, "version": product.version_id, "source": product.source,
            "verified_at": product.verified_at, "stale": product.stale,
        }
        if incomplete or not needs_explanation(question):
            return _direct_answer(route, label, "product_label", abstained=incomplete, evidence=evidence)
        _, explanation = split_explanation(question)
        answer = await _knowledge_answer(session, explanation or question, route, release_id=release_id)
        if answer.citations:
            answer.answer = label + " " + answer.answer
        else:
            answer.answer = label + " Chưa có nguồn còn hiệu lực cho phần giải thích."
        answer.product_evidence = evidence
        answer.abstained = False
        return answer
    return await _knowledge_answer(session, question, route, release_id=release_id)


def _direct_answer(
    route: str, message: str, strategy: str, *, abstained: bool = True, evidence: dict | None = None,
) -> ChatResponse:
    return ChatResponse(
        route=route, answer=message, citations=[], abstained=abstained, disclaimer=DISCLAIMER,
        product_evidence=evidence, retrieval_strategy=strategy, retrieval_ms=0.0,
        retrieval_trace={"ranked_sources": [], "candidate_count": 0},
    )


async def _knowledge_answer(
    session: AsyncSession, question: str, route: str, *, release_id: str | None,
) -> ChatResponse:
    if not is_nutrition_question(question):
        return _direct_answer(route, "Mình chưa có đủ nguồn đáng tin trong kho kiến thức để trả lời chắc chắn.",
                              "outside_knowledge")
    context = await retrieve(session, question, limit=6, release_id=release_id)
    if not context.hits:
        return ChatResponse(
            route=route,
            answer="Mình chưa có đủ nguồn đáng tin trong kho kiến thức để trả lời chắc chắn.",
            citations=[],
            abstained=True,
            disclaimer=DISCLAIMER,
            retrieval_strategy=context.strategy,
            release_version=context.release_version,
            retrieval_ms=context.retrieval_ms,
            retrieval_trace=context.trace,
        )
    citations = _answer_citations(_select_answer_context(context.hits))
    if not citations:
        return ChatResponse(
            route=route, answer="Mình chưa tìm được đoạn tài liệu đủ rõ để trả lời câu này.",
            citations=[], abstained=True, disclaimer=DISCLAIMER, retrieval_strategy=context.strategy,
            release_version=context.release_version, retrieval_ms=context.retrieval_ms, retrieval_trace=context.trace,
        )
    answer = " ".join(
        f"{' '.join(p.snippet for p in entry.passages)} [{i}]" for i, entry in enumerate(citations, 1)
    )
    return ChatResponse(
        route=route,
        answer=answer,
        citations=citations,
        abstained=False,
        disclaimer=DISCLAIMER,
        retrieval_strategy=context.strategy,
        release_version=context.release_version,
        retrieval_ms=context.retrieval_ms,
        retrieval_trace=context.trace,
    )


def snapshot_retriever(sources: list[SourceDocument]) -> tuple[HybridRetriever, str]:
    # Filter on every request, before accessing the immutable index. A withdrawn
    # or expired source must disappear even when a previous request warmed it.
    material = json.dumps(
        [(s.filename, s.title, s.body, s.metadata) for s in sorted(sources, key=lambda x: x.filename)
         if source_is_current(s.metadata)], ensure_ascii=False, sort_keys=True,
    )
    settings = get_settings()
    return _snapshot_index(
        material, _embedding_provider(), settings.rag_chunk_size_tokens, settings.rag_chunk_overlap_tokens,
        settings.rag_rrf_k, settings.rag_lexical_weight, settings.rag_semantic_weight,
    )


@lru_cache(maxsize=2)
def _snapshot_index(
    material: str, embedder: EmbeddingProvider, size: int, overlap: int,
    rrf_k: int, lexical_weight: float, semantic_weight: float,
) -> tuple[HybridRetriever, str]:
    drafts = [
        draft
        for filename, title, body, metadata in json.loads(material)
        for draft in chunk_document(SourceDocument(filename, title, body, metadata), size, overlap)
    ]
    embeddings = embedder.embed([draft.content for draft in drafts]) if drafts else []
    schema = json.dumps([size, overlap, embedder.model_name]).encode()
    version = sha256(schema + b"\n" + material.encode()).hexdigest()[:20]
    chunks = [
        IndexedChunk(
            id=f"snapshot:{version}:{draft.source_filename}:{draft.chunk_index}",
            source_filename=draft.source_filename, source_title=draft.source_title, source_url=draft.source_url,
            content=draft.content, heading_path=draft.heading_path, metadata=draft.metadata,
            embedding=tuple(vector), embedding_model=embedder.model_name,
        )
        for draft, vector in zip(drafts, embeddings, strict=True)
    ]
    return HybridRetriever(chunks, embedder, rrf_k=rrf_k, lexical_weight=lexical_weight,
                           semantic_weight=semantic_weight), version


def _embedding_provider():
    settings = get_settings()
    return create_embedding_provider(
        provider=settings.rag_embedding_provider,
        dimensions=settings.rag_embedding_dimensions,
        sentence_transformer_model=settings.rag_sentence_transformer_model,
    )


def _citation(hit: RetrievalHit, snippet: str) -> Citation:
    return Citation(
        source=hit.chunk.source_filename,
        title=hit.chunk.source_title,
        source_url=hit.chunk.source_url,
        snippet=snippet,
        chunk_id=hit.chunk.id,
        heading_path=list(hit.chunk.heading_path),
        lexical_score=round(hit.lexical_score, 6),
        semantic_score=round(hit.semantic_score, 6),
        fused_score=round(hit.fused_score, 8),
    )


def _select_answer_context(hits: list[RetrievalHit], primary_limit: int = 3, max_chunks: int = 4) -> list[RetrievalHit]:
    selected = hits[:primary_limit]
    seen = {hit.chunk.id for hit in selected}
    primary_sources = {hit.chunk.source_filename for hit in selected}
    for hit in hits[primary_limit:]:
        if len(selected) >= max_chunks:
            break
        if hit.chunk.id in seen:
            continue
        if hit.chunk.source_filename in primary_sources:
            selected.append(hit)
            seen.add(hit.chunk.id)
    return selected


def _answer_citations(hits: list[RetrievalHit]) -> list[Citation]:
    # Preserve complementary passages, including any qualification in the same
    # sentence. Each fragment retains its exact supporting chunk.
    citations: dict[str, Citation] = {}
    seen: set[str] = set()
    for hit in hits:
        source = hit.chunk.source_filename
        sentences = re.split(r"(?<=[.!?])\s+", hit.chunk.content.strip())
        included = [s for s in sentences if s[:1].isupper()][:3]
        for sentence in included:
            normalized = " ".join(sentence.casefold().split())
            if normalized in seen:
                continue
            seen.add(normalized)
            if source not in citations:
                citations[source] = _citation(hit, sentence)
            citation = citations[source]
            citation.passages.append(CitationPassage(chunk_id=hit.chunk.id, snippet=sentence))
    for citation in citations.values():
        citation.snippet = " … ".join(p.snippet for p in citation.passages)
    return list(citations.values())
