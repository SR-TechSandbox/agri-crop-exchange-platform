"""Idempotent daily buyer procurement demand seeder (IST calendar day).

Usage (from backend/):
    python -m app.scripts.seed_daily_demand
"""

from __future__ import annotations

import argparse
import logging
import random
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.database import get_sync_db
from app.models import Buyer, BuyerDailyDemand, BuyerType, Commodity

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("cropxchange.seed_daily_demand")

IST = ZoneInfo("Asia/Kolkata")

DEMAND_RANGES: dict[BuyerType, tuple[int, int]] = {
    BuyerType.APMC: (2000, 15000),
    BuyerType.ENAM: (2000, 15000),
    BuyerType.ONDC_SELLER_APP: (200, 1500),
    BuyerType.LOCAL_VENDOR: (100, 800),
}

SURPLUS_EXHAUSTION_PROB = 0.15

POPULAR_CROP_KEYWORDS: tuple[str, ...] = (
    "tomato",
    "onion",
    "potato",
    "capsicum",
    "carrot",
    "brinjal",
    "ragi",
    "maize",
    "mango",
    "banana",
    "coconut",
    "paddy",
    "groundnut",
    "chilli",
    "turmeric",
)

FLAGSHIP_CITY_KEYWORDS: tuple[str, ...] = (
    "hubballi",
    "hubli",
    "kolar",
    "bangarpet",
    "bengaluru",
    "bangalore",
    "mysuru",
    "mysore",
)

DEMO_PINCODES: set[str] = {"563116", "560001", "570001", "580001"}


def today_ist() -> date:
    """Return current calendar date in Asia/Kolkata (IST)."""
    return datetime.now(IST).date()


def _is_popular_crop(name: str) -> bool:
    lowered = name.lower()
    return any(kw in lowered for kw in POPULAR_CROP_KEYWORDS)


def _is_priority_buyer(name: str, district: str, pincode: str | None) -> bool:
    combined = f"{name} {district}".lower()
    if pincode and pincode in DEMO_PINCODES:
        return True
    return any(city in combined for city in FLAGSHIP_CITY_KEYWORDS)


def seed_daily_demand(target_date: date | None = None) -> dict[str, int | str]:
    """Idempotently populate buyer_daily_demand for target_date (default today IST)."""
    demand_date = target_date or today_ist()
    rng = random.Random(demand_date.toordinal())

    with get_sync_db() as session:
        buyers = session.execute(
            select(
                Buyer.id,
                Buyer.buyer_type,
                Buyer.name,
                Buyer.district,
                Buyer.pincode,
            ).where(Buyer.is_active.is_(True))
        ).all()
        commodities = session.execute(
            select(Commodity.id, Commodity.name).where(Commodity.is_active.is_(True))
        ).all()

        existing_pairs = set(
            session.execute(
                select(
                    BuyerDailyDemand.buyer_id, BuyerDailyDemand.commodity_id
                ).where(BuyerDailyDemand.demand_date == demand_date)
            ).all()
        )

        rows_to_insert: list[tuple[int, int, date, Decimal, Decimal]] = []
        exhausted_count = 0
        active_buyers: set[int] = set()

        for buyer_id, buyer_type, bname, bdistrict, bpincode in buyers:
            low, high = DEMAND_RANGES.get(buyer_type, (100, 800))
            is_priority = _is_priority_buyer(bname, bdistrict, bpincode)
            for commodity_id, cname in commodities:
                # Always advance RNG deterministically even if row already exists
                target_val = Decimal(rng.randint(low, high))
                is_exhausted = rng.random() < SURPLUS_EXHAUSTION_PROB
                # Guarantee active demand for flagship APMCs, demo-pincode buyers, and ONDC Seller Apps on popular crops
                if (is_priority or buyer_type == BuyerType.ONDC_SELLER_APP) and _is_popular_crop(cname):
                    is_exhausted = False
                remaining_val = Decimal("0.00") if is_exhausted else target_val
                if is_exhausted:
                    exhausted_count += 1
                else:
                    active_buyers.add(buyer_id)

                if (buyer_id, commodity_id) in existing_pairs:
                    continue

                rows_to_insert.append(
                    (
                        buyer_id,
                        commodity_id,
                        demand_date,
                        target_val,
                        remaining_val,
                    )
                )

        # Ensure existing ONDC Seller App rows on popular crops have active non-zero demand
        ondc_ids = [
            bid
            for bid, btype, _, _, _ in buyers
            if btype == BuyerType.ONDC_SELLER_APP
        ]
        popular_commodity_ids = [
            cid for cid, cname in commodities if _is_popular_crop(cname)
        ]
        if ondc_ids and popular_commodity_ids:
            zero_ondc_rows = session.scalars(
                select(BuyerDailyDemand).where(
                    BuyerDailyDemand.demand_date == demand_date,
                    BuyerDailyDemand.buyer_id.in_(ondc_ids),
                    BuyerDailyDemand.commodity_id.in_(popular_commodity_ids),
                    BuyerDailyDemand.remaining_qty_kg <= Decimal("0"),
                )
            ).all()
            ondc_low, ondc_high = DEMAND_RANGES[BuyerType.ONDC_SELLER_APP]
            for row in zero_ondc_rows:
                refill_val = Decimal(rng.randint(ondc_low, ondc_high))
                row.target_qty_kg = max(row.target_qty_kg, refill_val)
                row.remaining_qty_kg = row.target_qty_kg
            if zero_ondc_rows:
                session.commit()

        inserted = 0
        if rows_to_insert:
            raw_conn = session.connection().connection
            with raw_conn.cursor() as cur:
                cur.execute(
                    "CREATE TEMP TABLE tmp_buyer_daily_demand ("
                    "buyer_id INTEGER, commodity_id INTEGER, demand_date DATE, "
                    "target_qty_kg NUMERIC(12,2), remaining_qty_kg NUMERIC(12,2)) ON COMMIT DROP"
                )
                with cur.copy(
                    "COPY tmp_buyer_daily_demand "
                    "(buyer_id, commodity_id, demand_date, target_qty_kg, remaining_qty_kg) "
                    "FROM STDIN"
                ) as copy:
                    for row in rows_to_insert:
                        copy.write_row(row)
                cur.execute(
                    "INSERT INTO buyer_daily_demand "
                    "(buyer_id, commodity_id, demand_date, target_qty_kg, remaining_qty_kg) "
                    "SELECT buyer_id, commodity_id, demand_date, target_qty_kg, remaining_qty_kg "
                    "FROM tmp_buyer_daily_demand "
                    "ON CONFLICT (buyer_id, commodity_id, demand_date) DO NOTHING"
                )
                inserted = cur.rowcount or 0
            session.commit()

    summary = {
        "demand_date": demand_date.isoformat(),
        "buyers": len(buyers),
        "buyers_with_active_demand": len(active_buyers),
        "commodities": len(commodities),
        "inserted": inserted,
        "already_present": len(existing_pairs),
        "zero_remaining_pairs": exhausted_count,
    }
    logger.info("Daily demand seed summary: %s", summary)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Seed buyer_daily_demand for today (IST) or a given YYYY-MM-DD."
    )
    parser.add_argument(
        "--date",
        type=date.fromisoformat,
        default=None,
        help="Target date in YYYY-MM-DD (defaults to today IST).",
    )
    args = parser.parse_args()
    seed_daily_demand(args.date)


if __name__ == "__main__":
    main()
