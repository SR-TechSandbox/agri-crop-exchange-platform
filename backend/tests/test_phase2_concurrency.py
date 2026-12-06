"""Phase 2 API, Zero-PII, bulk priority, parent-child split, and concurrency tests."""

from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import AsyncGenerator

import httpx
import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.database import get_async_db
from app.main import app
from app.models import (
    BuyQuote,
    BuyQuoteStatus,
    Buyer,
    BuyerType,
    Commodity,
    Order,
    OrderStatus,
    SellEvent,
    SellEventStatus,
)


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


async def _fetch_seed_fixtures(session_maker) -> tuple[int, list[int], list[int]]:
    """Fetch a seeded commodity_id, distributed buyer IDs, and APMC buyer IDs."""
    async with session_maker() as db:
        commodity_id = (
            await db.execute(
                select(Commodity.id).where(Commodity.is_active.is_(True)).limit(1)
            )
        ).scalar_one()

        distributed_buyers = list(
            (
                await db.execute(
                    select(Buyer.id)
                    .where(
                        Buyer.is_active.is_(True),
                        Buyer.buyer_type.in_(
                            [BuyerType.LOCAL_VENDOR, BuyerType.ONDC_SELLER_APP]
                        ),
                    )
                    .limit(5)
                )
            )
            .scalars()
            .all()
        )
        apmc_buyers = list(
            (
                await db.execute(
                    select(Buyer.id)
                    .where(
                        Buyer.is_active.is_(True),
                        Buyer.buyer_type.in_([BuyerType.APMC, BuyerType.ENAM]),
                    )
                    .limit(5)
                )
            )
            .scalars()
            .all()
        )
    assert len(distributed_buyers) >= 3
    assert len(apmc_buyers) >= 2
    return commodity_id, distributed_buyers, apmc_buyers


async def _cleanup_root_events(session_maker, root_event_ids: list[str]) -> None:
    """Remove test-created Orders, BuyQuotes, and SellEvents cleanly."""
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
            # Clear self-referential parent_event_id before deleting sell_events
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


def _run_with_app(coro_fn):
    """Run an async test body against FastAPI + NullPool PostgreSQL and clean up."""

    async def runner():
        engine, session_maker = _make_test_session_maker()
        created_roots: list[str] = []

        async def _override_get_async_db() -> AsyncGenerator[AsyncSession, None]:
            async with session_maker() as session:
                yield session

        app.dependency_overrides[get_async_db] = _override_get_async_db
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                await coro_fn(client, session_maker, created_roots)
        finally:
            app.dependency_overrides.clear()
            await _cleanup_root_events(session_maker, created_roots)
            await engine.dispose()

    asyncio.run(runner())


def test_discovery_and_commodities_endpoints() -> None:
    async def body(client: httpx.AsyncClient, session_maker, created_roots: list[str]):
        resp = await client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

        comm_resp = await client.get("/api/v1/commodities")
        assert comm_resp.status_code == 200
        assert comm_resp.json()["total"] == 127

        filtered = await client.get(
            "/api/v1/commodities", params={"category": "Vegetables", "q": "Tomato"}
        )
        assert filtered.status_code == 200
        assert any("Tomato" in item["name"] for item in filtered.json()["items"])

        nearby = await client.get("/api/v1/pincodes/563116/nearby-buyers")
        assert nearby.status_code == 200
        data = nearby.json()
        assert data["pincode"] == "563116"
        assert 0 < len(data["apmc_enam_buyers"]) <= 5
        assert 0 < len(data["local_ondc_buyers"]) <= 10
        assert data["radius_fallback_applied"] is False
        assert all(b["distance_km"] <= 100.0 for b in data["apmc_enam_buyers"])
        assert all(5.0 <= b["distance_km"] <= 25.0 for b in data["local_ondc_buyers"])

        # Radius smaller than 5 km floor triggers 3-buyer fallback
        fallback_nearby = await client.get(
            "/api/v1/pincodes/563116/nearby-buyers",
            params={"local_radius_km": 2, "apmc_radius_km": 2},
        )
        assert fallback_nearby.status_code == 200
        fb_data = fallback_nearby.json()
        assert fb_data["radius_fallback_applied"] is True
        assert len(fb_data["apmc_enam_buyers"]) == 3
        assert len(fb_data["local_ondc_buyers"]) == 3

    _run_with_app(body)


