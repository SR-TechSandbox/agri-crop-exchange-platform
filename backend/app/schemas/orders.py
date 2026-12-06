"""Schemas for orders, renegotiation, and withdrawal."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.pii import NoPIIOptionalStr
from app.models.enums import BuyerType, CommodityCategory, CropGrade, OrderStatus


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    order_id: str
    root_event_id: str
    event_id: str
    quote_id: str
    buyer_id: int
    accepted_qty_kg: Decimal
    agreed_total_inr: Decimal
    validation_deadline: datetime
    status: OrderStatus
    notes: str | None = None
    created_at: datetime


class EnrichedOrderOut(OrderOut):
    commodity_id: int
    commodity_name: str
    category: CommodityCategory
    grade: CropGrade
    pincode: str
    district: str
    buyer_name: str
    buyer_type: BuyerType
    gross_price_per_kg: Decimal
    logistics_cost_inr: Decimal
    pickup_date: str


class OrderRenegotiateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agreed_total_inr: Decimal | None = Field(default=None, gt=0)
    grade: CropGrade | None = None
    notes: NoPIIOptionalStr = None

    @model_validator(mode="after")
    def require_at_least_one_change(self) -> "OrderRenegotiateRequest":
        if self.agreed_total_inr is None and self.grade is None and self.notes is None:
            raise ValueError(
                "At least one of agreed_total_inr, grade, or notes must be provided."
            )
        return self


class OrderWithdrawRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: NoPIIOptionalStr = None


class OrderWithdrawResponse(BaseModel):
    order: OrderOut
    republished_child_event_id: str | None = None
