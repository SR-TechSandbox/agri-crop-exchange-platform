"""Idempotent Phase 1 database seeder for CropXchange.

Usage (from backend/):
    python -m app.scripts.seed_data
"""

from __future__ import annotations

import argparse
import csv
import logging
import re
from collections import defaultdict
from pathlib import Path
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_sync_db
from app.models import Buyer, BuyerType, Commodity, CommodityCategory, Pincode, SystemConfig

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("cropxchange.seed")

LIVESTOCK_EXCLUSIONS: set[str] = {
    "bull",
    "calf",
    "cow",
    "goat",
    "he buffalo",
    "ox",
    "ram",
    "she buffalo",
    "sheep",
    "she goat",
}

DEFAULT_SYSTEM_CONFIG: list[tuple[str, str, str]] = [
    (
        "logistics_base_handling_per_quintal",
        "50",
        "Base loading/unloading handling charge in INR per quintal (100 kg).",
    ),
    (
        "logistics_rate_per_km_per_tonne",
        "12",
        "Transport rate in INR per kilometer per metric tonne (1000 kg).",
    ),
    (
        "min_intra_town_distance_km",
        "5",
        "Minimum effective Haversine distance floor in km for intra-town deliveries.",
    ),
    (
        "sim_publish_window_mins",
        "10",
        "Duration in minutes a newly published sell lot stays open for quotes.",
    ),
    (
        "sim_freeze_window_mins",
        "5",
        "Freeze window in minutes before expiration for final farmer quote selection.",
    ),
    (
        "sim_validation_window_mins",
        "2",
        "Buyer validation deadline in minutes after quote acceptance.",
    ),
    (
        "surplus_discount_min_pct",
        "5",
        "Minimum surplus clearance discount percentage applied to over-capacity quotes.",
    ),
    (
        "surplus_discount_max_pct",
        "10",
        "Maximum surplus clearance discount percentage applied to over-capacity quotes.",
    ),
    (
        "single_sell_threshold_kg",
        "1000",
        "Lot quantity threshold in kg separating SINGLE vs DISTRIBUTED sell recommendations.",
    ),
    (
        "default_apmc_radius_km",
        "100",
        "Default discovery radius in km for APMC/eNAM buyers in SINGLE sell mode.",
    ),
    (
        "default_apmc_max_buyers",
        "5",
        "Default maximum APMC/eNAM buyers matched per SINGLE sell event.",
    ),
    (
        "default_local_radius_km",
        "25",
        "Default discovery radius in km for Local Vendor/ONDC buyers in DISTRIBUTED sell mode.",
    ),
    (
        "default_local_max_buyers",
        "10",
        "Default maximum Local Vendor/ONDC buyers matched per DISTRIBUTED sell event.",
    ),
]