def test_pii_rejection() -> None:
    async def body(client: httpx.AsyncClient, session_maker, created_roots: list[str]):
        commodity_id, _, _ = await _fetch_seed_fixtures(session_maker)

        pii_samples = [
            "Call me on +91 9876543210 at the gate",
            "Reach me at 9876543210 after 5pm",
            "Send invoice to farmer.raju@example.com",
            "My Aadhaar is 1234 5678 9012 for KYC",
        ]
        for bad_note in pii_samples:
            resp = await client.post(
                "/api/v1/sell-events",
                json={
                    "commodity_id": commodity_id,
                    "grade": "A",
                    "quantity_kg": 500,
                    "pincode": "563116",
                    "notes": bad_note,
                },
            )
            assert resp.status_code == 422, f"Expected 422 for note: {bad_note}"

    _run_with_app(body)


def test_bulk_select_all_fifo_and_stale_quote_409() -> None:
    async def body(client: httpx.AsyncClient, session_maker, created_roots: list[str]):
        commodity_id, dist_buyers, _ = await _fetch_seed_fixtures(session_maker)

        pub_resp = await client.post(
            "/api/v1/sell-events",
            json={
                "commodity_id": commodity_id,
                "grade": "A",
                "quantity_kg": 750,
                "pincode": "563116",
                "notes": "Fresh morning harvest lot",
            },
        )
        assert pub_resp.status_code == 201
        pub_data = pub_resp.json()
        event = pub_data["event"]
        assert event["sell_mode"] == "DISTRIBUTED"
        event_id = event["event_id"]
        root_event_id = event["root_event_id"]
        created_roots.append(root_event_id)

        # 3 quotes at identical net price (40.00 INR/kg) in strict FIFO order
        q1_resp = await client.post(
            f"/api/v1/sell-events/{event_id}/quotes",
            json={
                "buyer_id": dist_buyers[0],
                "offered_qty_kg": 300,
                "gross_price_per_kg": 42,
                "logistics_cost_inr": 600,  # 2/kg -> net 40.00/kg
                "allow_partial_fill": False,
            },
        )
        assert q1_resp.status_code == 201
        q1_id = q1_resp.json()["quote_id"]

        await asyncio.sleep(0.02)

        q2_resp = await client.post(
            f"/api/v1/sell-events/{event_id}/quotes",
            json={
                "buyer_id": dist_buyers[1],
                "offered_qty_kg": 275,
                "gross_price_per_kg": 42,
                "logistics_cost_inr": 550,  # 2/kg -> net 40.00/kg
                "allow_partial_fill": False,
            },
        )
        assert q2_resp.status_code == 201
        q2_id = q2_resp.json()["quote_id"]

        await asyncio.sleep(0.02)

        q3_resp = await client.post(
            f"/api/v1/sell-events/{event_id}/quotes",
            json={
                "buyer_id": dist_buyers[2],
                "offered_qty_kg": 250,
                "gross_price_per_kg": 42,
                "logistics_cost_inr": 500,  # 2/kg -> net 40.00/kg
                "allow_partial_fill": False,
            },
        )
        assert q3_resp.status_code == 201
        q3_id = q3_resp.json()["quote_id"]

        # Bulk "Select All & Accept"
        bulk_resp = await client.post(
            f"/api/v1/sell-events/{event_id}/accept-bulk",
            json={},
        )
        assert bulk_resp.status_code == 200
        bulk_data = bulk_resp.json()

        assert bulk_data["event"]["status"] == SellEventStatus.PARTIALLY_FILLED_EXPIRED.value
        assert Decimal(bulk_data["event"]["remaining_qty_kg"]) == Decimal("175.00")

        accepted_orders = bulk_data["accepted_orders"]
        assert len(accepted_orders) == 2
        assert [o["quote_id"] for o in accepted_orders] == [q1_id, q2_id]
        assert sum(Decimal(o["accepted_qty_kg"]) for o in accepted_orders) == Decimal("575.00")

        assert bulk_data["skipped_quote_ids"] == [q3_id]
        child_event_id = bulk_data["child_event_id"]
        assert child_event_id is not None

        # Verify quote 3 status in DB
        quotes_resp = await client.get(f"/api/v1/sell-events/{event_id}/quotes")
        assert quotes_resp.status_code == 200
        status_by_id = {q["quote_id"]: q["status"] for q in quotes_resp.json()}
        assert status_by_id[q1_id] == BuyQuoteStatus.ACCEPTED.value
        assert status_by_id[q2_id] == BuyQuoteStatus.ACCEPTED.value
        assert status_by_id[q3_id] == BuyQuoteStatus.SKIPPED_INSUFFICIENT_LOT.value

        # Verify linked child event for remaining 175 kg
        child_resp = await client.get(f"/api/v1/sell-events/{child_event_id}")
        assert child_resp.status_code == 200
        child_detail = child_resp.json()
        assert child_detail["event"]["root_event_id"] == root_event_id
        assert child_detail["event"]["parent_event_id"] == event_id
        assert Decimal(child_detail["event"]["original_qty_kg"]) == Decimal("175.00")
        assert Decimal(child_detail["event"]["remaining_qty_kg"]) == Decimal("175.00")
        assert child_detail["event"]["status"] == SellEventStatus.OPEN.value
        assert len(child_detail["lineage"]) == 2

        # Stale quote against expired parent must return 409 with active_child_event_id
        stale_resp = await client.post(
            f"/api/v1/sell-events/{event_id}/quotes",
            json={
                "buyer_id": dist_buyers[0],
                "offered_qty_kg": 100,
                "gross_price_per_kg": 45,
                "logistics_cost_inr": 200,
            },
        )
        assert stale_resp.status_code == 409
        detail = stale_resp.json()["detail"]
        assert detail["code"] == "LOT_EXPIRED_OR_REISSUED"
        assert detail["active_child_event_id"] == child_event_id

    _run_with_app(body)


