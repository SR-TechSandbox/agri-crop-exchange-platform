"""Idempotent 7-day Karnataka APMC price sync worker with Redis caching.

Fetches prices from https://kar-agri-prices.duckdns.org/ with graceful
fallback to deterministic 7-day APMC price generation when offline or when
--seed-fallback is passed.

Usage (from backend/):
    python -m app.workers.price_sync
    python -m app.workers.price_sync --seed-fallback
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import random
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import redis.asyncio as aioredis
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.cache import redis_cache
from app.core.config import settings
from app.core.database import AsyncSessionLocal, get_sync_db
from app.models import Buyer, BuyerType, Commodity, CommodityCategory, MarketPriceCache

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("cropxchange.price_sync")

IST = ZoneInfo("Asia/Kolkata")
PRICE_API_BASE_URL = "https://kar-agri-prices.duckdns.org"
PRICE_CACHE_TTL_SECONDS = 86400  # 24 hours

CATEGORY_BASE_KG: dict[CommodityCategory, Decimal] = {
    CommodityCategory.VEGETABLES: Decimal("28.00"),
    CommodityCategory.FRUITS: Decimal("55.00"),
    CommodityCategory.GRAINS_MILLETS: Decimal("34.00"),
    CommodityCategory.PULSES: Decimal("88.00"),
    CommodityCategory.SPICES: Decimal("140.00"),
    CommodityCategory.OILSEEDS: Decimal("65.00"),
    CommodityCategory.PLANTATION_FLOWERS: Decimal("95.00"),
    CommodityCategory.OTHER: Decimal("40.00"),
}


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def normalize_modal_price_per_kg(raw_modal: Decimal) -> Decimal:
    """Convert APMC INR/quintal (>=250) or INR/kg (<250) to INR/kg."""
    per_kg = raw_modal / Decimal("100") if raw_modal >= Decimal("250") else raw_modal
    return _q2(per_kg)


def compute_trend_direction(yod_change_pct: Decimal | None) -> str:
    """Return UP, DOWN, or FLAT from percentage change vs. previous trade day."""
    if yod_change_pct is None or yod_change_pct == Decimal("0.00"):
        return "FLAT"
    return "UP" if yod_change_pct > Decimal("0") else "DOWN"


def price_redis_key(market_id: str, commodity_name: str) -> str:
    """Canonical Redis key for a 7-day APMC commodity price series."""
    return f"price:apmc:{market_id}:{commodity_name}"


async def fetch_external_apmc_prices(
    base_url: str = PRICE_API_BASE_URL,
    timeout_secs: float = 5.0,
) -> list[dict[str, Any]]:
    """Fetch recent APMC prices from kar-agri-prices.duckdns.org, returning [] on error."""
    candidate_paths = ("/api/prices", "/api/mandi-prices", "/api/market-prices")
    try:
        async with httpx.AsyncClient(
            base_url=base_url,
            timeout=timeout_secs,
            follow_redirects=True,
        ) as client:
            for path in candidate_paths:
                try:
                    resp = await client.get(path)
                except httpx.HTTPError:
                    continue
                if resp.status_code != 200:
                    continue
                if "application/json" not in (resp.headers.get("content-type") or ""):
                    continue
                data = resp.json()
                if isinstance(data, list) and data:
                    return data
                if isinstance(data, dict):
                    items = data.get("items") or data.get("prices") or data.get("data")
                    if isinstance(items, list) and items:
                        return items
    except Exception as exc:
        logger.warning("External APMC price fetch failed (%s): %s", base_url, exc)
    return []


def _parse_external_rows(raw_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normalize external API price payloads into market_price_cache dicts."""
    parsed: list[dict[str, Any]] = []
    for row in raw_rows:
        market_id = str(
            row.get("apmc_market_id")
            or row.get("market_id")
            or row.get("apmc_id")
            or ""
        ).strip()
        commodity_name = str(
            row.get("commodity_name") or row.get("commodity") or ""
        ).strip()
        raw_date = row.get("trade_date") or row.get("arrival_date") or row.get("date")
        if not market_id or not commodity_name or not raw_date:
            continue

        if isinstance(raw_date, date):
            tdate = raw_date
        else:
            tdate = date.fromisoformat(str(raw_date)[:10])

        modal = Decimal(str(row.get("modal_price") or row.get("modal") or "0"))
        if modal <= Decimal("0"):
            continue
        min_p = Decimal(str(row.get("min_price") or row.get("min") or modal))
        max_p = Decimal(str(row.get("max_price") or row.get("max") or modal))

        parsed.append(
            {
                "apmc_market_id": market_id,
                "commodity_name": commodity_name,
                "trade_date": tdate,
                "min_price": _q2(min_p),
                "max_price": _q2(max_p),
                "modal_price": _q2(modal),
            }
        )
    return parsed


