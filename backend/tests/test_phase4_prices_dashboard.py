"""Phase 4 tests: Logistics math, 7-day APMC price sync, enriched quotes, dashboard, config."""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from decimal import Decimal
from typing import AsyncGenerator

import httpx
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.cache import redis_cache
from app.core.config import settings
from app.core.database import get_async_db
from app.core.events import event_bus
from app.core.logistics import calculate_quote_realization
from app.main import app
from app.models import (
    BuyQuote,
    Buyer,
    BuyerType,
    Commodity,
    CommodityCategory,
    Order,
    SellEvent,
    SellMode,
)
from app.schemas.quotes import BENCHMARK_DISCLAIMER
from app.workers.price_sync import price_redis_key, sync_apmc_prices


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


def test_logistics_and_net_realization_math() -> None:
    # Same-point coordinates -> triggers 5.0 km intra-town floor
    dist_bd = calculate_quote_realization(
        lat1=13.04708,
        lon1=78.24932,
        lat2=13.04708,
        lon2=78.24932,
        qty_kg=Decimal("500"),
        gross_price_per_kg=Decimal("40.00"),
        sell_mode=SellMode.DISTRIBUTED,
        base_handling_per_quintal=Decimal("50"),
        rate_per_km_per_tonne=Decimal("12"),
        min_intra_town_distance_km=5.0,
    )
    # handling: 50 * (500/100) = 250.00
    # transport: 5.0 * 12 * (500/1000) = 30.00
    # total: 280.00; gross: 20000.00; net_payable: 19720.00
    assert dist_bd.distance_km == 5.0
    assert dist_bd.handling_cost_inr == Decimal("250.00")
    assert dist_bd.transport_cost_inr == Decimal("30.00")
    assert dist_bd.total_logistics_inr == Decimal("280.00")
    assert dist_bd.gross_total_inr == Decimal("20000.00")
    assert dist_bd.logistics_deduction_inr == Decimal("280.00")
    assert dist_bd.net_payable_to_farmer_inr == Decimal("19720.00")
    assert dist_bd.indicative_net_realization_inr is None

    # SINGLE APMC sell: ~10 km away -> indicative_net_realization_inr & net_realization_pct
    single_bd = calculate_quote_realization(
        lat1=13.04708,
        lon1=78.24932,
        lat2=13.04708,
        lon2=78.24932,
        qty_kg=Decimal("2000"),
        gross_price_per_kg=Decimal("30.00"),
        sell_mode=SellMode.SINGLE,
        base_handling_per_quintal=Decimal("50"),
        rate_per_km_per_tonne=Decimal("12"),
        min_intra_town_distance_km=5.0,
    )
    # handling: 50 * 20 = 1000.00; transport: 5 * 12 * 2 = 120.00; total: 1120.00
    # gross: 60000.00; net: 58880.00; pct: (58880 / 60000) * 100 = 98.13%
    assert single_bd.total_logistics_inr == Decimal("1120.00")
    assert single_bd.indicative_net_realization_inr == Decimal("58880.00")
    assert single_bd.net_realization_pct == Decimal("98.13")
    assert single_bd.logistics_deduction_inr is None


