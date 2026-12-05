"""Schemas for simulator configuration endpoints."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class SystemConfigItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    config_key: str
    config_value: str
    description: str | None = None
    updated_at: datetime


class SystemConfigListOut(BaseModel):
    items: list[SystemConfigItemOut]


class SystemConfigUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    config_value: Decimal | int | float
