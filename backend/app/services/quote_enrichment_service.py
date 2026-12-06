"""Enriches buyer quotes with itemized logistics, net realization, and APMC benchmarks."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.geo import haversine_km
from app.core.logistics import calculate_quote_realization
from app.models import Buyer, BuyerType, Commodity, Pincode, SellEvent
from app.schemas.quotes import (
    BENCHMARK_DISCLAIMER,
    ApmcBenchmarkOut,
    DailyBenchmarkPointOut,
    EnrichedBuyQuoteOut,
    LogisticsBreakdownOut,
)
from app.services.config_service import get_runtime_config
from app.services.trading_service import list_quotes_for_event
from app.workers.price_sync import get_apmc_benchmark_series


async def _find_nearest_apmc(
    db: AsyncSession,
    origin_lat: float,
    origin_lon: float,
    min_distance_km: float,
) -> Buyer | None:
    apmcs = (
        await db.execute(
            select(Buyer).where(
                Buyer.buyer_type == BuyerType.APMC,
                Buyer.is_active.is_(True),
                Buyer.market_id.is_not(None),
            )
        )
    ).scalars().all()
    if not apmcs:
        return None
    return min(
        apmcs,
        key=lambda b: haversine_km(
            origin_lat,
            origin_lon,
            b.latitude,
            b.longitude,
            min_distance_km=min_distance_km,
        ),
    )


async def _build_benchmark_for_buyer(
    db: AsyncSession,
    *,
    buyer: Buyer,
    nearest_apmc: Buyer | None,
    commodity_name: str,
    benchmark_cache: dict[str, ApmcBenchmarkOut],
) -> ApmcBenchmarkOut:
    target_apmc = (
        buyer
        if buyer.buyer_type in {BuyerType.APMC, BuyerType.ENAM} and buyer.market_id
        else nearest_apmc
    )
    if target_apmc is None or not target_apmc.market_id:
        return ApmcBenchmarkOut(
            grade_segregation_available=False,
            disclaimer=BENCHMARK_DISCLAIMER,
        )

    raw_market_id = target_apmc.market_id.removeprefix("ENAM-")
    if raw_market_id in benchmark_cache:
        return benchmark_cache[raw_market_id]

    series = await get_apmc_benchmark_series(db, raw_market_id, commodity_name)
    if series is None:
        out = ApmcBenchmarkOut(
            apmc_market_id=raw_market_id,
            apmc_name=target_apmc.name,
            grade_segregation_available=False,
            disclaimer=BENCHMARK_DISCLAIMER,
        )
    else:
        points = [
            DailyBenchmarkPointOut(
                trade_date=date.fromisoformat(p["trade_date"]),
                modal_price_per_kg=Decimal(str(p["modal_price_per_kg"])),
            )
            for p in series.get("last_7_days", [])
        ]
        latest_modal = (
            Decimal(str(series["latest_modal_price_per_kg"]))
            if series.get("latest_modal_price_per_kg") is not None
            else None
        )
        yod_pct = (
            Decimal(str(series["yod_change_pct"]))
            if series.get("yod_change_pct") is not None
            else None
        )
        out = ApmcBenchmarkOut(
            apmc_market_id=raw_market_id,
            apmc_name=target_apmc.name,
            last_7_days=points,
            latest_modal_price_per_kg=latest_modal,
            yod_change_pct=yod_pct,
            trend_direction=series.get("trend_direction", "FLAT"),
            grade_segregation_available=False,
            disclaimer=BENCHMARK_DISCLAIMER,
        )

    benchmark_cache[raw_market_id] = out
    return out


async def list_enriched_quotes_for_event(
    db: AsyncSession,
    event_id: str,
) -> list[EnrichedBuyQuoteOut]:
    """Return quotes with itemized logistics breakdown and 7-day APMC benchmarks."""
    event = await db.get(SellEvent, event_id)
    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Sell event '{event_id}' not found.",
        )

    quotes = await list_quotes_for_event(db, event_id)
    if not quotes:
        return []

    cfg = await get_runtime_config(db)
    pin_row = await db.get(Pincode, event.pincode)
    commodity = await db.get(Commodity, event.commodity_id)
    if pin_row is None or commodity is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Event reference pincode or commodity not found.",
        )

    buyer_ids = list({q.buyer_id for q in quotes})
    buyers = (
        await db.execute(select(Buyer).where(Buyer.id.in_(buyer_ids)))
    ).scalars().all()
    buyers_by_id = {b.id: b for b in buyers}

    nearest_apmc = await _find_nearest_apmc(
        db,
        pin_row.latitude,
        pin_row.longitude,
        cfg.min_intra_town_distance_km,
    )
    benchmark_cache: dict[str, ApmcBenchmarkOut] = {}

    enriched: list[EnrichedBuyQuoteOut] = []
    for quote in quotes:
        buyer = buyers_by_id[quote.buyer_id]
        realization = calculate_quote_realization(
            lat1=pin_row.latitude,
            lon1=pin_row.longitude,
            lat2=buyer.latitude,
            lon2=buyer.longitude,
            qty_kg=quote.offered_qty_kg,
            gross_price_per_kg=quote.gross_price_per_kg,
            sell_mode=event.sell_mode,
            base_handling_per_quintal=cfg.logistics_base_handling_per_quintal,
            rate_per_km_per_tonne=cfg.logistics_rate_per_km_per_tonne,
            min_intra_town_distance_km=cfg.min_intra_town_distance_km,
        )
        breakdown_out = LogisticsBreakdownOut(
            distance_km=realization.distance_km,
            handling_cost_inr=realization.handling_cost_inr,
            transport_cost_inr=realization.transport_cost_inr,
            total_logistics_inr=realization.total_logistics_inr,
            gross_total_inr=realization.gross_total_inr,
            logistics_deduction_inr=realization.logistics_deduction_inr,
            net_payable_to_farmer_inr=realization.net_payable_to_farmer_inr,
            indicative_net_realization_inr=realization.indicative_net_realization_inr,
            net_realization_pct=realization.net_realization_pct,
        )
        benchmark = await _build_benchmark_for_buyer(
            db,
            buyer=buyer,
            nearest_apmc=nearest_apmc,
            commodity_name=commodity.name,
            benchmark_cache=benchmark_cache,
        )

        enriched.append(
            EnrichedBuyQuoteOut(
                quote_id=quote.quote_id,
                event_id=quote.event_id,
                buyer_id=quote.buyer_id,
                offered_qty_kg=quote.offered_qty_kg,
                gross_price_per_kg=quote.gross_price_per_kg,
                logistics_cost_inr=quote.logistics_cost_inr,
                net_price_per_kg=quote.net_price_per_kg,
                is_surplus_quote=quote.is_surplus_quote,
                allow_partial_fill=quote.allow_partial_fill,
                status=quote.status,
                created_at=quote.created_at,
                buyer_name=buyer.name,
                buyer_type=buyer.buyer_type,
                handling_cost_inr=realization.handling_cost_inr,
                transport_cost_inr=realization.transport_cost_inr,
                total_logistics_inr=realization.total_logistics_inr,
                gross_total_inr=realization.gross_total_inr,
                logistics_deduction_inr=realization.logistics_deduction_inr,
                net_payable_to_farmer_inr=realization.net_payable_to_farmer_inr,
                indicative_net_realization_inr=realization.indicative_net_realization_inr,
                net_realization_pct=realization.net_realization_pct,
                logistics_breakdown=breakdown_out,
                apmc_benchmark=benchmark,
            )
        )

    return enriched
