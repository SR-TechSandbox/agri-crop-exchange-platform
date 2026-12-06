#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
COMPOSE_FILE="${REPO_ROOT}/docker-compose.prod.yml"
ENV_FILE="${REPO_ROOT}/.env.prod"
LOG_DIR="${SCRIPT_DIR}/logs"

DRY_RUN=false
for arg in "$@"; do
  case "${arg}" in
    --dry-run)
      DRY_RUN=true
      ;;
    -h|--help)
      echo "Usage: $0 [--dry-run]"
      exit 0
      ;;
    *)
      echo "Unknown option: ${arg}" >&2
      echo "Usage: $0 [--dry-run]" >&2
      exit 1
      ;;
  esac
done

mkdir -p "${LOG_DIR}"
LOG_FILE="${LOG_DIR}/reset-demo.log"

log() {
  printf '[%s] %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$*" | tee -a "${LOG_FILE}"
}

if [[ ! -f "${ENV_FILE}" ]]; then
  log "ERROR: ${ENV_FILE} not found."
  exit 1
fi

TRUNCATE_SQL="TRUNCATE TABLE orders, buy_quotes, sell_events, buyer_daily_demand RESTART IDENTITY CASCADE;"

if [[ "${DRY_RUN}" == "true" ]]; then
  log "[DRY-RUN] Would run PostgreSQL cleanup (preserving crops, buyers, pincodes, system_config, market_price_cache):"
  log "[DRY-RUN]   psql: ${TRUNCATE_SQL}"
  log "[DRY-RUN] Would clear Redis dashboard caches (preserving cropxchange:metrics:* counters):"
  log "[DRY-RUN]   redis-cli DEL dashboard:summary dashboard:by-category dashboard:by-buyer-group"
  log "[DRY-RUN] Would re-seed today's buyer demand:"
  log "[DRY-RUN]   docker compose -f ${COMPOSE_FILE} --env-file ${ENV_FILE} exec -T api python -m app.scripts.seed_daily_demand"
  exit 0
fi

log "Clearing transient simulation tables in PostgreSQL (preserving master data)..."
docker compose -f "${COMPOSE_FILE}" --env-file "${ENV_FILE}" exec -T postgres \
  sh -c "psql -v ON_ERROR_STOP=1 -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" -c \"${TRUNCATE_SQL}\"" 2>&1 | tee -a "${LOG_FILE}"

log "Clearing Redis dashboard caches (preserving portal metrics)..."
docker compose -f "${COMPOSE_FILE}" --env-file "${ENV_FILE}" exec -T redis \
  redis-cli DEL dashboard:summary dashboard:by-category dashboard:by-buyer-group 2>&1 | tee -a "${LOG_FILE}"

log "Re-seeding today's daily buyer procurement demand..."
docker compose -f "${COMPOSE_FILE}" --env-file "${ENV_FILE}" exec -T api \
  python -m app.scripts.seed_daily_demand 2>&1 | tee -a "${LOG_FILE}"

log "Demo reset complete."
