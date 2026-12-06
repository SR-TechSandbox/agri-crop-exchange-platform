"""Tests for allow_split option on SellEvent creation, quotes, bulk accept, and simulator."""

from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import AsyncGenerator

import httpx
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.services.config_service import get_runtime_config
from app.core.database import get_async_db
from app.main import app
from app.models import (
    BuyQuote,
    Buyer,
    BuyerDailyDemand,
    BuyerType,
    Commodity,
    Order,
    Pincode,
    SellEvent,
    SellMode,
)
from app.scripts.seed_daily_demand import today_ist
from app.workers.buyer_simulator import _simulate_single_buyer_quote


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


def test_allow_split_routing_validation_and_simulator() -> None:
    async def runner() -> None:
        engine, session_maker = _make_test_session_maker()
        created_roots: list[str] = []
        saved_demands: list[tuple[int, int, Decimal | None]] = []

        async def _override_get_async_db() -> AsyncGenerator[AsyncSession, None]:
            async with session_maker() as session:
                yield session

        app.dependency_overrides[get_async_db] = _override_get_async_db
        try:
            async with session_maker() as db:
                commodity = (
                    await db.execute(
                        select(Commodity)
                        .where(Commodity.is_active.is_(True))
                        .order_by(Commodity.id.asc())
                        .limit(1)
                    )
                ).scalar_one()
                pin = await db.get(Pincode, "563116")
                assert pin is not None
                local_buyers = (
                    await db.execute(
                        select(Buyer)
                        .where(
                            Buyer.is_active.is_(True),
                            Buyer.buyer_type == BuyerType.LOCAL_VENDOR,
                        )
                        .order_by(Buyer.id.asc())
                        .limit(2)
                    )
                ).scalars().all()
                assert len(local_buyers) == 2

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                # 1. SINGLE (>1000 kg) always forces allow_split=False even when client passes True
                single_resp = await client.post(
                    "/api/v1/sell-events",
                    json={
                        "commodity_id": commodity.id,
                        "grade": "A",
                        "quantity_kg": 1500,
                        "pincode": "563116",
                        "allow_split": True,
                    },
                )
                assert single_resp.status_code == 201, single_resp.text
                single_ev = single_resp.json()["event"]
                created_roots.append(single_ev["root_event_id"])
                assert single_ev["sell_mode"] == SellMode.SINGLE.value
                assert single_ev["allow_split"] is False

                # 2. DISTRIBUTED (<=1000 kg) honors allow_split=False
                dist_nosplit_resp = await client.post(
                    "/api/v1/sell-events",
                    json={
                        "commodity_id": commodity.id,
                        "grade": "A",
                        "quantity_kg": 600,
                        "pincode": "563116",
                        "allow_split": False,
                    },
                )
                assert dist_nosplit_resp.status_code == 201, dist_nosplit_resp.text
                dist_ev = dist_nosplit_resp.json()["event"]
                dist_event_id = dist_ev["event_id"]
                created_roots.append(dist_ev["root_event_id"])
                assert dist_ev["sell_mode"] == SellMode.DISTRIBUTED.value
                assert dist_ev["allow_split"] is False

                # 3. DISTRIBUTED honors default/True
                dist_split_resp = await client.post(
                    "/api/v1/sell-events",
                    json={
                        "commodity_id": commodity.id,
                        "grade": "A",
                        "quantity_kg": 500,
                        "pincode": "563116",
                    },
                )
                assert dist_split_resp.status_code == 201, dist_split_resp.text
                dist_split_ev = dist_split_resp.json()["event"]
                created_roots.append(dist_split_ev["root_event_id"])
                assert dist_split_ev["allow_split"] is True

                # 4. Verify allow_split is returned in GET /sell-events, GET /sell-events/{id}, and GET /buyers/{id}/matched-events
                list_resp = await client.get("/api/v1/sell-events", params={"status": "OPEN"})
                assert list_resp.status_code == 200
                list_by_id = {row["event_id"]: row for row in list_resp.json()}
                assert list_by_id[single_ev["event_id"]]["allow_split"] is False
                assert list_by_id[dist_event_id]["allow_split"] is False
                assert list_by_id[dist_split_ev["event_id"]]["allow_split"] is True

                detail_resp = await client.get(f"/api/v1/sell-events/{dist_event_id}")
                assert detail_resp.status_code == 200
                assert detail_resp.json()["event"]["allow_split"] is False

                matched_buyer_id = dist_nosplit_resp.json()["matched_buyers"][0]["buyer_id"]
                matched_resp = await client.get(
                    f"/api/v1/buyers/{matched_buyer_id}/matched-events"
                )
                assert matched_resp.status_code == 200
                matched_by_id = {row["event_id"]: row for row in matched_resp.json()}
                assert matched_by_id[dist_event_id]["allow_split"] is False

                # 5. Quote submission with partial qty (<600) on allow_split=False is rejected with 422
                b1, b2 = local_buyers[0], local_buyers[1]
                partial_quote_resp = await client.post(
                    f"/api/v1/sell-events/{dist_event_id}/quotes",
                    json={
                        "buyer_id": b1.id,
                        "gross_price_per_kg": "35.00",
                        "offered_qty_kg": "300",
                        "logistics_cost_inr": "100.00",
                    },
                )
                assert partial_quote_resp.status_code == 422
                assert "full-quantity quote" in partial_quote_resp.json()["detail"]

                # 6. Full-quantity quotes succeed on allow_split=False
                q1_resp = await client.post(
                    f"/api/v1/sell-events/{dist_event_id}/quotes",
                    json={
                        "buyer_id": b1.id,
                        "gross_price_per_kg": "35.00",
                        "offered_qty_kg": "600",
                        "logistics_cost_inr": "120.00",
                    },
                )
                assert q1_resp.status_code == 201, q1_resp.text
                q1_id = q1_resp.json()["quote_id"]

                q2_resp = await client.post(
                    f"/api/v1/sell-events/{dist_event_id}/quotes",
                    json={
                        "buyer_id": b2.id,
                        "gross_price_per_kg": "36.00",
                        "offered_qty_kg": "600",
                        "logistics_cost_inr": "120.00",
                    },
                )
                assert q2_resp.status_code == 201, q2_resp.text
                q2_id = q2_resp.json()["quote_id"]

                # 7. Bulk multi-quote accept is rejected with 422 when allow_split=False
                bulk_resp = await client.post(
                    f"/api/v1/sell-events/{dist_event_id}/accept-bulk",
                    json={"quote_ids": [q1_id, q2_id]},
                )
                assert bulk_resp.status_code == 422

                bulk_all_resp = await client.post(
                    f"/api/v1/sell-events/{dist_event_id}/accept-bulk",
                    json={},
                )
                assert bulk_all_resp.status_code == 422

                # 8. Simulator test on DISTRIBUTED allow_split=False lot:
                #    - buyer with demand 250 (<600) produces NO quote
                #    - buyer with demand 900 (>=600) produces a 600 kg full-lot quote
                sim_lot_resp = await client.post(
                    "/api/v1/sell-events",
                    json={
                        "commodity_id": commodity.id,
                        "grade": "A",
                        "quantity_kg": 600,
                        "pincode": "563116",
                        "allow_split": False,
                    },
                )
                assert sim_lot_resp.status_code == 201
                sim_ev_id = sim_lot_resp.json()["event"]["event_id"]
                created_roots.append(sim_lot_resp.json()["event"]["root_event_id"])

                async with session_maker() as db:
                    cfg = await get_runtime_config(db)
                    for buyer_obj, target_demand in (
                        (b1, Decimal("250.00")),
                        (b2, Decimal("900.00")),
                    ):
                        row = (
                            await db.execute(
                                select(BuyerDailyDemand).where(
                                    BuyerDailyDemand.buyer_id == buyer_obj.id,
                                    BuyerDailyDemand.commodity_id == commodity.id,
                                    BuyerDailyDemand.demand_date == today_ist(),
                                )
                            )
                        ).scalar_one_or_none()
                        if row is None:
                            saved_demands.append((buyer_obj.id, commodity.id, None))
                            db.add(
                                BuyerDailyDemand(
                                    buyer_id=buyer_obj.id,
                                    commodity_id=commodity.id,
                                    demand_date=today_ist(),
                                    target_qty_kg=target_demand,
                                    remaining_qty_kg=target_demand,
                                )
                            )
                        else:
                            saved_demands.append(
                                (buyer_obj.id, commodity.id, row.remaining_qty_kg)
                            )
                            row.remaining_qty_kg = target_demand
                    await db.commit()

                ok_small = await _simulate_single_buyer_quote(
                    session_maker=session_maker,
                    event_id=sim_ev_id,
                    buyer_id=b1.id,
                    pin_lat=pin.latitude,
                    pin_lon=pin.longitude,
                    cfg=cfg,
                    jitter_range=(0.0, 0.0),
                )
                assert ok_small is False

                ok_full = await _simulate_single_buyer_quote(
                    session_maker=session_maker,
                    event_id=sim_ev_id,
                    buyer_id=b2.id,
                    pin_lat=pin.latitude,
                    pin_lon=pin.longitude,
                    cfg=cfg,
                    jitter_range=(0.0, 0.0),
                )
                assert ok_full is True

                async with session_maker() as db:
                    b2_quote = (
                        await db.execute(
                            select(BuyQuote).where(
                                BuyQuote.event_id == sim_ev_id,
                                BuyQuote.buyer_id == b2.id,
                            )
                        )
                    ).scalar_one()
                    assert b2_quote.offered_qty_kg == Decimal("600.00")
                    assert b2_quote.allow_partial_fill is False
        finally:
            async with session_maker() as db:
                for buyer_id, comm_id, prev_rem in saved_demands:
                    row = (
                        await db.execute(
                            select(BuyerDailyDemand).where(
                                BuyerDailyDemand.buyer_id == buyer_id,
                                BuyerDailyDemand.commodity_id == comm_id,
                                BuyerDailyDemand.demand_date == today_ist(),
                            )
                        )
                    ).scalar_one_or_none()
                    if prev_rem is None and row is not None:
                        await db.delete(row)
                    elif prev_rem is not None and row is not None:
                        row.remaining_qty_kg = prev_rem
                await db.commit()
            app.dependency_overrides.clear()
            await _cleanup_root_events(session_maker, created_roots)
            await engine.dispose()

    asyncio.run(runner())
