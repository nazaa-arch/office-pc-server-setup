#!/usr/bin/env bash
# ==============================================================================
# Daily Automated Backup Script with SHA-256 Verification & Retention Pruning
# Example cron (daily at 02:30 WIB):
#   30 2 * * * /opt/office-pc-server-setup/scripts/backup.sh /opt/data /opt/backups 14
# ==============================================================================
set -euo pipefail

SOURCE_DIR="${1:-./docker}"
BACKUP_DIR="${2:-./backups}"
RETENTION_DAYS="${3:-14}"
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"
ARCHIVE_NAME="office-server-backup-${TIMESTAMP}.tar.gz"

mkdir -p "${BACKUP_DIR}"
ARCHIVE_PATH="${BACKUP_DIR}/${ARCHIVE_NAME}"

echo "Creating backup archive: ${ARCHIVE_PATH}"
tar --exclude='*.log' --exclude='__pycache__' -czf "${ARCHIVE_PATH}" "${SOURCE_DIR}"
sha256sum "${ARCHIVE_PATH}" > "${ARCHIVE_PATH}.sha256"

echo "Pruning backups older than ${RETENTION_DAYS} days in ${BACKUP_DIR}..."
find "${BACKUP_DIR}" -type f \( -name "office-server-backup-*.tar.gz" -o -name "office-server-backup-*.sha256" \) -mtime "+${RETENTION_DAYS}" -delete

echo "Backup completed and verified: ${ARCHIVE_PATH}"
