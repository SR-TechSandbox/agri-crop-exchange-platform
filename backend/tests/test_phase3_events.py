"""Phase 3 E2E tests: Redpanda events, Daily Demand, Buyer Auto-Match, and Scheduler."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import AsyncGenerator
from uuid import uuid4

import httpx
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.database import get_async_db
from app.core.events import event_bus
from app.main import app
from app.models import (
    BuyQuote,
    BuyerDailyDemand,
    Commodity,
    Order,
    OrderStatus,
    SellEvent,
    SellEventStatus,
)
from app.scripts.seed_daily_demand import seed_daily_demand, today_ist
from app.workers.buyer_simulator import run_buyer_simulator
from app.workers.scheduler import sweep_freeze_and_expiry, sweep_validation_window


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


def test_redpanda_e2e_buyer_automatch_and_child_retrigger() -> None:
    # 1. Seed today's buyer demand (idempotent)
    demand_summary = seed_daily_demand()
    assert demand_summary["buyers"] > 0
    assert demand_summary["commodities"] == 127

    async def runner() -> None:
        engine, session_maker = _make_test_session_maker()
        created_roots: list[str] = []
        demand_restore: tuple[int, int, Decimal] | None = None

        async def _override_get_async_db() -> AsyncGenerator[AsyncSession, None]:
            async with session_maker() as session:
                yield session

        app.dependency_overrides[get_async_db] = _override_get_async_db
        await event_bus.start()

        stop_event = asyncio.Event()
        ready_event = asyncio.Event()
        worker_task = asyncio.create_task(
            run_buyer_simulator(
                group_id=f"phase3-test-{uuid4().hex[:8]}",
                auto_offset_reset="latest",
                session_maker=session_maker,
                jitter_range=(0.05, 0.2),
                stop_event=stop_event,
                ready_event=ready_event,
            )
        )

        try:
            await asyncio.wait_for(ready_event.wait(), timeout=10.0)

            # Find Tomato commodity
            async with session_maker() as db:
                tomato_id = (
                    await db.execute(
                        select(Commodity.id)
                        .where(Commodity.name.ilike("%Tomato%"))
                        .order_by(Commodity.id.asc())
                        .limit(1)
                    )
                ).scalar_one()

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                # 2. Publish 750 kg DISTRIBUTED sell event for Tomato (Grade A) at PIN 563116
                pub_resp = await client.post(
                    "/api/v1/sell-events",
                    json={
                        "commodity_id": tomato_id,
                        "grade": "A",
                        "quantity_kg": 750,
                        "pincode": "563116",
                    },
                )
                assert pub_resp.status_code == 201
                pub_data = pub_resp.json()
                event_id = pub_data["event"]["event_id"]
                root_event_id = pub_data["event"]["root_event_id"]
                created_roots.append(root_event_id)
                assert pub_data["event"]["sell_mode"] == "DISTRIBUTED"
                assert len(pub_data["matched_buyers"]) >= 2

                # 3 & 4. Poll up to 5s for Redpanda -> Buyer Auto-Match quotes in Postgres
                quotes: list[dict] = []
                for _ in range(50):
                    q_resp = await client.get(f"/api/v1/sell-events/{event_id}/quotes")
                    assert q_resp.status_code == 200
                    quotes = q_resp.json()
                    if len(quotes) >= len(pub_data["matched_buyers"]):
                        break
                    await asyncio.sleep(0.1)

                assert len(quotes) >= 2, f"Expected >=2 auto-quotes within 5s, got {len(quotes)}"
                assert any(not q["is_surplus_quote"] for q in quotes)
                assert all(Decimal(q["logistics_cost_inr"]) > Decimal("0") for q in quotes)

                # Pick a partial normal quote (offered_qty_kg < 750) to trigger child split
                partial_normal = [
                    q
                    for q in quotes
                    if (not q["is_surplus_quote"])
                    and Decimal(q["offered_qty_kg"]) < Decimal("750")
                ]
                assert partial_normal, "Expected at least one partial normal quote for 750 kg distributed lot"
                chosen = partial_normal[0]
                chosen_buyer_id = chosen["buyer_id"]
                chosen_qty = Decimal(chosen["offered_qty_kg"])

                # Verify buyer_daily_demand was NOT decremented by quote submission
                async with session_maker() as db:
                    demand_before = (
                        await db.execute(
                            select(BuyerDailyDemand).where(
                                BuyerDailyDemand.buyer_id == chosen_buyer_id,
                                BuyerDailyDemand.commodity_id == tomato_id,
                                BuyerDailyDemand.demand_date == today_ist(),
                            )
                        )
                    ).scalar_one()
                    before_rem = demand_before.remaining_qty_kg
                    demand_restore = (chosen_buyer_id, tomato_id, before_rem)
                    assert before_rem >= chosen_qty

                # 5. Accept partial quote -> verify demand decremented & sell.child_created re-triggers quotes
                acc_resp = await client.post(
                    f"/api/v1/sell-events/{event_id}/quotes/{chosen['quote_id']}/accept"
                )
                assert acc_resp.status_code == 200
                child_event_id = acc_resp.json()["child_event_id"]
                assert child_event_id is not None

                async with session_maker() as db:
                    demand_after = (
                        await db.execute(
                            select(BuyerDailyDemand).where(
                                BuyerDailyDemand.buyer_id == chosen_buyer_id,
                                BuyerDailyDemand.commodity_id == tomato_id,
                                BuyerDailyDemand.demand_date == today_ist(),
                            )
                        )
                    ).scalar_one()
                    expected_after = max(Decimal("0.00"), before_rem - chosen_qty)
                    assert demand_after.remaining_qty_kg == expected_after

                # Wait up to 5s for sell.child_created -> fresh quotes on child_event_id
                child_quotes: list[dict] = []
                for _ in range(50):
                    cq_resp = await client.get(
                        f"/api/v1/sell-events/{child_event_id}/quotes"
                    )
                    assert cq_resp.status_code == 200
                    child_quotes = cq_resp.json()
                    if len(child_quotes) >= 2:
                        break
                    await asyncio.sleep(0.1)

                assert (
                    len(child_quotes) >= 2
                ), f"Expected fresh quotes on child {child_event_id}, got {len(child_quotes)}"
        finally:
            stop_event.set()
            await asyncio.wait_for(worker_task, timeout=10.0)
            await event_bus.stop()
            app.dependency_overrides.clear()
            await _cleanup_root_events(session_maker, created_roots)
            if demand_restore is not None:
                b_id, c_id, orig_rem = demand_restore
                async with session_maker() as db:
                    row = (
                        await db.execute(
                            select(BuyerDailyDemand).where(
                                BuyerDailyDemand.buyer_id == b_id,
                                BuyerDailyDemand.commodity_id == c_id,
                                BuyerDailyDemand.demand_date == today_ist(),
                            )
                        )
                    ).scalar_one_or_none()
                    if row is not None:
                        row.remaining_qty_kg = orig_rem
                        await db.commit()
            await engine.dispose()

    asyncio.run(runner())


def test_scheduler_freeze_expiry_and_validation_closure() -> None:
    async def runner() -> None:
        engine, session_maker = _make_test_session_maker()
        created_roots: list[str] = []

        async def _override_get_async_db() -> AsyncGenerator[AsyncSession, None]:
            async with session_maker() as session:
                yield session

        app.dependency_overrides[get_async_db] = _override_get_async_db
        try:
            async with session_maker() as db:
                commodity_id = (
                    await db.execute(
                        select(Commodity.id).where(Commodity.is_active.is_(True)).limit(1)
                    )
                ).scalar_one()

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                # Publish a lot with 0 quotes and move its freeze_at into the past
                pub_resp = await client.post(
                    "/api/v1/sell-events",
                    json={
                        "commodity_id": commodity_id,
                        "grade": "B",
                        "quantity_kg": 300,
                        "pincode": "563116",
                    },
                )
                assert pub_resp.status_code == 201
                ev_id = pub_resp.json()["event"]["event_id"]
                root_id = pub_resp.json()["event"]["root_event_id"]
                created_roots.append(root_id)

                # Publish second lot, submit 1 quote, accept -> then backdate validation_deadline
                pub2 = await client.post(
                    "/api/v1/sell-events",
                    json={
                        "commodity_id": commodity_id,
                        "grade": "A",
                        "quantity_kg": 200,
                        "pincode": "563116",
                    },
                )
                assert pub2.status_code == 201
                ev2_id = pub2.json()["event"]["event_id"]
                root2_id = pub2.json()["event"]["root_event_id"]
                created_roots.append(root2_id)
                buyer_id = pub2.json()["matched_buyers"][0]["buyer_id"]

                q_resp = await client.post(
                    f"/api/v1/sell-events/{ev2_id}/quotes",
                    json={
                        "buyer_id": buyer_id,
                        "offered_qty_kg": 200,
                        "gross_price_per_kg": 35,
                        "logistics_cost_inr": 200,
                    },
                )
                assert q_resp.status_code == 201
                acc_resp = await client.post(
                    f"/api/v1/sell-events/{ev2_id}/quotes/{q_resp.json()['quote_id']}/accept"
                )
                assert acc_resp.status_code == 200
                order_id = acc_resp.json()["order"]["order_id"]

            past = datetime.now(timezone.utc) - timedelta(minutes=1)
            async with session_maker() as db:
                ev1 = await db.get(SellEvent, ev_id)
                assert ev1 is not None
                ev1.freeze_at = past
                ord1 = await db.get(Order, order_id)
                assert ord1 is not None
                ord1.validation_deadline = past
                await db.commit()

            sweep_res = await sweep_freeze_and_expiry(session_maker=session_maker)
            assert sweep_res["expired"] >= 1
            confirmed = await sweep_validation_window(session_maker=session_maker)
            assert confirmed >= 1

            async with session_maker() as db:
                ev1_after = await db.get(SellEvent, ev_id)
                ord1_after = await db.get(Order, order_id)
                assert ev1_after is not None
                assert ev1_after.status == SellEventStatus.EXPIRED
                assert ord1_after is not None
                assert ord1_after.status == OrderStatus.CONFIRMED
        finally:
            await event_bus.stop()
            app.dependency_overrides.clear()
            await _cleanup_root_events(session_maker, created_roots)
            await engine.dispose()

    asyncio.run(runner())