def test_apmc_price_sync_and_enriched_quote_benchmark() -> None:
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
                apmc = (
                    await db.execute(
                        select(Buyer).where(
                            Buyer.buyer_type == BuyerType.APMC,
                            Buyer.market_id == "744",
                        )
                    )
                ).scalar_one()

            # Sync mocked 7-day external payload for Bangarpet APMC (market_id=744)
            today = date.today()
            mock_payload = [
                {
                    "apmc_market_id": "744",
                    "commodity_name": tomato.name,
                    "trade_date": (today - timedelta(days=6 - i)).isoformat(),
                    "min_price": 2200 + i * 100,
                    "max_price": 2800 + i * 100,
                    "modal_price": 2500 + i * 100,  # Day 5=3000, Day 6=3100 (+3.33%)
                }
                for i in range(7)
            ]
            sync_summary = await sync_apmc_prices(external_rows=mock_payload)
            assert sync_summary["source"] == "external_override"
            assert sync_summary["rows_upserted"] == 7

            # Verify Redis cache populated
            cached_series = await redis_cache.get_json(
                price_redis_key("744", tomato.name)
            )
            assert cached_series is not None
            assert len(cached_series["last_7_days"]) == 7
            assert cached_series["latest_modal_price_per_kg"] == "31.00"
            assert cached_series["yod_change_pct"] == "3.33"
            assert cached_series["trend_direction"] == "UP"

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                pub = await client.post(
                    "/api/v1/sell-events",
                    json={
                        "commodity_id": tomato.id,
                        "grade": "A",
                        "quantity_kg": 1500,
                        "pincode": "563116",
                    },
                )
                assert pub.status_code == 201
                ev_id = pub.json()["event"]["event_id"]
                created_roots.append(pub.json()["event"]["root_event_id"])

                q_resp = await client.post(
                    f"/api/v1/sell-events/{ev_id}/quotes",
                    json={
                        "buyer_id": apmc.id,
                        "offered_qty_kg": 1500,
                        "gross_price_per_kg": 35,
                        "logistics_cost_inr": 900,
                    },
                )
                assert q_resp.status_code == 201

                enriched_resp = await client.get(f"/api/v1/sell-events/{ev_id}/quotes")
                assert enriched_resp.status_code == 200
                items = enriched_resp.json()
                assert len(items) == 1
                item = items[0]

                assert Decimal(item["handling_cost_inr"]) == Decimal("750.00")
                assert Decimal(item["transport_cost_inr"]) > Decimal("0")
                assert Decimal(item["indicative_net_realization_inr"]) < Decimal(
                    item["gross_total_inr"]
                )
                assert Decimal(item["net_realization_pct"]) > Decimal("90.00")

                bm = item["apmc_benchmark"]
                assert bm["apmc_market_id"] == "744"
                assert len(bm["last_7_days"]) == 7
                assert Decimal(bm["latest_modal_price_per_kg"]) == Decimal("31.00")
                assert Decimal(bm["yod_change_pct"]) == Decimal("3.33")
                assert bm["trend_direction"] == "UP"
                assert bm["grade_segregation_available"] is False
                assert bm["disclaimer"] == BENCHMARK_DISCLAIMER
        finally:
            await event_bus.stop()
            await redis_cache.close()
            app.dependency_overrides.clear()
            await _cleanup_root_events(session_maker, created_roots)
            await engine.dispose()

    asyncio.run(runner())


