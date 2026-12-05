"""Runtime system configuration loader."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SystemConfig


@dataclass(frozen=True)
class RuntimeConfig:
    min_intra_town_distance_km: float = 5.0
    sim_publish_window_mins: int = 10
    sim_freeze_window_mins: int = 5
    sim_validation_window_mins: int = 2
    single_sell_threshold_kg: Decimal = Decimal("1000")
    default_apmc_radius_km: int = 100
    default_apmc_max_buyers: int = 5
    default_local_radius_km: int = 25
    default_local_max_buyers: int = 10
    logistics_base_handling_per_quintal: Decimal = Decimal("50")
    logistics_rate_per_km_per_tonne: Decimal = Decimal("12")
    surplus_discount_min_pct: Decimal = Decimal("5")
    surplus_discount_max_pct: Decimal = Decimal("10")


async def get_runtime_config(db: AsyncSession) -> RuntimeConfig:
    """Fetch runtime parameters from system_config with safe defaults."""
    rows = (await db.execute(select(SystemConfig))).scalars().all()
    cfg = {row.config_key: row.config_value for row in rows}

    return RuntimeConfig(
        min_intra_town_distance_km=float(
            cfg.get("min_intra_town_distance_km", "5")
        ),
        sim_publish_window_mins=int(cfg.get("sim_publish_window_mins", "10")),
        sim_freeze_window_mins=int(cfg.get("sim_freeze_window_mins", "5")),
        sim_validation_window_mins=int(
            cfg.get("sim_validation_window_mins", "2")
        ),
        single_sell_threshold_kg=Decimal(
            cfg.get("single_sell_threshold_kg", "1000")
        ),
        default_apmc_radius_km=int(cfg.get("default_apmc_radius_km", "100")),
        default_apmc_max_buyers=int(cfg.get("default_apmc_max_buyers", "5")),
        default_local_radius_km=int(cfg.get("default_local_radius_km", "25")),
        default_local_max_buyers=int(cfg.get("default_local_max_buyers", "10")),
        logistics_base_handling_per_quintal=Decimal(
            cfg.get("logistics_base_handling_per_quintal", "50")
        ),
        logistics_rate_per_km_per_tonne=Decimal(
            cfg.get("logistics_rate_per_km_per_tonne", "12")
        ),
        surplus_discount_min_pct=Decimal(
            cfg.get("surplus_discount_min_pct", "5")
        ),
        surplus_discount_max_pct=Decimal(
            cfg.get("surplus_discount_max_pct", "10")
        ),
    )