def test_concurrent_accept_zero_double_sell() -> None:
    async def body(client: httpx.AsyncClient, session_maker, created_roots: list[str]):
        commodity_id, dist_buyers, _ = await _fetch_seed_fixtures(session_maker)

        pub_resp = await client.post(
            "/api/v1/sell-events",
            json={
                "commodity_id": commodity_id,
                "grade": "B",
                "quantity_kg": 100,
                "pincode": "563116",
            },
        )
        assert pub_resp.status_code == 201
        event_id = pub_resp.json()["event"]["event_id"]
        root_event_id = pub_resp.json()["event"]["root_event_id"]
        created_roots.append(root_event_id)

        q1 = await client.post(
            f"/api/v1/sell-events/{event_id}/quotes",
            json={
                "buyer_id": dist_buyers[0],
                "offered_qty_kg": 100,
                "gross_price_per_kg": 35,
                "logistics_cost_inr": 100,
            },
        )
        q2 = await client.post(
            f"/api/v1/sell-events/{event_id}/quotes",
            json={
                "buyer_id": dist_buyers[1],
                "offered_qty_kg": 100,
                "gross_price_per_kg": 36,
                "logistics_cost_inr": 100,
            },
        )
        assert q1.status_code == 201 and q2.status_code == 201
        q1_id = q1.json()["quote_id"]
        q2_id = q2.json()["quote_id"]

        # Fire two simultaneous single-quote accept requests
        resp_a, resp_b = await asyncio.gather(
            client.post(f"/api/v1/sell-events/{event_id}/quotes/{q1_id}/accept"),
            client.post(f"/api/v1/sell-events/{event_id}/quotes/{q2_id}/accept"),
        )
        statuses = sorted([resp_a.status_code, resp_b.status_code])
        assert statuses == [200, 409], f"Unexpected concurrent statuses: {statuses}"

        # Confirm zero double-sell: exactly 1 order for 100 kg and event FILLED
        orders_resp = await client.get(
            "/api/v1/orders", params={"root_event_id": root_event_id}
        )
        assert orders_resp.status_code == 200
        orders = orders_resp.json()
        assert len(orders) == 1
        assert Decimal(orders[0]["accepted_qty_kg"]) == Decimal("100.00")

        ev_resp = await client.get(f"/api/v1/sell-events/{event_id}")
        assert ev_resp.status_code == 200
        assert ev_resp.json()["event"]["status"] == SellEventStatus.FILLED.value
        assert Decimal(ev_resp.json()["event"]["remaining_qty_kg"]) == Decimal("0.00")

    _run_with_app(body)


