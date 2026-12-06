"""Buyer directory, daily demands, and matched open sell-event lookup for Buyer Simulator UI."""

from __future__ import annotations

import random
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_db
from app.core.geo import haversine_km
from app.core.logistics import calculate_logistics_cost
from app.models import (
    Buyer,
    BuyerDailyDemand,
    BuyerType,
    Commodity,
    CommodityCategory,
    CropGrade,
    Pincode,
    SellEvent,
    SellEventStatus,
    SellMode,
)
from app.scripts.seed_daily_demand import DEMAND_RANGES, _is_popular_crop, today_ist
from app.services.config_service import get_runtime_config
from app.services.discovery_service import APMC_ENAM_TYPES

router = APIRouter(prefix="/buyers", tags=["buyers"])


class BuyerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    buyer_type: BuyerType
    market_id: str | None = None
    pincode: str | None = None
    district: str
    latitude: float
    longitude: float
    is_active: bool


class BuyerDemandItemOut(BaseModel):
    id: int
    buyer_id: int
    commodity_id: int
    commodity_name: str
    category: CommodityCategory
    demand_date: date
    target_qty_kg: Decimal
    remaining_qty_kg: Decimal
    status: str


class MatchedOpenEventOut(BaseModel):
    event_id: str
    root_event_id: str
    commodity_id: int
    commodity_name: str
    grade: CropGrade
    sell_mode: SellMode
    allow_split: bool
    original_qty_kg: Decimal
    remaining_qty_kg: Decimal
    pincode: str
    district: str
    distance_km: float
    estimated_logistics_inr: Decimal
    freeze_at: datetime
    expires_at: datetime
    created_at: datetime


@router.get("", response_model=list[BuyerOut])
async def list_buyers(
    buyer_type: BuyerType | None = Query(default=None),
    district: str | None = Query(default=None),
    q: str | None = Query(default=None),
    active_demand_only: bool = Query(
        default=False,
        description="Filter to buyers with remaining_qty_kg > 0 for today (IST)",
    ),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_async_db),
) -> list[BuyerOut]:
    """List active buyers filterable by type, district, active demand, and search query."""
    stmt = select(Buyer).where(Buyer.is_active.is_(True))
    if buyer_type is not None:
        stmt = stmt.where(Buyer.buyer_type == buyer_type)
    if district:
        stmt = stmt.where(Buyer.district.ilike(f"%{district.strip()}%"))
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        # Only match pincode when searching LOCAL_VENDOR specifically
        if buyer_type == BuyerType.LOCAL_VENDOR:
            stmt = stmt.where(
                or_(
                    Buyer.name.ilike(pattern),
                    Buyer.district.ilike(pattern),
                    Buyer.pincode.ilike(pattern),
                )
            )
        else:
            stmt = stmt.where(
                or_(
                    Buyer.name.ilike(pattern),
                    Buyer.district.ilike(pattern),
                )
            )

    if active_demand_only:
        demand_date = today_ist()
        stmt = stmt.where(
            exists(
                select(BuyerDailyDemand.id).where(
                    BuyerDailyDemand.buyer_id == Buyer.id,
                    BuyerDailyDemand.demand_date == demand_date,
                    BuyerDailyDemand.remaining_qty_kg > Decimal("0"),
                )
            )
        )

    stmt = stmt.order_by(Buyer.buyer_type.asc(), Buyer.name.asc()).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return [BuyerOut.model_validate(r) for r in rows]


@router.get("/{buyer_id}/demands", response_model=list[BuyerDemandItemOut])
async def list_buyer_demands(
    buyer_id: int,
    limit: int = Query(default=30, ge=1, le=200),
    db: AsyncSession = Depends(get_async_db),
) -> list[BuyerDemandItemOut]:
    """Return today's (IST) buyer_daily_demand rows for a buyer."""
    buyer = await db.get(Buyer, buyer_id)
    if buyer is None or not buyer.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Active buyer id={buyer_id} not found.",
        )

    demand_date = today_ist()
    rows = (
        await db.execute(
            select(BuyerDailyDemand, Commodity.name, Commodity.category)
            .join(Commodity, BuyerDailyDemand.commodity_id == Commodity.id)
            .where(
                BuyerDailyDemand.buyer_id == buyer_id,
                BuyerDailyDemand.demand_date == demand_date,
            )
            .order_by(
                BuyerDailyDemand.remaining_qty_kg.desc(),
                Commodity.name.asc(),
            )
            .limit(limit)
        )
    ).all()

    return [
        BuyerDemandItemOut(
            id=d.id,
            buyer_id=d.buyer_id,
            commodity_id=d.commodity_id,
            commodity_name=cname,
            category=cat,
            demand_date=d.demand_date,
            target_qty_kg=d.target_qty_kg,
            remaining_qty_kg=d.remaining_qty_kg,
            status="ACTIVE" if d.remaining_qty_kg > Decimal("0") else "FULFILLED_SURPLUS",
        )
        for d, cname, cat in rows
    ]