def _generate_fallback_7day_rows(
    apmc_market_ids: list[str],
    commodities: list[tuple[int, str, CommodityCategory]],
    end_date: date,
    days: int = 7,
) -> list[dict[str, Any]]:
    """Generate deterministic 7-day rolling APMC prices (INR/quintal) for all APMCs."""
    rows: list[dict[str, Any]] = []
    start_date = end_date - timedelta(days=days - 1)

    for market_id in apmc_market_ids:
        for comm_id, comm_name, comm_cat in commodities:
            base_kg = CATEGORY_BASE_KG.get(comm_cat, Decimal("40.00"))
            spread = Decimal(str(0.88 + ((comm_id * 7) % 31) * 0.01))
            rng = random.Random(f"{market_id}:{comm_name}:{start_date.isoformat()}")
            market_factor = Decimal(str(round(rng.uniform(0.92, 1.08), 4)))
            current_quintal = base_kg * spread * market_factor * Decimal("100")

            for offset in range(days):
                tdate = start_date + timedelta(days=offset)
                daily_drift = Decimal(str(round(rng.uniform(0.96, 1.045), 4)))
                current_quintal = max(Decimal("500.00"), current_quintal * daily_drift)
                modal = _q2(current_quintal)
                min_p = _q2(modal * Decimal("0.90"))
                max_p = _q2(modal * Decimal("1.10"))
                rows.append(
                    {
                        "apmc_market_id": market_id,
                        "commodity_name": comm_name,
                        "trade_date": tdate,
                        "min_price": min_p,
                        "max_price": max_p,
                        "modal_price": modal,
                    }
                )
    return rows