def test_validation_window_renegotiate_withdraw_and_root_cancel() -> None:
    async def body(client: httpx.AsyncClient, session_maker, created_roots: list[str]):
        commodity_id, _, apmc_buyers = await _fetch_seed_fixtures(session_maker)

        # Publish 1500 kg -> auto-selects SINGLE mode (APMC/eNAM)
        pub_resp = await client.post(
            "/api/v1/sell-events",
            json={
                "commodity_id": commodity_id,
                "grade": "A",
                "quantity_kg": 1500,
                "pincode": "563116",
            },
        )
        assert pub_resp.status_code == 201
        assert pub_resp.json()["event"]["sell_mode"] == "SINGLE"
        event_id = pub_resp.json()["event"]["event_id"]
        root_event_id = pub_resp.json()["event"]["root_event_id"]
        created_roots.append(root_event_id)

        q_resp = await client.post(
            f"/api/v1/sell-events/{event_id}/quotes",
            json={
                "buyer_id": apmc_buyers[0],
                "offered_qty_kg": 1500,
                "gross_price_per_kg": 30,
                "logistics_cost_inr": 1500,
            },
        )
        assert q_resp.status_code == 201
        quote_id = q_resp.json()["quote_id"]

        acc_resp = await client.post(
            f"/api/v1/sell-events/{event_id}/quotes/{quote_id}/accept"
        )
        assert acc_resp.status_code == 200
        order_id = acc_resp.json()["order"]["order_id"]

        # Renegotiate PII must be rejected with 422
        bad_reneg = await client.post(
            f"/api/v1/orders/{order_id}/renegotiate",
            json={"notes": "Contact driver 9876543210"},
        )
        assert bad_reneg.status_code == 422

        # Valid renegotiation within T-2m window
        reneg_resp = await client.post(
            f"/api/v1/orders/{order_id}/renegotiate",
            json={
                "agreed_total_inr": 42000,
                "grade": "B",
                "notes": "Moisture adjustment agreed at mandi weighbridge",
            },
        )
        assert reneg_resp.status_code == 200
        assert (
            reneg_resp.json()["status"] == OrderStatus.RENEGOTIATED_CONFIRMED.value
        )
        assert Decimal(reneg_resp.json()["agreed_total_inr"]) == Decimal("42000.00")

        # Withdraw order within T-2m -> spawns linked child event for freed 1500 kg
        withdraw_resp = await client.post(
            f"/api/v1/orders/{order_id}/withdraw",
            json={"reason": "Buyer logistics vehicle delayed"},
        )
        assert withdraw_resp.status_code == 200
        w_data = withdraw_resp.json()
        assert w_data["order"]["status"] == OrderStatus.CANCELLED.value
        republished_id = w_data["republished_child_event_id"]
        assert republished_id is not None

        child_resp = await client.get(f"/api/v1/sell-events/{republished_id}")
        assert child_resp.status_code == 200
        child_ev = child_resp.json()["event"]
        assert child_ev["root_event_id"] == root_event_id
        assert child_ev["parent_event_id"] == event_id
        assert Decimal(child_ev["original_qty_kg"]) == Decimal("1500.00")
        assert child_ev["status"] == SellEventStatus.OPEN.value

        # Submit quote on republished child, then cancel root event -> terminates child & quote
        child_q = await client.post(
            f"/api/v1/sell-events/{republished_id}/quotes",
            json={
                "buyer_id": apmc_buyers[1],
                "offered_qty_kg": 1500,
                "gross_price_per_kg": 29,
                "logistics_cost_inr": 1500,
            },
        )
        assert child_q.status_code == 201

        cancel_resp = await client.post(f"/api/v1/sell-events/{root_event_id}/cancel")
        assert cancel_resp.status_code == 200
        c_data = cancel_resp.json()
        assert republished_id in c_data["cancelled_event_ids"]
        assert c_data["rejected_quote_count"] == 1

        after_cancel = await client.get(f"/api/v1/sell-events/{republished_id}")
        assert after_cancel.json()["event"]["status"] == SellEventStatus.CANCELLED.value
        assert (
            after_cancel.json()["quotes"][0]["status"]
            == BuyQuoteStatus.REJECTED_EXPIRED.value
        )

    _run_with_app(body)


