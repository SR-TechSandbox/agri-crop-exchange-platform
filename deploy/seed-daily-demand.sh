#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
COMPOSE_FILE="${REPO_ROOT}/docker-compose.prod.yml"
ENV_FILE="${REPO_ROOT}/.env.prod"
LOG_DIR="${SCRIPT_DIR}/logs"

mkdir -p "${LOG_DIR}"
LOG_FILE="${LOG_DIR}/seed-daily-demand.log"

log() {
  printf '[%s] %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$*" | tee -a "${LOG_FILE}"
}

if [[ ! -f "${ENV_FILE}" ]]; then
  log "ERROR: ${ENV_FILE} not found."
  exit 1
fi

log "Refreshing daily buyer procurement demand (IST calendar day)..."
docker compose -f "${COMPOSE_FILE}" --env-file "${ENV_FILE}" exec -T api python -m app.scripts.seed_daily_demand 2>&1 | tee -a "${LOG_FILE}"
log "Daily demand refresh complete."
