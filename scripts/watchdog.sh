#!/usr/bin/env bash
# ==============================================================================
# 24/7 Edge Server Watchdog & Media Ring-Buffer Pruner
# - Auto-recovers unhealthy Docker containers (default: office-* containers)
# - Auto-recovers stopped/failed systemd units (e.g., audio bridge / Studio AI)
# - Verifies local HTTP health endpoints (e.g., Caddy / MediaMTX / bridge API)
# - Prunes old CCTV motion clips & recordings by retention age + disk ring-buffer
#   so 5-second motion recordings never fill the disk.
#
# Designed to run via systemd timer (see docs/SYSTEMD_WATCHDOG.md) or cron.
# ==============================================================================
set -euo pipefail

WATCHDOG_CONTAINERS="${WATCHDOG_CONTAINERS:-}"
WATCHDOG_SYSTEMD_UNITS="${WATCHDOG_SYSTEMD_UNITS:-}"
WATCHDOG_ENDPOINTS="${WATCHDOG_ENDPOINTS:-}"
WATCHDOG_RECORDINGS_DIR="${WATCHDOG_RECORDINGS_DIR:-}"
WATCHDOG_RETENTION_DAYS="${WATCHDOG_RETENTION_DAYS:-7}"
WATCHDOG_MAX_DISK_PCT="${WATCHDOG_MAX_DISK_PCT:-85}"
WATCHDOG_MIN_FREE_GB="${WATCHDOG_MIN_FREE_GB:-10}"
WATCHDOG_MAX_PRUNE_PER_RUN="${WATCHDOG_MAX_PRUNE_PER_RUN:-500}"
WATCHDOG_LOCK_FILE="${WATCHDOG_LOCK_FILE:-/tmp/office-server-watchdog.lock}"
DRY_RUN=false

log() {
  local level="$1"
  shift
  printf '[%s] [%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "${level}" "$*"
}

usage() {
  cat <<'EOF'
Usage: watchdog.sh [OPTIONS]

Options:
  --containers LIST       Comma-separated Docker container names to watch
                          (default: auto-detect running/stopped office-* containers)
  --systemd-units LIST    Comma-separated systemd unit names to keep active
  --endpoints LIST        Comma-separated HTTP/HTTPS health URLs to probe
  --recordings-dir PATH   Directory holding CCTV clips/recordings for ring-buffer pruning
  --retention-days N      Delete recordings older than N days (default: 7)
  --max-disk-pct N        Prune oldest recordings while disk usage >= N% (default: 85)
  --min-free-gb N         Prune oldest recordings while free space < N GB (default: 10)
  --dry-run               Log actions without restarting services or deleting files
  -h, --help              Show this help message

Environment variables:
  WATCHDOG_CONTAINERS, WATCHDOG_SYSTEMD_UNITS, WATCHDOG_ENDPOINTS,
  WATCHDOG_RECORDINGS_DIR, WATCHDOG_RETENTION_DAYS, WATCHDOG_MAX_DISK_PCT,
  WATCHDOG_MIN_FREE_GB, WATCHDOG_MAX_PRUNE_PER_RUN, WATCHDOG_LOCK_FILE
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --containers)
      WATCHDOG_CONTAINERS="$2"
      shift 2
      ;;
    --systemd-units)
      WATCHDOG_SYSTEMD_UNITS="$2"
      shift 2
      ;;
    --endpoints)
      WATCHDOG_ENDPOINTS="$2"
      shift 2
      ;;
    --recordings-dir)
      WATCHDOG_RECORDINGS_DIR="$2"
      shift 2
      ;;
    --retention-days)
      WATCHDOG_RETENTION_DAYS="$2"
      shift 2
      ;;
    --max-disk-pct)
      WATCHDOG_MAX_DISK_PCT="$2"
      shift 2
      ;;
    --min-free-gb)
      WATCHDOG_MIN_FREE_GB="$2"
      shift 2
      ;;
    --dry-run)
      DRY_RUN=true
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      log "ERROR" "Unknown option: $1"
      usage >&2
      exit 2
      ;;
  esac
done

# Prevent overlapping runs when invoked frequently by systemd timer or cron.
if command -v flock >/dev/null 2>&1; then
  exec 9>"${WATCHDOG_LOCK_FILE}"
  if ! flock -n 9; then
    log "INFO" "Another watchdog instance is already running (${WATCHDOG_LOCK_FILE}); exiting."
    exit 0
  fi
fi

failures=0