def _attach_yod_change_pct(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compute day-over-day % change vs. previous trade_date per (market, commodity)."""
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[(row["apmc_market_id"], row["commodity_name"])].append(row)

    enriched: list[dict[str, Any]] = []
    for key, series in grouped.items():
        series.sort(key=lambda r: r["trade_date"])
        prev_modal: Decimal | None = None
        for row in series:
            if prev_modal is not None and prev_modal > Decimal("0"):
                pct = _q2(((row["modal_price"] - prev_modal) / prev_modal) * Decimal("100"))
            else:
                pct = Decimal("0.00")
            row["yod_change_pct"] = pct
            prev_modal = row["modal_price"]
            enriched.append(row)
    return enriched


def _upsert_price_rows_sync(rows: list[dict[str, Any]]) -> int:
    """Bulk upsert rows into market_price_cache using PostgreSQL COPY + ON CONFLICT."""
    if not rows:
        return 0

    with get_sync_db() as session:
        raw_conn = session.connection().connection
        with raw_conn.cursor() as cur:
            cur.execute(
                "CREATE TEMP TABLE tmp_market_price_cache ("
                "apmc_market_id VARCHAR(64), commodity_name VARCHAR(120), "
                "trade_date DATE, min_price NUMERIC(10,2), max_price NUMERIC(10,2), "
                "modal_price NUMERIC(10,2), yod_change_pct NUMERIC(6,2)) ON COMMIT DROP"
            )
            with cur.copy(
                "COPY tmp_market_price_cache "
                "(apmc_market_id, commodity_name, trade_date, min_price, max_price, modal_price, yod_change_pct) "
                "FROM STDIN"
            ) as copy:
                for row in rows:
                    copy.write_row(
                        (
                            row["apmc_market_id"],
                            row["commodity_name"],
                            row["trade_date"],
                            row["min_price"],
                            row["max_price"],
                            row["modal_price"],
                            row["yod_change_pct"],
                        )
                    )
            cur.execute(
                "INSERT INTO market_price_cache "
                "(apmc_market_id, commodity_name, trade_date, min_price, max_price, modal_price, yod_change_pct) "
                "SELECT apmc_market_id, commodity_name, trade_date, min_price, max_price, modal_price, yod_change_pct "
                "FROM tmp_market_price_cache "
                "ON CONFLICT (apmc_market_id, commodity_name, trade_date) DO UPDATE SET "
                "min_price = EXCLUDED.min_price, "
                "max_price = EXCLUDED.max_price, "
                "modal_price = EXCLUDED.modal_price, "
                "yod_change_pct = EXCLUDED.yod_change_pct"
            )
            affected = cur.rowcount or 0
        session.commit()
    return affected


async def _cache_series_in_redis(rows: list[dict[str, Any]]) -> int:
    """Cache rolling 7-day series in Redis under price:apmc:{market_id}:{commodity}."""
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[(row["apmc_market_id"], row["commodity_name"])].append(row)

    if not grouped:
        return 0

    try:
        client = aioredis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=2.0,
            socket_timeout=3.0,
        )
        try:
            pipe = client.pipeline(transaction=False)
            cached_count = 0
            for (market_id, commodity_name), series in grouped.items():
                series.sort(key=lambda r: r["trade_date"])
                recent = series[-7:]
                latest = recent[-1]
                yod_pct = latest.get("yod_change_pct")
                payload = {
                    "apmc_market_id": market_id,
                    "commodity_name": commodity_name,
                    "last_7_days": [
                        {
                            "trade_date": item["trade_date"].isoformat(),
                            "modal_price_per_kg": str(
                                normalize_modal_price_per_kg(item["modal_price"])
                            ),
                        }
                        for item in recent
                    ],
                    "latest_modal_price_per_kg": str(
                        normalize_modal_price_per_kg(latest["modal_price"])
                    ),
                    "yod_change_pct": str(yod_pct) if yod_pct is not None else "0.00",
                    "trend_direction": compute_trend_direction(yod_pct),
                }
                pipe.set(
                    price_redis_key(market_id, commodity_name),
                    json.dumps(payload),
                    ex=PRICE_CACHE_TTL_SECONDS,
                )
                cached_count += 1
                if cached_count % 2000 == 0:
                    await pipe.execute()
            await pipe.execute()
            return cached_count
        finally:
            await client.aclose()
    except (RedisError, OSError) as exc:
        logger.warning("Redis price cache update skipped/failed: %s", exc)
        return 0


async def sync_apmc_prices(
    *,
    seed_fallback: bool = False,
    external_rows: list[dict[str, Any]] | None = None,
    reference_date: date | None = None,
) -> dict[str, Any]:
    """Run idempotent 7-day APMC price sync into PostgreSQL and Redis."""
    today = reference_date or datetime.now(IST).date()

    raw_rows: list[dict[str, Any]] = []
    source = "fallback"

    if external_rows is not None:
        raw_rows = _parse_external_rows(external_rows)
        if raw_rows:
            source = "external_override"
    elif not seed_fallback:
        fetched = await fetch_external_apmc_prices()
        raw_rows = _parse_external_rows(fetched)
        if raw_rows:
            source = "external_api"

    if not raw_rows:
        source = "fallback"
        with get_sync_db() as session:
            apmc_ids = sorted(
                {
                    mid
                    for mid in session.scalars(
                        select(Buyer.market_id).where(
                            Buyer.buyer_type == BuyerType.APMC,
                            Buyer.is_active.is_(True),
                            Buyer.market_id.is_not(None),
                        )
                    ).all()
                    if mid
                }
            )
            commodities = session.execute(
                select(Commodity.id, Commodity.name, Commodity.category).where(
                    Commodity.is_active.is_(True)
                )
            ).all()

        raw_rows = _generate_fallback_7day_rows(
            apmc_market_ids=apmc_ids,
            commodities=[(c[0], c[1], c[2]) for c in commodities],
            end_date=today,
            days=7,
        )

    enriched_rows = _attach_yod_change_pct(raw_rows)
    upserted = await asyncio.to_thread(_upsert_price_rows_sync, enriched_rows)
    cached_series = await _cache_series_in_redis(enriched_rows)

    summary = {
        "source": source,
        "reference_date": today.isoformat(),
        "rows_upserted": upserted,
        "redis_series_cached": cached_series,
    }
    logger.info("APMC price sync summary: %s", summary)
    return summary


async def get_apmc_benchmark_series(
    db: AsyncSession,
    market_id: str,
    commodity_name: str,
) -> dict[str, Any] | None:
    """Fetch 7-day APMC benchmark from Redis (or market_price_cache on miss)."""
    key = price_redis_key(market_id, commodity_name)
    cached = await redis_cache.get_json(key)
    if cached is not None:
        return cached

    rows = (
        await db.execute(
            select(MarketPriceCache)
            .where(
                MarketPriceCache.apmc_market_id == market_id,
                MarketPriceCache.commodity_name == commodity_name,
            )
            .order_by(MarketPriceCache.trade_date.desc())
            .limit(7)
        )
    ).scalars().all()

    if not rows:
        return None

    ordered = list(reversed(rows))
    latest = ordered[-1]
    yod_pct = latest.yod_change_pct
    payload = {
        "apmc_market_id": market_id,
        "commodity_name": commodity_name,
        "last_7_days": [
            {
                "trade_date": r.trade_date.isoformat(),
                "modal_price_per_kg": str(normalize_modal_price_per_kg(r.modal_price)),
            }
            for r in ordered
        ],
        "latest_modal_price_per_kg": str(
            normalize_modal_price_per_kg(latest.modal_price)
        ),
        "yod_change_pct": str(yod_pct) if yod_pct is not None else "0.00",
        "trend_direction": compute_trend_direction(yod_pct),
    }
    await redis_cache.set_json(key, payload, ttl_seconds=PRICE_CACHE_TTL_SECONDS)
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sync 7-day Karnataka APMC prices into PostgreSQL and Redis."
    )
    parser.add_argument(
        "--seed-fallback",
        action="store_true",
        help="Skip external API and populate 7-day fallback history directly.",
    )
    args = parser.parse_args()
    asyncio.run(sync_apmc_prices(seed_fallback=args.seed_fallback))


if __name__ == "__main__":
    main()
