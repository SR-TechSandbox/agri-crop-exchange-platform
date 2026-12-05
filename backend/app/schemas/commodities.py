"""Schemas for commodities endpoints."""

from pydantic import BaseModel, ConfigDict

from app.models.enums import CommodityCategory


class CommodityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    category: CommodityCategory
    ondc_code: str | None = None
    default_unit: str
    is_active: bool


class CommodityListResponse(BaseModel):
    total: int
    items: list[CommodityOut]
