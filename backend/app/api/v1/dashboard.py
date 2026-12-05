"""Exchange analytics dashboard endpoints backed by 30-second Redis caching."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import redis_cache
from app.core.database import get_async_db
from app.models import (
    Buyer,
    BuyerType,
    Commodity,
    CommodityCategory,
    Order,
    OrderStatus,
    SellEvent,
    SellEventStatus,
    SellMode,
)
from app.schemas.dashboard import (
    BuyerGroupAnalyticsItemOut,
    CategoryAnalyticsItemOut,
    DashboardByBuyerGroupOut,
    DashboardByCategoryOut,
    DashboardSummaryOut,
    SellModeSplitOut,
)

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

DASHBOARD_CACHE_TTL_SECONDS = 30
KEY_SUMMARY = "dashboard:summary"
KEY_BY_CATEGORY = "dashboard:by-category"
KEY_BY_BUYER_GROUP = "dashboard:by-buyer-group"


def _q2(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _q3(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


@router.get("/summary", response_model=DashboardSummaryOut)
async def get_dashboard_summary(
    db: AsyncSession = Depends(get_async_db),
) -> DashboardSummaryOut:
    """Return headline exchange KPIs cached in Redis for 30 seconds."""
    cached = await redis_cache.get_json(KEY_SUMMARY)
    if cached is not None:
        return DashboardSummaryOut.model_validate(cached)

    rows = (
        await db.execute(
            select(
                Order.accepted_qty_kg,
                Order.agreed_total_inr,
                Order.created_at,
                SellEvent.created_at,
                SellEvent.sell_mode,
            )
            .join(SellEvent, Order.event_id == SellEvent.event_id)
            .where(Order.status != OrderStatus.CANCELLED)
        )
    ).all()

    total_orders = len(rows)
    total_value = Decimal("0.00")
    total_qty_kg = Decimal("0.00")
    fill_durations: list[float] = []
    single_count = 0
    distributed_count = 0

    for qty_kg, total_inr, order_ts, event_ts, sell_mode in rows:
        total_qty_kg += qty_kg
        total_value += total_inr
        if order_ts and event_ts:
            fill_durations.append(max(0.0, (order_ts - event_ts).total_seconds()))
        if sell_mode == SellMode.SINGLE:
            single_count += 1
        elif sell_mode == SellMode.DISTRIBUTED:
            distributed_count += 1

    active_open_lots = (
        await db.scalar(
            select(func.count())
            .select_from(SellEvent)
            .where(SellEvent.status == SellEventStatus.OPEN)
        )
    ) or 0

    avg_fill_secs = (
        round(sum(fill_durations) / len(fill_durations), 2)
        if fill_durations
        else 0.0
    )

    if total_orders > 0:
        single_pct = _q2((Decimal(single_count) / Decimal(total_orders)) * Decimal("100"))
        distributed_pct = _q2(
            (Decimal(distributed_count) / Decimal(total_orders)) * Decimal("100")
        )
    else:
        single_pct = Decimal("0.00")
        distributed_pct = Decimal("0.00")

    result = DashboardSummaryOut(
        total_orders_handled=total_orders,
        total_trade_value_inr=_q2(total_value),
        total_volume_tonnes=_q3(total_qty_kg / Decimal("1000")),
        active_open_lots=active_open_lots,
        avg_time_to_fill_secs=avg_fill_secs,
        single_vs_distributed_split=SellModeSplitOut(
            single_count=single_count,
            single_pct=single_pct,
            distributed_count=distributed_count,
            distributed_pct=distributed_pct,
        ),
    )
    await redis_cache.set_json(
        KEY_SUMMARY, result.model_dump(mode="json"), ttl_seconds=DASHBOARD_CACHE_TTL_SECONDS
    )
    return result


@router.get("/by-category", response_model=DashboardByCategoryOut)
async def get_dashboard_by_category(
    db: AsyncSession = Depends(get_async_db),
) -> DashboardByCategoryOut:
    """Return trade volume, order count, and value grouped by commodity category."""
    cached = await redis_cache.get_json(KEY_BY_CATEGORY)
    if cached is not None:
        return DashboardByCategoryOut.model_validate(cached)

    rows = (
        await db.execute(
            select(
                Commodity.category,
                func.count(Order.order_id),
                func.coalesce(func.sum(Order.accepted_qty_kg), 0),
                func.coalesce(func.sum(Order.agreed_total_inr), 0),
            )
            .join(SellEvent, Order.event_id == SellEvent.event_id)
            .join(Commodity, SellEvent.commodity_id == Commodity.id)
            .where(Order.status != OrderStatus.CANCELLED)
            .group_by(Commodity.category)
        )
    ).all()

    by_cat: dict[CommodityCategory, tuple[int, Decimal, Decimal]] = {
        cat: (cnt, Decimal(str(qty)), Decimal(str(val)))
        for cat, cnt, qty, val in rows
    }

    items = [
        CategoryAnalyticsItemOut(
            category=cat,
            order_count=by_cat.get(cat, (0, Decimal("0"), Decimal("0")))[0],
            volume_tonnes=_q3(
                by_cat.get(cat, (0, Decimal("0"), Decimal("0")))[1] / Decimal("1000")
            ),
            total_value_inr=_q2(
                by_cat.get(cat, (0, Decimal("0"), Decimal("0")))[2]
            ),
        )
        for cat in CommodityCategory
    ]
    items.sort(key=lambda item: (-item.total_value_inr, item.category.value))

    result = DashboardByCategoryOut(items=items)
    await redis_cache.set_json(
        KEY_BY_CATEGORY,
        result.model_dump(mode="json"),
        ttl_seconds=DASHBOARD_CACHE_TTL_SECONDS,
    )
    return result


@router.get("/by-buyer-group", response_model=DashboardByBuyerGroupOut)
async def get_dashboard_by_buyer_group(
    db: AsyncSession = Depends(get_async_db),
) -> DashboardByBuyerGroupOut:
    """Return trade volume, order count, value, and share % grouped by buyer_type."""
    cached = await redis_cache.get_json(KEY_BY_BUYER_GROUP)
    if cached is not None:
        return DashboardByBuyerGroupOut.model_validate(cached)

    rows = (
        await db.execute(
            select(
                Buyer.buyer_type,
                func.count(Order.order_id),
                func.coalesce(func.sum(Order.accepted_qty_kg), 0),
                func.coalesce(func.sum(Order.agreed_total_inr), 0),
            )
            .join(Buyer, Order.buyer_id == Buyer.id)
            .where(Order.status != OrderStatus.CANCELLED)
            .group_by(Buyer.buyer_type)
        )
    ).all()

    by_group: dict[BuyerType, tuple[int, Decimal, Decimal]] = {
        btype: (cnt, Decimal(str(qty)), Decimal(str(val)))
        for btype, cnt, qty, val in rows
    }
    grand_total_value = sum((entry[2] for entry in by_group.values()), Decimal("0"))

    items: list[BuyerGroupAnalyticsItemOut] = []
    for btype in BuyerType:
        cnt, qty, val = by_group.get(btype, (0, Decimal("0"), Decimal("0")))
        share = (
            _q2((val / grand_total_value) * Decimal("100"))
            if grand_total_value > Decimal("0")
            else Decimal("0.00")
        )
        items.append(
            BuyerGroupAnalyticsItemOut(
                buyer_type=btype,
                order_count=cnt,
                volume_tonnes=_q3(qty / Decimal("1000")),
                total_value_inr=_q2(val),
                share_pct=share,
            )
        )
    items.sort(key=lambda item: (-item.total_value_inr, item.buyer_type.value))

    result = DashboardByBuyerGroupOut(items=items)
    await redis_cache.set_json(
        KEY_BY_BUYER_GROUP,
        result.model_dump(mode="json"),
        ttl_seconds=DASHBOARD_CACHE_TTL_SECONDS,
    )
    return result
