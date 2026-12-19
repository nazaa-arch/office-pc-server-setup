#!/usr/bin/env bash
# ==============================================================================
# Daily Automated Backup Script (Configs + Docker Named Volumes)
# - Sets umask 077 so backups & checksums are readable only by owner (0600)
# - Stops SQLite-backed containers briefly for consistent snapshots (auto-restarts on exit)
# - Filters volumes by Compose project label (with fallback to known volume names)
# - Verifies archive integrity via `tar -tzf` and `sha256sum -c`
#
# Example root cron (daily at 02:30 WIB via `sudo crontab -e`):
#   30 2 * * * /opt/office-pc-server-setup/scripts/backup.sh /opt/office-pc-server-setup/docker /var/backups/office-server 14 >> /var/log/office-backup.log 2>&1
# ==============================================================================
set -euo pipefail
umask 077

CONFIG_DIR="${1:-./docker}"
BACKUP_DIR="${2:-./backups}"
RETENTION_DAYS="${3:-14}"
COMPOSE_PROJECT="${4:-docker}"
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"
STAGING_DIR="$(mktemp -d)"
ARCHIVE_NAME="office-server-backup-${TIMESTAMP}.tar.gz"
STOPPED_CONTAINERS=()

cleanup() {
  local exit_code=$?
  if [[ ${#STOPPED_CONTAINERS[@]} -gt 0 ]] && command -v docker >/dev/null 2>&1; then
    echo "Restarting stopped containers: ${STOPPED_CONTAINERS[*]}"
    docker start "${STOPPED_CONTAINERS[@]}" >/dev/null || true
  fi
  rm -rf "${STAGING_DIR}"
  exit "${exit_code}"
}
trap cleanup EXIT INT TERM

mkdir -p "${BACKUP_DIR}"
chmod 700 "${BACKUP_DIR}"

echo "[1/4] Copying configuration directory (${CONFIG_DIR})..."
mkdir -p "${STAGING_DIR}/config"
cp -a "${CONFIG_DIR}/." "${STAGING_DIR}/config/"

if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  echo "[2/4] Pausing running SQLite-backed office containers for consistent snapshots..."
  for cname in office-uptime-kuma office-open-webui office-portainer; do
    running="$(docker inspect -f '{{.State.Running}}' "${cname}" 2>/dev/null || echo "false")"
    if [[ "${running}" == "true" ]]; then
      docker stop "${cname}" >/dev/null
      STOPPED_CONTAINERS+=("${cname}")
    fi
  done

  echo "[3/4] Backing up Docker named volumes..."
  mkdir -p "${STAGING_DIR}/volumes"
  VOLUME_LIST="$(docker volume ls --filter "label=com.docker.compose.project=${COMPOSE_PROJECT}" --format '{{.Name}}' 2>/dev/null || true)"
  if [[ -z "${VOLUME_LIST}" ]]; then
    VOLUME_LIST="$(docker volume ls --format '{{.Name}}' | grep -E '(uptime_kuma_data|open_webui_data|portainer_data|caddy_data|caddy_config)$' || true)"
  fi
  if [[ -n "${VOLUME_LIST}" ]]; then
    while IFS= read -r vol; do
      [[ -z "${vol}" ]] && continue
      # Skip huge Ollama model cache volume (re-pullable) unless explicitly desired
      if [[ "${vol}" == *ollama_data ]]; then
        continue
      fi
      echo "  - Volume: ${vol}"
      docker run --rm \
        -v "${vol}:/volume:ro" \
        -v "${STAGING_DIR}/volumes:/out" \
        alpine:3.21 \
        tar -czf "/out/${vol}.tar.gz" -C /volume .
    done <<< "${VOLUME_LIST}"
  else
    echo "  (No matching Docker named volumes found yet.)"
  fi
else
  echo "[2/4] Docker daemon not reachable — backing up config directory only."
fi

ARCHIVE_PATH="${BACKUP_DIR}/${ARCHIVE_NAME}"
echo "[4/4] Creating and verifying archive: ${ARCHIVE_PATH}"
tar --exclude='*.log' --exclude='__pycache__' -czf "${ARCHIVE_PATH}" -C "${STAGING_DIR}" .
chmod 600 "${ARCHIVE_PATH}"

(
  cd "${BACKUP_DIR}"
  sha256sum "${ARCHIVE_NAME}" > "${ARCHIVE_NAME}.sha256"
  chmod 600 "${ARCHIVE_NAME}.sha256"
  sha256sum -c "${ARCHIVE_NAME}.sha256" >/dev/null
)
tar -tzf "${ARCHIVE_PATH}" >/dev/null

echo "Pruning backups older than ${RETENTION_DAYS} days in ${BACKUP_DIR}..."
find "${BACKUP_DIR}" -type f \( -name "office-server-backup-*.tar.gz" -o -name "office-server-backup-*.sha256" \) -mtime "+${RETENTION_DAYS}" -delete

echo "Backup completed and verified (tar + sha256): ${ARCHIVE_PATH}"
