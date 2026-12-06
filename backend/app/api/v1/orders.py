"""Order listing, enriched detail, validation-window renegotiation, and withdrawal endpoints."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_db
from app.models import BuyQuote, Buyer, Commodity, Order, OrderStatus, Pincode, SellEvent
from app.schemas.orders import (
    EnrichedOrderOut,
    OrderOut,
    OrderRenegotiateRequest,
    OrderWithdrawRequest,
    OrderWithdrawResponse,
)
from app.services import trading_service

router = APIRouter(prefix="/orders", tags=["orders"])

IST = ZoneInfo("Asia/Kolkata")
LATE_EVENING_CUTOFF_HOUR_IST = 18


def _compute_pickup_date_ist(created_at: datetime) -> str:
    """Format pickup date in IST (e.g., 06-Dec-2026), rolling to next day after 18:00 IST."""
    aware = (
        created_at.replace(tzinfo=timezone.utc)
        if created_at.tzinfo is None
        else created_at
    )
    created_ist = aware.astimezone(IST)
    pickup_dt = (
        created_ist + timedelta(days=1)
        if created_ist.hour >= LATE_EVENING_CUTOFF_HOUR_IST
        else created_ist
    )
    return pickup_dt.strftime("%d-%b-%Y")


def _enriched_order_select():
    return (
        select(
            Order,
            SellEvent.commodity_id,
            SellEvent.grade,
            SellEvent.pincode,
            Commodity.name.label("commodity_name"),
            Commodity.category.label("category"),
            Pincode.district.label("district"),
            Buyer.name.label("buyer_name"),
            Buyer.buyer_type.label("buyer_type"),
            BuyQuote.gross_price_per_kg,
            BuyQuote.logistics_cost_inr,
        )
        .join(SellEvent, Order.event_id == SellEvent.event_id)
        .join(Commodity, SellEvent.commodity_id == Commodity.id)
        .outerjoin(Pincode, SellEvent.pincode == Pincode.pincode)
        .join(Buyer, Order.buyer_id == Buyer.id)
        .join(BuyQuote, Order.quote_id == BuyQuote.quote_id)
    )


def _row_to_enriched_order(row) -> EnrichedOrderOut:
    (
        order,
        commodity_id,
        grade,
        pincode,
        commodity_name,
        category,
        district,
        buyer_name,
        buyer_type,
        gross_price_per_kg,
        logistics_cost_inr,
    ) = row
    return EnrichedOrderOut(
        order_id=order.order_id,
        root_event_id=order.root_event_id,
        event_id=order.event_id,
        quote_id=order.quote_id,
        buyer_id=order.buyer_id,
        accepted_qty_kg=order.accepted_qty_kg,
        agreed_total_inr=order.agreed_total_inr,
        validation_deadline=order.validation_deadline,
        status=order.status,
        notes=order.notes,
        created_at=order.created_at,
        commodity_id=commodity_id,
        commodity_name=commodity_name,
        category=category,
        grade=grade,
        pincode=pincode,
        district=district or "",
        buyer_name=buyer_name,
        buyer_type=buyer_type,
        gross_price_per_kg=gross_price_per_kg,
        logistics_cost_inr=logistics_cost_inr,
        pickup_date=_compute_pickup_date_ist(order.created_at),
    )


def _parse_status_list(raw_status: str) -> list[OrderStatus]:
    parsed: list[OrderStatus] = []
    for token in raw_status.split(","):
        cleaned = token.strip().upper()
        if not cleaned:
            continue
        try:
            parsed.append(OrderStatus(cleaned))
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid order status '{token.strip()}'.",
            ) from exc
    return parsed


@router.get("", response_model=list[EnrichedOrderOut])
async def list_orders(
    scope: Literal["today", "history", "all"] | None = Query(
        default=None,
        description="Order scope: 'today' (IST today), 'history' (all non-cancelled), or 'all'",
    ),
    status_filter: str | None = Query(
        default=None,
        alias="status",
        description="Comma-separated order statuses (e.g. ACCEPTED,CONFIRMED,RENEGOTIATED_CONFIRMED)",
    ),
    root_event_id: str | None = Query(default=None, description="Root sell event ID"),
    buyer_id: int | None = Query(default=None, description="Filter by buyer ID"),
    db: AsyncSession = Depends(get_async_db),
) -> list[EnrichedOrderOut]:
    """List enriched orders filtered by scope, status, root_event_id, and/or buyer_id."""
    stmt = _enriched_order_select()

    if scope == "today":
        now_ist = datetime.now(IST)
        today_start_ist = datetime(
            now_ist.year, now_ist.month, now_ist.day, 0, 0, 0, tzinfo=IST
        )
        tomorrow_start_ist = today_start_ist + timedelta(days=1)
        stmt = stmt.where(
            Order.created_at >= today_start_ist.astimezone(timezone.utc),
            Order.created_at < tomorrow_start_ist.astimezone(timezone.utc),
        )
    elif scope == "history":
        stmt = stmt.where(Order.status != OrderStatus.CANCELLED)

    if status_filter is not None and status_filter.strip():
        statuses = _parse_status_list(status_filter)
        if statuses:
            stmt = stmt.where(Order.status.in_(statuses))

    if root_event_id is not None:
        stmt = stmt.where(Order.root_event_id == root_event_id)
    if buyer_id is not None:
        stmt = stmt.where(Order.buyer_id == buyer_id)

    stmt = stmt.order_by(
        Order.created_at.asc()
        if (root_event_id is not None and buyer_id is None and scope is None)
        else Order.created_at.desc()
    )

    rows = (await db.execute(stmt)).all()
    return [_row_to_enriched_order(row) for row in rows]


@router.get("/{order_id}", response_model=EnrichedOrderOut)
async def get_order(
    order_id: str,
    db: AsyncSession = Depends(get_async_db),
) -> EnrichedOrderOut:
    """Fetch a single order with full commodity, logistics, and buyer enrichment."""
    row = (
        await db.execute(_enriched_order_select().where(Order.order_id == order_id))
    ).one_or_none()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order '{order_id}' not found.",
        )
    return _row_to_enriched_order(row)


@router.post("/{order_id}/renegotiate", response_model=OrderOut)
async def renegotiate_order(
    order_id: str,
    payload: OrderRenegotiateRequest,
    db: AsyncSession = Depends(get_async_db),
) -> OrderOut:
    """Renegotiate agreed price/grade within the T-2m validation window."""
    order = await trading_service.renegotiate_order(db, order_id, payload)
    return OrderOut.model_validate(order)


@router.post("/{order_id}/withdraw", response_model=OrderWithdrawResponse)
async def withdraw_order(
    order_id: str,
    payload: OrderWithdrawRequest | None = None,
    db: AsyncSession = Depends(get_async_db),
) -> OrderWithdrawResponse:
    """Withdraw an order within validation_deadline and republish freed lot quantity."""
    order, child_event_id = await trading_service.withdraw_order(
        db, order_id, payload or OrderWithdrawRequest()
    )
    return OrderWithdrawResponse(
        order=OrderOut.model_validate(order),
        republished_child_event_id=child_event_id,
    )
