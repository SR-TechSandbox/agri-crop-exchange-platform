# CropXchange — Agriculture Crops Trade Exchange Simulator

**CropXchange** (`agri-crop-exchange-platform`) is an interactive reverse-auction agricultural marketplace simulator connecting farmers with APMC mandis, eNAM hubs, ONDC seller apps, and local vendors across Karnataka.

---

## 1. Overview & Key Features

- **Mobile-First 7-Language PWA:** Full UI and multi-language crop search across **127 Karnataka crops** in English (`en`), Kannada (`kn`), Hindi (`hi`), Tamil (`ta`), Telugu (`te`), Marathi (`mr`), and Malayalam (`ml`).
- **Seller (Farmer) Workflow:** Price-free 3-step lot publishing (`1. Pick Crop` → `2. Lot Details` → `3. Live Quotes`), live quote sorting/filtering (`Best Net`, `Nearest Distance`, `Highest Qty`, `Lowest Logistics`), single-quote and Price-Time Priority bulk acceptance, plus a dedicated **My Orders & Quotes** workspace (`Live Quotes`, `Today's Successful Orders`, `Order History`) with expandable multi-buyer distributed order groups.
- **Buyer (Simulator) Workflow:** Switch between simulated **APMC**, **eNAM**, **ONDC Seller App**, and **Local Vendor** buyers, view matched `OPEN` lots and daily procurement demands, inspect `Full Lot Only` vs `Split Allowed` constraints, submit manual quotes, and confirm/renegotiate/withdraw accepted orders.
- **Redpanda-Driven Auto-Quotes:** Publishing a lot or spawning a child split lot triggers automated, distance- and demand-aware competing quotes from eligible buyers.
- **Date-by-Date 7-Day APMC Price Comparison:** Side-by-side 7-day Karnataka APMC price benchmarking (synced from `https://kar-agri-prices.duckdns.org/` with deterministic offline fallback).
- **Exchange Dashboard & Metrics:** Live KPIs, category/buyer-group analytics, zero-PII portal traffic metrics strip (`page_hits`, `requests_served`, `unique_visitors` via Redis HyperLogLog with in-memory fallback), read-only Exchange **Config** modal (`ADMIN_API_KEY` protected on backend writes), and an external **Daily Prices ↗** link (`https://kar-agri-prices.duckdns.org/`).

### Core Exchange Rules

- **Pincode-Date Event IDs:** Root lots use `<pincode>_<DDMMM>_<seq>` (e.g., `563116_06Dec_01`). Remaining unaccepted quantities from partial fills automatically spawn linked child lots (`_C1`, `_C2`, ...).
- **Strict Sell Routing:**
  - `<= 1,000 kg` → **`DISTRIBUTED`** (local vendors & ONDC seller apps), with an optional **Allow Split Orders (Multiple Buyers)** toggle (`allow_split`, default `true`; when turned off, partial quotes and multi-quote bulk accept are rejected and lots require full-quantity bids).
  - `> 1,000 kg` → **`SINGLE`** (APMC / eNAM mandis; splitting is strictly disabled and `allow_split` is always forced to `false`).
- **Lifecycle Windows:** `T-5m` freeze/expiry window for collecting and accepting quotes, followed by a `T-2m` post-acceptance validation window (`CONFIRM`, `RENEGOTIATE`, `WITHDRAW`).

---

## 2. Tech Stack & Architecture

- **Backend:** FastAPI, SQLAlchemy (async `asyncpg` + sync `psycopg`), Alembic, PostgreSQL 16, Redpanda (Kafka-compatible event bus), Redis 7, APScheduler.
- **Frontend:** React 18, TypeScript, Vite 6, Tailwind CSS, Lucide Icons, Recharts.

### Infrastructure Ports (`docker-compose.yml`)

| Service | Container Name | Host Binding | Notes |
| --- | --- | --- | --- |
| PostgreSQL 16 | `cropxchange-postgres` | `127.0.0.1:5433` | Mapped to container port `5432` |
| Redis 7 | `cropxchange-redis` | `127.0.0.1:6379` | Caches prices, dashboard KPIs, metrics |
| Redpanda | `cropxchange-redpanda` | `127.0.0.1:19092` | External Kafka API (`sell.published`, `sell.child_created`, `order.accepted`, `lot.expired`) |

---

## 3. Prerequisites

- **Docker Desktop** (with Docker Compose v2)
- **Python 3.11+**
- **Node.js 18+** & **npm**

---

## 4. First-Time Setup

### 1) Clone & Checkout Branch

```bash
git clone <repo-url>
cd agri-crop-exchange-platform
git checkout feature/simulator
```

### 2) Environment Configuration

Copy `.env.example` to `.env` at the repository root:

```bash
cp .env.example .env
```

> **Admin Config Note:** Exchange configuration updates (`PUT /api/v1/config`) are read-only in the UI and protected on the backend via `ADMIN_API_KEY`. Set `ADMIN_API_KEY=<your-secret>` in `.env` if you need to call `PUT /api/v1/config` administratively.

