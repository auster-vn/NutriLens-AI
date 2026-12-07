from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from app.core.models import Base, ProductCache
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from app.products.openfoodfacts import ProductUpstreamError
from app.products.service import get_or_fetch_product
from fastapi import HTTPException


@pytest.fixture
async def session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine, expire_on_commit=False)() as db:
        yield db
    await engine.dispose()


def _cached_product() -> ProductCache:
    return ProductCache(
        barcode="12345678",
        name="Cached product",
        nutriments={},
        cached_at=datetime.now(UTC) - timedelta(days=30),
    )


@pytest.mark.asyncio
async def test_stale_product_falls_back_to_cache_when_upstream_is_unavailable(session):
    product = _cached_product()
    session.add(product)
    await session.commit()

    with patch(
        "app.products.service.fetch_product",
        new=AsyncMock(side_effect=ProductUpstreamError("Open Food Facts is temporarily unavailable.")),
    ):
        result = await get_or_fetch_product(session, product.barcode)

    assert result is product
    assert result.name == "Cached product"


@pytest.mark.asyncio
async def test_refresh_updates_cache_timestamp(session):
    product = _cached_product()
    previous_cached_at = product.cached_at
    session.add(product)
    await session.commit()
    refreshed = {
        "barcode": product.barcode,
        "name": "Fresh product",
        "nutriments": {"sugars_100g": 2},
    }

    with patch("app.products.service.fetch_product", new=AsyncMock(return_value=refreshed)):
        result = await get_or_fetch_product(session, product.barcode)

    assert result.name == "Fresh product"
    # SQLAlchemy DateTime is timezone-naive in both SQLite and PostgreSQL.
    assert result.cached_at > previous_cached_at.replace(tzinfo=None)
    assert result.nutriments["sugars_100g"] == 2


@pytest.mark.asyncio
async def test_upstream_failure_without_cache_returns_bad_gateway(session):

    with (
        patch(
            "app.products.service.fetch_product",
            new=AsyncMock(side_effect=ProductUpstreamError("Open Food Facts is temporarily unavailable.")),
        ),
        pytest.raises(HTTPException) as exc_info,
    ):
        await get_or_fetch_product(session, "12345678")

    assert exc_info.value.status_code == 502
