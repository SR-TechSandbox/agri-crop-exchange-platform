"""Schemas for pincode lookup and nearby buyer discovery."""

from pydantic import BaseModel, ConfigDict

from app.models.enums import BuyerType


class NearbyBuyerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    buyer_id: int
    name: str
    buyer_type: BuyerType
    market_id: str | None = None
    pincode: str | None = None
    district: str
    latitude: float
    longitude: float
    distance_km: float


class NearbyBuyersResponse(BaseModel):
    pincode: str
    office_name: str
    district: str
    latitude: float
    longitude: float
    apmc_enam_buyers: list[NearbyBuyerOut]
    local_ondc_buyers: list[NearbyBuyerOut]
    radius_fallback_applied: bool = False
