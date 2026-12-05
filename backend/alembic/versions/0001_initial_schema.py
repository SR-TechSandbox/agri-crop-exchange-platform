"""Initial CropXchange Phase 1 schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-05
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

commodity_category_enum = sa.Enum(
    "Vegetables",
    "Fruits",
    "Grains/Millets",
    "Pulses",
    "Spices",
    "Oilseeds",
    "Plantation/Flowers",
    "Other",
    name="commodity_category_enum",
)

buyer_type_enum = sa.Enum(
    "APMC",
    "ENAM",
    "ONDC_SELLER_APP",
    "LOCAL_VENDOR",
    name="buyer_type_enum",
)

grade_enum = sa.Enum("A", "B", "C", name="grade_enum")

sell_mode_enum = sa.Enum("SINGLE", "DISTRIBUTED", name="sell_mode_enum")

sell_event_status_enum = sa.Enum(
    "OPEN",
    "FROZEN",
    "PARTIALLY_FILLED_EXPIRED",
    "FILLED",
    "EXPIRED",
    "CANCELLED",
    name="sell_event_status_enum",
)

buy_quote_status_enum = sa.Enum(
    "PENDING",
    "ACCEPTED",
    "REJECTED_EXPIRED",
    "SKIPPED_INSUFFICIENT_LOT",
    name="buy_quote_status_enum",
)

order_status_enum = sa.Enum(
    "ACCEPTED",
    "RENEGOTIATED_CONFIRMED",
    "CONFIRMED",
    "CANCELLED",
    name="order_status_enum",
)


def upgrade() -> None:
    op.create_table(
        "commodities",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("category", commodity_category_enum, nullable=False),
        sa.Column("ondc_code", sa.String(length=64), nullable=True),
        sa.Column("default_unit", sa.String(length=16), server_default="kg", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_index(op.f("ix_commodities_name"), "commodities", ["name"], unique=True)
    op.create_index(op.f("ix_commodities_category"), "commodities", ["category"], unique=False)

    op.create_table(
        "pincodes",
        sa.Column("pincode", sa.String(length=10), nullable=False),
        sa.Column("office_name", sa.String(length=150), nullable=False),
        sa.Column("district", sa.String(length=100), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("pincode"),
    )
    op.create_index(op.f("ix_pincodes_district"), "pincodes", ["district"], unique=False)

    op.create_table(
        "buyers",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("buyer_type", buyer_type_enum, nullable=False),
        sa.Column("market_id", sa.String(length=64), nullable=True),
        sa.Column("pincode", sa.String(length=10), nullable=True),
        sa.Column("district", sa.String(length=100), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_buyers_buyer_type"), "buyers", ["buyer_type"], unique=False)
    op.create_index(op.f("ix_buyers_market_id"), "buyers", ["market_id"], unique=False)
    op.create_index(op.f("ix_buyers_pincode"), "buyers", ["pincode"], unique=False)
    op.create_index(op.f("ix_buyers_district"), "buyers", ["district"], unique=False)

    op.create_table(
        "market_price_cache",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("apmc_market_id", sa.String(length=64), nullable=False),
        sa.Column("commodity_name", sa.String(length=120), nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("min_price", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("max_price", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("modal_price", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("yod_change_pct", sa.Numeric(precision=6, scale=2), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "apmc_market_id",
            "commodity_name",
            "trade_date",
            name="uq_market_price_cache_key",
        ),
    )
    op.create_index(
        op.f("ix_market_price_cache_apmc_market_id"),
        "market_price_cache",
        ["apmc_market_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_market_price_cache_commodity_name"),
        "market_price_cache",
        ["commodity_name"],
        unique=False,
    )
    op.create_index(
        op.f("ix_market_price_cache_trade_date"),
        "market_price_cache",
        ["trade_date"],
        unique=False,
    )

    op.create_table(
        "system_config",
        sa.Column("config_key", sa.String(length=100), nullable=False),
        sa.Column("config_value", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("config_key"),
    )

    op.create_table(
        "buyer_daily_demand",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("buyer_id", sa.Integer(), nullable=False),
        sa.Column("commodity_id", sa.Integer(), nullable=False),
        sa.Column("demand_date", sa.Date(), nullable=False),
        sa.Column("target_qty_kg", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("remaining_qty_kg", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["commodity_id"], ["commodities.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "buyer_id",
            "commodity_id",
            "demand_date",
            name="uq_buyer_commodity_demand_date",
        ),
    )
    op.create_index(
        op.f("ix_buyer_daily_demand_buyer_id"),
        "buyer_daily_demand",
        ["buyer_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_buyer_daily_demand_commodity_id"),
        "buyer_daily_demand",
        ["commodity_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_buyer_daily_demand_demand_date"),
        "buyer_daily_demand",
        ["demand_date"],
        unique=False,
    )

    op.create_table(
        "sell_events",
        sa.Column("event_id", sa.String(length=32), nullable=False),
        sa.Column("root_event_id", sa.String(length=32), nullable=False),
        sa.Column("parent_event_id", sa.String(length=32), nullable=True),
        sa.Column("commodity_id", sa.Integer(), nullable=False),
        sa.Column("grade", grade_enum, nullable=False),
        sa.Column("sell_mode", sell_mode_enum, nullable=False),
        sa.Column("original_qty_kg", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("remaining_qty_kg", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("pincode", sa.String(length=10), nullable=False),
        sa.Column(
            "status",
            sell_event_status_enum,
            server_default="OPEN",
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("freeze_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["commodity_id"], ["commodities.id"]),
        sa.ForeignKeyConstraint(
            ["parent_event_id"], ["sell_events.event_id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("event_id"),
    )
    op.create_index(
        op.f("ix_sell_events_root_event_id"), "sell_events", ["root_event_id"], unique=False
    )
    op.create_index(
        op.f("ix_sell_events_parent_event_id"),
        "sell_events",
        ["parent_event_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_sell_events_commodity_id"), "sell_events", ["commodity_id"], unique=False
    )
    op.create_index(op.f("ix_sell_events_pincode"), "sell_events", ["pincode"], unique=False)
    op.create_index(op.f("ix_sell_events_status"), "sell_events", ["status"], unique=False)

    op.create_table(
        "buy_quotes",
        sa.Column("quote_id", sa.String(length=36), nullable=False),
        sa.Column("event_id", sa.String(length=32), nullable=False),
        sa.Column("buyer_id", sa.Integer(), nullable=False),
        sa.Column("offered_qty_kg", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("gross_price_per_kg", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("logistics_cost_inr", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("net_price_per_kg", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column(
            "is_surplus_quote",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "allow_partial_fill",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "status",
            buy_quote_status_enum,
            server_default="PENDING",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
        sa.ForeignKeyConstraint(["event_id"], ["sell_events.event_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("quote_id"),
    )
    op.create_index(op.f("ix_buy_quotes_event_id"), "buy_quotes", ["event_id"], unique=False)
    op.create_index(op.f("ix_buy_quotes_buyer_id"), "buy_quotes", ["buyer_id"], unique=False)
    op.create_index(op.f("ix_buy_quotes_status"), "buy_quotes", ["status"], unique=False)

    op.create_table(
        "orders",
        sa.Column("order_id", sa.String(length=36), nullable=False),
        sa.Column("root_event_id", sa.String(length=32), nullable=False),
        sa.Column("event_id", sa.String(length=32), nullable=False),
        sa.Column("quote_id", sa.String(length=36), nullable=False),
        sa.Column("buyer_id", sa.Integer(), nullable=False),
        sa.Column("accepted_qty_kg", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("agreed_total_inr", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("validation_deadline", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "status",
            order_status_enum,
            server_default="ACCEPTED",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["buyer_id"], ["buyers.id"]),
        sa.ForeignKeyConstraint(["event_id"], ["sell_events.event_id"]),
        sa.ForeignKeyConstraint(["quote_id"], ["buy_quotes.quote_id"]),
        sa.PrimaryKeyConstraint("order_id"),
        sa.UniqueConstraint("quote_id"),
    )
    op.create_index(
        op.f("ix_orders_root_event_id"), "orders", ["root_event_id"], unique=False
    )
    op.create_index(op.f("ix_orders_event_id"), "orders", ["event_id"], unique=False)
    op.create_index(op.f("ix_orders_buyer_id"), "orders", ["buyer_id"], unique=False)
    op.create_index(op.f("ix_orders_status"), "orders", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_orders_status"), table_name="orders")
    op.drop_index(op.f("ix_orders_buyer_id"), table_name="orders")
    op.drop_index(op.f("ix_orders_event_id"), table_name="orders")
    op.drop_index(op.f("ix_orders_root_event_id"), table_name="orders")
    op.drop_table("orders")

    op.drop_index(op.f("ix_buy_quotes_status"), table_name="buy_quotes")
    op.drop_index(op.f("ix_buy_quotes_buyer_id"), table_name="buy_quotes")
    op.drop_index(op.f("ix_buy_quotes_event_id"), table_name="buy_quotes")
    op.drop_table("buy_quotes")

    op.drop_index(op.f("ix_sell_events_status"), table_name="sell_events")
    op.drop_index(op.f("ix_sell_events_pincode"), table_name="sell_events")
    op.drop_index(op.f("ix_sell_events_commodity_id"), table_name="sell_events")
    op.drop_index(op.f("ix_sell_events_parent_event_id"), table_name="sell_events")
    op.drop_index(op.f("ix_sell_events_root_event_id"), table_name="sell_events")
    op.drop_table("sell_events")

    op.drop_index(
        op.f("ix_buyer_daily_demand_demand_date"), table_name="buyer_daily_demand"
    )
    op.drop_index(
        op.f("ix_buyer_daily_demand_commodity_id"), table_name="buyer_daily_demand"
    )
    op.drop_index(op.f("ix_buyer_daily_demand_buyer_id"), table_name="buyer_daily_demand")
    op.drop_table("buyer_daily_demand")

    op.drop_table("system_config")

    op.drop_index(
        op.f("ix_market_price_cache_trade_date"), table_name="market_price_cache"
    )
    op.drop_index(
        op.f("ix_market_price_cache_commodity_name"), table_name="market_price_cache"
    )
    op.drop_index(
        op.f("ix_market_price_cache_apmc_market_id"), table_name="market_price_cache"
    )
    op.drop_table("market_price_cache")

    op.drop_index(op.f("ix_buyers_district"), table_name="buyers")
    op.drop_index(op.f("ix_buyers_pincode"), table_name="buyers")
    op.drop_index(op.f("ix_buyers_market_id"), table_name="buyers")
    op.drop_index(op.f("ix_buyers_buyer_type"), table_name="buyers")
    op.drop_table("buyers")

    op.drop_index(op.f("ix_pincodes_district"), table_name="pincodes")
    op.drop_table("pincodes")

    op.drop_index(op.f("ix_commodities_category"), table_name="commodities")
    op.drop_index(op.f("ix_commodities_name"), table_name="commodities")
    op.drop_table("commodities")

    bind = op.get_bind()
    order_status_enum.drop(bind, checkfirst=True)
    buy_quote_status_enum.drop(bind, checkfirst=True)
    sell_event_status_enum.drop(bind, checkfirst=True)
    sell_mode_enum.drop(bind, checkfirst=True)
    grade_enum.drop(bind, checkfirst=True)
    buyer_type_enum.drop(bind, checkfirst=True)
    commodity_category_enum.drop(bind, checkfirst=True)
