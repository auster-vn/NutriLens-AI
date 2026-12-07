import asyncio
import logging
from datetime import UTC, datetime, timedelta

from app.core.database import SessionLocal
from app.core.models import LabelJob
from app.products.label_store import build_extraction
from fastapi import HTTPException
from sqlalchemy import and_, or_, select, update

MAX_ATTEMPTS = 3
logger = logging.getLogger(__name__)


async def process_next(factory=SessionLocal) -> bool:
    now = datetime.now(UTC).replace(tzinfo=None)
    available = or_(LabelJob.status == "queued", and_(LabelJob.status == "running", LabelJob.lease_until < now))
    async with factory() as session:
        job_id = await session.scalar(select(LabelJob.id).where(available).order_by(LabelJob.created_at).limit(1))
        if not job_id:
            return False
        claimed = await session.execute(
            update(LabelJob)
            .where(LabelJob.id == job_id, available)
            .values(
                status="running",
                attempts=LabelJob.attempts + 1,
                lease_until=now + timedelta(minutes=10),
            )
            .returning(LabelJob.attempts)
        )
        attempt = claimed.scalar_one_or_none()
        await session.commit()
        if attempt is None:
            return True
        job = await session.get(LabelJob, job_id)
        barcode, data, mime, owner, user_id = job.barcode, job.image, job.mime, job.owner, job.user_id
    result = None
    status, error = "failed", None
    try:
        if attempt > MAX_ATTEMPTS:
            raise HTTPException(422, "Đã hết số lần thử đọc nhãn.")
        result = await build_extraction(barcode, data, mime, owner, user_id)
        status = "succeeded"
    except HTTPException as exc:
        error = "Ảnh chưa đủ rõ. Vui lòng chụp lại." if exc.status_code == 422 else "Dịch vụ OCR đang gián đoạn."
        if exc.status_code >= 500 and attempt < MAX_ATTEMPTS:
            status = "queued"
    except Exception:
        logger.exception("OCR failed for job %s", job_id)
        status = "queued" if attempt < MAX_ATTEMPTS else "failed"
        error = "Không đọc được ảnh nhãn."
    async with factory() as session:
        if result is not None:
            session.add(result)
            await session.flush()
        updates = {"status": status, "error": error, "lease_until": None}
        if result is not None:
            updates["result_id"] = result.id
        if status != "queued":
            updates["image"] = None
        changed = await session.execute(
            update(LabelJob)
            .where(
                LabelJob.id == job_id,
                LabelJob.attempts == attempt,
                LabelJob.status == "running",
            )
            .values(**updates)
        )
        if changed.rowcount:
            await session.commit()
    return True


async def run_worker(schema_task):
    await schema_task
    while True:
        try:
            worked = await process_next()
        except Exception:
            logger.exception("OCR queue temporarily unavailable")
            worked = False
        await asyncio.sleep(0.2 if worked else 2)
