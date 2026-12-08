import re
from dataclasses import dataclass
from time import perf_counter

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.models import RagRelease
from app.products.evidence import product_answer
from app.products.scoring import DISCLAIMER
from app.rag.chunking import chunk_document
from app.rag.contracts import IndexedChunk, RetrievalHit
from app.rag.embeddings import create_embedding_provider
from app.rag.experiment import RetrievalExperiment
from app.rag.pipeline import active_release, collect_approved_sources
from app.rag.retrieval import HybridRetriever
from app.rag.service import classify_route, is_nutrition_question, needs_explanation, refers_to_label, source_is_current
from app.schemas.products import ProductOut
from app.schemas.rag import ChatResponse, Citation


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
    embedder = _embedding_provider()
    result = None
    release = await session.get(RagRelease, release_id) if release_id else await active_release(session)
    if release_id and release is None:
        raise ValueError("Knowledge release not found.")
    if release is not None:
        experiment = RetrievalExperiment(settings, embedder)
        try:
            result = await experiment.run(session, release.id, question, limit)
            chunks = None
        except ValueError:
            result = None
        if result is not None:
            strategy = f"hybrid_release:{experiment.store.backend_name}"
            release_id = release.id
            release_version = release.version
            hits = result.hits
            trace = result.trace
        else:
            return RetrievalContext(
                [], "release_model_mismatch", release.id, release.version,
                round((perf_counter() - started) * 1000, 2), {"error": "embedding_model_mismatch"},
            )
    else:
        chunks = await _ephemeral_chunks(session)
        strategy = "hybrid_ephemeral"
        release_id = None
        release_version = None
    if release is None or result is None:
        retriever = HybridRetriever(
            chunks,
            embedder,
            rrf_k=settings.rag_rrf_k,
            lexical_weight=settings.rag_lexical_weight,
            semantic_weight=settings.rag_semantic_weight,
        )
        hits = retriever.search(question, limit=max(limit * 3, 10))
        trace = {"candidate_count": len(chunks), "returned_count": len(hits), "release_id": None}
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
    answer = await _knowledge_answer(session, question, barcode, release_id=release_id)
    if product is None:
        if barcode or refers_to_label(question):
            answer.answer = (
                "Chưa lấy được nhãn của mã vạch này để trả lời về sản phẩm." if barcode
                else "Bạn gửi mã vạch hoặc quét nhãn để mình xem đúng sản phẩm nhé."
            )
            answer.abstained = True
            answer.citations = []
        return answer
    label, incomplete = product_answer(question, product)
    answer.product_evidence = {
        "barcode": product.barcode, "version": product.version_id, "source": product.source,
        "verified_at": product.verified_at, "stale": product.stale,
    }
    explains = needs_explanation(question)
    if incomplete or not explains or not answer.citations:
        answer.answer = label
        if explains and not incomplete and not answer.citations:
            answer.answer += " Chưa có nguồn còn hiệu lực cho phần giải thích."
        answer.citations = []
    else:
        answer.answer = label + " " + answer.answer
    answer.abstained = incomplete
    return answer


async def _knowledge_answer(
    session: AsyncSession,
    question: str,
    barcode: str | None = None,
    *,
    release_id: str | None = None,
) -> ChatResponse:
    clauses = re.split(r"[?;]|(?:\s+v[àa]\s+)", question, flags=re.I)
    explanation = next((part for part in reversed(clauses) if needs_explanation(part)), "")
    query = explanation if barcode and explanation.strip() else question
    context = await retrieve(session, query, limit=6, release_id=release_id)
    route = classify_route(question, barcode)
    if not is_nutrition_question(question):
        context = RetrievalContext(
            [],
            context.strategy,
            context.release_id,
            context.release_version,
            context.retrieval_ms,
            context.trace,
        )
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
    selected = _select_answer_context(context.hits)
    answer = " ".join(f"{_sentence(hit.chunk.content)} [{i}]" for i, hit in enumerate(selected, 1))
    if route == "product" and not barcode:
        answer += " Hiện chưa có barcode nên mình không thể xác nhận thông tin riêng của sản phẩm."
    return ChatResponse(
        route=route,
        answer=answer,
        citations=[_citation(hit) for hit in selected],
        abstained=False,
        disclaimer=DISCLAIMER,
        retrieval_strategy=context.strategy,
        release_version=context.release_version,
        retrieval_ms=context.retrieval_ms,
        retrieval_trace=context.trace,
    )


async def _ephemeral_chunks(session: AsyncSession) -> list[IndexedChunk]:
    settings = get_settings()
    sources = await collect_approved_sources(session)
    drafts = [
        chunk
        for source in sources
        if source_is_current(source.metadata)
        for chunk in chunk_document(
            source,
            max_tokens=settings.rag_chunk_size_tokens,
            overlap_tokens=settings.rag_chunk_overlap_tokens,
        )
    ]
    embedder = _embedding_provider()
    embeddings = embedder.embed([draft.content for draft in drafts])
    return [
        IndexedChunk(
            id=f"ephemeral:{draft.source_filename}:{draft.chunk_index}",
            source_filename=draft.source_filename,
            source_title=draft.source_title,
            source_url=draft.source_url,
            content=draft.content,
            heading_path=draft.heading_path,
            metadata=draft.metadata,
            embedding=tuple(embedding),
            embedding_model=embedder.model_name,
        )
        for draft, embedding in zip(drafts, embeddings, strict=True)
    ]


def _embedding_provider():
    settings = get_settings()
    return create_embedding_provider(
        provider=settings.rag_embedding_provider,
        dimensions=settings.rag_embedding_dimensions,
        sentence_transformer_model=settings.rag_sentence_transformer_model,
    )


def _citation(hit: RetrievalHit) -> Citation:
    return Citation(
        source=hit.chunk.source_filename,
        title=hit.chunk.source_title,
        source_url=hit.chunk.source_url,
        snippet=hit.chunk.content[:420],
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


def _sentence(text: str) -> str:
    cleaned = " ".join(text.split()).strip()
    # A chunk can start mid-sentence where it overlaps the previous passage.
    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    complete = [s for s in sentences if s[:1].isupper()]
    sentence = " ".join((complete or sentences)[:3])
    return sentence if sentence.endswith((".", "!", "?")) else sentence + "."
