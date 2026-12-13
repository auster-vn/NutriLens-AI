"""Read-only source review reminders. Runs at boot and daily while the service is awake."""

import asyncio
import logging
from collections import Counter
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import RagChunk
from app.rag.pipeline import active_release, collect_approved_sources

log = logging.getLogger("nutrilens.review")


def review_due(rows, today: date) -> dict:
    due = []
    for filename, meta in rows:
        try:
            days = (date.fromisoformat(meta["expires_at"]) - today).days
        except (ValueError, TypeError, KeyError):
            days = None
        if days is not None and days > 30:
            continue
        window = "invalid" if days is None else "expired" if days <= 0 else next(
            str(n) for n in (7, 14, 30) if days <= n
        )
        due.append({"source": filename, "window": window, "days": days, "owner": meta.get("review_owner")})
    due.sort(key=lambda item: (item["days"] if item["days"] is not None else -99999, item["source"]))
    return {"by_window": dict(Counter(x["window"] for x in due)), "sources": due}


async def review_report(session: AsyncSession) -> dict:
    release = await active_release(session)
    if release:
        rows = (await session.execute(select(RagChunk.source_filename, RagChunk.metadata_json).where(
            RagChunk.release_id == release.id, RagChunk.chunk_index == 0
        ))).all()
    else:
        rows = [(s.filename, s.metadata) for s in await collect_approved_sources(session)]
    return {"version": release.version if release else "snapshot", **review_due(rows, datetime.now(UTC).date())}


async def check_daily(schema_task):
    from app.core.database import SessionLocal

    await asyncio.shield(schema_task)
    while True:
        try:
            async with SessionLocal() as session:
                report = await review_report(session)
            if report["sources"]:
                log.warning("Source review due, version=%s counts=%s first=%s", report["version"],
                            report["by_window"], [s["source"] for s in report["sources"][:10]])
        except Exception:
            log.exception("Unable to check source dates")
        await asyncio.sleep(86400)