@router.post("/{buyer_id}/demands/seed", response_model=list[BuyerDemandItemOut])
async def seed_buyer_demands_on_demand(
    buyer_id: int,
    limit: int = Query(default=30, ge=1, le=200),
    db: AsyncSession = Depends(get_async_db),
) -> list[BuyerDemandItemOut]:
    """Seed or refresh today's (IST) daily demand for a specific buyer on demand."""
    buyer = await db.get(Buyer, buyer_id)
    if buyer is None or not buyer.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Active buyer id={buyer_id} not found.",
        )

    demand_date = today_ist()
    rng = random.Random(f"{demand_date.toordinal()}:{buyer_id}")
    low, high = DEMAND_RANGES.get(buyer.buyer_type, (100, 800))

    commodities = (
        await db.execute(select(Commodity).where(Commodity.is_active.is_(True)))
    ).scalars().all()
    existing_rows = (
        await db.execute(
            select(BuyerDailyDemand).where(
                BuyerDailyDemand.buyer_id == buyer_id,
                BuyerDailyDemand.demand_date == demand_date,
            )
        )
    ).scalars().all()
    existing_by_comm = {row.commodity_id: row for row in existing_rows}

    for comm in commodities:
        target_val = Decimal(rng.randint(low, high))
        is_popular = _is_popular_crop(comm.name)
        is_exhausted = (not is_popular) and (rng.random() < 0.15)
        rem_val = Decimal("0.00") if is_exhausted else target_val

        existing = existing_by_comm.get(comm.id)
        if existing is None:
            db.add(
                BuyerDailyDemand(
                    buyer_id=buyer_id,
                    commodity_id=comm.id,
                    demand_date=demand_date,
                    target_qty_kg=target_val,
                    remaining_qty_kg=rem_val,
                )
            )
        elif is_popular and existing.remaining_qty_kg <= Decimal("0"):
            existing.target_qty_kg = max(existing.target_qty_kg, target_val)
            existing.remaining_qty_kg = existing.target_qty_kg

    await db.commit()
    return await list_buyer_demands(buyer_id=buyer_id, limit=limit, db=db)


@router.get("/{buyer_id}/matched-events", response_model=list[MatchedOpenEventOut])
async def list_matched_open_events(
    buyer_id: int,
    db: AsyncSession = Depends(get_async_db),
) -> list[MatchedOpenEventOut]:
    """List active OPEN sell events compatible with the buyer's channel and distance."""
    buyer = await db.get(Buyer, buyer_id)
    if buyer is None or not buyer.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Active buyer id={buyer_id} not found.",
        )

    cfg = await get_runtime_config(db)
    now = datetime.now(timezone.utc)
    allowed_mode = (
        SellMode.SINGLE if buyer.buyer_type in APMC_ENAM_TYPES else SellMode.DISTRIBUTED
    )

    rows = (
        await db.execute(
            select(SellEvent, Commodity.name, Pincode)
            .join(Commodity, SellEvent.commodity_id == Commodity.id)
            .join(Pincode, SellEvent.pincode == Pincode.pincode)
            .where(
                SellEvent.status == SellEventStatus.OPEN,
                SellEvent.sell_mode == allowed_mode,
                SellEvent.freeze_at > now,
                SellEvent.expires_at > now,
            )
            .order_by(SellEvent.created_at.desc())
            .limit(50)
        )
    ).all()

    matched: list[MatchedOpenEventOut] = []
    for event, commodity_name, pin in rows:
        dist_km = round(
            haversine_km(
                pin.latitude,
                pin.longitude,
                buyer.latitude,
                buyer.longitude,
                min_distance_km=cfg.min_intra_town_distance_km,
            ),
            2,
        )
        max_radius = (
            event.max_radius_km
            if event.max_radius_km is not None
            else (
                cfg.default_apmc_radius_km
                if event.sell_mode == SellMode.SINGLE
                else cfg.default_local_radius_km
            )
        )
        if dist_km > max(max_radius, 250):
            continue

        _, _, _, est_logistics = calculate_logistics_cost(
            distance_km=dist_km,
            qty_kg=event.remaining_qty_kg,
            base_handling_per_quintal=cfg.logistics_base_handling_per_quintal,
            rate_per_km_per_tonne=cfg.logistics_rate_per_km_per_tonne,
            min_intra_town_distance_km=cfg.min_intra_town_distance_km,
        )
        matched.append(
            MatchedOpenEventOut(
                event_id=event.event_id,
                root_event_id=event.root_event_id,
                commodity_id=event.commodity_id,
                commodity_name=commodity_name,
                grade=event.grade,
                sell_mode=event.sell_mode,
                allow_split=event.allow_split,
                original_qty_kg=event.original_qty_kg,
                remaining_qty_kg=event.remaining_qty_kg,
                pincode=event.pincode,
                district=pin.district,
                distance_km=dist_km,
                estimated_logistics_inr=est_logistics,
                freeze_at=event.freeze_at,
                expires_at=event.expires_at,
                created_at=event.created_at,
            )
        )

    matched.sort(key=lambda item: (item.distance_km, item.expires_at))
    return matched
