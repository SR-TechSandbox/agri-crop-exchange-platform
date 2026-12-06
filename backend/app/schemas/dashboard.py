"""Schemas for Exchange Analytics Dashboard endpoints."""

from decimal import Decimal

from pydantic import BaseModel

from app.models.enums import BuyerType, CommodityCategory


class SellModeSplitOut(BaseModel):
    single_count: int
    single_pct: Decimal
    distributed_count: int
    distributed_pct: Decimal


class DashboardSummaryOut(BaseModel):
    total_orders_handled: int
    total_trade_value_inr: Decimal
    total_volume_tonnes: Decimal
    active_open_lots: int
    avg_time_to_fill_secs: float
    single_vs_distributed_split: SellModeSplitOut


class CategoryAnalyticsItemOut(BaseModel):
    category: CommodityCategory
    order_count: int
    volume_tonnes: Decimal
    total_value_inr: Decimal


class DashboardByCategoryOut(BaseModel):
    items: list[CategoryAnalyticsItemOut]


class BuyerGroupAnalyticsItemOut(BaseModel):
    buyer_type: BuyerType
    order_count: int
    volume_tonnes: Decimal
    total_value_inr: Decimal
    share_pct: Decimal


class DashboardByBuyerGroupOut(BaseModel):
    items: list[BuyerGroupAnalyticsItemOut]
