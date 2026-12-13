from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache
from hashlib import sha256
from time import perf_counter

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.auth.security import get_optional_user
from app.core.database import get_session
from app.core.models import RagAnswerAudit, User
from app.core.security import validate_barcode
from app.products.catalog import label_owner, resolve_product
from app.products.service import product_to_schema
from app.rag.runtime import answer_with_retrieval, follow_up_query, retrieve
from app.rag.service import classify_route
from app.schemas.rag import ChatRequest, ChatResponse, Citation, RagSearchOut, RagSearchRequest

router = APIRouter(tags=["rag"])


@lru_cache(maxsize=2)
def _standalone_bind(engine: AsyncEngine) -> AsyncEngine:
    # The option engine shares the existing pool. Connections revert to their
    # normal isolation when returned, before any later product writes.
    return engine.execution_options(isolation_level="AUTOCOMMIT")


@asynccontextmanager
async def standalone_rag_session(session: AsyncSession) -> AsyncIterator[AsyncSession]:
    # Public RAG reads committed documents; its only write is one answer audit.
    # Avoid a separate network round trip for BEGIN on an otherwise idle session.
    # Product resolution, pending writes and callers with a transaction keep it.
    bind = session.bind
    if isinstance(bind, AsyncEngine) and bind.dialect.name == "postgresql" and not session.in_transaction():
        async with AsyncSession(_standalone_bind(bind), expire_on_commit=False) as standalone:
            yield standalone
    else:
        yield session


@router.post("/api/rag/search", response_model=RagSearchOut)
async def rag_search(
    request: RagSearchRequest,
    session: AsyncSession = Depends(get_session),
) -> RagSearchOut:
    async with standalone_rag_session(session) as reader:
        context = await retrieve(reader, request.question, request.limit)
    return RagSearchOut(
        query=request.question,
        results=[
            Citation(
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
            for hit in context.hits
        ],
    )


@router.post("/api/chat/stream", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    owner: str = Depends(label_owner),
    user: User | None = Depends(get_optional_user),
    session: AsyncSession = Depends(get_session),
) -> ChatResponse:
    started_at = perf_counter()
    product = None
    if request.barcode:
        barcode = validate_barcode(request.barcode)
        if classify_route(request.question, barcode) != "rag":
            try:
                product = product_to_schema(await resolve_product(session, barcode, owner, request.version))
            except HTTPException as exc:
                if exc.status_code not in {404, 502}:
                    raise
    async with standalone_rag_session(session) as serving:
        question = request.question
        if request.follow_up and not request.barcode:
            context = request.follow_up
            question = follow_up_query(question, context.food_key, context.nutrients) or question
        answer = await answer_with_retrieval(serving, question, request.barcode, product=product)
        if request.barcode:
            answer.follow_up = None
        serving.add(
            RagAnswerAudit(
                user_id=user.id if user else None,
                question_hash=sha256(request.question.strip().lower().encode()).hexdigest(),
                route=answer.route,
                diagnostics={
                    "strategy": answer.retrieval_strategy,
                    "release": answer.release_version or (answer.retrieval_trace or {}).get("corpus_version"),
                    "label_version": (answer.product_evidence or {}).get("version"),
                    "partial": answer.partial,
                    "reason": (answer.retrieval_trace or {}).get("reason") or (
                        "incomplete" if answer.partial else "insufficient" if answer.abstained else "answered"
                    ),
                    "retrieval_ms": answer.retrieval_ms,
                    "follow_up": question != request.question,
                },
                abstained=answer.abstained,
                citation_count=len(answer.citations),
                latency_ms=round((perf_counter() - started_at) * 1000),
            )
        )
        await serving.commit()
    return answer
