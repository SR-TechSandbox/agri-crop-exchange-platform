"""Live simulator configuration endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import secrets

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_async_db
from app.models import SystemConfig
from app.schemas.config import (
    SystemConfigItemOut,
    SystemConfigListOut,
    SystemConfigUpdateRequest,
)

router = APIRouter(prefix="/config", tags=["config"])

# (min_val, max_val, is_integer)
CONFIG_BOUNDS: dict[str, tuple[Decimal, Decimal, bool]] = {
    "logistics_base_handling_per_quintal": (Decimal("0"), Decimal("5000"), False),
    "logistics_rate_per_km_per_tonne": (Decimal("0"), Decimal("1000"), False),
    "min_intra_town_distance_km": (Decimal("1"), Decimal("50"), False),
    "sim_publish_window_mins": (Decimal("1"), Decimal("1440"), True),
    "sim_freeze_window_mins": (Decimal("1"), Decimal("720"), True),
    "sim_validation_window_mins": (Decimal("1"), Decimal("120"), True),
    "surplus_discount_min_pct": (Decimal("0"), Decimal("50"), False),
    "surplus_discount_max_pct": (Decimal("0"), Decimal("80"), False),
    "single_sell_threshold_kg": (Decimal("1"), Decimal("100000"), False),
    "default_apmc_radius_km": (Decimal("1"), Decimal("1000"), True),
    "default_apmc_max_buyers": (Decimal("1"), Decimal("100"), True),
    "default_local_radius_km": (Decimal("1"), Decimal("500"), True),
    "default_local_max_buyers": (Decimal("1"), Decimal("100"), True),
}


@router.get("", response_model=SystemConfigListOut)
async def list_system_config(
    db: AsyncSession = Depends(get_async_db),
) -> SystemConfigListOut:
    """Return all simulator configuration keys and current values."""
    rows = (
        await db.execute(select(SystemConfig).order_by(SystemConfig.config_key.asc()))
    ).scalars().all()
    return SystemConfigListOut(
        items=[SystemConfigItemOut.model_validate(r) for r in rows]
    )


def require_admin_key(
    x_admin_key: str | None = Header(default=None, alias="X-Admin-Key"),
) -> None:
    """Reject config mutations unless X-Admin-Key matches configured ADMIN_API_KEY."""
    expected = (settings.ADMIN_API_KEY or "").strip()
    if not expected or not x_admin_key or not secrets.compare_digest(x_admin_key, expected):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Configuration is read-only; valid X-Admin-Key header required.",
        )


@router.patch(
    "/{config_key}",
    response_model=SystemConfigItemOut,
    dependencies=[Depends(require_admin_key)],
)
async def update_system_config(
    config_key: str,
    payload: SystemConfigUpdateRequest,
    db: AsyncSession = Depends(get_async_db),
) -> SystemConfigItemOut:
    """Update a numeric simulator parameter with bounds validation."""
    row = await db.get(SystemConfig, config_key)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"System config key '{config_key}' not found.",
        )

    numeric_val = Decimal(str(payload.config_value))
    bounds = CONFIG_BOUNDS.get(config_key)
    if bounds is not None:
        min_val, max_val, is_int = bounds
        if numeric_val < min_val or numeric_val > max_val:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Value {numeric_val} for '{config_key}' must be between "
                    f"{min_val} and {max_val}."
                ),
            )
        if is_int and numeric_val != numeric_val.to_integral_value():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Value for '{config_key}' must be an integer.",
            )
        formatted = (
            str(int(numeric_val))
            if is_int or numeric_val == numeric_val.to_integral_value()
            else str(numeric_val.normalize())
        )
    else:
        formatted = str(numeric_val)

    row.config_value = formatted
    row.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(row)
    return SystemConfigItemOut.model_validate(row)
