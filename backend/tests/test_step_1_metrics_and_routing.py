"""Step 1 tests: Portal traffic metrics (Redis + fallback) and strict sell_mode routing."""

from __future__ import annotations

import asyncio
from typing import AsyncGenerator

import httpx
from redis.exceptions import RedisError
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.v1 import metrics as metrics_mod
from app.core.cache import redis_cache
from app.core.config import settings
from app.core.database import get_async_db
from app.main import app
from app.models import BuyQuote, Commodity, Order, SellEvent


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


def test_portal_metrics_endpoints_and_middleware() -> None:
    async def runner() -> None:
        # Clear Redis metric keys for deterministic assertion
        await redis_cache.delete(
            metrics_mod.REDIS_KEY_PAGE_HITS,
            metrics_mod.REDIS_KEY_REQUESTS_SERVED,
            metrics_mod.REDIS_KEY_UNIQUE_VISITORS,
        )
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                # 1. Initial GET /api/v1/metrics
                r0 = await client.get("/api/v1/metrics")
                assert r0.status_code == 200
                assert r0.json() == {
                    "page_hits": 0,
                    "requests_served": 0,
                    "unique_visitors": 0,
                }

                # 2. Visit 1 from Agent A
                v1 = await client.post(
                    "/api/v1/metrics/visit",
                    headers={"user-agent": "CropXchange-Browser-A"},
                )
                assert v1.status_code == 200
                assert v1.json()["page_hits"] == 1
                assert v1.json()["unique_visitors"] == 1
                assert v1.json()["requests_served"] == 0

                # 3. Repeat visit from Agent A -> page_hits=2, unique_visitors stays 1
                v2 = await client.post(
                    "/api/v1/metrics/visit",
                    headers={"user-agent": "CropXchange-Browser-A"},
                )
                assert v2.status_code == 200
                assert v2.json()["page_hits"] == 2
                assert v2.json()["unique_visitors"] == 1
                assert v2.json()["requests_served"] == 0

                # 4. Visit from Agent B -> unique_visitors=2
                v3 = await client.post(
                    "/api/v1/metrics/visit",
                    headers={"user-agent": "CropXchange-Browser-B"},
                )
                assert v3.status_code == 200
                assert v3.json()["page_hits"] == 3
                assert v3.json()["unique_visitors"] == 2
                assert v3.json()["requests_served"] == 0

                # 5. Non-metrics /api/v1/* request increments requests_served
                engine, session_maker = _make_test_session_maker()

                async def _override_get_async_db() -> AsyncGenerator[AsyncSession, None]:
                    async with session_maker() as session:
                        yield session

                app.dependency_overrides[get_async_db] = _override_get_async_db
                try:
                    comm = await client.get("/api/v1/commodities")
                    assert comm.status_code == 200
                finally:
                    app.dependency_overrides.clear()
                    await engine.dispose()

                r1 = await client.get("/api/v1/metrics")
                assert r1.status_code == 200
                assert r1.json() == {
                    "page_hits": 3,
                    "requests_served": 1,
                    "unique_visitors": 2,
                }
        finally:
            await redis_cache.delete(
                metrics_mod.REDIS_KEY_PAGE_HITS,
                metrics_mod.REDIS_KEY_REQUESTS_SERVED,
                metrics_mod.REDIS_KEY_UNIQUE_VISITORS,
            )
            await redis_cache.close()

    asyncio.run(runner())


def test_portal_metrics_in_memory_fallback(monkeypatch) -> None:
    def _broken_client():
        raise RedisError("Redis unavailable in test")

    monkeypatch.setattr(redis_cache, "client", _broken_client)
    metrics_mod._mem_page_hits = 0
    metrics_mod._mem_requests_served = 0
    metrics_mod._mem_unique_visitors.clear()

    async def runner() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            v1 = await client.post(
                "/api/v1/metrics/visit",
                headers={"user-agent": "Fallback-Agent"},
            )
            assert v1.status_code == 200
            assert v1.json()["page_hits"] == 1
            assert v1.json()["unique_visitors"] == 1

            await metrics_mod.increment_requests_served()
            m = await client.get("/api/v1/metrics")
            assert m.status_code == 200
            assert m.json() == {
                "page_hits": 1,
                "requests_served": 1,
                "unique_visitors": 1,
            }

    asyncio.run(runner())


