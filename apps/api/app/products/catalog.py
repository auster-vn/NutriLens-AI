"""Immutable label snapshots, scoped corrections and serialized catalog updates."""

import hashlib
import json
import secrets
from datetime import UTC, datetime

from app.auth.security import get_optional_user
from app.core.config import get_settings
from app.core.models import LabelProposal, ProductCache, ProductLabelExtraction, ProductVersion, User
from app.products.label_extraction import parse_label_text
from app.products.openfoodfacts import _completeness_score
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

PRODUCT_COLUMNS = (
    "barcode",
    "name",
    "brand",
    "categories",
    "ingredients_text",
    "allergens",
    "additives",
    "nutriments",
    "nutriscore",
    "ecoscore",
    "image_url",
    "source",
    "completeness_score",
    "raw_summary",
)


def label_owner(request: Request, response: Response, user: User | None = Depends(get_optional_user)) -> str:
    if user:
        return "user:" + user.id
    token = request.cookies.get("nutrilens_label_session")
    if not token or len(token) != 43:
        token = secrets.token_urlsafe(32)
        response.set_cookie(
            "nutrilens_label_session",
            token,
            httponly=True,
            samesite="lax",
            secure=get_settings().auth_cookie_secure,
            max_age=30 * 86400,
        )
    return "guest:" + hashlib.sha256(token.encode()).hexdigest()


def snapshot(product: ProductCache) -> dict:
    return {k: getattr(product, k) for k in PRODUCT_COLUMNS}


def version_id(payload: dict) -> str:
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


async def archive(session: AsyncSession, payload: dict) -> str:
    version = version_id(payload)
    insert = pg_insert if session.get_bind().dialect.name == "postgresql" else sqlite_insert
    await session.execute(
        insert(ProductVersion)
        .values(id=version, barcode=payload["barcode"], payload=payload)
        .on_conflict_do_nothing(index_elements=["id"])
    )
    return version


async def catalog_lock(session: AsyncSession, barcode: str) -> None:
    if session.get_bind().dialect.name == "postgresql":
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": "product:" + barcode}
        )

    elif session.get_bind().dialect.name == "sqlite":
        await session.execute(text("UPDATE product_cache SET barcode = barcode WHERE 0"))


async def private_product(
    session: AsyncSession, barcode: str, owner: str, requested: str | None = None
) -> ProductCache | None:
    query = (
        select(LabelProposal)
        .where(LabelProposal.owner_key == owner, LabelProposal.barcode == barcode)
        .order_by(LabelProposal.created_at.desc(), LabelProposal.id.desc())
    )
    if requested is None:
        query = query.where(LabelProposal.status == "pending").limit(1)
    for proposal in await session.scalars(query):
        if requested is None or version_id(proposal.payload) == requested:
            return ProductCache(**proposal.payload, cached_at=proposal.created_at)
    return None


async def resolve_product(
    session: AsyncSession, barcode: str, owner: str, requested: str | None = None
) -> ProductCache:
    from app.products.service import get_or_fetch_product

    private = await private_product(session, barcode, owner, requested)
    if private is not None:
        return private
    if requested:
        stored = await session.get(ProductVersion, requested)
        if stored and stored.barcode == barcode:
            return ProductCache(**stored.payload, cached_at=stored.created_at)
        current = await session.get(ProductCache, barcode)
        if current and current.source != "package_ocr_user_confirmed" and requested == version_id(snapshot(current)):
            return current
        raise HTTPException(409, "Phiên bản sản phẩm không còn khả dụng. Vui lòng quét lại.")
    return await get_or_fetch_product(session, barcode)


def as_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    return (value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)).isoformat()


async def migrate_confirmed_labels(session: AsyncSession) -> None:
    """Recover pre-review confirmations without making an unreviewed label public."""
    rows = await session.scalars(
        select(ProductLabelExtraction).where(ProductLabelExtraction.status == "confirmed").with_for_update()
    )
    insert = pg_insert if session.get_bind().dialect.name == "postgresql" else sqlite_insert
    for row in rows:
        data = dict(row.extracted_json or {})
        confirmed = data.get("confirmed") or {}
        parsed = parse_label_text(row.raw_text or "")
        original = confirmed.get("nutriments") or {}
        matched = {k: v for k, v in original.items() if k in parsed.nutriments and parsed.nutriments[k] == v}
        owner = "user:" + row.user_id if row.user_id else data.get("_owner") or "legacy:" + row.id
        product = ProductCache(
            barcode=row.barcode,
            source="package_ocr_private",
            name=confirmed.get("name") or row.barcode,
            brand=confirmed.get("brand"),
            ingredients_text=confirmed.get("ingredients_text"),
            categories=[],
            allergens=sorted(set(confirmed.get("allergens") or []) - set(parsed.traces)),
            additives=confirmed.get("additives") or [],
            nutriments=matched,
            raw_summary={
                "extraction_id": row.id,
                "image_sha256": row.image_sha256,
                "legacy_nutriments": original,
                "traces": parsed.traces,
                "fields": parsed.fields,
                "extractor_version": row.extractor_version,
            },
        )
        product.completeness_score = _completeness_score(snapshot(product))
        await session.execute(
            insert(LabelProposal)
            .values(
                id=row.id,
                barcode=row.barcode,
                owner_key=owner,
                payload=snapshot(product),
                created_at=row.confirmed_at or row.created_at,
            )
            .on_conflict_do_nothing(index_elements=["id"])
        )
        data["_owner"] = owner
        await session.execute(
            update(ProductLabelExtraction)
            .where(ProductLabelExtraction.id == row.id, ProductLabelExtraction.status == "confirmed")
            .values(extracted_json=data, status="pending_review")
        )
    await session.commit()
