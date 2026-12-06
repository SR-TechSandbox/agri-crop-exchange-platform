"""Schemas for sell events, discovery routing, and atomic acceptance."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.core.pii import NoPIIOptionalStr
from app.models.enums import CommodityCategory, CropGrade, SellEventStatus, SellMode
from app.schemas.orders import OrderOut
from app.schemas.pincodes import NearbyBuyerOut
from app.schemas.quotes import BuyQuoteOut


class SellEventCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    commodity_id: int
    grade: CropGrade
    quantity_kg: Decimal = Field(gt=0)
    pincode: str = Field(min_length=6, max_length=10)
    sell_mode: SellMode | None = None
    allow_split: bool = True
    max_radius_km: int | None = Field(default=None, gt=0)
    max_buyers: int | None = Field(default=None, gt=0)
    notes: NoPIIOptionalStr = None


class SellEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event_id: str
    root_event_id: str
    parent_event_id: str | None = None
    commodity_id: int
    grade: CropGrade
    sell_mode: SellMode
    original_qty_kg: Decimal
    remaining_qty_kg: Decimal
    pincode: str
    status: SellEventStatus
    version: int
    max_radius_km: int | None = None
    max_buyers: int | None = None
    allow_split: bool = True
    notes: str | None = None
    freeze_at: datetime
    expires_at: datetime
    created_at: datetime


class SellEventListItemOut(BaseModel):
    event_id: str
    root_event_id: str
    parent_event_id: str | None = None
    commodity_id: int
    commodity_name: str
    category: CommodityCategory
    grade: CropGrade
    sell_mode: SellMode
    quantity_kg: Decimal
    original_qty_kg: Decimal
    remaining_qty_kg: Decimal
    pincode: str
    district: str
    status: SellEventStatus
    quote_count: int
    allow_split: bool = True
    notes: str | None = None
    freeze_at: datetime
    expires_at: datetime
    created_at: datetime


class SellEventPublishResponse(BaseModel):
    event: SellEventOut
    matched_buyers: list[NearbyBuyerOut]
    radius_fallback_applied: bool = False


class SellEventDetailResponse(BaseModel):
    event: SellEventOut
    lineage: list[SellEventOut]
    child_events: list[SellEventOut]
    quotes: list[BuyQuoteOut]


class AcceptBulkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quote_ids: list[str] | None = None


class AcceptSingleResponse(BaseModel):
    order: OrderOut
    event: SellEventOut
    child_event_id: str | None = None


class AcceptBulkResponse(BaseModel):
    event: SellEventOut
    accepted_orders: list[OrderOut]
    skipped_quote_ids: list[str]
    child_event_id: str | None = None


class CancelRootResponse(BaseModel):
    root_event_id: str
    cancelled_event_ids: list[str]
    rejected_quote_count: int
