"""Core marketplace trading models: sell events, buy quotes, and orders."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import (
    BuyQuoteStatus,
    CropGrade,
    OrderStatus,
    SellEventStatus,
    SellMode,
)


def _enum_values(enum_cls: type) -> list[str]:
    return [member.value for member in enum_cls]


class SellEvent(Base):
    """Farmer crop sell lot (root or child split lot) with optimistic locking."""

    __tablename__ = "sell_events"

    event_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    root_event_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    parent_event_id: Mapped[str | None] = mapped_column(
        ForeignKey("sell_events.event_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    commodity_id: Mapped[int] = mapped_column(
        ForeignKey("commodities.id"), nullable=False, index=True
    )
    grade: Mapped[CropGrade] = mapped_column(
        SAEnum(CropGrade, name="grade_enum", values_callable=_enum_values),
        nullable=False,
    )
    sell_mode: Mapped[SellMode] = mapped_column(
        SAEnum(SellMode, name="sell_mode_enum", values_callable=_enum_values),
        nullable=False,
    )
    original_qty_kg: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    remaining_qty_kg: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    pincode: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    status: Mapped[SellEventStatus] = mapped_column(
        SAEnum(
            SellEventStatus,
            name="sell_event_status_enum",
            values_callable=_enum_values,
        ),
        nullable=False,
        default=SellEventStatus.OPEN,
        server_default=SellEventStatus.OPEN.value,
        index=True,
    )
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    max_radius_km: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_buyers: Mapped[int | None] = mapped_column(Integer, nullable=True)
    allow_split: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true"), default=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    freeze_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __mapper_args__ = {"version_id_col": version}

    commodity: Mapped["Commodity"] = relationship(back_populates="sell_events")
    parent_event: Mapped["SellEvent | None"] = relationship(
        remote_side=[event_id], back_populates="child_events"
    )
    child_events: Mapped[list["SellEvent"]] = relationship(
        back_populates="parent_event"
    )
    buy_quotes: Mapped[list["BuyQuote"]] = relationship(
        back_populates="sell_event", cascade="all, delete-orphan"
    )
    orders: Mapped[list["Order"]] = relationship(back_populates="sell_event")


class BuyQuote(Base):
    """Buyer bid/quote submitted against a sell event."""

    __tablename__ = "buy_quotes"

    quote_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    event_id: Mapped[str] = mapped_column(
        ForeignKey("sell_events.event_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    buyer_id: Mapped[int] = mapped_column(
        ForeignKey("buyers.id"), nullable=False, index=True
    )
    offered_qty_kg: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    gross_price_per_kg: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    logistics_cost_inr: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    net_price_per_kg: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    is_surplus_quote: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    allow_partial_fill: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    status: Mapped[BuyQuoteStatus] = mapped_column(
        SAEnum(
            BuyQuoteStatus,
            name="buy_quote_status_enum",
            values_callable=_enum_values,
        ),
        nullable=False,
        default=BuyQuoteStatus.PENDING,
        server_default=BuyQuoteStatus.PENDING.value,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    sell_event: Mapped["SellEvent"] = relationship(back_populates="buy_quotes")
    buyer: Mapped["Buyer"] = relationship(back_populates="buy_quotes")
    order: Mapped["Order | None"] = relationship(back_populates="quote", uselist=False)


class Order(Base):
    """Confirmed or pending-validation trade order resulting from an accepted quote."""

    __tablename__ = "orders"

    order_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    root_event_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    event_id: Mapped[str] = mapped_column(
        ForeignKey("sell_events.event_id"), nullable=False, index=True
    )
    quote_id: Mapped[str] = mapped_column(
        ForeignKey("buy_quotes.quote_id"), nullable=False, unique=True
    )
    buyer_id: Mapped[int] = mapped_column(
        ForeignKey("buyers.id"), nullable=False, index=True
    )
    accepted_qty_kg: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    agreed_total_inr: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    validation_deadline: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    status: Mapped[OrderStatus] = mapped_column(
        SAEnum(OrderStatus, name="order_status_enum", values_callable=_enum_values),
        nullable=False,
        default=OrderStatus.ACCEPTED,
        server_default=OrderStatus.ACCEPTED.value,
        index=True,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    sell_event: Mapped["SellEvent"] = relationship(back_populates="orders")
    quote: Mapped["BuyQuote"] = relationship(back_populates="order")
    buyer: Mapped["Buyer"] = relationship(back_populates="orders")
