"""Background lifecycle timer scheduler (T-5m freeze/expiry, T-2m confirmation, daily jobs).

Usage (from backend/):
    python -m app.workers.scheduler
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import AsyncSessionLocal
from app.core.events import TOPIC_LOT_EXPIRED, ensure_topics_exist, publish_event
from app.models import (
    BuyQuote,
    BuyQuoteStatus,
    Order,
    OrderStatus,
    SellEvent,
    SellEventStatus,
)
from app.scripts.seed_daily_demand import seed_daily_demand
from app.workers.price_sync import sync_apmc_prices

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("cropxchange.scheduler")

IST = ZoneInfo("Asia/Kolkata")


async def sweep_freeze_and_expiry(
    session_maker: async_sessionmaker[AsyncSession] = AsyncSessionLocal,
) -> dict[str, int]:
    """Transition OPEN events past freeze_at and FROZEN events past expires_at."""
    now = datetime.now(timezone.utc)
    frozen_count = 0
    expired_count = 0
    lot_expired_payloads: list[tuple[str, dict]] = []

    async with session_maker() as db:
        open_due = (
            await db.execute(
                select(SellEvent)
                .where(
                    SellEvent.status == SellEventStatus.OPEN,
                    SellEvent.freeze_at <= now,
                )
                .with_for_update(skip_locked=True)
            )
        ).scalars().all()

        for ev in open_due:
            quote_count = (
                await db.scalar(
                    select(func.count())
                    .select_from(BuyQuote)
                    .where(BuyQuote.event_id == ev.event_id)
                )
            ) or 0

            if quote_count == 0 or ev.expires_at <= now:
                ev.status = SellEventStatus.EXPIRED
                pending_quotes = (
                    await db.execute(
                        select(BuyQuote)
                        .where(
                            BuyQuote.event_id == ev.event_id,
                            BuyQuote.status == BuyQuoteStatus.PENDING,
                        )
                        .with_for_update()
                    )
                ).scalars().all()
                for quote in pending_quotes:
                    quote.status = BuyQuoteStatus.REJECTED_EXPIRED
                expired_count += 1
                lot_expired_payloads.append(
                    (
                        ev.root_event_id,
                        {
                            "event_id": ev.event_id,
                            "root_event_id": ev.root_event_id,
                            "final_status": SellEventStatus.EXPIRED.value,
                            "reason": "NO_QUOTES_AT_FREEZE"
                            if quote_count == 0
                            else "EXPIRES_AT_REACHED",
                        },
                    )
                )
            else:
                ev.status = SellEventStatus.FROZEN
                frozen_count += 1

        frozen_due = (
            await db.execute(
                select(SellEvent)
                .where(
                    SellEvent.status == SellEventStatus.FROZEN,
                    SellEvent.expires_at <= now,
                )
                .with_for_update(skip_locked=True)
            )
        ).scalars().all()

        for ev in frozen_due:
            ev.status = SellEventStatus.EXPIRED
            pending_quotes = (
                await db.execute(
                    select(BuyQuote)
                    .where(
                        BuyQuote.event_id == ev.event_id,
                        BuyQuote.status == BuyQuoteStatus.PENDING,
                    )
                    .with_for_update()
                )
            ).scalars().all()
            for quote in pending_quotes:
                quote.status = BuyQuoteStatus.REJECTED_EXPIRED
            expired_count += 1
            lot_expired_payloads.append(
                (
                    ev.root_event_id,
                    {
                        "event_id": ev.event_id,
                        "root_event_id": ev.root_event_id,
                        "final_status": SellEventStatus.EXPIRED.value,
                        "reason": "EXPIRES_AT_REACHED",
                    },
                )
            )

        await db.commit()

    for root_id, payload in lot_expired_payloads:
        await publish_event(TOPIC_LOT_EXPIRED, root_id, payload)

    if frozen_count or expired_count:
        logger.info(
            "Lifecycle sweep: frozen=%d expired=%d", frozen_count, expired_count
        )
    return {"frozen": frozen_count, "expired": expired_count}


async def sweep_validation_window(
    session_maker: async_sessionmaker[AsyncSession] = AsyncSessionLocal,
) -> int:
    """Auto-confirm ACCEPTED orders whose T-2m validation_deadline has elapsed."""
    now = datetime.now(timezone.utc)
    confirmed_count = 0

    async with session_maker() as db:
        due_orders = (
            await db.execute(
                select(Order)
                .where(
                    Order.status == OrderStatus.ACCEPTED,
                    Order.validation_deadline <= now,
                )
                .with_for_update(skip_locked=True)
            )
        ).scalars().all()

        for order in due_orders:
            order.status = OrderStatus.CONFIRMED
            confirmed_count += 1

        await db.commit()

    if confirmed_count:
        logger.info("Validation closure confirmed %d orders.", confirmed_count)
    return confirmed_count


async def purge_old_trading_data(
    retention_hours: int = 72,
    session_maker: async_sessionmaker[AsyncSession] = AsyncSessionLocal,
) -> dict[str, int]:
    """Delete sell_events, buy_quotes, and orders older than retention_hours (default 72h)."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=retention_hours)

    async with session_maker() as db:
        old_event_ids = list(
            (
                await db.execute(
                    select(SellEvent.event_id).where(SellEvent.created_at < cutoff)
                )
            )
            .scalars()
            .all()
        )
        if not old_event_ids:
            return {"orders_deleted": 0, "quotes_deleted": 0, "events_deleted": 0}

        orders_res = await db.execute(
            delete(Order).where(Order.event_id.in_(old_event_ids))
        )
        quotes_res = await db.execute(
            delete(BuyQuote).where(BuyQuote.event_id.in_(old_event_ids))
        )
        # Clear parent links pointing to or from purged events before deleting rows
        child_links = (
            await db.execute(
                select(SellEvent).where(
                    SellEvent.parent_event_id.in_(old_event_ids)
                )
            )
        ).scalars().all()
        for ev in child_links:
            ev.parent_event_id = None
        await db.flush()

        events_res = await db.execute(
            delete(SellEvent).where(SellEvent.event_id.in_(old_event_ids))
        )
        await db.commit()

    summary = {
        "orders_deleted": orders_res.rowcount or 0,
        "quotes_deleted": quotes_res.rowcount or 0,
        "events_deleted": events_res.rowcount or 0,
    }
    logger.info("72h purge completed: %s", summary)
    return summary