# Ordered keyword rules for mapping APMC commodity names to CropXchange categories.
CATEGORY_KEYWORDS: list[tuple[CommodityCategory, tuple[str, ...]]] = [
    (
        CommodityCategory.SPICES,
        (
            "turmeric",
            "chilli",
            "chillies",
            "pepper",
            "cardamom",
            "clove",
            "coriander",
            "cumin",
            "jeera",
            "fenugreek",
            "methi",
            "tamarind",
            "ginger",
            "garlic",
            "cinnamon",
            "nutmeg",
            "fennel",
            "ajwain",
            "mustard",
            "saffron",
            "dry chillies",
        ),
    ),
    (
        CommodityCategory.PULSES,
        (
            "gram",
            "dal",
            "dhal",
            "arhar",
            "tur",
            "toor",
            "moong",
            "mung",
            "urad",
            "masoor",
            "cowpea",
            "alasande",
            "avare",
            "lentil",
            "peas",
            "beans",
            "horse gram",
            "bengal gram",
            "green gram",
            "black gram",
            "red gram",
            "rajma",
        ),
    ),
    (
        CommodityCategory.OILSEEDS,
        (
            "groundnut",
            "peanut",
            "sunflower",
            "soyabean",
            "soybean",
            "sesamum",
            "sesame",
            "til",
            "castor",
            "niger",
            "safflower",
            "linseed",
            "rapeseed",
            "copra",
            "neem",
            "pongamia",
            "honge",
            "mahua",
        ),
    ),
    (
        CommodityCategory.GRAINS_MILLETS,
        (
            "paddy",
            "rice",
            "wheat",
            "ragi",
            "jowar",
            "sorghum",
            "maize",
            "corn",
            "bajra",
            "millet",
            "navane",
            "same",
            "barley",
            "oats",
            "foxtail",
            "korra",
            "varagu",
            "kodo",
            "sajje",
        ),
    ),
    (
        CommodityCategory.PLANTATION_FLOWERS,
        (
            "arecanut",
            "supari",
            "betel",
            "coconut",
            "tender coconut",
            "coffee",
            "tea",
            "rubber",
            "cashew",
            "cocoa",
            "cotton",
            "sugarcane",
            "jaggery",
            "tobacco",
            "flower",
            "jasmine",
            "marigold",
            "rose",
            "chrysanthemum",
            "tuberose",
            "crossandra",
            "kakada",
            "mallige",
            "sevanthige",
            "kanakambara",
            "silk",
            "cocoon",
            "bamboo",
            "wood",
            "timber",
        ),
    ),
    (
        CommodityCategory.FRUITS,
        (
            "mango",
            "banana",
            "grape",
            "pomegranate",
            "papaya",
            "watermelon",
            "muskmelon",
            "guava",
            "sapota",
            "chikoo",
            "apple",
            "orange",
            "mosambi",
            "sweet lime",
            "lime",
            "lemon",
            "jackfruit",
            "pineapple",
            "custard apple",
            "sitaphal",
            "fig",
            "jamun",
            "ber",
            "amla",
            "pear",
            "plum",
            "litchi",
            "strawberry",
            "kiwi",
            "dragon fruit",
            "pomelo",
            "wood apple",
        ),
    ),
    (
        CommodityCategory.VEGETABLES,
        (
            "tomato",
            "onion",
            "potato",
            "brinjal",
            "eggplant",
            "cabbage",
            "cauliflower",
            "carrot",
            "radish",
            "beetroot",
            "bhindi",
            "ladies finger",
            "okra",
            "capsicum",
            "gourd",
            "cucumber",
            "pumpkin",
            "ash gourd",
            "bitter gourd",
            "bottle gourd",
            "ridge gourd",
            "snake gourd",
            "ivy gourd",
            "sponge gourd",
            "drumstick",
            "spinach",
            "palak",
            "amaranthus",
            "leaves",
            "knol-khol",
            "turnip",
            "sweet potato",
            "tapioca",
            "yam",
            "elephant foot",
            "colocasia",
            "cluster beans",
            "french beans",
            "green chilli",
            "squash",
            "chow",
            "chayote",
            "mushroom",
            "curry leaf",
            "mint",
        ),
    ),
]


def classify_commodity(name: str) -> CommodityCategory:
    """Map a commodity name to a standard CropXchange category."""
    lowered = name.strip().lower()
    # Special disambiguation: beans can be vegetable (french/cluster/broad) or pulse (field/dry)
    if "french bean" in lowered or "cluster bean" in lowered or "broad bean" in lowered:
        return CommodityCategory.VEGETABLES
    if "green chilli" in lowered:
        return CommodityCategory.VEGETABLES

    for category, keywords in CATEGORY_KEYWORDS:
        if any(kw in lowered for kw in keywords):
            return category
    return CommodityCategory.OTHER


def make_ondc_code(name: str, index: int) -> str:
    """Create a deterministic ONDC-style agri catalog code."""
    slug = re.sub(r"[^A-Z0-9]+", "-", name.strip().upper()).strip("-")
    return f"ONDC:RET10:{slug[:24]}-{index:03d}"


