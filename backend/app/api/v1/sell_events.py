"""Sell event publishing, listing, lineage lookup, cancellation, and atomic quote acceptance."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_db
from app.models import BuyQuote, Commodity, Pincode, SellEvent, SellEventStatus
from app.schemas.sell_events import (
    AcceptBulkRequest,
    AcceptBulkResponse,
    AcceptSingleResponse,
    CancelRootResponse,
    SellEventCreate,
    SellEventDetailResponse,
    SellEventListItemOut,
    SellEventPublishResponse,
)
from app.services import trading_service

router = APIRouter(prefix="/sell-events", tags=["sell-events"])


def _parse_sell_event_statuses(raw_status: str) -> list[SellEventStatus] | None:
    tokens = [t.strip().upper() for t in raw_status.split(",") if t.strip()]
    if not tokens or "ALL" in tokens:
        return None
    parsed: list[SellEventStatus] = []
    for token in tokens:
        try:
            parsed.append(SellEventStatus(token))
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid sell event status '{token}'.",
            ) from exc
    return parsed


@router.get("", response_model=list[SellEventListItemOut])
async def list_sell_events(
    status_filter: str | None = Query(
        default=SellEventStatus.OPEN.value,
        alias="status",
        description="Filter by status (default OPEN; comma-separated or ALL)",
    ),
    db: AsyncSession = Depends(get_async_db),
) -> list[SellEventListItemOut]:
    """List sell events (defaulting to OPEN active lots) with quote counts and commodity info."""
    quote_count_subq = (
        select(
            BuyQuote.event_id,
            func.count(BuyQuote.quote_id).label("quote_count"),
        )
        .group_by(BuyQuote.event_id)
        .subquery()
    )

    stmt = (
        select(
            SellEvent,
            Commodity.name.label("commodity_name"),
            Commodity.category.label("category"),
            Pincode.district.label("district"),
            func.coalesce(quote_count_subq.c.quote_count, 0).label("quote_count"),
        )
        .join(Commodity, SellEvent.commodity_id == Commodity.id)
        .outerjoin(Pincode, SellEvent.pincode == Pincode.pincode)
        .outerjoin(quote_count_subq, SellEvent.event_id == quote_count_subq.c.event_id)
    )

    if status_filter is not None and status_filter.strip():
        statuses = _parse_sell_event_statuses(status_filter)
        if statuses is not None:
            stmt = stmt.where(SellEvent.status.in_(statuses))

    stmt = stmt.order_by(SellEvent.created_at.desc())
    rows = (await db.execute(stmt)).all()

    return [
        SellEventListItemOut(
            event_id=ev.event_id,
            root_event_id=ev.root_event_id,
            parent_event_id=ev.parent_event_id,
            commodity_id=ev.commodity_id,
            commodity_name=commodity_name,
            category=category,
            grade=ev.grade,
            sell_mode=ev.sell_mode,
            quantity_kg=ev.original_qty_kg,
            original_qty_kg=ev.original_qty_kg,
            remaining_qty_kg=ev.remaining_qty_kg,
            pincode=ev.pincode,
            district=district or "",
            status=ev.status,
            quote_count=int(quote_count or 0),
            allow_split=ev.allow_split,
            notes=ev.notes,
            freeze_at=ev.freeze_at,
            expires_at=ev.expires_at,
            created_at=ev.created_at,
        )
        for ev, commodity_name, category, district, quote_count in rows
    ]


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
