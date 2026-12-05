# CropXchange Seed Data

Place the following Phase 1 seed source files in this directory before running `python -m app.scripts.seed_data`:

1. `commodities.txt` — Commodity names (137 total; 10 livestock entries are filtered out to seed 127 agri-crops).
2. `karnataka_pincodes.csv` — Karnataka pincode coordinates (1,343 rows: `pincode`, `office_name`, `district`, `latitude`, `longitude`).
3. `karnataka_apmc_geocoded_v3.csv` — Geocoded Karnataka APMC markets (167 rows with `market_id`, market/APMC name, `district`, `pincode`, `latitude`, `longitude`).
