"""Phase 1 database and geospatial verification CLI.

Usage (from backend/):
    python -m app.scripts.verify_phase1
"""

from __future__ import annotations

import sys

from sqlalchemy import func, select

from app.core.database import get_sync_db
from app.core.geo import haversine_km
from app.models import Buyer, BuyerType, Commodity, Pincode, SystemConfig

TEST_PINCODE = "563116"
EXPECTED_CROPS = 127
EXPECTED_PINCODES = 1343
MIN_EXPECTED_APMCS = 167


def verify_phase1(target_pincode: str = TEST_PINCODE) -> int:
    """Validate Phase 1 seeded row counts and Haversine nearest-buyer lookup."""
    failures: list[str] = []

    with get_sync_db() as session:
        crop_count = session.scalar(select(func.count()).select_from(Commodity)) or 0
        pincode_count = session.scalar(select(func.count()).select_from(Pincode)) or 0
        config_count = session.scalar(select(func.count()).select_from(SystemConfig)) or 0

        buyer_type_rows = session.execute(
            select(Buyer.buyer_type, func.count()).group_by(Buyer.buyer_type)
        ).all()
        buyer_counts = {btype.value: cnt for btype, cnt in buyer_type_rows}
        apmc_count = buyer_counts.get(BuyerType.APMC.value, 0)

        print("=== Phase 1 Row Counts ===")
        print(f"commodities   : {crop_count} (expected {EXPECTED_CROPS})")
        print(f"pincodes      : {pincode_count} (expected {EXPECTED_PINCODES})")
        print(f"system_config : {config_count}")
        print(f"buyers        : {buyer_counts}")

        if crop_count != EXPECTED_CROPS:
            failures.append(f"Expected {EXPECTED_CROPS} crops, found {crop_count}")
        if pincode_count != EXPECTED_PINCODES:
            failures.append(
                f"Expected {EXPECTED_PINCODES} pincodes, found {pincode_count}"
            )
        if apmc_count < MIN_EXPECTED_APMCS:
            failures.append(
                f"Expected at least {MIN_EXPECTED_APMCS} APMC buyers, found {apmc_count}"
            )
        if config_count < 9:
            failures.append(f"Expected at least 9 system_config keys, found {config_count}")

        pin_row = session.get(Pincode, target_pincode)
        if pin_row is None:
            failures.append(f"Test pincode {target_pincode} not found in pincodes table")
            print(f"\n[FAIL] Pincode {target_pincode} missing.")
        else:
            print(
                f"\n=== Haversine Lookup for PIN {pin_row.pincode} "
                f"({pin_row.office_name}, {pin_row.district}) ==="
            )
            print(f"Coordinates: ({pin_row.latitude:.6f}, {pin_row.longitude:.6f})")

            apmc_buyers = session.scalars(
                select(Buyer).where(
                    Buyer.buyer_type == BuyerType.APMC, Buyer.is_active.is_(True)
                )
            ).all()
            nearest_apmcs = sorted(
                (
                    (
                        haversine_km(
                            pin_row.latitude,
                            pin_row.longitude,
                            b.latitude,
                            b.longitude,
                        ),
                        b,
                    )
                    for b in apmc_buyers
                ),
                key=lambda item: item[0],
            )[:5]

            print("\nNearest 5 APMCs:")
            for dist_km, buyer in nearest_apmcs:
                print(
                    f"  - {buyer.name} ({buyer.district}, market_id={buyer.market_id}) "
                    f"-> {dist_km:.2f} km"
                )

            local_vendors = session.scalars(
                select(Buyer).where(
                    Buyer.buyer_type == BuyerType.LOCAL_VENDOR,
                    Buyer.is_active.is_(True),
                )
            ).all()
            nearest_vendors = sorted(
                (
                    (
                        haversine_km(
                            pin_row.latitude,
                            pin_row.longitude,
                            b.latitude,
                            b.longitude,
                        ),
                        b,
                    )
                    for b in local_vendors
                ),
                key=lambda item: item[0],
            )[:5]

            print("\nNearest 5 Local Vendors (with 5.0 km intra-town floor):")
            for dist_km, buyer in nearest_vendors:
                print(
                    f"  - {buyer.name} (PIN {buyer.pincode}, {buyer.district}) "
                    f"-> {dist_km:.2f} km"
                )

    if failures:
        print("\nVerification FAILED:")
        for err in failures:
            print(f"  * {err}")
        return 1

    print("\nPhase 1 verification PASSED.")
    return 0


def main() -> None:
    sys.exit(verify_phase1())


if __name__ == "__main__":
    main()