### 3) Start Backing Infrastructure

```bash
docker compose up -d
docker compose ps
```

Wait until `cropxchange-postgres`, `cropxchange-redis`, and `cropxchange-redpanda` report `healthy`.

### 4) Backend Setup, Migrations & Initial Seeds

```bash
cd backend
python -m venv .venv
```

Activate the virtual environment:

- **Windows (Git Bash):**
  ```bash
  source .venv/Scripts/activate
  ```
- **Windows (PowerShell):**
  ```powershell
  .\.venv\Scripts\Activate.ps1
  ```
- **Linux / macOS:**
  ```bash
  source .venv/bin/activate
  ```

Install dependencies, run Alembic migrations, and run the seed scripts:

```bash
pip install -r requirements.txt
python -m alembic upgrade head
python -m app.scripts.seed_data
python -m app.scripts.seed_daily_demand
python -m app.workers.price_sync --seed-fallback
```

*(Optional verification check for Phase 1 reference data: `python -m app.scripts.verify_phase1`.)*

### 5) Frontend Setup

From the repository root:

```bash
cd frontend
npm install
```

---

## 5. How to Start the Whole App (Local Development)

Run the full local stack across **5 terminals** (ensure Docker infrastructure is healthy first):

### Terminal 1 — Infrastructure (Postgres, Redpanda, Redis)

```bash
docker compose up -d
docker compose ps
```

### Terminal 2 — Backend API (Port `8001`) & Daily Demand Seed

```bash
cd backend
source .venv/Scripts/activate        # or: source .venv/bin/activate on Linux/macOS
python -m app.scripts.seed_daily_demand
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

- Verify API & Swagger docs at: **`http://127.0.0.1:8001/docs`**

### Terminal 3 — Buyer Auto-Quote Simulator Worker

```bash
cd backend
source .venv/Scripts/activate        # or: source .venv/bin/activate on Linux/macOS
python -m app.workers.buyer_simulator
```

### Terminal 4 — Timer / Scheduler Worker

```bash
cd backend
source .venv/Scripts/activate        # or: source .venv/bin/activate on Linux/macOS
python -m app.workers.scheduler
```

### Terminal 5 — Frontend PWA

```bash
cd frontend
npm run dev
```

- Verify the PWA in your browser at: **`http://127.0.0.1:5173`** (Vite binds to `127.0.0.1:5173` per `frontend/vite.config.ts`; if occupied, check the terminal output for the assigned port such as `5174`).

---

## 6. Stopping & Resetting Data

### Stop All Services

1. Press **`Ctrl + C`** in Terminals 2, 3, 4, and 5 to stop Uvicorn, the simulator worker, the scheduler worker, and Vite.
2. Stop Docker containers from the repository root:
   ```bash
   docker compose down
   ```

### Wipe & Re-Seed Local Data Cleanly

To wipe PostgreSQL, Redis, and Redpanda volumes and start fresh:

```bash
docker compose down -v
docker compose up -d
cd backend
source .venv/Scripts/activate        # or: source .venv/bin/activate on Linux/macOS
python -m alembic upgrade head
python -m app.scripts.seed_data
python -m app.scripts.seed_daily_demand
python -m app.workers.price_sync --seed-fallback
```

---

## 7. Testing & Verification

### Backend Tests

Ensure Docker services (`postgres`, `redis`, `redpanda`) are running and migrations are applied, then run:

```bash
cd backend
source .venv/Scripts/activate        # or: source .venv/bin/activate on Linux/macOS
python -m pytest
```

> **Note:** If you leave `app.workers.buyer_simulator` running during the full `pytest` run, background auto-quotes or pre-existing demo orders can cause timing/count mismatches in phase integration assertions. Stop the standalone worker before running the full suite for deterministic results.

### Frontend Type-Check & Production Build

```bash
cd frontend
npm run build
```

This runs `tsc -b && vite build` and outputs the production bundle to `frontend/dist/`.

---

## 8. Common Troubleshooting (Windows Git Bash & Local Dev)

