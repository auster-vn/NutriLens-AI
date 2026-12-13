import json
from collections.abc import Sequence
from datetime import UTC, datetime
from hashlib import sha256
from time import perf_counter

from sqlalchemy import func, literal, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.models import DataPipelineRun, RagChunk, RagDocument, RagRelease
from app.rag.chunking import CHUNK_FORMAT, chunk_document
from app.rag.contracts import IndexedChunk, SourceDocument
from app.rag.embeddings import create_embedding_provider
from app.rag.service import has_prompt_injection_risk, load_documents, source_is_current, validate_metadata


async def current_knowledge(
    session: AsyncSession, food_keys: frozenset[str] = frozenset(),
) -> tuple[str | None, str | None, list[SourceDocument]]:
    # With no published release the same statement sees the document overrides,
    # including withdrawals. A change on another worker is visible on the next query.
    anchor = select(literal(1).label("singleton")).subquery()
    rows = (await session.execute(
        select(RagRelease.id, RagRelease.version, RagDocument)
        .select_from(anchor)
        .outerjoin(RagRelease, RagRelease.status == "published")
        .outerjoin(RagDocument, RagRelease.id.is_(None))
        .execution_options(populate_existing=True)
    )).all()
    release_id, version, _ = rows[0]
    if release_id is not None:
        return release_id, version, []
    return None, None, _approved_sources([d for _, _, d in rows if d is not None], food_keys)


async def collect_approved_sources(session: AsyncSession) -> list[SourceDocument]:
    documents = (await session.scalars(select(RagDocument))).all()
    return _approved_sources(documents)


def _approved_sources(
    documents: Sequence[RagDocument], food_keys: frozenset[str] | None = None,
) -> list[SourceDocument]:
    sources = {
        document.filename: SourceDocument(
            filename=document.filename,
            title=document.title,
            body=document.body,
            metadata=document.metadata,
        )
        for document in load_documents()
        if food_keys is None or (document.metadata.get("food_key") in food_keys if food_keys
                                 else not document.metadata.get("food_key"))
    }
    for document in documents:
        if document.status in {"withdrawn", "retired"}:
            sources.pop(document.filename, None)
            continue
        if document.status != "approved":
            continue
        sources[document.filename] = SourceDocument(
            filename=document.filename,
            title=document.title,
            body=document.content,
            metadata={**(document.metadata_json or {}), "document_version": document.version},
            document_id=document.id,
        )
    if food_keys is None:
        return list(sources.values())
    # Filter overrides too. A renamed or re-scoped replacement must not
    # revive its bundled predecessor or pollute per-food BM25 statistics.
    return [s for s in sources.values() if (s.metadata.get("food_key") in food_keys
            if food_keys else not s.metadata.get("food_key"))]


async def unavailable_sources(session: AsyncSession, snapshots: dict[str, dict]) -> set[str]:
    if not snapshots:
        return set()
    rows = await session.execute(
        select(RagDocument.filename, RagDocument.status, RagDocument.metadata_json, RagDocument.version).where(
            RagDocument.filename.in_(snapshots)
        )
    )
    return {
        name
        for name, status, metadata, version in rows
        if status in {"withdrawn", "retired"}
        or (status == "approved" and not source_is_current(metadata or {}))
        or (version > 1 and snapshots[name].get("document_version") != version)
    }


async def _check_release_sources(session: AsyncSession, release: RagRelease) -> None:
    rows = await session.execute(
        select(RagChunk.source_filename, RagChunk.metadata_json).where(RagChunk.release_id == release.id)
    )
    metadata = dict(rows.all())
    expired = {name for name, values in metadata.items() if not source_is_current(values or {})}
    expired.update(await unavailable_sources(session, metadata))
    if expired:
        raise ValueError("Knowledge sources require review: " + ", ".join(sorted(expired)))


def source_rejection(source: SourceDocument) -> dict | None:
    invalid = validate_metadata(source.metadata)
    if invalid:
        return {"filename": source.filename, "reason": "missing_metadata", "fields": invalid}
    if not source_is_current(source.metadata):
        reason = "outside_approval_period"
    elif has_prompt_injection_risk(source.body):
        reason = "prompt_injection_risk"
    elif not source.body.strip():
        reason = "empty_content"
    else:
        return None
    return {"filename": source.filename, "reason": reason}


