"""Reference data, buyer directory, market cache, and system configuration models."""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum as SAEnum,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import BuyerType, CommodityCategory


def _enum_values(enum_cls: type) -> list[str]:
    return [member.value for member in enum_cls]


class Commodity(Base):
    """Supported agricultural commodities."""

    __tablename__ = "commodities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    category: Mapped[CommodityCategory] = mapped_column(
        SAEnum(
            CommodityCategory,
            name="commodity_category_enum",
            values_callable=_enum_values,
        ),
        nullable=False,
        index=True,
    )
    ondc_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    default_unit: Mapped[str] = mapped_column(
        String(16), nullable=False, default="kg", server_default="kg"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )

    daily_demands: Mapped[list["BuyerDailyDemand"]] = relationship(
        back_populates="commodity"
    )
    sell_events: Mapped[list["SellEvent"]] = relationship(back_populates="commodity")


class Pincode(Base):
    """Karnataka postal codes with office metadata and WGS84 coordinates."""

    __tablename__ = "pincodes"

    pincode: Mapped[str] = mapped_column(String(10), primary_key=True)
    office_name: Mapped[str] = mapped_column(String(150), nullable=False)
    district: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)


class Buyer(Base):
    """Simulated market buyers (APMC, eNAM, ONDC Seller Apps, Local Vendors)."""

    __tablename__ = "buyers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    buyer_type: Mapped[BuyerType] = mapped_column(
        SAEnum(BuyerType, name="buyer_type_enum", values_callable=_enum_values),
        nullable=False,
        index=True,
    )
    market_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    pincode: Mapped[str | None] = mapped_column(String(10), nullable=True, index=True)
    district: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )

    daily_demands: Mapped[list["BuyerDailyDemand"]] = relationship(
        back_populates="buyer", cascade="all, delete-orphan"
    )
    buy_quotes: Mapped[list["BuyQuote"]] = relationship(back_populates="buyer")
    orders: Mapped[list["Order"]] = relationship(back_populates="buyer")


class BuyerDailyDemand(Base):
    """Daily simulated buyer procurement targets and remaining capacity."""

    __tablename__ = "buyer_daily_demand"
    __table_args__ = (
        UniqueConstraint(
            "buyer_id",
            "commodity_id",
            "demand_date",
            name="uq_buyer_commodity_demand_date",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    buyer_id: Mapped[int] = mapped_column(
        ForeignKey("buyers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    commodity_id: Mapped[int] = mapped_column(
        ForeignKey("commodities.id", ondelete="CASCADE"), nullable=False, index=True
    )
    demand_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    target_qty_kg: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    remaining_qty_kg: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    buyer: Mapped["Buyer"] = relationship(back_populates="daily_demands")
    commodity: Mapped["Commodity"] = relationship(back_populates="daily_demands")


class MarketPriceCache(Base):
    """Cached APMC modal/min/max prices and YoY/DoD movement."""

    __tablename__ = "market_price_cache"
    __table_args__ = (
        UniqueConstraint(
            "apmc_market_id",
            "commodity_name",
            "trade_date",
            name="uq_market_price_cache_key",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    apmc_market_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    commodity_name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    min_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    max_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    modal_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    yod_change_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)


class SystemConfig(Base):
    """Runtime key-value parameters for logistics, timing windows, and thresholds."""

    __tablename__ = "system_config"

    config_key: Mapped[str] = mapped_column(String(100), primary_key=True)
    config_value: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