| Symptom | Cause | Fix |
| --- | --- | --- |
| `ModuleNotFoundError: No module named 'app'` | Running `uvicorn`, `alembic`, or workers from the repo root instead of `backend/`. | Always `cd backend` before running `python -m uvicorn ...`, `python -m alembic ...`, or `python -m app.workers.*`. |
| `alembic: Permission denied` (or script shim errors in Windows Git Bash) | Directly invoking the `alembic` executable shim inside `.venv/Scripts/`. | Run Alembic as a Python module: `python -m alembic upgrade head`. |
| Frontend loads with empty crops/buyers or network errors | Backend is not running on port `8001` or proxy target mismatches. | Ensure Backend API is running on `127.0.0.1:8001` and confirm `frontend/vite.config.ts` proxies `/api` and `/health` to `http://127.0.0.1:8001`. |
| No auto-quotes appear after publishing a lot | Daily buyer demands are missing for today (IST) or `buyer_simulator` is offline. | Run `python -m app.scripts.seed_daily_demand` inside `backend/` and keep `python -m app.workers.buyer_simulator` running in Terminal 3. |
| Port `5432` vs `5433` Postgres connection refused | Local Postgres instance conflicting with Docker Postgres. | Use `POSTGRES_PORT=5433` (matching `.env.example` and `docker-compose.yml`'s `127.0.0.1:5433:5432` port mapping). |

---

## 9. Production Deployment (OCI Always Free + DuckDNS + Caddy)

The production stack in `docker-compose.prod.yml` runs PostgreSQL, Redis, Redpanda, FastAPI (`api`), `buyer_simulator`, `scheduler`, the Nginx-served React PWA (`frontend`), and **Caddy** (`caddy:2-alpine`) with automatic HTTPS on ports `80` and `443`.

### 1) OCI VM Prerequisites

- **OS:** Ubuntu 22.04 or 24.04 (ARM Ampere A1 or AMD E2 Micro/Flex) with Docker Engine and Docker Compose v2 plugin installed.
- **Ingress Firewall Rules:** Open TCP **80** and **443** (and optionally UDP **443** for HTTP/3) in **both** places:
  1. **OCI Console → VCN → Subnet → Security List** (Ingress Rules for `0.0.0.0/0`).
  2. **Ubuntu VM firewall** (`ufw` / `iptables`):
     ```bash
     sudo ufw allow 80/tcp
     sudo ufw allow 443/tcp
     sudo ufw allow 443/udp
     ```
     *(If using OCI's default `iptables` image rules instead of `ufw`, allow ports `80`/`443` before the `REJECT` rule and persist with `netfilter-persistent save`.)*

### 2) DuckDNS Setup

1. Create `<subdomain>.duckdns.org` at [duckdns.org](https://www.duckdns.org/) pointing to your OCI VM's public IPv4 address.
2. *(Optional if your OCI public IP is ephemeral)* Add a DuckDNS update cron on the VM:
   ```cron
   */5 * * * * curl -fsS "https://www.duckdns.org/update?domains=<subdomain>&token=<duckdns_token>&ip=" >/dev/null 2>&1
   ```

### 3) Production Environment Setup

Copy `.env.prod.example` to `.env.prod` on the VM and replace all placeholder secrets:

```bash
cp .env.prod.example .env.prod
```

Generate strong random secrets:

```bash
openssl rand -hex 32   # Use separate outputs for POSTGRES_PASSWORD, ADMIN_API_KEY, and METRICS_SALT
```

Edit `.env.prod` so Caddy issues a Let's Encrypt certificate for your domain:

```env
DOMAIN=<subdomain>.duckdns.org
CORS_ORIGINS=https://<subdomain>.duckdns.org
ADMIN_API_KEY=<generated-admin-key>
METRICS_SALT=<generated-metrics-salt>
POSTGRES_USER=cropxchange
POSTGRES_PASSWORD=<generated-db-password>
POSTGRES_DB=cropxchange
```

### 4) First Deploy & Subsequent Updates

Run the automated deployment script from the repository root:

```bash
chmod +x deploy/deploy.sh deploy/seed-daily-demand.sh deploy/reset-demo.sh
./deploy/deploy.sh
```

`deploy/deploy.sh` pulls the latest git commits (`--ff-only`, or pass `--no-pull`), builds and starts `docker-compose.prod.yml`, waits for `api` (`/health`) to become healthy, runs idempotent master-data, daily-demand, and 7-day APMC price seeds, and prunes dangling Docker images.

### 5) Scheduling Cron Jobs (`crontab -e`)

Test `--dry-run` before enabling the demo reset:

```bash
./deploy/reset-demo.sh --dry-run
```

Then open `crontab -e` and add whichever schedule fits your environment (replace `/home/ubuntu/agri-crop-exchange-platform` with your repo path):

```cron
# Refresh daily buyer procurement demand every midnight IST (18:30 UTC) — preserves order history
30 18 * * * /home/ubuntu/agri-crop-exchange-platform/deploy/seed-daily-demand.sh

# Optional: Reset public-demo simulation tables every 6 hours (preserves crops, buyers, pincodes, config & portal metrics)
0 */6 * * * /home/ubuntu/agri-crop-exchange-platform/deploy/reset-demo.sh
```

Logs are written with UTC timestamps to `deploy/logs/`.

### 6) Operations & Cost Hygiene

- **View live logs:**
  ```bash
  docker compose -f docker-compose.prod.yml --env-file .env.prod logs -f api buyer_simulator scheduler
  ```
- **Update runtime config administratively (`X-Admin-Key`):**
  ```bash
  curl -X PUT "https://<subdomain>.duckdns.org/api/v1/config" \
    -H "Content-Type: application/json" \
    -H "X-Admin-Key: <your-ADMIN_API_KEY>" \
    -d '{"updates": {"sim_publish_window_mins": 5}}'
  ```
- **Cleanly stop the stack before shutting down or stopping the OCI VM:**
  ```bash
  docker compose -f docker-compose.prod.yml --env-file .env.prod down
  ```