async def ingest_knowledge_release(
    session: AsyncSession,
    *,
    version: str | None = None,
) -> RagRelease:
    settings = get_settings()
    embedder = create_embedding_provider(
        provider=settings.rag_embedding_provider,
        dimensions=settings.rag_embedding_dimensions,
        sentence_transformer_model=settings.rag_sentence_transformer_model,
    )
    config = {
        "chunk_format": CHUNK_FORMAT,
        "chunk_size_tokens": settings.rag_chunk_size_tokens,
        "chunk_overlap_tokens": settings.rag_chunk_overlap_tokens,
        "embedding_dimensions": settings.rag_embedding_dimensions,
        "embedding_provider": settings.rag_embedding_provider,
        "embedding_model": embedder.model_name,
    }
    run = DataPipelineRun(pipeline="knowledge_ingestion", status="running", config_json=config)
    session.add(run)
    await session.commit()
    await session.refresh(run)
    run_id = run.id
    started = perf_counter()
    try:
        sources = await collect_approved_sources(session)
        run.input_count = len(sources)
        accepted: list[SourceDocument] = []
        rejections: list[dict[str, str | list[str]]] = []
        for source in sources:
            rejection = source_rejection(source)
            if rejection is None:
                accepted.append(source)
            else:
                rejections.append(rejection)
        if not accepted:
            raise ValueError("No valid approved documents are available for ingestion.")

        drafts = [
            chunk
            for source in accepted
            for chunk in chunk_document(
                source,
                max_tokens=settings.rag_chunk_size_tokens,
                overlap_tokens=settings.rag_chunk_overlap_tokens,
            )
        ]
        # Read one vector per unique hash even with many historical releases.
        # Small batches also stay below the parameter limit on older SQLite.
        contents = {d.content_hash: d.content for d in drafts}
        digests = list(contents)
        reusable = {}
        for offset in range(0, len(digests), 500):
            chosen = (
                select(func.min(RagChunk.id))
                .where(RagChunk.content_hash.in_(digests[offset:offset + 500]),
                       RagChunk.embedding_model == embedder.model_name)
                .group_by(RagChunk.content_hash)
            )
            rows = await session.execute(select(RagChunk.content_hash, RagChunk.embedding)
                                         .where(RagChunk.id.in_(chosen)))
            reusable.update({k: v for k, v in rows if v and len(v) == embedder.dimensions})
        missing = [k for k in contents if k not in reusable]
        for offset in range(0, len(missing), 64):
            batch = missing[offset:offset + 64]
            vectors = embedder.embed([contents[k] for k in batch])
            reusable.update(zip(batch, vectors, strict=True))
        embeddings = [reusable[d.content_hash] for d in drafts]
        reused_embedding_count = len(drafts) - len(missing)
        manifest_material = "\n".join(
            json.dumps(
                [source.filename, source.title, source.metadata, sha256(source.body.encode()).hexdigest()],
                ensure_ascii=False,
                sort_keys=True,
            )
            for source in sorted(accepted, key=lambda item: item.filename)
        )
        manifest_hash = sha256((manifest_material + repr(sorted(config.items()))).encode()).hexdigest()
        release_version = version or f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{manifest_hash[:8]}"
        existing = await session.scalar(select(RagRelease).where(RagRelease.version == release_version))
        if existing is not None:
            raise ValueError(f"Knowledge release {release_version} already exists.")
        release = RagRelease(
            version=release_version,
            status="draft",
            manifest_hash=manifest_hash,
            pipeline_run_id=run.id,
            document_count=len(accepted),
            chunk_count=len(drafts),
            metrics_json={
                "total_tokens": sum(draft.token_count for draft in drafts),
                "average_chunk_tokens": round(sum(draft.token_count for draft in drafts) / len(drafts), 2),
                "embedding_model": embedder.model_name,
                "corpus_hash": sha256(manifest_material.encode()).hexdigest(),
                "rejections": rejections,
                "reused_embedding_count": reused_embedding_count,
                "generated_embedding_count": len(drafts) - reused_embedding_count,
            },
        )
        session.add(release)
        await session.flush()
        session.add_all(
            [
                RagChunk(
                    release_id=release.id,
                    source_document_id=draft.source_document_id,
                    source_filename=draft.source_filename,
                    source_title=draft.source_title,
                    source_url=draft.source_url,
                    chunk_index=draft.chunk_index,
                    heading_path=list(draft.heading_path),
                    content=draft.content,
                    content_hash=draft.content_hash,
                    token_count=draft.token_count,
                    metadata_json=draft.metadata,
                    embedding=embedding,
                    embedding_model=embedder.model_name,
                )
                for draft, embedding in zip(drafts, embeddings, strict=True)
            ]
        )
        run.status = "succeeded"
        run.output_count = len(drafts)
        run.rejected_count = len(rejections)
        run.metrics_json = {
            "release_version": release_version,
            "manifest_hash": manifest_hash,
            "documents_accepted": len(accepted),
            "reused_embedding_count": reused_embedding_count,
            "generated_embedding_count": len(drafts) - reused_embedding_count,
            "duration_ms": round((perf_counter() - started) * 1000, 2),
        }
        run.finished_at = datetime.now(UTC).replace(tzinfo=None)
        await session.commit()
        await session.refresh(release)
        return release
    except Exception as exc:
        await session.rollback()
        persisted_run = await session.get(DataPipelineRun, run_id)
        if persisted_run is not None:
            persisted_run.status = "failed"
            persisted_run.error_message = str(exc)[:1000]
            persisted_run.finished_at = datetime.now(UTC).replace(tzinfo=None)
            persisted_run.metrics_json = {"duration_ms": round((perf_counter() - started) * 1000, 2)}
            await session.commit()
        raise