async def run_daily_demand_job() -> None:
    """Run sync daily demand seeder in a worker thread."""
    await asyncio.to_thread(seed_daily_demand)


async def run_daily_price_sync_job() -> None:
    """Run daily 06:30 IST APMC price sync job."""
    await sync_apmc_prices(seed_fallback=False)


async def run_lifecycle_tick() -> None:
    """Combined 15-second sweep executed by APScheduler."""
    await sweep_freeze_and_expiry()
    await sweep_validation_window()


def build_scheduler() -> AsyncIOScheduler:
    """Configure APScheduler with 15s lifecycle sweeps and IST daily cron jobs."""
    scheduler = AsyncIOScheduler(timezone=IST)
    scheduler.add_job(
        run_lifecycle_tick,
        trigger=IntervalTrigger(seconds=15),
        id="lifecycle_sweep_15s",
        replace_existing=True,
        max_instances=1,
    )
    scheduler.add_job(
        run_daily_demand_job,
        trigger=CronTrigger(hour=0, minute=5, timezone=IST),
        id="daily_buyer_demand_0005_ist",
        replace_existing=True,
    )
    scheduler.add_job(
        purge_old_trading_data,
        trigger=CronTrigger(hour=2, minute=0, timezone=IST),
        id="daily_purge_72h_0200_ist",
        replace_existing=True,
    )
    scheduler.add_job(
        run_daily_price_sync_job,
        trigger=CronTrigger(hour=6, minute=30, timezone=IST),
        id="daily_apmc_price_sync_0630_ist",
        replace_existing=True,
    )
    return scheduler


async def run_scheduler_forever() -> None:
    """Start the scheduler and keep running until interrupted."""
    await ensure_topics_exist()
    scheduler = build_scheduler()
    scheduler.start()
    logger.info("Lifecycle scheduler started (15s interval + IST daily cron jobs).")
    try:
        while True:
            await asyncio.sleep(3600)
    finally:
        scheduler.shutdown(wait=False)


def main() -> None:
    try:
        asyncio.run(run_scheduler_forever())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Lifecycle scheduler stopped.")


if __name__ == "__main__":
    main()