def test_dashboard_kpis_and_redis_caching() -> None:
    async def runner() -> None:
        engine, session_maker = _make_test_session_maker()
        created_roots: list[str] = []

        async def _override_get_async_db() -> AsyncGenerator[AsyncSession, None]:
            async with session_maker() as session:
                yield session

        app.dependency_overrides[get_async_db] = _override_get_async_db
        try:
            await redis_cache.delete(
                "dashboard:summary",
                "dashboard:by-category",
                "dashboard:by-buyer-group",
            )

            async with session_maker() as db:
                veg = (
                    await db.execute(
                        select(Commodity)
                        .where(Commodity.category == CommodityCategory.VEGETABLES)
                        .limit(1)
                    )
                ).scalar_one()
                fruit = (
                    await db.execute(
                        select(Commodity)
                        .where(Commodity.category == CommodityCategory.FRUITS)
                        .limit(1)
                    )
                ).scalar_one()
                apmc_buyer = (
                    await db.execute(
                        select(Buyer)
                        .where(Buyer.buyer_type == BuyerType.APMC)
                        .limit(1)
                    )
                ).scalar_one()
                local_buyer = (
                    await db.execute(
                        select(Buyer)
                        .where(Buyer.buyer_type == BuyerType.LOCAL_VENDOR)
                        .limit(1)
                    )
                ).scalar_one()

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                # Order 1: SINGLE APMC Vegetable (1500 kg)
                p1 = (
                    await client.post(
                        "/api/v1/sell-events",
                        json={
                            "commodity_id": veg.id,
                            "grade": "A",
                            "quantity_kg": 1500,
                            "pincode": "563116",
                        },
                    )
                ).json()
                created_roots.append(p1["event"]["root_event_id"])
                q1 = (
                    await client.post(
                        f"/api/v1/sell-events/{p1['event']['event_id']}/quotes",
                        json={
                            "buyer_id": apmc_buyer.id,
                            "offered_qty_kg": 1500,
                            "gross_price_per_kg": 30,
                            "logistics_cost_inr": 1500,
                        },
                    )
                ).json()
                a1 = await client.post(
                    f"/api/v1/sell-events/{p1['event']['event_id']}/quotes/{q1['quote_id']}/accept"
                )
                assert a1.status_code == 200

                # Order 2: DISTRIBUTED Local Vendor Fruit (500 kg)
                p2 = (
                    await client.post(
                        "/api/v1/sell-events",
                        json={
                            "commodity_id": fruit.id,
                            "grade": "B",
                            "quantity_kg": 500,
                            "pincode": "563116",
                        },
                    )
                ).json()
                created_roots.append(p2["event"]["root_event_id"])
                q2 = (
                    await client.post(
                        f"/api/v1/sell-events/{p2['event']['event_id']}/quotes",
                        json={
                            "buyer_id": local_buyer.id,
                            "offered_qty_kg": 500,
                            "gross_price_per_kg": 52,
                            "logistics_cost_inr": 500,
                        },
                    )
                ).json()
                a2 = await client.post(
                    f"/api/v1/sell-events/{p2['event']['event_id']}/quotes/{q2['quote_id']}/accept"
                )
                assert a2.status_code == 200

                # Clear cache right before querying dashboard so fresh totals are computed
                await redis_cache.delete(
                    "dashboard:summary",
                    "dashboard:by-category",
                    "dashboard:by-buyer-group",
                )

                sum_resp = await client.get("/api/v1/dashboard/summary")
                assert sum_resp.status_code == 200
                summary = sum_resp.json()
                assert summary["total_orders_handled"] == 2
                assert Decimal(summary["total_volume_tonnes"]) == Decimal("2.000")
                # Order 1: (30 - 1)*1500 = 43500; Order 2: (52 - 1)*500 = 25500 -> 69000
                assert Decimal(summary["total_trade_value_inr"]) == Decimal("69000.00")
                assert summary["single_vs_distributed_split"]["single_count"] == 1
                assert summary["single_vs_distributed_split"]["distributed_count"] == 1
                assert Decimal(summary["single_vs_distributed_split"]["single_pct"]) == Decimal("50.00")

                cat_resp = await client.get("/api/v1/dashboard/by-category")
                assert cat_resp.status_code == 200
                cats = {item["category"]: item for item in cat_resp.json()["items"]}
                assert Decimal(cats["Vegetables"]["total_value_inr"]) == Decimal("43500.00")
                assert Decimal(cats["Fruits"]["total_value_inr"]) == Decimal("25500.00")

                bg_resp = await client.get("/api/v1/dashboard/by-buyer-group")
                assert bg_resp.status_code == 200
                groups = {item["buyer_type"]: item for item in bg_resp.json()["items"]}
                assert groups["APMC"]["order_count"] == 1
                assert groups["LOCAL_VENDOR"]["order_count"] == 1
                assert (
                    Decimal(groups["APMC"]["share_pct"])
                    + Decimal(groups["LOCAL_VENDOR"]["share_pct"])
                    == Decimal("100.00")
                )

                # Confirm Redis keys were populated
                assert await redis_cache.get_json("dashboard:summary") is not None
                assert await redis_cache.get_json("dashboard:by-category") is not None
                assert await redis_cache.get_json("dashboard:by-buyer-group") is not None
        finally:
            await redis_cache.delete(
                "dashboard:summary",
                "dashboard:by-category",
                "dashboard:by-buyer-group",
            )
            await event_bus.stop()
            await redis_cache.close()
            app.dependency_overrides.clear()
            await _cleanup_root_events(session_maker, created_roots)
            await engine.dispose()

    asyncio.run(runner())


