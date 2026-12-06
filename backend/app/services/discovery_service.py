"""Geospatial nearby buyer discovery and Reverse-ONDC routing."""

from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.geo import haversine_km
from app.models import Buyer, BuyerType, Pincode, SellMode
from app.schemas.pincodes import NearbyBuyerOut, NearbyBuyersResponse
from app.services.config_service import get_runtime_config

APMC_ENAM_TYPES = {BuyerType.APMC, BuyerType.ENAM}
LOCAL_ONDC_TYPES = {BuyerType.LOCAL_VENDOR, BuyerType.ONDC_SELLER_APP}
FALLBACK_BUYER_COUNT = 3


def _to_nearby_buyer(
    buyer: Buyer,
    origin_lat: float,
    origin_lon: float,
    min_distance_km: float,
) -> NearbyBuyerOut:
    distance = round(
        haversine_km(
            origin_lat,
            origin_lon,
            buyer.latitude,
            buyer.longitude,
            min_distance_km=min_distance_km,
        ),
        2,
    )
    return NearbyBuyerOut(
        buyer_id=buyer.id,
        name=buyer.name,
        buyer_type=buyer.buyer_type,
        market_id=buyer.market_id,
        pincode=buyer.pincode,
        district=buyer.district,
        latitude=buyer.latitude,
        longitude=buyer.longitude,
        distance_km=distance,
    )


def _filter_and_cap_buyers(
    candidates: list[NearbyBuyerOut],
    max_radius_km: int,
    max_buyers: int,
    ensure_ondc_slots: bool = False,
) -> tuple[list[NearbyBuyerOut], bool]:
    """Filter buyers within max_radius_km, sort by distance ASC, cap at max_buyers.

    If zero buyers fall within max_radius_km, falls back to the nearest 3 buyers
    regardless of distance and sets radius_fallback_applied=True.
    When ensure_ondc_slots=True and ONDC_SELLER_APP buyers exist within max_radius_km,
    reserves up to 2 slots so DISTRIBUTED lots receive both Local Vendor and ONDC quotes.
    """
    sorted_all = sorted(candidates, key=lambda b: (b.distance_km, b.buyer_id))
    within_radius = [b for b in sorted_all if b.distance_km <= max_radius_km]
    if not within_radius:
        return sorted_all[:FALLBACK_BUYER_COUNT], True

    if ensure_ondc_slots and max_buyers >= 2:
        ondc_within = [
            b for b in within_radius if b.buyer_type == BuyerType.ONDC_SELLER_APP
        ]
        if ondc_within:
            reserved_ondc = ondc_within[: min(2, max_buyers // 2)]
            reserved_ids = {b.buyer_id for b in reserved_ondc}
            others = [b for b in within_radius if b.buyer_id not in reserved_ids]
            combined = reserved_ondc + others[: max_buyers - len(reserved_ondc)]
            combined.sort(key=lambda b: (b.distance_km, b.buyer_id))
            return combined, False

    return within_radius[:max_buyers], False


async def get_nearby_buyers_for_pincode(
    db: AsyncSession,
    pincode: str,
    apmc_radius_km: int | None = None,
    apmc_max_buyers: int | None = None,
    local_radius_km: int | None = None,
    local_max_buyers: int | None = None,
) -> NearbyBuyersResponse:
    """Return nearest APMC/eNAM and Local/ONDC buyers for a given pincode."""
    pin_row = await db.get(Pincode, pincode)
    if pin_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Pincode '{pincode}' not found.",
        )

    cfg = await get_runtime_config(db)
    resolved_apmc_radius = (
        apmc_radius_km if apmc_radius_km is not None else cfg.default_apmc_radius_km
    )
    resolved_apmc_max = (
        apmc_max_buyers if apmc_max_buyers is not None else cfg.default_apmc_max_buyers
    )
    resolved_local_radius = (
        local_radius_km if local_radius_km is not None else cfg.default_local_radius_km
    )
    resolved_local_max = (
        local_max_buyers if local_max_buyers is not None else cfg.default_local_max_buyers
    )

    buyers = (
        await db.execute(select(Buyer).where(Buyer.is_active.is_(True)))
    ).scalars().all()

    apmc_enam_all: list[NearbyBuyerOut] = []
    local_ondc_all: list[NearbyBuyerOut] = []

    for buyer in buyers:
        entry = _to_nearby_buyer(
            buyer,
            pin_row.latitude,
            pin_row.longitude,
            cfg.min_intra_town_distance_km,
        )
        if buyer.buyer_type in APMC_ENAM_TYPES:
            apmc_enam_all.append(entry)
        elif buyer.buyer_type in LOCAL_ONDC_TYPES:
            local_ondc_all.append(entry)

    apmc_enam, apmc_fallback = _filter_and_cap_buyers(
        apmc_enam_all, resolved_apmc_radius, resolved_apmc_max
    )
    local_ondc, local_fallback = _filter_and_cap_buyers(
        local_ondc_all,
        resolved_local_radius,
        resolved_local_max,
        ensure_ondc_slots=True,
    )

    return NearbyBuyersResponse(
        pincode=pin_row.pincode,
        office_name=pin_row.office_name,
        district=pin_row.district,
        latitude=pin_row.latitude,
        longitude=pin_row.longitude,
        apmc_enam_buyers=apmc_enam,
        local_ondc_buyers=local_ondc,
        radius_fallback_applied=(apmc_fallback or local_fallback),
    )


async def match_buyers_for_sell_mode(
    db: AsyncSession,
    pincode: str,
    sell_mode: SellMode,
    max_radius_km: int,
    max_buyers: int,
) -> tuple[list[NearbyBuyerOut], bool]:
    """Select eligible buyers for sell_mode applying radius, cap, and 3-buyer fallback."""
    pin_row = await db.get(Pincode, pincode)
    if pin_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Pincode '{pincode}' not found.",
        )

    cfg = await get_runtime_config(db)
    target_types = APMC_ENAM_TYPES if sell_mode == SellMode.SINGLE else LOCAL_ONDC_TYPES

    buyers = (
        await db.execute(
            select(Buyer).where(
                Buyer.is_active.is_(True),
                Buyer.buyer_type.in_(target_types),
            )
        )
    ).scalars().all()

    candidates = [
        _to_nearby_buyer(
            buyer,
            pin_row.latitude,
            pin_row.longitude,
            cfg.min_intra_town_distance_km,
        )
        for buyer in buyers
    ]
    return _filter_and_cap_buyers(
        candidates,
        max_radius_km,
        max_buyers,
        ensure_ondc_slots=(sell_mode == SellMode.DISTRIBUTED),
    )
