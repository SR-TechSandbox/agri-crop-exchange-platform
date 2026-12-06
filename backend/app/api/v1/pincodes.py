"""Pincode search, lookup, and nearby buyer discovery endpoints."""

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_db
from app.models import Pincode
from app.schemas.pincodes import NearbyBuyersResponse
from app.services.discovery_service import get_nearby_buyers_for_pincode

router = APIRouter(prefix="/pincodes", tags=["pincodes"])


class PincodeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    pincode: str
    office_name: str
    district: str
    latitude: float
    longitude: float


@router.get("", response_model=list[PincodeOut])
async def search_pincodes(
    q: str = Query(default="", description="Search by pincode, office name, or district"),
    limit: int = Query(default=15, ge=1, le=50),
    db: AsyncSession = Depends(get_async_db),
) -> list[PincodeOut]:
    """Autocomplete Karnataka pincodes by code, post office, or district."""
    stmt = select(Pincode)
    cleaned = q.strip()
    if cleaned:
        pattern = f"%{cleaned}%"
        stmt = stmt.where(
            or_(
                Pincode.pincode.ilike(f"{cleaned}%"),
                Pincode.office_name.ilike(pattern),
                Pincode.district.ilike(pattern),
            )
        )
    stmt = stmt.order_by(Pincode.pincode.asc()).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return [PincodeOut.model_validate(r) for r in rows]


@router.get("/{pincode}/nearby-buyers", response_model=NearbyBuyersResponse)
async def get_nearby_buyers(
    pincode: str,
    apmc_radius_km: int | None = Query(default=None, gt=0),
    apmc_max_buyers: int | None = Query(default=None, gt=0, le=100),
    local_radius_km: int | None = Query(default=None, gt=0),
    local_max_buyers: int | None = Query(default=None, gt=0, le=100),
    db: AsyncSession = Depends(get_async_db),
) -> NearbyBuyersResponse:
    """Return nearby APMC/eNAM and Local Vendor/ONDC Seller App buyers for a pincode."""
    return await get_nearby_buyers_for_pincode(
        db,
        pincode,
        apmc_radius_km=apmc_radius_km,
        apmc_max_buyers=apmc_max_buyers,
        local_radius_km=local_radius_km,
        local_max_buyers=local_max_buyers,
    )
