"""Tests verifying ONDC Seller App daily demand seeding, API exposure, and distributed matching."""

from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import AsyncGenerator

import httpx
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.database import get_async_db
from app.main import app
from app.models import (
    BuyQuote,
    Buyer,
    BuyerDailyDemand,
    BuyerType,
    Commodity,
    Order,
    SellEvent,
)
from app.scripts.seed_daily_demand import DEMAND_RANGES, seed_daily_demand, today_ist
from app.workers.buyer_simulator import process_sell_event_message


def _make_test_session_maker() -> tuple:
    engine = create_async_engine(
        settings.async_database_url,
        poolclass=NullPool,
        echo=False,
    )
    session_maker = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    return engine, session_maker


async def _cleanup_root_events(session_maker, root_event_ids: list[str]) -> None:
    if not root_event_ids:
        return
    async with session_maker() as db:
        event_ids = list(
            (
                await db.execute(
                    select(SellEvent.event_id).where(
                        SellEvent.root_event_id.in_(root_event_ids)
                    )
                )
            )
            .scalars()
            .all()
        )
        if event_ids:
            await db.execute(
                delete(Order).where(Order.root_event_id.in_(root_event_ids))
            )
            await db.execute(
                delete(BuyQuote).where(BuyQuote.event_id.in_(event_ids))
            )
            events = (
                await db.execute(
                    select(SellEvent).where(SellEvent.root_event_id.in_(root_event_ids))
                )
            ).scalars().all()
            for ev in events:
                ev.parent_event_id = None
            await db.flush()
            await db.execute(
                delete(SellEvent).where(SellEvent.root_event_id.in_(root_event_ids))
            )
        await db.commit()


def test_ondc_demand_seeding_api_and_distributed_quotes() -> None:
    assert DEMAND_RANGES[BuyerType.ONDC_SELLER_APP] == (200, 1500)
    seed_summary = seed_daily_demand()
    assert seed_summary["buyers_with_active_demand"] == seed_summary["buyers"]

    async def runner() -> None:
        engine, session_maker = _make_test_session_maker()
        created_roots: list[str] = []

        async def _override_get_async_db() -> AsyncGenerator[AsyncSession, None]:
            async with session_maker() as session:
                yield session

        app.dependency_overrides[get_async_db] = _override_get_async_db
        try:
            async with session_maker() as db:
                tomato = (
                    await db.execute(
                        select(Commodity)
                        .where(Commodity.name.ilike("%Tomato%"))
                        .order_by(Commodity.id.asc())
                        .limit(1)
                    )
                ).scalar_one()
                ondc_buyers = (
                    await db.execute(
                        select(Buyer).where(
                            Buyer.is_active.is_(True),
                            Buyer.buyer_type == BuyerType.ONDC_SELLER_APP,
                        )
                    )
                ).scalars().all()
                assert len(ondc_buyers) > 0

                ondc_ids = [b.id for b in ondc_buyers]
                ondc_demands = (
                    await db.execute(
                        select(BuyerDailyDemand).where(
                            BuyerDailyDemand.buyer_id.in_(ondc_ids),
                            BuyerDailyDemand.commodity_id == tomato.id,
                            BuyerDailyDemand.demand_date == today_ist(),
                            BuyerDailyDemand.remaining_qty_kg > Decimal("0"),
                        )
                    )
                ).scalars().all()
                # At least 50% (in fact 100%) of ONDC apps have active Tomato demand
                assert len(ondc_demands) >= max(1, len(ondc_buyers) // 2)

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                # 1. Verify GET /api/v1/buyers/{buyer_id}/demands returns ONDC demands
                sample_ondc = ondc_buyers[0]
                dem_resp = await client.get(
                    f"/api/v1/buyers/{sample_ondc.id}/demands",
                    params={"limit": 30},
                )
                assert dem_resp.status_code == 200
                dem_items = dem_resp.json()
                assert len(dem_items) > 0
                assert any(
                    Decimal(item["remaining_qty_kg"]) > Decimal("0")
                    for item in dem_items
                )

                # 2. Publish a DISTRIBUTED lot at 563116 -> matches both LOCAL_VENDOR & ONDC_SELLER_APP
                pub_resp = await client.post(
                    "/api/v1/sell-events",
                    json={
                        "commodity_id": tomato.id,
                        "grade": "A",
                        "quantity_kg": 600,
                        "pincode": "563116",
                    },
                )
                assert pub_resp.status_code == 201
                pub_data = pub_resp.json()
                event_id = pub_data["event"]["event_id"]
                created_roots.append(pub_data["event"]["root_event_id"])
                matched_buyers = pub_data["matched_buyers"]
                matched_types = {b["buyer_type"] for b in matched_buyers}
                assert BuyerType.LOCAL_VENDOR.value in matched_types
                assert BuyerType.ONDC_SELLER_APP.value in matched_types

                # 3. Run simulator directly to verify quotes from both Local Vendors and ONDC Apps
                submitted = await process_sell_event_message(
                    {
                        "event_type": "sell.published",
                        "payload": {
                            "event_id": event_id,
                            "pincode": "563116",
                            "eligible_buyer_ids": [b["buyer_id"] for b in matched_buyers],
                        },
                    },
                    session_maker=session_maker,
                    jitter_range=(0.0, 0.01),
                )
                assert submitted >= 2

                quotes_resp = await client.get(f"/api/v1/sell-events/{event_id}/quotes")
                assert quotes_resp.status_code == 200
                quote_types = {q["buyer_type"] for q in quotes_resp.json()}
                assert BuyerType.LOCAL_VENDOR.value in quote_types
                assert BuyerType.ONDC_SELLER_APP.value in quote_types
        finally:
            app.dependency_overrides.clear()
            await _cleanup_root_events(session_maker, created_roots)
            await engine.dispose()

    asyncio.run(runner())
