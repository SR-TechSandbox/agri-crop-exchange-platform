"""Step A tests: Pincode-date event IDs, child _C<n> IDs, enriched orders, and active lots."""

from __future__ import annotations

import asyncio
import re
from datetime import datetime, timezone
from decimal import Decimal
from typing import AsyncGenerator
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.v1.orders import _compute_pickup_date_ist
from app.core.config import settings
from app.core.database import get_async_db
from app.main import app
from app.models import (
    BuyQuote,
    Buyer,
    BuyerType,
    Commodity,
    Order,
    OrderStatus,
    SellEvent,
    SellEventStatus,
)

IST = ZoneInfo("Asia/Kolkata")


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


def test_pickup_date_ist_helper() -> None:
    # 12:00 IST (06:30 UTC) -> same IST day
    midday_utc = datetime(2026, 12, 6, 6, 30, tzinfo=timezone.utc)
    assert _compute_pickup_date_ist(midday_utc) == "06-Dec-2026"

    # 19:00 IST (13:30 UTC) -> rolls over to next IST day
    evening_utc = datetime(2026, 12, 6, 13, 30, tzinfo=timezone.utc)
    assert _compute_pickup_date_ist(evening_utc) == "07-Dec-2026"


def test_pincode_date_event_ids_and_child_lineage() -> None:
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
                dist_buyers = list(
                    (
                        await db.execute(
                            select(Buyer.id)
                            .where(
                                Buyer.is_active.is_(True),
                                Buyer.buyer_type.in_(
                                    [BuyerType.LOCAL_VENDOR, BuyerType.ONDC_SELLER_APP]
                                ),
                            )
                            .limit(2)
                        )
                    )
                    .scalars()
                    .all()
                )
            assert len(dist_buyers) >= 2

            date_tag = datetime.now(IST).strftime("%d%b")
            expected_pattern = re.compile(rf"^563116_{re.escape(date_tag)}_\d{{2,}}$")

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                p1 = await client.post(
                    "/api/v1/sell-events",
                    json={
                        "commodity_id": commodity_id,
                        "grade": "A",
                        "quantity_kg": 600,
                        "pincode": "563116",
                    },
                )
                assert p1.status_code == 201
                ev1_id = p1.json()["event"]["event_id"]
                created_roots.append(ev1_id)
                assert expected_pattern.match(ev1_id), f"Unexpected event_id: {ev1_id}"
                assert not ev1_id.startswith("CX-")

                p2 = await client.post(
                    "/api/v1/sell-events",
                    json={
                        "commodity_id": commodity_id,
                        "grade": "B",
                        "quantity_kg": 400,
                        "pincode": "563116",
                    },
                )
                assert p2.status_code == 201
                ev2_id = p2.json()["event"]["event_id"]
                created_roots.append(ev2_id)
                assert expected_pattern.match(ev2_id), f"Unexpected event_id: {ev2_id}"
                seq1 = int(ev1_id.rsplit("_", 1)[-1])
                seq2 = int(ev2_id.rsplit("_", 1)[-1])
                assert seq2 == seq1 + 1

                # Partial fill -> _C1
                q1 = await client.post(
                    f"/api/v1/sell-events/{ev1_id}/quotes",
                    json={
                        "buyer_id": dist_buyers[0],
                        "offered_qty_kg": 250,
                        "gross_price_per_kg": 40,
                        "logistics_cost_inr": 250,
                    },
                )
                assert q1.status_code == 201
                acc1 = await client.post(
                    f"/api/v1/sell-events/{ev1_id}/quotes/{q1.json()['quote_id']}/accept"
                )
                assert acc1.status_code == 200
                child1_id = acc1.json()["child_event_id"]
                assert child1_id == f"{ev1_id}_C1"
                order_id = acc1.json()["order"]["order_id"]

                # Withdrawal of that order -> _C2
                w_resp = await client.post(
                    f"/api/v1/orders/{order_id}/withdraw",
                    json={"reason": "Test withdrawal child ID"},
                )
                assert w_resp.status_code == 200
                child2_id = w_resp.json()["republished_child_event_id"]
                assert child2_id == f"{ev1_id}_C2"
        finally:
            app.dependency_overrides.clear()
            await _cleanup_root_events(session_maker, created_roots)
            await engine.dispose()

    asyncio.run(runner())


