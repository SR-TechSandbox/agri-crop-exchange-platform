"""Automated Buyer Auto-Match & Quoting Worker.

Consumes `sell.published` and `sell.child_created` events from Redpanda and
generates staggered, distance-aware buyer quotes with demand & surplus logic.

Usage (from backend/):
    python -m app.workers.buyer_simulator
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from aiokafka import AIOKafkaConsumer
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.events import (
    TOPIC_SELL_CHILD_CREATED,
    TOPIC_SELL_PUBLISHED,
    ensure_topics_exist,
)
from app.core.geo import haversine_km
from app.core.logistics import calculate_logistics_cost
from app.models import (
    Buyer,
    BuyerDailyDemand,
    BuyerType,
    Commodity,
    CommodityCategory,
    CropGrade,
    MarketPriceCache,
    Pincode,
    SellEvent,
    SellEventStatus,
    SellMode,
)
from app.schemas.quotes import BuyQuoteCreate
from app.scripts.seed_daily_demand import today_ist
from app.services.config_service import RuntimeConfig, get_runtime_config
from app.services.trading_service import submit_quote

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("cropxchange.buyer_simulator")

CATEGORY_BASE_PRICE_INR_PER_KG: dict[CommodityCategory, Decimal] = {
    CommodityCategory.VEGETABLES: Decimal("28.00"),
    CommodityCategory.FRUITS: Decimal("55.00"),
    CommodityCategory.GRAINS_MILLETS: Decimal("34.00"),
    CommodityCategory.PULSES: Decimal("88.00"),
    CommodityCategory.SPICES: Decimal("140.00"),
    CommodityCategory.OILSEEDS: Decimal("65.00"),
    CommodityCategory.PLANTATION_FLOWERS: Decimal("95.00"),
    CommodityCategory.OTHER: Decimal("40.00"),
}

GRADE_MULTIPLIER: dict[CropGrade, Decimal] = {
    CropGrade.A: Decimal("1.10"),
    CropGrade.B: Decimal("1.00"),
    CropGrade.C: Decimal("0.85"),
}


def _q2(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


async def _resolve_modal_price_per_kg(
    db: AsyncSession,
    commodity: Commodity,
    grade: CropGrade,
    buyer_market_id: str | None,
) -> Decimal:
    """Resolve modal price per kg from market_price_cache or category baseline."""
    stmt = select(MarketPriceCache).where(
        MarketPriceCache.commodity_name == commodity.name
    )
    if buyer_market_id:
        market_row = (
            await db.execute(
                stmt.where(MarketPriceCache.apmc_market_id == buyer_market_id)
                .order_by(MarketPriceCache.trade_date.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
    else:
        market_row = None

    if market_row is None:
        market_row = (
            await db.execute(
                stmt.order_by(MarketPriceCache.trade_date.desc()).limit(1)
            )
        ).scalar_one_or_none()

    if market_row is not None and market_row.modal_price > Decimal("0"):
        raw_modal = market_row.modal_price
        # Agmarknet APMC prices are typically INR/quintal (>= 250)
        base_kg = raw_modal / Decimal("100") if raw_modal >= Decimal("250") else raw_modal
    else:
        cat_base = CATEGORY_BASE_PRICE_INR_PER_KG.get(
            commodity.category, Decimal("40.00")
        )
        # Deterministic per-commodity spread (0.88x - 1.18x)
        spread = Decimal(str(0.88 + ((commodity.id * 7) % 31) * 0.01))
        base_kg = cat_base * spread

    multiplier = GRADE_MULTIPLIER.get(grade, Decimal("1.00"))
    return _q2(base_kg * multiplier)


def compute_logistics_cost_inr(
    *,
    distance_km: float,
    qty_kg: Decimal,
    base_handling_per_quintal: Decimal,
    rate_per_km_per_tonne: Decimal,
    min_intra_town_distance_km: float = 5.0,
) -> Decimal:
    """Compute logistics cost using centralized CropXchange logistics math."""
    _, _, _, total = calculate_logistics_cost(
        distance_km=distance_km,
        qty_kg=qty_kg,
        base_handling_per_quintal=base_handling_per_quintal,
        rate_per_km_per_tonne=rate_per_km_per_tonne,
        min_intra_town_distance_km=min_intra_town_distance_km,
    )
    return total


async def _simulate_single_buyer_quote(
    *,
    session_maker: async_sessionmaker[AsyncSession],
    event_id: str,
    buyer_id: int,
    pin_lat: float,
    pin_lon: float,
    cfg: RuntimeConfig,
    jitter_range: tuple[float, float],
) -> bool:
    """Simulate a single matched buyer evaluating demand and submitting a quote."""
    rng = random.Random(f"{event_id}:{buyer_id}")
    delay = rng.uniform(jitter_range[0], jitter_range[1])
    if delay > 0:
        await asyncio.sleep(delay)

    async with session_maker() as db:
        event = await db.get(SellEvent, event_id)
        if event is None or event.status != SellEventStatus.OPEN:
            return False

        buyer = await db.get(Buyer, buyer_id)
        if buyer is None or not buyer.is_active:
            return False

        commodity = await db.get(Commodity, event.commodity_id)
        if commodity is None:
            return False

        distance_km = haversine_km(
            pin_lat,
            pin_lon,
            buyer.latitude,
            buyer.longitude,
            min_distance_km=cfg.min_intra_town_distance_km,
        )

        modal_price = await _resolve_modal_price_per_kg(
            db, commodity, event.grade, buyer.market_id
        )

        demand_row = (
            await db.execute(
                select(BuyerDailyDemand).where(
                    BuyerDailyDemand.buyer_id == buyer.id,
                    BuyerDailyDemand.commodity_id == event.commodity_id,
                    BuyerDailyDemand.demand_date == today_ist(),
                )
            )
        ).scalar_one_or_none()

        remaining_demand = (
            demand_row.remaining_qty_kg if demand_row is not None else Decimal("0.00")
        )

        event_rem = event.remaining_qty_kg
        if remaining_demand > Decimal("0"):
            if not event.allow_split and remaining_demand < event_rem:
                return False
            is_surplus = False
            offered_qty = event_rem if not event.allow_split else min(event_rem, remaining_demand)
            if (
                event.allow_split
                and event.sell_mode == SellMode.DISTRIBUTED
                and buyer.buyer_type == BuyerType.LOCAL_VENDOR
                and offered_qty > Decimal("400")
            ):
                # Cap some local vendor bids to realistic micro-lot sizes
                offered_qty = min(offered_qty, Decimal(rng.randint(200, 450)))
            price_factor = Decimal(str(round(rng.uniform(0.97, 1.04), 4)))
            gross_price = _q2(modal_price * price_factor)
        else:
            is_surplus = True
            if event.sell_mode == SellMode.SINGLE or not event.allow_split:
                offered_qty = event_rem
            else:
                offered_qty = min(event_rem, Decimal(rng.randint(150, 500)))
            discount_pct = rng.uniform(
                float(cfg.surplus_discount_min_pct),
                float(cfg.surplus_discount_max_pct),
            )
            gross_price = _q2(
                modal_price * Decimal(str(round(1.0 - discount_pct / 100.0, 4)))
            )

        offered_qty = _q2(offered_qty)
        if offered_qty <= Decimal("0"):
            return False

        logistics_cost = compute_logistics_cost_inr(
            distance_km=distance_km,
            qty_kg=offered_qty,
            base_handling_per_quintal=cfg.logistics_base_handling_per_quintal,
            rate_per_km_per_tonne=cfg.logistics_rate_per_km_per_tonne,
            min_intra_town_distance_km=cfg.min_intra_town_distance_km,
        )

        # Ensure positive net realization after logistics
        min_gross = _q2((logistics_cost / offered_qty) + Decimal("2.00"))
        if gross_price < min_gross:
            gross_price = min_gross

        allow_partial = (
            False
            if not event.allow_split
            else (
                buyer.buyer_type == BuyerType.ONDC_SELLER_APP
                or offered_qty >= event_rem
            )
        )

        quote_payload = BuyQuoteCreate(
            buyer_id=buyer.id,
            offered_qty_kg=offered_qty,
            gross_price_per_kg=gross_price,
            logistics_cost_inr=logistics_cost,
            is_surplus_quote=is_surplus,
            allow_partial_fill=allow_partial,
        )

        try:
            await submit_quote(db, event_id, quote_payload)
            return True
        except HTTPException as exc:
            if exc.status_code == 409:
                logger.info(
                    "Buyer %d skipped stale/closed event %s (409).",
                    buyer_id,
                    event_id,
                )
                return False
            raise


async def process_sell_event_message(
    envelope: dict[str, Any],
    *,
    session_maker: async_sessionmaker[AsyncSession] = AsyncSessionLocal,
    jitter_range: tuple[float, float] = (0.2, 1.5),
) -> int:
    """Process one sell.published or sell.child_created envelope and return quote count."""
    payload = envelope.get("payload") or {}
    event_id = payload.get("event_id")
    eligible_buyer_ids: list[int] = payload.get("eligible_buyer_ids") or []
    pincode = payload.get("pincode")

    if not event_id or not eligible_buyer_ids or not pincode:
        return 0

    async with session_maker() as db:
        cfg = await get_runtime_config(db)
        pin_row = await db.get(Pincode, pincode)
        if pin_row is None:
            logger.warning("Pincode %s missing for event %s.", pincode, event_id)
            return 0
        pin_lat, pin_lon = pin_row.latitude, pin_row.longitude

    results = await asyncio.gather(
        *[
            _simulate_single_buyer_quote(
                session_maker=session_maker,
                event_id=event_id,
                buyer_id=buyer_id,
                pin_lat=pin_lat,
                pin_lon=pin_lon,
                cfg=cfg,
                jitter_range=jitter_range,
            )
            for buyer_id in eligible_buyer_ids
        ],
        return_exceptions=True,
    )

    submitted_count = 0
    for res in results:
        if res is True:
            submitted_count += 1
        elif isinstance(res, Exception):
            logger.exception("Error simulating buyer quote for %s: %s", event_id, res)

    logger.info(
        "Processed %s event=%s: submitted %d/%d buyer quotes.",
        envelope.get("event_type"),
        event_id,
        submitted_count,
        len(eligible_buyer_ids),
    )
    return submitted_count


async def run_buyer_simulator(
    *,
    group_id: str = "cropxchange-buyer-simulator",
    auto_offset_reset: str = "latest",
    max_messages: int | None = None,
    session_maker: async_sessionmaker[AsyncSession] = AsyncSessionLocal,
    jitter_range: tuple[float, float] = (0.2, 1.5),
    stop_event: asyncio.Event | None = None,
    ready_event: asyncio.Event | None = None,
) -> int:
    """Run the Redpanda consumer loop for buyer auto-matching."""
    await ensure_topics_exist(settings.KAFKA_BOOTSTRAP_SERVERS)

    consumer = AIOKafkaConsumer(
        TOPIC_SELL_PUBLISHED,
        TOPIC_SELL_CHILD_CREATED,
        bootstrap_servers=settings.KAFKA_BOOTSTRAP_SERVERS,
        group_id=group_id,
        auto_offset_reset=auto_offset_reset,
        value_deserializer=lambda raw: json.loads(raw.decode("utf-8")),
    )
    await consumer.start()
    logger.info(
        "Buyer simulator listening on %s (group=%s)",
        settings.KAFKA_BOOTSTRAP_SERVERS,
        group_id,
    )
    if ready_event is not None:
        # Ensure partition assignment completes before producer emits test events
        for _ in range(40):
            if consumer.assignment():
                break
            await consumer.getmany(timeout_ms=50)
        ready_event.set()

    processed = 0
    in_flight: set[asyncio.Task] = set()
    try:
        while True:
            if stop_event is not None and stop_event.is_set():
                break
            if max_messages is not None and processed >= max_messages:
                break

            records = await consumer.getmany(timeout_ms=500, max_records=10)
            for _tp, msgs in records.items():
                for msg in msgs:
                    processed += 1
                    task = asyncio.create_task(
                        process_sell_event_message(
                            msg.value,
                            session_maker=session_maker,
                            jitter_range=jitter_range,
                        )
                    )
                    in_flight.add(task)
                    task.add_done_callback(in_flight.discard)
                    if max_messages is not None and processed >= max_messages:
                        break
                if max_messages is not None and processed >= max_messages:
                    break

        if in_flight:
            await asyncio.gather(*in_flight, return_exceptions=True)
    finally:
        await consumer.stop()

    return processed


def main() -> None:
    try:
        asyncio.run(run_buyer_simulator())
    except KeyboardInterrupt:
        logger.info("Buyer simulator stopped.")


if __name__ == "__main__":
    main()