check_docker_containers() {
  if ! command -v docker >/dev/null 2>&1 || ! docker info >/dev/null 2>&1; then
    log "INFO" "Docker daemon not reachable; skipping container checks."
    return 0
  fi

  local containers=()
  if [[ -n "${WATCHDOG_CONTAINERS}" ]]; then
    IFS=',' read -r -a containers <<< "${WATCHDOG_CONTAINERS}"
  else
    while IFS= read -r cname; do
      [[ -n "${cname}" ]] && containers+=("${cname}")
    done < <(docker ps -a --filter "name=^/office-" --format '{{.Names}}' 2>/dev/null || true)
  fi

  if [[ ${#containers[@]} -eq 0 ]]; then
    log "INFO" "No target Docker containers found."
    return 0
  fi

  local cname status health
  for cname in "${containers[@]}"; do
    cname="${cname//[[:space:]]/}"
    [[ -z "${cname}" ]] && continue

    status="$(docker inspect -f '{{.State.Status}}' "${cname}" 2>/dev/null || echo "missing")"
    if [[ "${status}" == "missing" ]]; then
      log "WARN" "Container '${cname}' does not exist."
      failures=$((failures + 1))
      continue
    fi

    health="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "${cname}" 2>/dev/null || echo "none")"

    if [[ "${health}" == "unhealthy" ]]; then
      log "WARN" "Container '${cname}' is unhealthy; restarting."
      if [[ "${DRY_RUN}" == "true" ]]; then
        log "DRY-RUN" "Would run: docker restart ${cname}"
      else
        if docker restart "${cname}" >/dev/null; then
          log "ACTION" "Restarted unhealthy container '${cname}'."
        else
          log "ERROR" "Failed to restart container '${cname}'."
          failures=$((failures + 1))
        fi
      fi
    elif [[ "${status}" == "exited" || "${status}" == "dead" ]]; then
      log "WARN" "Container '${cname}' is in state '${status}'; starting."
      if [[ "${DRY_RUN}" == "true" ]]; then
        log "DRY-RUN" "Would run: docker start ${cname}"
      else
        if docker start "${cname}" >/dev/null; then
          log "ACTION" "Started stopped container '${cname}'."
        else
          log "ERROR" "Failed to start container '${cname}'."
          failures=$((failures + 1))
        fi
      fi
    else
      log "OK" "Container '${cname}': status=${status} health=${health}"
    fi
  done
}

check_systemd_units() {
  [[ -z "${WATCHDOG_SYSTEMD_UNITS}" ]] && return 0
  if ! command -v systemctl >/dev/null 2>&1; then
    log "WARN" "systemctl not available; skipping systemd unit checks."
    return 0
  fi

  local units=()
  IFS=',' read -r -a units <<< "${WATCHDOG_SYSTEMD_UNITS}"

  local unit
  for unit in "${units[@]}"; do
    unit="${unit//[[:space:]]/}"
    [[ -z "${unit}" ]] && continue

    if systemctl is-active --quiet "${unit}"; then
      log "OK" "systemd unit '${unit}' is active."
    else
      log "WARN" "systemd unit '${unit}' is not active; attempting restart."
      if [[ "${DRY_RUN}" == "true" ]]; then
        log "DRY-RUN" "Would run: systemctl restart ${unit}"
      else
        if systemctl restart "${unit}"; then
          log "ACTION" "Restarted systemd unit '${unit}'."
        else
          log "ERROR" "Failed to restart systemd unit '${unit}'."
          failures=$((failures + 1))
        fi
      fi
    fi
  done
}

check_endpoints() {
  [[ -z "${WATCHDOG_ENDPOINTS}" ]] && return 0
  if ! command -v curl >/dev/null 2>&1; then
    log "WARN" "curl not available; skipping HTTP endpoint probes."
    return 0
  fi

  local endpoints=()
  IFS=',' read -r -a endpoints <<< "${WATCHDOG_ENDPOINTS}"

  local url
  for url in "${endpoints[@]}"; do
    url="${url//[[:space:]]/}"
    [[ -z "${url}" ]] && continue

    if curl -fsS --max-time 5 "${url}" >/dev/null 2>&1; then
      log "OK" "Endpoint healthy: ${url}"
    else
      log "WARN" "Endpoint probe failed: ${url}"
      failures=$((failures + 1))
    fi
  done
}

get_disk_used_pct() {
  local dir="$1"
  df -P "${dir}" | awk 'NR==2 {gsub(/%/, "", $5); print $5}'
}

get_disk_free_gb() {
  local dir="$1"
  df -Pk "${dir}" | awk 'NR==2 {printf "%d\n", int($4 / 1048576)}'
}

prune_recordings_ring_buffer() {
  [[ -z "${WATCHDOG_RECORDINGS_DIR}" ]] && return 0
  if [[ ! -d "${WATCHDOG_RECORDINGS_DIR}" ]]; then
    log "WARN" "Recordings directory does not exist: ${WATCHDOG_RECORDINGS_DIR}"
    return 0
  fi

  # 1. Age-based retention pruning
  if [[ "${WATCHDOG_RETENTION_DAYS}" =~ ^[0-9]+$ ]] && [[ "${WATCHDOG_RETENTION_DAYS}" -gt 0 ]]; then
    local expired_count=0
    while IFS= read -r -d '' file; do
      if [[ "${DRY_RUN}" == "true" ]]; then
        log "DRY-RUN" "Would delete expired clip: ${file}"
      else
        rm -f -- "${file}"
      fi
      expired_count=$((expired_count + 1))
    done < <(find "${WATCHDOG_RECORDINGS_DIR}" -type f -mtime "+${WATCHDOG_RETENTION_DAYS}" -print0 2>/dev/null || true)

    if [[ ${expired_count} -gt 0 ]]; then
      log "ACTION" "Pruned ${expired_count} recording file(s) older than ${WATCHDOG_RETENTION_DAYS} days."
    fi
  fi

  # 2. Ring-buffer FIFO pruning when disk usage exceeds threshold or free space is low
  local used_pct free_gb pruned=0
  used_pct="$(get_disk_used_pct "${WATCHDOG_RECORDINGS_DIR}")"
  free_gb="$(get_disk_free_gb "${WATCHDOG_RECORDINGS_DIR}")"

  if [[ "${used_pct}" -ge "${WATCHDOG_MAX_DISK_PCT}" || "${free_gb}" -lt "${WATCHDOG_MIN_FREE_GB}" ]]; then
    log "WARN" "Disk pressure on ${WATCHDOG_RECORDINGS_DIR}: used=${used_pct}% (max=${WATCHDOG_MAX_DISK_PCT}%), free=${free_gb}GB (min=${WATCHDOG_MIN_FREE_GB}GB)."

    local oldest_file
    while [[ "${used_pct}" -ge "${WATCHDOG_MAX_DISK_PCT}" || "${free_gb}" -lt "${WATCHDOG_MIN_FREE_GB}" ]]; do
      if [[ ${pruned} -ge "${WATCHDOG_MAX_PRUNE_PER_RUN}" ]]; then
        log "WARN" "Reached max prune cap (${WATCHDOG_MAX_PRUNE_PER_RUN}) for this run."
        break
      fi

      oldest_file="$(
        find "${WATCHDOG_RECORDINGS_DIR}" -type f -printf '%T@ %p\n' 2>/dev/null \
          | sort -n \
          | head -n 1 \
          | cut -d' ' -f2- || true
      )"
      [[ -z "${oldest_file}" ]] && break

      if [[ "${DRY_RUN}" == "true" ]]; then
        log "DRY-RUN" "Would ring-buffer prune oldest file: ${oldest_file}"
        break
      fi

      rm -f -- "${oldest_file}"
      pruned=$((pruned + 1))
      used_pct="$(get_disk_used_pct "${WATCHDOG_RECORDINGS_DIR}")"
      free_gb="$(get_disk_free_gb "${WATCHDOG_RECORDINGS_DIR}")"
    done

    if [[ ${pruned} -gt 0 ]]; then
      log "ACTION" "Ring-buffer pruned ${pruned} oldest file(s). Disk now: used=${used_pct}%, free=${free_gb}GB."
    fi
  else
    log "OK" "Recordings disk healthy (${WATCHDOG_RECORDINGS_DIR}): used=${used_pct}%, free=${free_gb}GB."
  fi

  # Clean up empty dated subdirectories without removing the root recordings directory
  if [[ "${DRY_RUN}" == "false" ]]; then
    find "${WATCHDOG_RECORDINGS_DIR}" -mindepth 1 -type d -empty -delete 2>/dev/null || true
  fi
}

log "INFO" "Starting Office Server Watchdog (dry_run=${DRY_RUN})"
check_docker_containers
check_systemd_units
check_endpoints
prune_recordings_ring_buffer

if [[ ${failures} -gt 0 ]]; then
  log "WARN" "Watchdog completed with ${failures} warning/failure(s)."
  exit 1
fi

log "INFO" "Watchdog completed cleanly."
exit 0
