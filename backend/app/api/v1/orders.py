"""Order listing, validation-window renegotiation, and withdrawal endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_db
from app.models import Order
from app.schemas.orders import (
    OrderOut,
    OrderRenegotiateRequest,
    OrderWithdrawRequest,
    OrderWithdrawResponse,
)
from app.services import trading_service

router = APIRouter(prefix="/orders", tags=["orders"])


@router.get("", response_model=list[OrderOut])
async def list_orders(
    root_event_id: str | None = Query(default=None, description="Root sell event ID"),
    buyer_id: int | None = Query(default=None, description="Filter by buyer ID"),
    db: AsyncSession = Depends(get_async_db),
) -> list[OrderOut]:
    """List orders filtered by root_event_id and/or buyer_id."""
    if root_event_id is None and buyer_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide root_event_id or buyer_id.",
        )

    stmt = select(Order)
    if root_event_id is not None:
        stmt = stmt.where(Order.root_event_id == root_event_id)
    if buyer_id is not None:
        stmt = stmt.where(Order.buyer_id == buyer_id)
    stmt = stmt.order_by(Order.created_at.desc() if buyer_id else Order.created_at.asc())

    orders = (await db.execute(stmt)).scalars().all()
    return [OrderOut.model_validate(o) for o in orders]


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