def _pick_col(row: dict[str, str], candidates: Iterable[str], required: bool = True) -> str:
    """Lookup a CSV field using case-insensitive column aliases."""
    normalized = {k.strip().lower(): (v.strip() if v is not None else "") for k, v in row.items() if k}
    for alias in candidates:
        if alias in normalized and normalized[alias] != "":
            return normalized[alias]
    if required:
        raise KeyError(
            f"Missing required column from aliases {list(candidates)} in row keys {list(normalized.keys())}"
        )
    return ""


def seed_system_config(session: Session) -> int:
    """Idempotently upsert default system_config parameters."""
    for key, value, description in DEFAULT_SYSTEM_CONFIG:
        stmt = (
            pg_insert(SystemConfig)
            .values(config_key=key, config_value=value, description=description)
            .on_conflict_do_update(
                index_elements=[SystemConfig.config_key],
                set_={"config_value": value, "description": description},
            )
        )
        session.execute(stmt)
    return len(DEFAULT_SYSTEM_CONFIG)


def seed_commodities(session: Session, file_path: Path) -> int:
    """Read commodities.txt, exclude livestock, and upsert agri-crops."""
    if not file_path.exists():
        raise FileNotFoundError(f"Missing commodities seed file: {file_path}")

    seen: set[str] = set()
    agri_names: list[str] = []
    with file_path.open("r", encoding="utf-8-sig") as fh:
        for raw_line in fh:
            name = raw_line.strip()
            if not name or name.startswith("#"):
                continue
            lowered = name.lower()
            if lowered in LIVESTOCK_EXCLUSIONS:
                continue
            if lowered in seen:
                continue
            seen.add(lowered)
            agri_names.append(name)

    for idx, name in enumerate(agri_names, start=1):
        category = classify_commodity(name)
        ondc_code = make_ondc_code(name, idx)
        stmt = (
            pg_insert(Commodity)
            .values(
                name=name,
                category=category,
                ondc_code=ondc_code,
                default_unit="kg",
                is_active=True,
            )
            .on_conflict_do_update(
                index_elements=[Commodity.name],
                set_={
                    "category": category,
                    "ondc_code": ondc_code,
                    "default_unit": "kg",
                    "is_active": True,
                },
            )
        )
        session.execute(stmt)

    return len(agri_names)


def seed_pincodes(session: Session, file_path: Path) -> list[dict]:
    """Load all Karnataka pincodes from CSV idempotently."""
    if not file_path.exists():
        raise FileNotFoundError(f"Missing pincodes seed file: {file_path}")

    rows_by_pin: dict[str, dict] = {}
    with file_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            pin = _pick_col(row, ("pincode", "pin_code", "pin"))
            office = _pick_col(
                row, ("office_name", "officename", "office", "post_office", "name")
            )
            district = _pick_col(row, ("district", "districtname", "district_name"))
            lat = float(_pick_col(row, ("latitude", "lat")))
            lon = float(_pick_col(row, ("longitude", "lon", "lng", "long")))

            rows_by_pin[pin] = {
                "pincode": pin,
                "office_name": office,
                "district": district,
                "latitude": lat,
                "longitude": lon,
            }

    records = list(rows_by_pin.values())
    if records:
        # Batch upsert to keep statement size small and fast
        batch_size = 500
        for i in range(0, len(records), batch_size):
            batch = records[i : i + batch_size]
            stmt = pg_insert(Pincode).values(batch)
            stmt = stmt.on_conflict_do_update(
                index_elements=[Pincode.pincode],
                set_={
                    "office_name": stmt.excluded.office_name,
                    "district": stmt.excluded.district,
                    "latitude": stmt.excluded.latitude,
                    "longitude": stmt.excluded.longitude,
                },
            )
            session.execute(stmt)

    return records