async def _lock_publication(session: AsyncSession) -> None:
    if session.get_bind().dialect.name == "postgresql":
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtext('nutrilens_knowledge_release'))"))
    elif session.get_bind().dialect.name == "sqlite":
        await session.execute(text("UPDATE rag_releases SET status = status WHERE 0"))


async def _activate_release(session: AsyncSession, release_id: str) -> RagRelease:
    await _lock_publication(session)
    release = await session.get(RagRelease, release_id, populate_existing=True)
    if release is None:
        raise ValueError("Knowledge release not found.")
    if release.status not in {"draft", "retired"}:
        return release
    await _check_release_sources(session, release)
    result = await session.execute(select(RagRelease).where(RagRelease.status == "published"))
    for current in result.scalars().all():
        current.status = "retired"
    release.status = "published"
    release.published_at = datetime.now(UTC).replace(tzinfo=None)
    await session.commit()
    await session.refresh(release)
    return release


async def rollback_release(session: AsyncSession) -> RagRelease:
    await _lock_publication(session)
    current = await session.scalar(select(RagRelease).where(RagRelease.status == "published"))
    candidates = await session.execute(
        select(RagRelease)
        .where(RagRelease.status == "retired")
        .order_by(RagRelease.published_at.desc(), RagRelease.created_at.desc())
        .limit(1)
    )
    target = candidates.scalar_one_or_none()
    if target is None:
        raise ValueError("No retired release is available for rollback.")
    await _check_release_sources(session, target)
    if current is not None:
        current.status = "retired"
    target.status = "published"
    target.published_at = datetime.now(UTC).replace(tzinfo=None)
    await session.commit()
    await session.refresh(target)
    return target


async def active_release(session: AsyncSession) -> RagRelease | None:
    return await session.scalar(select(RagRelease).where(RagRelease.status == "published"))


async def indexed_chunks(
    session: AsyncSession, release_id: str, *, food_keys: frozenset[str] | None = None,
) -> list[IndexedChunk]:
    query = select(RagChunk).where(RagChunk.release_id == release_id)
    if food_keys:
        query = query.where(RagChunk.metadata_json["food_key"].as_string().in_(sorted(food_keys)))
    elif food_keys is not None:
        query = query.where(RagChunk.metadata_json["food_key"].as_string().is_(None))
    result = await session.execute(query.order_by(RagChunk.source_filename, RagChunk.chunk_index))
    return [
        IndexedChunk(
            id=chunk.id,
            source_filename=chunk.source_filename,
            source_title=chunk.source_title,
            source_url=chunk.source_url,
            content=chunk.content,
            heading_path=tuple(chunk.heading_path or []),
            metadata=chunk.metadata_json or {},
            embedding=tuple(chunk.embedding or []),
            embedding_model=chunk.embedding_model,
        )
        for chunk in result.scalars().all()
    ]
