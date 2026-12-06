"""Core trading service: publish, quote, atomic single/bulk accept, renegotiate, withdraw, cancel."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.events import (
    TOPIC_ORDER_ACCEPTED,
    TOPIC_ORDER_CANCELLED,
    TOPIC_QUOTE_SUBMITTED,
    TOPIC_SELL_CHILD_CREATED,
    TOPIC_SELL_PUBLISHED,
    publish_event,
)
from app.models import (
    Buyer,
    BuyerDailyDemand,
    BuyQuote,
    BuyQuoteStatus,
    Commodity,
    Order,
    OrderStatus,
    Pincode,
    SellEvent,
    SellEventStatus,
    SellMode,
)
from app.schemas.orders import OrderRenegotiateRequest, OrderWithdrawRequest
from app.schemas.quotes import BuyQuoteCreate
from app.schemas.sell_events import (
    AcceptBulkRequest,
    AcceptBulkResponse,
    AcceptSingleResponse,
    CancelRootResponse,
    SellEventCreate,
    SellEventDetailResponse,
    SellEventOut,
    SellEventPublishResponse,
)
from app.scripts.seed_daily_demand import today_ist
from app.services.config_service import RuntimeConfig, get_runtime_config
from app.services.discovery_service import match_buyers_for_sell_mode

IST = ZoneInfo("Asia/Kolkata")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _quantize_money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


async def _generate_event_id(db: AsyncSession, pincode: str) -> str:
    """Generate a unique readable event_id like 563116_06Dec_01 (IST date)."""
    now_ist = datetime.now(IST)
    date_tag = now_ist.strftime("%d%b")
    day_start_utc = datetime(
        now_ist.year, now_ist.month, now_ist.day, 0, 0, 0, tzinfo=IST
    ).astimezone(timezone.utc)
    prefix = f"{pincode}_{date_tag}_"

    existing_ids = (
        await db.execute(
            select(SellEvent.event_id).where(
                SellEvent.event_id == SellEvent.root_event_id,
                SellEvent.event_id.like(f"{prefix}%"),
                SellEvent.created_at >= day_start_utc,
            )
        )
    ).scalars().all()

    max_seq = 0
    for eid in existing_ids:
        suffix = eid[len(prefix) :]
        if suffix.isdigit():
            max_seq = max(max_seq, int(suffix))

    start_seq = max(len(existing_ids), max_seq) + 1
    for offset in range(100):
        candidate = f"{prefix}{start_seq + offset:02d}"
        if await db.get(SellEvent, candidate) is None:
            return candidate
    return f"{prefix}{uuid4().hex[:6].upper()}"


async def _generate_child_event_id(db: AsyncSession, root_event_id: str) -> str:
    """Generate a unique child event_id like <root_event_id>_C1, _C2."""
    prefix = f"{root_event_id}_C"
    existing_ids = (
        await db.execute(
            select(SellEvent.event_id).where(
                SellEvent.root_event_id == root_event_id,
                SellEvent.event_id.like(f"{prefix}%"),
            )
        )
    ).scalars().all()

    max_n = 0
    for eid in existing_ids:
        suffix = eid[len(prefix) :]
        if suffix.isdigit():
            max_n = max(max_n, int(suffix))

    start_n = max(len(existing_ids), max_n) + 1
    for offset in range(100):
        candidate = f"{prefix}{start_n + offset}"
        if await db.get(SellEvent, candidate) is None:
            return candidate
    return f"{prefix}{uuid4().hex[:4].upper()}"


async def _find_active_child_event_id(
    db: AsyncSession,
    root_event_id: str,
    exclude_event_id: str,
) -> str | None:
    """Return the latest OPEN child event_id under the given root_event_id."""
    stmt = (
        select(SellEvent.event_id)
        .where(
            SellEvent.root_event_id == root_event_id,
            SellEvent.event_id != exclude_event_id,
            SellEvent.status == SellEventStatus.OPEN,
        )
        .order_by(SellEvent.created_at.desc())
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def _spawn_child_event(
    db: AsyncSession,
    *,
    parent_event: SellEvent,
    qty_kg: Decimal,
    cfg: RuntimeConfig,
    now: datetime,
) -> SellEvent:
    """Create a linked child SellEvent for remaining or withdrawn quantity."""
    child_id = await _generate_child_event_id(db, parent_event.root_event_id)
    freeze_at = now + timedelta(minutes=cfg.sim_freeze_window_mins)
    expires_at = max(
        parent_event.expires_at,
        now + timedelta(minutes=cfg.sim_publish_window_mins),
    )
    child = SellEvent(
        event_id=child_id,
        root_event_id=parent_event.root_event_id,
        parent_event_id=parent_event.event_id,
        commodity_id=parent_event.commodity_id,
        grade=parent_event.grade,
        sell_mode=parent_event.sell_mode,
        original_qty_kg=qty_kg,
        remaining_qty_kg=qty_kg,
        pincode=parent_event.pincode,
        status=SellEventStatus.OPEN,
        version=1,
        max_radius_km=parent_event.max_radius_km,
        max_buyers=parent_event.max_buyers,
        allow_split=parent_event.allow_split,
        notes=parent_event.notes,
        freeze_at=freeze_at,
        expires_at=expires_at,
    )
    db.add(child)
    return child


async def _decrement_buyer_daily_demand(
    db: AsyncSession,
    *,
    buyer_id: int,
    commodity_id: int,
    accepted_qty_kg: Decimal,
) -> None:
    """Decrement buyer_daily_demand.remaining_qty_kg atomically on farmer acceptance."""
    demand = (
        await db.execute(
            select(BuyerDailyDemand)
            .where(
                BuyerDailyDemand.buyer_id == buyer_id,
                BuyerDailyDemand.commodity_id == commodity_id,
                BuyerDailyDemand.demand_date == today_ist(),
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if demand is not None:
        demand.remaining_qty_kg = max(
            Decimal("0.00"), demand.remaining_qty_kg - accepted_qty_kg
        )


def _sell_event_bus_payload(
    event: SellEvent,
    eligible_buyer_ids: list[int],
) -> dict:
    return {
        "event_id": event.event_id,
        "root_event_id": event.root_event_id,
        "parent_event_id": event.parent_event_id,
        "commodity_id": event.commodity_id,
        "grade": event.grade.value,
        "sell_mode": event.sell_mode.value,
        "original_qty_kg": str(event.original_qty_kg),
        "remaining_qty_kg": str(event.remaining_qty_kg),
        "pincode": event.pincode,
        "max_radius_km": event.max_radius_km,
        "max_buyers": event.max_buyers,
        "allow_split": event.allow_split,
        "freeze_at": event.freeze_at.isoformat(),
        "expires_at": event.expires_at.isoformat(),
        "eligible_buyer_ids": eligible_buyer_ids,
    }


async def _emit_child_created_event(
    db: AsyncSession,
    child: SellEvent,
    cfg: RuntimeConfig,
) -> None:
    """Resolve matched buyers for a newly committed child event and emit sell.child_created."""
    max_radius = (
        child.max_radius_km
        if child.max_radius_km is not None
        else (
            cfg.default_apmc_radius_km
            if child.sell_mode == SellMode.SINGLE
            else cfg.default_local_radius_km
        )
    )
    max_buyers = (
        child.max_buyers
        if child.max_buyers is not None
        else (
            cfg.default_apmc_max_buyers
            if child.sell_mode == SellMode.SINGLE
            else cfg.default_local_max_buyers
        )
    )
    matched, _ = await match_buyers_for_sell_mode(
        db,
        child.pincode,
        child.sell_mode,
        max_radius_km=max_radius,
        max_buyers=max_buyers,
    )
    await publish_event(
        TOPIC_SELL_CHILD_CREATED,
        child.root_event_id,
        _sell_event_bus_payload(child, [b.buyer_id for b in matched]),
    )


async def _raise_stale_lot_conflict(
    db: AsyncSession,
    event: SellEvent,
    reason: str,
) -> None:
    active_child_id = await _find_active_child_event_id(
        db, event.root_event_id, event.event_id
    )
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={
            "code": "LOT_EXPIRED_OR_REISSUED",
            "message": reason,
            "active_child_event_id": active_child_id,
        },
    )


async def publish_sell_event(
    db: AsyncSession,
    payload: SellEventCreate,
) -> SellEventPublishResponse:
    """Create a root SellEvent and route it to eligible buyers."""
    commodity = await db.get(Commodity, payload.commodity_id)
    if commodity is None or not commodity.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Active commodity id={payload.commodity_id} not found.",
        )

    pin_row = await db.get(Pincode, payload.pincode)
    if pin_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Pincode '{payload.pincode}' not found.",
        )

    cfg = await get_runtime_config(db)
    expected_sell_mode = (
        SellMode.SINGLE
        if payload.quantity_kg > cfg.single_sell_threshold_kg
        else SellMode.DISTRIBUTED
    )
    if payload.sell_mode is not None and payload.sell_mode != expected_sell_mode:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"sell_mode '{payload.sell_mode.value}' is not permitted for "
                f"quantity_kg={payload.quantity_kg}. Lots > {cfg.single_sell_threshold_kg} kg "
                f"must use SINGLE; lots <= {cfg.single_sell_threshold_kg} kg must use DISTRIBUTED."
            ),
        )
    sell_mode = expected_sell_mode
    resolved_allow_split = (
        False if sell_mode == SellMode.SINGLE else payload.allow_split
    )

    if sell_mode == SellMode.SINGLE:
        resolved_max_radius_km = (
            payload.max_radius_km
            if payload.max_radius_km is not None
            else cfg.default_apmc_radius_km
        )
        resolved_max_buyers = (
            payload.max_buyers
            if payload.max_buyers is not None
            else cfg.default_apmc_max_buyers
        )
    else:
        resolved_max_radius_km = (
            payload.max_radius_km
            if payload.max_radius_km is not None
            else cfg.default_local_radius_km
        )
        resolved_max_buyers = (
            payload.max_buyers
            if payload.max_buyers is not None
            else cfg.default_local_max_buyers
        )

    event: SellEvent | None = None
    for attempt in range(5):
        now = _utc_now()
        event_id = await _generate_event_id(db, payload.pincode)
        event = SellEvent(
            event_id=event_id,
            root_event_id=event_id,
            parent_event_id=None,
            commodity_id=payload.commodity_id,
            grade=payload.grade,
            sell_mode=sell_mode,
            original_qty_kg=payload.quantity_kg,
            remaining_qty_kg=payload.quantity_kg,
            pincode=payload.pincode,
            status=SellEventStatus.OPEN,
            version=1,
            max_radius_km=resolved_max_radius_km,
            max_buyers=resolved_max_buyers,
            allow_split=resolved_allow_split,
            notes=payload.notes,
            freeze_at=now + timedelta(minutes=cfg.sim_freeze_window_mins),
            expires_at=now + timedelta(minutes=cfg.sim_publish_window_mins),
        )
        db.add(event)
        try:
            await db.commit()
            break
        except IntegrityError:
            await db.rollback()
            if attempt == 4:
                raise
    assert event is not None
    await db.refresh(event)

    matched_buyers, radius_fallback_applied = await match_buyers_for_sell_mode(
        db,
        payload.pincode,
        sell_mode,
        max_radius_km=resolved_max_radius_km,
        max_buyers=resolved_max_buyers,
    )
    await publish_event(
        TOPIC_SELL_PUBLISHED,
        event.root_event_id,
        _sell_event_bus_payload(event, [b.buyer_id for b in matched_buyers]),
    )
    return SellEventPublishResponse(
        event=SellEventOut.model_validate(event),
        matched_buyers=matched_buyers,
        radius_fallback_applied=radius_fallback_applied,
    )


async def get_sell_event_detail(
    db: AsyncSession,
    event_id: str,
) -> SellEventDetailResponse:
    """Fetch a sell event along with its full root_event_id lineage, children, and quotes."""
    event = await db.get(SellEvent, event_id)
    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Sell event '{event_id}' not found.",
        )

    lineage_rows = (
        await db.execute(
            select(SellEvent)
            .where(SellEvent.root_event_id == event.root_event_id)
            .order_by(SellEvent.created_at.asc())
        )
    ).scalars().all()

    child_rows = [row for row in lineage_rows if row.parent_event_id == event.event_id]

    quotes = (
        await db.execute(
            select(BuyQuote)
            .where(BuyQuote.event_id == event.event_id)
            .order_by(BuyQuote.net_price_per_kg.desc(), BuyQuote.created_at.asc())
        )
    ).scalars().all()

    return SellEventDetailResponse(
        event=SellEventOut.model_validate(event),
        lineage=[SellEventOut.model_validate(r) for r in lineage_rows],
        child_events=[SellEventOut.model_validate(r) for r in child_rows],
        quotes=quotes,
    )


async def submit_quote(
    db: AsyncSession,
    event_id: str,
    payload: BuyQuoteCreate,
) -> BuyQuote:
    """Submit a buyer quote against an open sell event, rejecting stale lots with 409."""
    event = await db.get(SellEvent, event_id)
    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Sell event '{event_id}' not found.",
        )

    buyer = await db.get(Buyer, payload.buyer_id)
    if buyer is None or not buyer.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Active buyer id={payload.buyer_id} not found.",
        )

    now = _utc_now()
    if event.status != SellEventStatus.OPEN:
        await _raise_stale_lot_conflict(
            db,
            event,
            f"Sell event '{event_id}' has status {event.status.value} and is closed for quotes.",
        )
    if now >= event.freeze_at or now >= event.expires_at:
        await _raise_stale_lot_conflict(
            db,
            event,
            f"Sell event '{event_id}' quote window has frozen or expired.",
        )

    if not event.allow_split and payload.offered_qty_kg < event.remaining_qty_kg:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="This lot requires a full-quantity quote (split orders not allowed).",
        )

    logistics_per_kg = payload.logistics_cost_inr / payload.offered_qty_kg
    net_price = _quantize_money(payload.gross_price_per_kg - logistics_per_kg)

    quote = BuyQuote(
        quote_id=str(uuid4()),
        event_id=event_id,
        buyer_id=payload.buyer_id,
        offered_qty_kg=payload.offered_qty_kg,
        gross_price_per_kg=_quantize_money(payload.gross_price_per_kg),
        logistics_cost_inr=_quantize_money(payload.logistics_cost_inr),
        net_price_per_kg=net_price,
        is_surplus_quote=payload.is_surplus_quote,
        allow_partial_fill=payload.allow_partial_fill,
        status=BuyQuoteStatus.PENDING,
    )
    db.add(quote)
    await db.commit()
    await db.refresh(quote)
    await publish_event(
        TOPIC_QUOTE_SUBMITTED,
        event.root_event_id,
        {
            "quote_id": quote.quote_id,
            "event_id": quote.event_id,
            "root_event_id": event.root_event_id,
            "buyer_id": quote.buyer_id,
            "offered_qty_kg": str(quote.offered_qty_kg),
            "gross_price_per_kg": str(quote.gross_price_per_kg),
            "logistics_cost_inr": str(quote.logistics_cost_inr),
            "net_price_per_kg": str(quote.net_price_per_kg),
            "is_surplus_quote": quote.is_surplus_quote,
            "allow_partial_fill": quote.allow_partial_fill,
        },
    )
    return quote


async def list_quotes_for_event(
    db: AsyncSession,
    event_id: str,
) -> list[BuyQuote]:
    """List all quotes for an event sorted by Price-Time Priority."""
    event = await db.get(SellEvent, event_id)
    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Sell event '{event_id}' not found.",
        )

    rows = (
        await db.execute(
            select(BuyQuote)
            .where(BuyQuote.event_id == event_id)
            .order_by(BuyQuote.net_price_per_kg.desc(), BuyQuote.created_at.asc())
        )
    ).scalars().all()
    return list(rows)


async def accept_single_quote(
    db: AsyncSession,
    event_id: str,
    quote_id: str,
) -> AcceptSingleResponse:
    """Atomically accept one quote using SELECT ... FOR UPDATE and spawn child if partial."""
    cfg = await get_runtime_config(db)
    now = _utc_now()

    event = (
        await db.execute(
            select(SellEvent).where(SellEvent.event_id == event_id).with_for_update()
        )
    ).scalar_one_or_none()
    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Sell event '{event_id}' not found.",
        )

    if event.status != SellEventStatus.OPEN or now >= event.expires_at:
        await _raise_stale_lot_conflict(
            db,
            event,
            f"Sell event '{event_id}' is no longer OPEN (status={event.status.value}).",
        )

    quote = (
        await db.execute(
            select(BuyQuote)
            .where(BuyQuote.quote_id == quote_id, BuyQuote.event_id == event_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if quote is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Quote '{quote_id}' not found on event '{event_id}'.",
        )

    if quote.status != BuyQuoteStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Quote '{quote_id}' is already {quote.status.value}.",
        )

    if quote.offered_qty_kg <= event.remaining_qty_kg:
        accepted_qty = quote.offered_qty_kg
    elif quote.allow_partial_fill and event.remaining_qty_kg > Decimal("0"):
        accepted_qty = event.remaining_qty_kg
    else:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Insufficient remaining quantity ({event.remaining_qty_kg} kg) "
                f"for quote requiring {quote.offered_qty_kg} kg."
            ),
        )

    agreed_total = _quantize_money(quote.net_price_per_kg * accepted_qty)
    quote.status = BuyQuoteStatus.ACCEPTED

    order = Order(
        order_id=str(uuid4()),
        root_event_id=event.root_event_id,
        event_id=event.event_id,
        quote_id=quote.quote_id,
        buyer_id=quote.buyer_id,
        accepted_qty_kg=accepted_qty,
        agreed_total_inr=agreed_total,
        validation_deadline=now + timedelta(minutes=cfg.sim_validation_window_mins),
        status=OrderStatus.ACCEPTED,
    )
    db.add(order)

    await _decrement_buyer_daily_demand(
        db,
        buyer_id=quote.buyer_id,
        commodity_id=event.commodity_id,
        accepted_qty_kg=accepted_qty,
    )

    # Reject all other pending quotes on this lot
    other_quotes = (
        await db.execute(
            select(BuyQuote)
            .where(
                BuyQuote.event_id == event_id,
                BuyQuote.quote_id != quote_id,
                BuyQuote.status == BuyQuoteStatus.PENDING,
            )
            .with_for_update()
        )
    ).scalars().all()
    for other in other_quotes:
        other.status = BuyQuoteStatus.REJECTED_EXPIRED

    event.remaining_qty_kg = event.remaining_qty_kg - accepted_qty
    child_event_id: str | None = None
    child_event: SellEvent | None = None

    if event.remaining_qty_kg > Decimal("0"):
        event.status = SellEventStatus.PARTIALLY_FILLED_EXPIRED
        child = await _spawn_child_event(
            db,
            parent_event=event,
            qty_kg=event.remaining_qty_kg,
            cfg=cfg,
            now=now,
        )
        child_event_id = child.event_id
        child_event = child
    else:
        event.status = SellEventStatus.FILLED

    await db.commit()
    await db.refresh(event)
    await db.refresh(order)

    await publish_event(
        TOPIC_ORDER_ACCEPTED,
        event.root_event_id,
        {
            "order_id": order.order_id,
            "event_id": order.event_id,
            "quote_id": order.quote_id,
            "buyer_id": order.buyer_id,
            "accepted_qty_kg": str(order.accepted_qty_kg),
            "agreed_total_inr": str(order.agreed_total_inr),
            "validation_deadline": order.validation_deadline.isoformat(),
        },
    )
    if child_event is not None:
        await db.refresh(child_event)
        await _emit_child_created_event(db, child_event, cfg)

    return AcceptSingleResponse(
        order=order,
        event=SellEventOut.model_validate(event),
        child_event_id=child_event_id,
    )


async def accept_bulk_quotes(
    db: AsyncSession,
    event_id: str,
    payload: AcceptBulkRequest,
) -> AcceptBulkResponse:
    """Atomically accept quotes in Price-Time Priority (net_price DESC, created_at ASC)."""
    cfg = await get_runtime_config(db)
    now = _utc_now()

    event = (
        await db.execute(
            select(SellEvent).where(SellEvent.event_id == event_id).with_for_update()
        )
    ).scalar_one_or_none()
    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Sell event '{event_id}' not found.",
        )

    if event.status != SellEventStatus.OPEN or now >= event.expires_at:
        await _raise_stale_lot_conflict(
            db,
            event,
            f"Sell event '{event_id}' is no longer OPEN (status={event.status.value}).",
        )

    all_pending = (
        await db.execute(
            select(BuyQuote)
            .where(
                BuyQuote.event_id == event_id,
                BuyQuote.status == BuyQuoteStatus.PENDING,
            )
            .with_for_update()
        )
    ).scalars().all()

    if payload.quote_ids is not None:
        target_ids = set(payload.quote_ids)
        selected_quotes = [q for q in all_pending if q.quote_id in target_ids]
        unselected_quotes = [q for q in all_pending if q.quote_id not in target_ids]
    else:
        selected_quotes = list(all_pending)
        unselected_quotes = []

    if not selected_quotes:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"No PENDING quotes available to accept on event '{event_id}'.",
        )

    if not event.allow_split and (
        (payload.quote_ids is not None and len(payload.quote_ids) > 1)
        or len(selected_quotes) > 1
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Split / multi-quote acceptance is not allowed for this lot (allow_split=false).",
        )

    # Price-Time Priority: highest net_price_per_kg first, earliest created_at FIFO tie-breaker
    selected_quotes.sort(
        key=lambda q: (-q.net_price_per_kg, q.created_at, q.quote_id)
    )

    accepted_orders: list[Order] = []
    skipped_quote_ids: list[str] = []
    validation_deadline = now + timedelta(minutes=cfg.sim_validation_window_mins)

    for quote in selected_quotes:
        if event.remaining_qty_kg <= Decimal("0"):
            quote.status = BuyQuoteStatus.REJECTED_EXPIRED
            continue

        if quote.offered_qty_kg <= event.remaining_qty_kg:
            accepted_qty = quote.offered_qty_kg
        elif quote.allow_partial_fill and event.remaining_qty_kg > Decimal("0"):
            accepted_qty = event.remaining_qty_kg
        else:
            quote.status = BuyQuoteStatus.SKIPPED_INSUFFICIENT_LOT
            skipped_quote_ids.append(quote.quote_id)
            continue

        agreed_total = _quantize_money(quote.net_price_per_kg * accepted_qty)
        quote.status = BuyQuoteStatus.ACCEPTED
        order = Order(
            order_id=str(uuid4()),
            root_event_id=event.root_event_id,
            event_id=event.event_id,
            quote_id=quote.quote_id,
            buyer_id=quote.buyer_id,
            accepted_qty_kg=accepted_qty,
            agreed_total_inr=agreed_total,
            validation_deadline=validation_deadline,
            status=OrderStatus.ACCEPTED,
        )
        db.add(order)
        accepted_orders.append(order)
        event.remaining_qty_kg = event.remaining_qty_kg - accepted_qty
        await _decrement_buyer_daily_demand(
            db,
            buyer_id=quote.buyer_id,
            commodity_id=event.commodity_id,
            accepted_qty_kg=accepted_qty,
        )

    child_event_id: str | None = None
    child_event: SellEvent | None = None
    if accepted_orders:
        for quote in unselected_quotes:
            quote.status = BuyQuoteStatus.REJECTED_EXPIRED

        if event.remaining_qty_kg > Decimal("0"):
            event.status = SellEventStatus.PARTIALLY_FILLED_EXPIRED
            child = await _spawn_child_event(
                db,
                parent_event=event,
                qty_kg=event.remaining_qty_kg,
                cfg=cfg,
                now=now,
            )
            child_event_id = child.event_id
            child_event = child
        else:
            event.status = SellEventStatus.FILLED

    await db.commit()
    await db.refresh(event)
    for order in accepted_orders:
        await db.refresh(order)

    for order in accepted_orders:
        await publish_event(
            TOPIC_ORDER_ACCEPTED,
            event.root_event_id,
            {
                "order_id": order.order_id,
                "event_id": order.event_id,
                "quote_id": order.quote_id,
                "buyer_id": order.buyer_id,
                "accepted_qty_kg": str(order.accepted_qty_kg),
                "agreed_total_inr": str(order.agreed_total_inr),
                "validation_deadline": order.validation_deadline.isoformat(),
            },
        )
    if child_event is not None:
        await db.refresh(child_event)
        await _emit_child_created_event(db, child_event, cfg)

    return AcceptBulkResponse(
        event=SellEventOut.model_validate(event),
        accepted_orders=accepted_orders,
        skipped_quote_ids=skipped_quote_ids,
        child_event_id=child_event_id,
    )


async def list_orders_by_root_event(
    db: AsyncSession,
    root_event_id: str,
) -> list[Order]:
    """Return all orders associated with a root_event_id."""
    rows = (
        await db.execute(
            select(Order)
            .where(Order.root_event_id == root_event_id)
            .order_by(Order.created_at.asc())
        )
    ).scalars().all()
    return list(rows)


async def renegotiate_order(
    db: AsyncSession,
    order_id: str,
    payload: OrderRenegotiateRequest,
) -> Order:
    """Renegotiate agreed total or grade/notes within the T-2m validation window."""
    now = _utc_now()
    order = (
        await db.execute(
            select(Order).where(Order.order_id == order_id).with_for_update()
        )
    ).scalar_one_or_none()
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order '{order_id}' not found.",
        )

    if order.status in {OrderStatus.CANCELLED, OrderStatus.CONFIRMED}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Order '{order_id}' cannot be renegotiated in status {order.status.value}.",
        )
    if now > order.validation_deadline:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Validation deadline passed for order '{order_id}'.",
        )

    if payload.agreed_total_inr is not None:
        order.agreed_total_inr = _quantize_money(payload.agreed_total_inr)

    note_parts: list[str] = []
    if payload.grade is not None:
        note_parts.append(f"Renegotiated grade: {payload.grade.value}")
    if payload.notes is not None:
        note_parts.append(payload.notes)
    if note_parts:
        order.notes = "; ".join(note_parts)

    order.status = OrderStatus.RENEGOTIATED_CONFIRMED
    await db.commit()
    await db.refresh(order)
    return order


async def withdraw_order(
    db: AsyncSession,
    order_id: str,
    payload: OrderWithdrawRequest,
) -> tuple[Order, str | None]:
    """Withdraw an order within validation_deadline and republish freed qty as child lot."""
    cfg = await get_runtime_config(db)
    now = _utc_now()

    order = (
        await db.execute(
            select(Order).where(Order.order_id == order_id).with_for_update()
        )
    ).scalar_one_or_none()
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order '{order_id}' not found.",
        )

    if order.status == OrderStatus.CANCELLED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Order '{order_id}' is already CANCELLED.",
        )
    if now > order.validation_deadline:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Validation deadline passed for order '{order_id}'.",
        )

    order.status = OrderStatus.CANCELLED
    if payload.reason:
        order.notes = f"Withdrawn: {payload.reason}"

    lineage = (
        await db.execute(
            select(SellEvent)
            .where(SellEvent.root_event_id == order.root_event_id)
            .with_for_update()
        )
    ).scalars().all()

    root_event = next((e for e in lineage if e.event_id == order.root_event_id), None)
    source_event = next((e for e in lineage if e.event_id == order.event_id), root_event)
    is_root_cancelled = any(e.status == SellEventStatus.CANCELLED for e in lineage)

    republished_child_id: str | None = None
    child_event: SellEvent | None = None
    if (
        source_event is not None
        and root_event is not None
        and not is_root_cancelled
        and now < max(root_event.expires_at, order.validation_deadline)
    ):
        child = await _spawn_child_event(
            db,
            parent_event=source_event,
            qty_kg=order.accepted_qty_kg,
            cfg=cfg,
            now=now,
        )
        republished_child_id = child.event_id
        child_event = child

    await db.commit()
    await db.refresh(order)

    await publish_event(
        TOPIC_ORDER_CANCELLED,
        order.root_event_id,
        {
            "order_id": order.order_id,
            "event_id": order.event_id,
            "buyer_id": order.buyer_id,
            "accepted_qty_kg": str(order.accepted_qty_kg),
            "reason": payload.reason or "WITHDRAWN",
            "republished_child_event_id": republished_child_id,
        },
    )
    if child_event is not None:
        await db.refresh(child_event)
        await _emit_child_created_event(db, child_event, cfg)

    return order, republished_child_id


async def cancel_root_sell_event(
    db: AsyncSession,
    root_event_id: str,
) -> CancelRootResponse:
    """Cancel an entire root_event_id family, terminating open child events & pending quotes."""
    events = (
        await db.execute(
            select(SellEvent)
            .where(SellEvent.root_event_id == root_event_id)
            .with_for_update()
        )
    ).scalars().all()
    if not events:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Root sell event '{root_event_id}' not found.",
        )

    event_ids = [e.event_id for e in events]
    cancelled_event_ids: list[str] = []
    for ev in events:
        if ev.status in {
            SellEventStatus.OPEN,
            SellEventStatus.FROZEN,
            SellEventStatus.PARTIALLY_FILLED_EXPIRED,
        }:
            ev.status = SellEventStatus.CANCELLED
            cancelled_event_ids.append(ev.event_id)

    pending_quotes = (
        await db.execute(
            select(BuyQuote)
            .where(
                BuyQuote.event_id.in_(event_ids),
                BuyQuote.status == BuyQuoteStatus.PENDING,
            )
            .with_for_update()
        )
    ).scalars().all()
    for quote in pending_quotes:
        quote.status = BuyQuoteStatus.REJECTED_EXPIRED

    await db.commit()
    await publish_event(
        TOPIC_ORDER_CANCELLED,
        root_event_id,
        {
            "root_event_id": root_event_id,
            "cancelled_event_ids": cancelled_event_ids,
            "rejected_quote_count": len(pending_quotes),
            "reason": "ROOT_CANCELLED",
        },
    )
    return CancelRootResponse(
        root_event_id=root_event_id,
        cancelled_event_ids=cancelled_event_ids,
        rejected_quote_count=len(pending_quotes),
    )