def _upsert_buyer(
    session: Session,
    existing_by_market: dict[tuple[BuyerType, str], Buyer],
    existing_by_identity: dict[tuple[BuyerType, str, str | None, str], Buyer],
    *,
    name: str,
    buyer_type: BuyerType,
    market_id: str | None,
    pincode: str | None,
    district: str,
    latitude: float,
    longitude: float,
) -> None:
    """Idempotently insert or update a buyer record."""
    existing: Buyer | None = None
    if market_id:
        existing = existing_by_market.get((buyer_type, market_id))
    if existing is None:
        existing = existing_by_identity.get((buyer_type, name, pincode, district))

    if existing is not None:
        existing.name = name
        existing.market_id = market_id
        existing.pincode = pincode
        existing.district = district
        existing.latitude = latitude
        existing.longitude = longitude
        existing.is_active = True
    else:
        buyer = Buyer(
            name=name,
            buyer_type=buyer_type,
            market_id=market_id,
            pincode=pincode,
            district=district,
            latitude=latitude,
            longitude=longitude,
            is_active=True,
        )
        session.add(buyer)
        if market_id:
            existing_by_market[(buyer_type, market_id)] = buyer
        existing_by_identity[(buyer_type, name, pincode, district)] = buyer


def seed_buyers(
    session: Session,
    apmc_file: Path,
    pincode_records: list[dict],
) -> dict[str, int]:
    """Seed APMC, ENAM, LOCAL_VENDOR, and ONDC_SELLER_APP buyers idempotently."""
    if not apmc_file.exists():
        raise FileNotFoundError(f"Missing APMC seed file: {apmc_file}")

    existing_buyers = session.scalars(select(Buyer)).all()
    existing_by_market: dict[tuple[BuyerType, str], Buyer] = {
        (b.buyer_type, b.market_id): b
        for b in existing_buyers
        if b.market_id
    }
    existing_by_identity: dict[tuple[BuyerType, str, str | None, str], Buyer] = {
        (b.buyer_type, b.name, b.pincode, b.district): b for b in existing_buyers
    }

    counts = {
        BuyerType.APMC.value: 0,
        BuyerType.ENAM.value: 0,
        BuyerType.LOCAL_VENDOR.value: 0,
        BuyerType.ONDC_SELLER_APP.value: 0,
    }

    apmc_rows: list[dict] = []
    with apmc_file.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            name = _pick_col(
                row, ("apmc_name", "market_name", "name", "apmc", "market")
            )
            market_id = _pick_col(
                row, ("market_id", "apmc_id", "market_code", "id"), required=False
            ) or None
            district = _pick_col(row, ("district", "district_name", "districtname"))
            pincode = (
                _pick_col(row, ("pincode", "pin_code", "pin"), required=False) or None
            )
            lat = float(_pick_col(row, ("latitude", "lat")))
            lon = float(_pick_col(row, ("longitude", "lon", "lng", "long")))
            enam_flag = _pick_col(
                row, ("is_enam", "enam", "enam_enabled"), required=False
            ).lower()

            apmc_rows.append(
                {
                    "name": name,
                    "market_id": market_id,
                    "district": district,
                    "pincode": pincode,
                    "latitude": lat,
                    "longitude": lon,
                    "is_enam": enam_flag in {"1", "true", "yes", "y"},
                }
            )

    # 1) All APMCs
    enam_districts_seeded: set[str] = set()
    has_explicit_enam = any(r["is_enam"] for r in apmc_rows)

    for row in apmc_rows:
        _upsert_buyer(
            session,
            existing_by_market,
            existing_by_identity,
            name=row["name"],
            buyer_type=BuyerType.APMC,
            market_id=row["market_id"],
            pincode=row["pincode"],
            district=row["district"],
            latitude=row["latitude"],
            longitude=row["longitude"],
        )
        counts[BuyerType.APMC.value] += 1

        # 2) eNAM buyers: explicit CSV flag if present, else primary APMC per district
        should_add_enam = (
            row["is_enam"]
            if has_explicit_enam
            else row["district"].lower() not in enam_districts_seeded
        )
        if should_add_enam:
            enam_districts_seeded.add(row["district"].lower())
            enam_market_id = (
                f"ENAM-{row['market_id']}" if row["market_id"] else None
            )
            _upsert_buyer(
                session,
                existing_by_market,
                existing_by_identity,
                name=f"eNAM {row['name']}",
                buyer_type=BuyerType.ENAM,
                market_id=enam_market_id,
                pincode=row["pincode"],
                district=row["district"],
                latitude=row["latitude"],
                longitude=row["longitude"],
            )
            counts[BuyerType.ENAM.value] += 1

    # 3) Local vendors (1-2 realistic vendors per pincode) & district grouping for ONDC
    district_coords: dict[str, list[tuple[float, float, str]]] = defaultdict(list)
    for pin_rec in pincode_records:
        pin = pin_rec["pincode"]
        office = pin_rec["office_name"]
        district = pin_rec["district"]
        lat = pin_rec["latitude"]
        lon = pin_rec["longitude"]
        district_coords[district].append((lat, lon, pin))

        vendor_count = 2 if (sum(ord(ch) for ch in pin) % 2 == 0) else 1
        for vendor_num in range(1, vendor_count + 1):
            _upsert_buyer(
                session,
                existing_by_market,
                existing_by_identity,
                name=f"{office} (Local) Vendor {vendor_num}",
                buyer_type=BuyerType.LOCAL_VENDOR,
                market_id=None,
                pincode=pin,
                district=district,
                latitude=lat,
                longitude=lon,
            )
            counts[BuyerType.LOCAL_VENDOR.value] += 1

    # 4) Regional ONDC Seller Apps per district
    ondc_brands = ("ONDC AgriConnect", "ONDC GraminMart")
    for district, coords in sorted(district_coords.items()):
        avg_lat = sum(c[0] for c in coords) / len(coords)
        avg_lon = sum(c[1] for c in coords) / len(coords)
        rep_pin = coords[0][2]
        for brand in ondc_brands:
            _upsert_buyer(
                session,
                existing_by_market,
                existing_by_identity,
                name=f"{brand} - {district}",
                buyer_type=BuyerType.ONDC_SELLER_APP,
                market_id=None,
                pincode=rep_pin,
                district=district,
                latitude=round(avg_lat, 6),
                longitude=round(avg_lon, 6),
            )
            counts[BuyerType.ONDC_SELLER_APP.value] += 1

    return counts


