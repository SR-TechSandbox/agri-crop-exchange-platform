"""Schemas for buyer quotes, logistics breakdowns, and APMC benchmarks."""

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import BuyQuoteStatus, BuyerType

BENCHMARK_DISCLAIMER = (
    "Market benchmark reflects unsegregated APMC modal prices; "
    "your Grade A/B/C quality may command a different price."
)


class BuyQuoteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    buyer_id: int
    offered_qty_kg: Decimal = Field(gt=0)
    gross_price_per_kg: Decimal = Field(gt=0)
    logistics_cost_inr: Decimal = Field(ge=0)
    is_surplus_quote: bool = False
    allow_partial_fill: bool = False


class BuyQuoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    quote_id: str
    event_id: str
    buyer_id: int
    offered_qty_kg: Decimal
    gross_price_per_kg: Decimal
    logistics_cost_inr: Decimal
    net_price_per_kg: Decimal
    is_surplus_quote: bool
    allow_partial_fill: bool
    status: BuyQuoteStatus
    created_at: datetime


class LogisticsBreakdownOut(BaseModel):
    distance_km: float
    handling_cost_inr: Decimal
    transport_cost_inr: Decimal
    total_logistics_inr: Decimal
    gross_total_inr: Decimal
    logistics_deduction_inr: Decimal | None = None
    net_payable_to_farmer_inr: Decimal | None = None
    indicative_net_realization_inr: Decimal | None = None
    net_realization_pct: Decimal | None = None


class DailyBenchmarkPointOut(BaseModel):
    trade_date: date
    modal_price_per_kg: Decimal


class ApmcBenchmarkOut(BaseModel):
    apmc_market_id: str | None = None
    apmc_name: str | None = None
    last_7_days: list[DailyBenchmarkPointOut] = []
    latest_modal_price_per_kg: Decimal | None = None
    yod_change_pct: Decimal | None = None
    trend_direction: str = "FLAT"
    grade_segregation_available: bool = False
    disclaimer: str = BENCHMARK_DISCLAIMER


class EnrichedBuyQuoteOut(BuyQuoteOut):
    buyer_name: str
    buyer_type: BuyerType
    handling_cost_inr: Decimal
    transport_cost_inr: Decimal
    total_logistics_inr: Decimal
    gross_total_inr: Decimal
    logistics_deduction_inr: Decimal | None = None
    net_payable_to_farmer_inr: Decimal | None = None
    indicative_net_realization_inr: Decimal | None = None
    net_realization_pct: Decimal | None = None
    logistics_breakdown: LogisticsBreakdownOut
    apmc_benchmark: ApmcBenchmarkOut
