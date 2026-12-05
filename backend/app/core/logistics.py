"""Centralized logistics cost and net realization calculator."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from app.core.geo import haversine_km
from app.models.enums import SellMode


def _q2(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class LogisticsBreakdown:
    """Itemized logistics and farmer realization breakdown for a quote."""

    distance_km: float
    handling_cost_inr: Decimal
    transport_cost_inr: Decimal
    total_logistics_inr: Decimal
    gross_total_inr: Decimal
    logistics_deduction_inr: Decimal | None = None
    net_payable_to_farmer_inr: Decimal | None = None
    indicative_net_realization_inr: Decimal | None = None
    net_realization_pct: Decimal | None = None


def calculate_logistics_cost(
    *,
    distance_km: float,
    qty_kg: Decimal,
    base_handling_per_quintal: Decimal,
    rate_per_km_per_tonne: Decimal,
    min_intra_town_distance_km: float = 5.0,
) -> tuple[float, Decimal, Decimal, Decimal]:
    """Compute effective distance, handling, transport, and total logistics INR."""
    effective_distance = round(max(float(distance_km), float(min_intra_town_distance_km)), 2)
    handling = _q2(base_handling_per_quintal * (qty_kg / Decimal("100")))
    transport = _q2(
        Decimal(str(effective_distance))
        * rate_per_km_per_tonne
        * (qty_kg / Decimal("1000"))
    )
    total = _q2(handling + transport)
    return effective_distance, handling, transport, total


def calculate_quote_realization(
    *,
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    qty_kg: Decimal,
    gross_price_per_kg: Decimal,
    sell_mode: SellMode,
    base_handling_per_quintal: Decimal,
    rate_per_km_per_tonne: Decimal,
    min_intra_town_distance_km: float = 5.0,
) -> LogisticsBreakdown:
    """Calculate itemized logistics and sell-mode-specific farmer net realization."""
    raw_or_floored_dist = haversine_km(
        lat1,
        lon1,
        lat2,
        lon2,
        min_distance_km=min_intra_town_distance_km,
    )
    effective_dist, handling, transport, total_logistics = calculate_logistics_cost(
        distance_km=raw_or_floored_dist,
        qty_kg=qty_kg,
        base_handling_per_quintal=base_handling_per_quintal,
        rate_per_km_per_tonne=rate_per_km_per_tonne,
        min_intra_town_distance_km=min_intra_town_distance_km,
    )
    gross_total = _q2(gross_price_per_kg * qty_kg)

    if sell_mode == SellMode.DISTRIBUTED:
        net_payable = _q2(gross_total - total_logistics)
        return LogisticsBreakdown(
            distance_km=effective_dist,
            handling_cost_inr=handling,
            transport_cost_inr=transport,
            total_logistics_inr=total_logistics,
            gross_total_inr=gross_total,
            logistics_deduction_inr=total_logistics,
            net_payable_to_farmer_inr=net_payable,
            indicative_net_realization_inr=None,
            net_realization_pct=None,
        )

    indicative_net = _q2(gross_total - total_logistics)
    net_pct = (
        _q2((indicative_net / gross_total) * Decimal("100"))
        if gross_total > Decimal("0")
        else Decimal("0.00")
    )
    return LogisticsBreakdown(
        distance_km=effective_dist,
        handling_cost_inr=handling,
        transport_cost_inr=transport,
        total_logistics_inr=total_logistics,
        gross_total_inr=gross_total,
        logistics_deduction_inr=None,
        net_payable_to_farmer_inr=None,
        indicative_net_realization_inr=indicative_net,
        net_realization_pct=net_pct,
    )