def test_strict_sell_mode_enforcement() -> None:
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
                # 1. <= 1000 kg with SINGLE must be rejected (422)
                bad_small = await client.post(
                    "/api/v1/sell-events",
                    json={
                        "commodity_id": commodity_id,
                        "grade": "A",
                        "quantity_kg": 1000,
                        "pincode": "563116",
                        "sell_mode": "SINGLE",
                    },
                )
                assert bad_small.status_code == 422

                # 2. > 1000 kg with DISTRIBUTED must be rejected (422)
                bad_large = await client.post(
                    "/api/v1/sell-events",
                    json={
                        "commodity_id": commodity_id,
                        "grade": "A",
                        "quantity_kg": 1500,
                        "pincode": "563116",
                        "sell_mode": "DISTRIBUTED",
                    },
                )
                assert bad_large.status_code == 422

                # 3. Matching explicit modes succeed (201)
                ok_dist = await client.post(
                    "/api/v1/sell-events",
                    json={
                        "commodity_id": commodity_id,
                        "grade": "A",
                        "quantity_kg": 1000,
                        "pincode": "563116",
                        "sell_mode": "DISTRIBUTED",
                    },
                )
                assert ok_dist.status_code == 201
                assert ok_dist.json()["event"]["sell_mode"] == "DISTRIBUTED"
                created_roots.append(ok_dist.json()["event"]["root_event_id"])

                ok_single = await client.post(
                    "/api/v1/sell-events",
                    json={
                        "commodity_id": commodity_id,
                        "grade": "B",
                        "quantity_kg": 1500,
                        "pincode": "563116",
                        "sell_mode": "SINGLE",
                    },
                )
                assert ok_single.status_code == 201
                assert ok_single.json()["event"]["sell_mode"] == "SINGLE"
                created_roots.append(ok_single.json()["event"]["root_event_id"])
        finally:
            app.dependency_overrides.clear()
            await _cleanup_root_events(session_maker, created_roots)
            await engine.dispose()

    asyncio.run(runner())


def test_config_readonly_and_admin_key_enforcement() -> None:
    async def runner() -> None:
        engine, session_maker = _make_test_session_maker()

        async def _override_get_async_db() -> AsyncGenerator[AsyncSession, None]:
            async with session_maker() as session:
                yield session

        app.dependency_overrides[get_async_db] = _override_get_async_db
        orig_admin_key = settings.ADMIN_API_KEY
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                get_resp = await client.get("/api/v1/config")
                assert get_resp.status_code == 200
                items = get_resp.json()["items"]
                assert len(items) > 0

                # Unset ADMIN_API_KEY -> 403
                settings.ADMIN_API_KEY = ""
                r1 = await client.patch(
                    "/api/v1/config/logistics_rate_per_km_per_tonne",
                    json={"config_value": 15},
                    headers={"X-Admin-Key": "anything"},
                )
                assert r1.status_code == 403

                # Configured ADMIN_API_KEY -> missing or wrong header returns 403
                settings.ADMIN_API_KEY = "backend-only-secret"
                r2 = await client.patch(
                    "/api/v1/config/logistics_rate_per_km_per_tonne",
                    json={"config_value": 15},
                )
                assert r2.status_code == 403

                r3 = await client.patch(
                    "/api/v1/config/logistics_rate_per_km_per_tonne",
                    json={"config_value": 15},
                    headers={"X-Admin-Key": "wrong"},
                )
                assert r3.status_code == 403

                # Matching X-Admin-Key succeeds (and restore original value)
                orig_val = next(
                    i["config_value"]
                    for i in items
                    if i["config_key"] == "logistics_rate_per_km_per_tonne"
                )
                r4 = await client.patch(
                    "/api/v1/config/logistics_rate_per_km_per_tonne",
                    json={"config_value": float(orig_val)},
                    headers={"X-Admin-Key": "backend-only-secret"},
                )
                assert r4.status_code == 200
        finally:
            settings.ADMIN_API_KEY = orig_admin_key
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(runner())
