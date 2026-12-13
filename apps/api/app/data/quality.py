from datetime import UTC, datetime, timedelta

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.models import DataPipelineRun, ProductCache, RagChunk, RagRelease, ScanHistory
from app.data.freshness import review_report


async def build_data_quality_report(session: AsyncSession) -> dict:
    now = datetime.now(UTC)
    cutoff = now.replace(tzinfo=None) - timedelta(hours=get_settings().product_cache_ttl_hours)
    cached_at = func.coalesce(ProductCache.cached_at, ProductCache.updated_at)
    fields = ["name", "brand", "ingredients_text", "nutriscore", "image_url"]
    missing_counts = [
        func.count().filter(or_(getattr(ProductCache, name).is_(None), getattr(ProductCache, name) == "")).label(name)
        for name in fields
    ]
    product = (
        (
            await session.execute(
                select(
                    func.count().label("total"),
                    func.avg(func.coalesce(ProductCache.completeness_score, 0)).label("mean"),
                    func.count().filter(or_(cached_at.is_(None), cached_at < cutoff)).label("stale"),
                    *missing_counts,
                ).select_from(ProductCache)
            )
        )
        .mappings()
        .one()
    )
    chunk = (
        await session.execute(
            select(
                func.count(),
                func.avg(RagChunk.token_count),
                func.count().filter(
                    or_(RagChunk.embedding.is_(None), cast(RagChunk.embedding, String).in_(["[]", "null"]))
                ),
            ).select_from(RagChunk)
        )
    ).one()
    unique_chunks = select(RagChunk.release_id, RagChunk.content_hash).distinct().subquery()
    unique_count = await session.scalar(select(func.count()).select_from(unique_chunks))
    statuses = dict(
        (await session.execute(select(DataPipelineRun.status, func.count()).group_by(DataPipelineRun.status))).all()
    )
    latest_run = await session.scalar(
        select(DataPipelineRun.id).order_by(DataPipelineRun.started_at.desc(), DataPipelineRun.id.desc()).limit(1)
    )
    # Aggregate recurring scans of shared products only. No user IDs or private edits.
    scans = (select(ScanHistory.barcode, func.count().label("uses"))
             .where(ScanHistory.created_at >= now.replace(tzinfo=None) - timedelta(days=30))
             .group_by(ScanHistory.barcode).subquery())
    backlog = (await session.execute(
        select(ProductCache.barcode, scans.c.uses, ProductCache.completeness_score, cached_at.label("last_seen"))
        .join(scans, scans.c.barcode == ProductCache.barcode)
        .where(ProductCache.source != "package_ocr_user_confirmed",
               or_(ProductCache.completeness_score < 80, ProductCache.completeness_score.is_(None),
                   cached_at < cutoff, cached_at.is_(None)))
        .order_by(scans.c.uses.desc(), ProductCache.barcode).limit(50)
    )).mappings().all()
    return {
        "source_review": await review_report(session),
        "label_review": [dict(row) for row in backlog],
        "generated_at": now.isoformat(),
        "products": {
            "count": product["total"],
            "average_completeness": round(float(product["mean"] or 0), 2),
            "stale_count": product["stale"],
            "missing_field_rates": {
                f: round(product[f] / product["total"], 4) if product["total"] else 0 for f in fields
            },
        },
        "knowledge": {
            "release_count": await session.scalar(select(func.count()).select_from(RagRelease)),
            "published_release": await session.scalar(
                select(RagRelease.version).where(RagRelease.status == "published")
            ),
            "chunk_count": chunk[0],
            "duplicate_chunk_hashes_within_release": chunk[0] - unique_count,
            "empty_embeddings": chunk[2],
            "average_chunk_tokens": round(float(chunk[1] or 0), 2),
        },
        "pipelines": {
            "run_count": sum(statuses.values()),
            "succeeded": statuses.get("succeeded", 0),
            "failed": statuses.get("failed", 0),
            "blocked": statuses.get("blocked", 0),
            "latest_run_id": latest_run,
        },
    }
