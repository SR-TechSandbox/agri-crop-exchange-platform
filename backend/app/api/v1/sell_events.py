"""Sell event publishing, lineage lookup, cancellation, and atomic quote acceptance."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_db
from app.schemas.sell_events import (
    AcceptBulkRequest,
    AcceptBulkResponse,
    AcceptSingleResponse,
    CancelRootResponse,
    SellEventCreate,
    SellEventDetailResponse,
    SellEventPublishResponse,
)
from app.services import trading_service

router = APIRouter(prefix="/sell-events", tags=["sell-events"])


@router.post(
    "",
    response_model=SellEventPublishResponse,
    status_code=status.HTTP_201_CREATED,
)
async def publish_sell_event(
    payload: SellEventCreate,
    db: AsyncSession = Depends(get_async_db),
) -> SellEventPublishResponse:
    """Publish a farmer sell lot (no asking price) and route to eligible buyers."""
    return await trading_service.publish_sell_event(db, payload)


@router.get("/{event_id}", response_model=SellEventDetailResponse)
async def get_sell_event(
    event_id: str,
    db: AsyncSession = Depends(get_async_db),
) -> SellEventDetailResponse:
    """Fetch a sell event with full root_event_id lineage, child events, and quotes."""
    return await trading_service.get_sell_event_detail(db, event_id)


@router.post("/{root_event_id}/cancel", response_model=CancelRootResponse)
async def cancel_root_sell_event(
    root_event_id: str,
    db: AsyncSession = Depends(get_async_db),
) -> CancelRootResponse:
    """Cancel an entire root sell event, closing open child events and pending quotes."""
    return await trading_service.cancel_root_sell_event(db, root_event_id)


@router.post(
    "/{event_id}/quotes/{quote_id}/accept",
    response_model=AcceptSingleResponse,
)
async def accept_single_quote(
    event_id: str,
    quote_id: str,
    db: AsyncSession = Depends(get_async_db),
) -> AcceptSingleResponse:
    """Atomically accept a single buyer quote with row-level locking."""
    return await trading_service.accept_single_quote(db, event_id, quote_id)


@router.post("/{event_id}/accept-bulk", response_model=AcceptBulkResponse)
async def accept_bulk_quotes(
    event_id: str,
    payload: AcceptBulkRequest | None = None,
    db: AsyncSession = Depends(get_async_db),
) -> AcceptBulkResponse:
    """Atomically accept quotes in Price-Time Priority (net_price DESC, created_at ASC)."""
    return await trading_service.accept_bulk_quotes(
        db, event_id, payload or AcceptBulkRequest()
    )