def test_config_update_updates_logistics_math() -> None:
    async def runner() -> None:
        engine, session_maker = _make_test_session_maker()
        created_roots: list[str] = []

        async def _override_get_async_db() -> AsyncGenerator[AsyncSession, None]:
            async with session_maker() as session:
                yield session

        app.dependency_overrides[get_async_db] = _override_get_async_db
        rate_modified = False
        orig_admin_key = settings.ADMIN_API_KEY
        test_admin_key = "test-admin-secret-key"
        admin_headers = {"X-Admin-Key": test_admin_key}
        try:
            async with session_maker() as db:
                commodity_id = (
                    await db.execute(
                        select(Commodity.id).where(Commodity.is_active.is_(True)).limit(1)
                    )
                ).scalar_one()
                apmc = (
                    await db.execute(
                        select(Buyer).where(
                            Buyer.buyer_type == BuyerType.APMC,
                            Buyer.market_id == "744",
                        )
                    )
                ).scalar_one()

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                cfg_list = await client.get("/api/v1/config")
                assert cfg_list.status_code == 200
                keys = {item["config_key"] for item in cfg_list.json()["items"]}
                assert "logistics_rate_per_km_per_tonne" in keys

                # Must return 403 when ADMIN_API_KEY is unset or header is missing/wrong
                settings.ADMIN_API_KEY = ""
                unset_patch = await client.patch(
                    "/api/v1/config/logistics_rate_per_km_per_tonne",
                    json={"config_value": 24},
                    headers=admin_headers,
                )
                assert unset_patch.status_code == 403

                settings.ADMIN_API_KEY = test_admin_key
                no_header_patch = await client.patch(
                    "/api/v1/config/logistics_rate_per_km_per_tonne",
                    json={"config_value": 24},
                )
                assert no_header_patch.status_code == 403

                bad_header_patch = await client.patch(
                    "/api/v1/config/logistics_rate_per_km_per_tonne",
                    json={"config_value": 24},
                    headers={"X-Admin-Key": "wrong-key"},
                )
                assert bad_header_patch.status_code == 403

                # Out-of-bounds value must be rejected with 422 when authorized
                bad_patch = await client.patch(
                    "/api/v1/config/logistics_rate_per_km_per_tonne",
                    json={"config_value": -5},
                    headers=admin_headers,
                )
                assert bad_patch.status_code == 422

                pub = (
                    await client.post(
                        "/api/v1/sell-events",
                        json={
                            "commodity_id": commodity_id,
                            "grade": "A",
                            "quantity_kg": 1500,
                            "pincode": "563116",
                        },
                    )
                ).json()
                ev_id = pub["event"]["event_id"]
                created_roots.append(pub["event"]["root_event_id"])

                q_resp = await client.post(
                    f"/api/v1/sell-events/{ev_id}/quotes",
                    json={
                        "buyer_id": apmc.id,
                        "offered_qty_kg": 1500,
                        "gross_price_per_kg": 35,
                        "logistics_cost_inr": 900,
                    },
                )
                assert q_resp.status_code == 201

                before_quotes = (
                    await client.get(f"/api/v1/sell-events/{ev_id}/quotes")
                ).json()
                transport_before = Decimal(before_quotes[0]["transport_cost_inr"])

                # Double rate from 12 -> 24 INR/km/tonne
                patch_resp = await client.patch(
                    "/api/v1/config/logistics_rate_per_km_per_tonne",
                    json={"config_value": 24},
                    headers=admin_headers,
                )
                assert patch_resp.status_code == 200
                assert patch_resp.json()["config_value"] == "24"
                rate_modified = True

                after_quotes = (
                    await client.get(f"/api/v1/sell-events/{ev_id}/quotes")
                ).json()
                transport_after = Decimal(after_quotes[0]["transport_cost_inr"])
                assert transport_after == transport_before * Decimal("2")
        finally:
            if rate_modified:
                transport = httpx.ASGITransport(app=app)
                async with httpx.AsyncClient(
                    transport=transport, base_url="http://testserver"
                ) as client:
                    await client.patch(
                        "/api/v1/config/logistics_rate_per_km_per_tonne",
                        json={"config_value": 12},
                        headers=admin_headers,
                    )
            settings.ADMIN_API_KEY = orig_admin_key
            await event_bus.stop()
            await redis_cache.close()
            app.dependency_overrides.clear()
            await _cleanup_root_events(session_maker, created_roots)
            await engine.dispose()

    asyncio.run(runner())