def run_seed(seed_dir: Path | None = None) -> None:
    """Execute full Phase 1 idempotent seed inside a single transaction."""
    resolved_dir = seed_dir or settings.resolved_seed_dir
    commodities_file = resolved_dir / "commodities.txt"
    pincodes_file = resolved_dir / "karnataka_pincodes.csv"
    apmc_file = resolved_dir / "karnataka_apmc_geocoded_v3.csv"

    logger.info("Using seed directory: %s", resolved_dir)

    with get_sync_db() as session:
        with session.begin():
            cfg_count = seed_system_config(session)
            logger.info("Upserted %d system_config entries.", cfg_count)

            crop_count = seed_commodities(session, commodities_file)
            logger.info("Upserted %d commodities (livestock excluded).", crop_count)

            pincode_records = seed_pincodes(session, pincodes_file)
            logger.info("Upserted %d pincodes.", len(pincode_records))

            buyer_counts = seed_buyers(session, apmc_file, pincode_records)
            logger.info("Seeded buyers summary: %s", buyer_counts)

    logger.info("Phase 1 seed completed successfully.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed CropXchange Phase 1 reference data.")
    parser.add_argument(
        "--seed-dir",
        type=Path,
        default=None,
        help="Override path to directory containing commodities.txt and CSV seed files.",
    )
    args = parser.parse_args()
    run_seed(args.seed_dir)


if __name__ == "__main__":
    main()
