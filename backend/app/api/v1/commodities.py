"""Commodities endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_db
from app.models import Commodity, CommodityCategory
from app.schemas.commodities import CommodityListResponse, CommodityOut

router = APIRouter(prefix="/commodities", tags=["commodities"])


@router.get("", response_model=CommodityListResponse)
async def list_commodities(
    category: CommodityCategory | None = Query(
        default=None, description="Filter by commodity category"
    ),
    q: str | None = Query(
        default=None, min_length=1, description="Case-insensitive name search"
    ),
    db: AsyncSession = Depends(get_async_db),
) -> CommodityListResponse:
    """List active agricultural commodities filterable by category or search query."""
    stmt = select(Commodity).where(Commodity.is_active.is_(True))
    if category is not None:
        stmt = stmt.where(Commodity.category == category)
    if q is not None:
        stmt = stmt.where(Commodity.name.ilike(f"%{q.strip()}%"))
    stmt = stmt.order_by(Commodity.name.asc())

    rows = (await db.execute(stmt)).scalars().all()
    items = [CommodityOut.model_validate(r) for r in rows]
    return CommodityListResponse(total=len(items), items=items)
