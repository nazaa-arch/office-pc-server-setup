#!/usr/bin/env bash
# Expert Linux Server Antivirus & Active Intrusion/Sabotage Guard setup & runner.
# Installs ClamAV + freshclam, rkhunter, optional USB storage lockdown, and daily systemd timer.
set -euo pipefail

ACTION="${1:-scan}"
TARGET_DIR="${2:-/opt}"
QUARANTINE_DIR="${QUARANTINE_DIR:-/var/quarantine/office-server}"
FIM_BASELINE="${FIM_BASELINE:-/etc/office-server/fim-baseline.json}"
WEBHOOK_URL="${ALERT_WEBHOOK_URL:-}"

log() {
  printf '[%s] [security-guard] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"
}

notify() {
  local msg="$1"
  log "$msg"
  if [[ -n "$WEBHOOK_URL" ]] && command -v curl >/dev/null 2>&1; then
    local escaped
    escaped=$(printf '%s' "$msg" | sed 's/\\/\\\\/g; s/"/\\"/g')
    curl -fsS -m 10 -H "Content-Type: application/json" \
      -d "{\"text\":\"${escaped}\",\"content\":\"${escaped}\"}" \
      "$WEBHOOK_URL" >/dev/null 2>&1 || true
  fi
}

case "$ACTION" in
  install)
    log "Installing ClamAV, rkhunter, and security defense tools..."
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install -y -qq clamav clamav-daemon rkhunter auditd fail2ban
    systemctl stop clamav-freshclam || true
    freshclam || true
    systemctl enable --now clamav-freshclam clamav-daemon fail2ban auditd
    mkdir -p "$QUARANTINE_DIR" /etc/office-server
    chmod 700 "$QUARANTINE_DIR"
    log "Antivirus & intrusion defense installed."
    ;;

  lock-usb)
    log "Disabling USB mass storage kernel module (prevents physical USB malware insertion)..."
    printf 'install usb-storage /bin/true\nblacklist usb-storage\n' > /etc/modprobe.d/disable-usb-storage.conf
    modprobe -r usb-storage 2>/dev/null || true
    log "USB storage locked. Reboot or keep module unloaded."
    ;;

  fim-init)
    log "Creating SHA-256 File Integrity baseline at $FIM_BASELINE..."
    python3 -m server_setup guard fim-init \
      --baseline "$FIM_BASELINE" \
      --paths /etc/passwd /etc/sudoers /etc/ssh/sshd_config /etc/crontab "$TARGET_DIR"
    ;;

  scan|quarantine)
    EXTRA_FLAGS=()
    if [[ "$ACTION" == "quarantine" ]]; then
      EXTRA_FLAGS+=(--quarantine "$QUARANTINE_DIR")
    fi
    log "Running heuristic + ClamAV scan on $TARGET_DIR and /tmp..."
    rc=0
    python3 -m server_setup guard scan --dir "$TARGET_DIR" "${EXTRA_FLAGS[@]}" || rc=$?
    python3 -m server_setup guard scan --dir /tmp --temp-elf "${EXTRA_FLAGS[@]}" || rc=$?
    if [[ -f "$FIM_BASELINE" ]]; then
      python3 -m server_setup guard fim-verify --baseline "$FIM_BASELINE" || rc=$?
    fi
    if [[ "$rc" -ne 0 ]]; then
      notify "CRITICAL ALERT: Security Guard detected malware, intrusion, or file tampering on $(hostname)!"
      exit "$rc"
    fi
    log "Clean: no malware or unauthorized file tampering detected."
    ;;

  *)
    echo "Usage: sudo bash scripts/security-guard.sh {install|lock-usb|fim-init|scan|quarantine} [target_dir]" >&2
    exit 1
    ;;
esac