def test_discovery_radius_cap_inheritance_and_fallback() -> None:
    async def body(client: httpx.AsyncClient, session_maker, created_roots: list[str]):
        commodity_id, dist_buyers, _ = await _fetch_seed_fixtures(session_maker)

        # 1. SINGLE defaults resolved from system_config (100 km / 5 buyers)
        single_resp = await client.post(
            "/api/v1/sell-events",
            json={
                "commodity_id": commodity_id,
                "grade": "A",
                "quantity_kg": 1200,
                "pincode": "563116",
            },
        )
        assert single_resp.status_code == 201
        single_data = single_resp.json()
        created_roots.append(single_data["event"]["root_event_id"])
        assert single_data["event"]["max_radius_km"] == 100
        assert single_data["event"]["max_buyers"] == 5
        assert single_data["radius_fallback_applied"] is False
        assert 1 <= len(single_data["matched_buyers"]) <= 5
        assert all(b["distance_km"] <= 100.0 for b in single_data["matched_buyers"])

        # 2. Custom DISTRIBUTED overrides + child event inheritance on partial fill
        custom_resp = await client.post(
            "/api/v1/sell-events",
            json={
                "commodity_id": commodity_id,
                "grade": "A",
                "quantity_kg": 500,
                "pincode": "563116",
                "max_radius_km": 15,
                "max_buyers": 4,
            },
        )
        assert custom_resp.status_code == 201
        custom_data = custom_resp.json()
        ev = custom_data["event"]
        created_roots.append(ev["root_event_id"])
        assert ev["max_radius_km"] == 15
        assert ev["max_buyers"] == 4
        assert custom_data["radius_fallback_applied"] is False
        assert 1 <= len(custom_data["matched_buyers"]) <= 4
        distances = [b["distance_km"] for b in custom_data["matched_buyers"]]
        assert distances == sorted(distances)
        assert all(d <= 15.0 for d in distances)

        q_resp = await client.post(
            f"/api/v1/sell-events/{ev['event_id']}/quotes",
            json={
                "buyer_id": dist_buyers[0],
                "offered_qty_kg": 200,
                "gross_price_per_kg": 40,
                "logistics_cost_inr": 200,
            },
        )
        assert q_resp.status_code == 201
        acc_resp = await client.post(
            f"/api/v1/sell-events/{ev['event_id']}/quotes/{q_resp.json()['quote_id']}/accept"
        )
        assert acc_resp.status_code == 200
        child_id = acc_resp.json()["child_event_id"]
        assert child_id is not None

        child_detail = (await client.get(f"/api/v1/sell-events/{child_id}")).json()
        assert child_detail["event"]["max_radius_km"] == 15
        assert child_detail["event"]["max_buyers"] == 4

        # 3. Tight radius (< 5 km intra-town floor) triggers nearest-3 fallback
        fb_resp = await client.post(
            "/api/v1/sell-events",
            json={
                "commodity_id": commodity_id,
                "grade": "B",
                "quantity_kg": 400,
                "pincode": "563116",
                "max_radius_km": 2,
                "max_buyers": 10,
            },
        )
        assert fb_resp.status_code == 201
        fb_data = fb_resp.json()
        created_roots.append(fb_data["event"]["root_event_id"])
        assert fb_data["radius_fallback_applied"] is True
        assert len(fb_data["matched_buyers"]) == 3

    _run_with_app(body)
