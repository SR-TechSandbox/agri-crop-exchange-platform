#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
COMPOSE_FILE="${REPO_ROOT}/docker-compose.prod.yml"
ENV_FILE="${REPO_ROOT}/.env.prod"
LOG_DIR="${SCRIPT_DIR}/logs"

NO_PULL=false
for arg in "$@"; do
  case "${arg}" in
    --no-pull)
      NO_PULL=true
      ;;
    -h|--help)
      echo "Usage: $0 [--no-pull]"
      exit 0
      ;;
    *)
      echo "Unknown option: ${arg}" >&2
      echo "Usage: $0 [--no-pull]" >&2
      exit 1
      ;;
  esac
done

mkdir -p "${LOG_DIR}"
LOG_FILE="${LOG_DIR}/deploy.log"

log() {
  printf '[%s] %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$*" | tee -a "${LOG_FILE}"
}

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "ERROR: ${ENV_FILE} not found." >&2
  echo "Copy the template and configure secrets before deploying:" >&2
  echo "  cp .env.prod.example .env.prod" >&2
  echo "  nano .env.prod" >&2
  exit 1
fi

if [[ "${NO_PULL}" == "false" ]] && git -C "${REPO_ROOT}" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  log "Pulling latest changes from Git..."
  git -C "${REPO_ROOT}" pull --ff-only | tee -a "${LOG_FILE}"
else
  log "Skipping git pull (--no-pull or not a git worktree)."
fi

log "Building and starting production containers..."
docker compose -f "${COMPOSE_FILE}" --env-file "${ENV_FILE}" up -d --build --remove-orphans

log "Waiting for api service health check..."
MAX_ATTEMPTS=30
ATTEMPT=1
until docker compose -f "${COMPOSE_FILE}" --env-file "${ENV_FILE}" exec -T api curl -fsS http://127.0.0.1:8001/health >/dev/null 2>&1; do
  if (( ATTEMPT >= MAX_ATTEMPTS )); then
    log "ERROR: api did not become healthy after ${MAX_ATTEMPTS} attempts."
    docker compose -f "${COMPOSE_FILE}" --env-file "${ENV_FILE}" logs --tail=50 api | tee -a "${LOG_FILE}"
    exit 1
  fi
  log "Waiting for api (${ATTEMPT}/${MAX_ATTEMPTS})..."
  sleep 2
  ((ATTEMPT++))
done
log "API is healthy."

log "Running idempotent database master data & daily demand seeding..."
docker compose -f "${COMPOSE_FILE}" --env-file "${ENV_FILE}" exec -T api python -m app.scripts.seed_data | tee -a "${LOG_FILE}"
docker compose -f "${COMPOSE_FILE}" --env-file "${ENV_FILE}" exec -T api python -m app.scripts.seed_daily_demand | tee -a "${LOG_FILE}"

log "Syncing 7-day Karnataka APMC benchmark prices (with offline fallback)..."
if ! docker compose -f "${COMPOSE_FILE}" --env-file "${ENV_FILE}" exec -T api python -m app.workers.price_sync | tee -a "${LOG_FILE}"; then
  log "Live price sync unavailable; seeding fallback APMC prices..."
  docker compose -f "${COMPOSE_FILE}" --env-file "${ENV_FILE}" exec -T api python -m app.workers.price_sync --seed-fallback | tee -a "${LOG_FILE}"
fi

log "Pruning dangling Docker images to preserve OCI disk space..."
docker image prune -f | tee -a "${LOG_FILE}"

log "Deployment complete."
docker compose -f "${COMPOSE_FILE}" --env-file "${ENV_FILE}" ps | tee -a "${LOG_FILE}"