def test_enriched_orders_and_active_sell_events_endpoints() -> None:
    async def runner() -> None:
        engine, session_maker = _make_test_session_maker()
        created_roots: list[str] = []

        async def _override_get_async_db() -> AsyncGenerator[AsyncSession, None]:
            async with session_maker() as session:
                yield session

        app.dependency_overrides[get_async_db] = _override_get_async_db
        try:
            async with session_maker() as db:
                commodity = (
                    await db.execute(
                        select(Commodity).where(Commodity.is_active.is_(True)).limit(1)
                    )
                ).scalar_one()
                dist_buyers = list(
                    (
                        await db.execute(
                            select(Buyer)
                            .where(
                                Buyer.is_active.is_(True),
                                Buyer.buyer_type.in_(
                                    [BuyerType.LOCAL_VENDOR, BuyerType.ONDC_SELLER_APP]
                                ),
                            )
                            .limit(2)
                        )
                    )
                    .scalars()
                    .all()
                )
            assert len(dist_buyers) >= 2

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                # 1. Publish two lots; keep one OPEN with 1 quote, fill the other
                pub_open = await client.post(
                    "/api/v1/sell-events",
                    json={
                        "commodity_id": commodity.id,
                        "grade": "A",
                        "quantity_kg": 500,
                        "pincode": "563116",
                    },
                )
                assert pub_open.status_code == 201
                open_ev_id = pub_open.json()["event"]["event_id"]
                created_roots.append(open_ev_id)

                q_open = await client.post(
                    f"/api/v1/sell-events/{open_ev_id}/quotes",
                    json={
                        "buyer_id": dist_buyers[0].id,
                        "offered_qty_kg": 300,
                        "gross_price_per_kg": 44,
                        "logistics_cost_inr": 300,
                    },
                )
                assert q_open.status_code == 201

                # GET /api/v1/sell-events?status=OPEN
                active_resp = await client.get(
                    "/api/v1/sell-events", params={"status": "OPEN"}
                )
                assert active_resp.status_code == 200
                active_items = {item["event_id"]: item for item in active_resp.json()}
                assert open_ev_id in active_items
                open_lot = active_items[open_ev_id]
                assert open_lot["commodity_name"] == commodity.name
                assert open_lot["pincode"] == "563116"
                assert Decimal(open_lot["quantity_kg"]) == Decimal("500.00")
                assert Decimal(open_lot["remaining_qty_kg"]) == Decimal("500.00")
                assert open_lot["quote_count"] >= 1
                assert "freeze_at" in open_lot
                assert "created_at" in open_lot

                # Default GET /api/v1/sell-events (no status param) also returns OPEN lots
                default_resp = await client.get("/api/v1/sell-events")
                assert default_resp.status_code == 200
                assert all(
                    item["status"] == SellEventStatus.OPEN.value
                    for item in default_resp.json()
                )

                # 2. Publish second lot and accept quote to produce an enriched order
                pub_filled = await client.post(
                    "/api/v1/sell-events",
                    json={
                        "commodity_id": commodity.id,
                        "grade": "B",
                        "quantity_kg": 400,
                        "pincode": "563116",
                    },
                )
                assert pub_filled.status_code == 201
                filled_ev_id = pub_filled.json()["event"]["event_id"]
                created_roots.append(filled_ev_id)

                q_fill = await client.post(
                    f"/api/v1/sell-events/{filled_ev_id}/quotes",
                    json={
                        "buyer_id": dist_buyers[1].id,
                        "offered_qty_kg": 400,
                        "gross_price_per_kg": 45,
                        "logistics_cost_inr": 400,
                    },
                )
                assert q_fill.status_code == 201
                acc = await client.post(
                    f"/api/v1/sell-events/{filled_ev_id}/quotes/{q_fill.json()['quote_id']}/accept"
                )
                assert acc.status_code == 200
                order_id = acc.json()["order"]["order_id"]

                # GET /api/v1/orders/{order_id}
                detail_resp = await client.get(f"/api/v1/orders/{order_id}")
                assert detail_resp.status_code == 200
                ord_detail = detail_resp.json()
                assert ord_detail["order_id"] == order_id
                assert ord_detail["event_id"] == filled_ev_id
                assert ord_detail["root_event_id"] == filled_ev_id
                assert ord_detail["status"] == OrderStatus.ACCEPTED.value
                assert ord_detail["commodity_id"] == commodity.id
                assert ord_detail["commodity_name"] == commodity.name
                assert ord_detail["category"] == commodity.category.value
                assert ord_detail["grade"] == "B"
                assert ord_detail["pincode"] == "563116"
                assert ord_detail["district"]
                assert ord_detail["buyer_id"] == dist_buyers[1].id
                assert ord_detail["buyer_name"] == dist_buyers[1].name
                assert ord_detail["buyer_type"] == dist_buyers[1].buyer_type.value
                assert Decimal(ord_detail["accepted_qty_kg"]) == Decimal("400.00")
                assert Decimal(ord_detail["gross_price_per_kg"]) == Decimal("45.00")
                assert Decimal(ord_detail["logistics_cost_inr"]) == Decimal("400.00")
                assert Decimal(ord_detail["agreed_total_inr"]) == Decimal("17600.00")
                assert re.match(r"^\d{2}-[A-Za-z]{3}-\d{4}$", ord_detail["pickup_date"])
                assert ord_detail["created_at"]
                assert ord_detail["validation_deadline"]

                # Missing order -> 404
                missing_resp = await client.get("/api/v1/orders/nonexistent-order-id")
                assert missing_resp.status_code == 404

                # GET /api/v1/orders with scope, status, buyer_id, root_event_id
                today_resp = await client.get(
                    "/api/v1/orders",
                    params={
                        "scope": "today",
                        "status": "ACCEPTED,CONFIRMED,RENEGOTIATED_CONFIRMED",
                        "buyer_id": dist_buyers[1].id,
                    },
                )
                assert today_resp.status_code == 200
                assert any(o["order_id"] == order_id for o in today_resp.json())

                # Withdraw order -> CANCELLED; verify scope=history excludes it
                w_resp = await client.post(
                    f"/api/v1/orders/{order_id}/withdraw",
                    json={"reason": "Testing history filter"},
                )
                assert w_resp.status_code == 200

                history_resp = await client.get(
                    "/api/v1/orders",
                    params={"scope": "history", "root_event_id": filled_ev_id},
                )
                assert history_resp.status_code == 200
                assert all(o["order_id"] != order_id for o in history_resp.json())

                all_resp = await client.get(
                    "/api/v1/orders",
                    params={"scope": "all", "root_event_id": filled_ev_id},
                )
                assert all_resp.status_code == 200
                assert any(
                    o["order_id"] == order_id
                    and o["status"] == OrderStatus.CANCELLED.value
                    for o in all_resp.json()
                )
        finally:
            app.dependency_overrides.clear()
            await _cleanup_root_events(session_maker, created_roots)
            await engine.dispose()

    asyncio.run(runner())
