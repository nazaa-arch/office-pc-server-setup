#!/usr/bin/env bash
# Auto-check & auto-test GitHub repository updater with automatic rollback on test failure.
# Designed to run unattended via systemd timer (e.g. weekly Sun 03:00 WIB) on Ubuntu Server.
#
# Manifest format (repos.conf, one entry per line):
#   /opt/my-app|main|pytest -q|sudo systemctl restart my-app
#   /opt/sba-toolkit/app|main|node --test tests/*.test.mjs|docker compose up -d --build
set -euo pipefail

MANIFEST="${1:-/etc/office-server/repos.conf}"
WEBHOOK_URL="${ALERT_WEBHOOK_URL:-}"
DRY_RUN="${DRY_RUN:-0}"

log() {
  printf '[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"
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

if [[ ! -f "$MANIFEST" ]]; then
  log "Manifest not found: $MANIFEST (copy docs/AUTO_UPDATE_GITHUB.md example to $MANIFEST)"
  exit 1
fi

updated_count=0
failed_count=0

while IFS='|' read -r repo_dir branch test_cmd restart_cmd; do
  # Skip empty lines and comments
  [[ -z "${repo_dir:-}" || "$repo_dir" =~ ^[[:space:]]*# ]] && continue
  branch="${branch:-main}"

  if [[ ! -d "$repo_dir/.git" ]]; then
    notify "SKIP: $repo_dir is not a git repository"
    continue
  fi

  log "Checking $repo_dir ($branch)..."
  (
    cd "$repo_dir"
    git fetch --prune origin "$branch" >/dev/null 2>&1
    local_sha=$(git rev-parse HEAD)
    remote_sha=$(git rev-parse "origin/$branch")

    if [[ "$local_sha" == "$remote_sha" ]]; then
      log "Up-to-date: $repo_dir ($local_sha)"
      exit 0
    fi

    log "Update found in $repo_dir: ${local_sha:0:7} -> ${remote_sha:0:7}"
    if [[ "$DRY_RUN" == "1" ]]; then
      notify "DRY-RUN: Update available for $repo_dir (${local_sha:0:7} -> ${remote_sha:0:7})"
      exit 0
    fi

    if ! git merge --ff-only "origin/$branch" >/dev/null 2>&1; then
      notify "FAIL: $repo_dir cannot fast-forward merge; manual review required"
      exit 2
    fi

    if [[ -n "${test_cmd:-}" ]]; then
      log "Running tests in $repo_dir: $test_cmd"
      if ! bash -c "$test_cmd"; then
        log "Tests FAILED in $repo_dir — rolling back to ${local_sha:0:7}"
        git reset --hard "$local_sha" >/dev/null 2>&1
        notify "ROLLBACK: $repo_dir failed tests on ${remote_sha:0:7}; restored ${local_sha:0:7}"
        exit 2
      fi
    fi

    if [[ -n "${restart_cmd:-}" ]]; then
      log "Applying restart/deploy in $repo_dir: $restart_cmd"
      if ! bash -c "$restart_cmd"; then
        log "Restart FAILED in $repo_dir — rolling back to ${local_sha:0:7}"
        git reset --hard "$local_sha" >/dev/null 2>&1
        notify "ROLLBACK: $repo_dir restart failed on ${remote_sha:0:7}; restored ${local_sha:0:7}"
        exit 2
      fi
    fi

    notify "UPDATED: $repo_dir (${local_sha:0:7} -> ${remote_sha:0:7}) — tests passed & restarted"
    exit 10
  )
  rc=$?
  if [[ "$rc" -eq 10 ]]; then
    updated_count=$((updated_count + 1))
  elif [[ "$rc" -ne 0 ]]; then
    failed_count=$((failed_count + 1))
  fi
done < "$MANIFEST"

log "Auto-updater finished: updated=$updated_count failed=$failed_count"
[[ "$failed_count" -eq 0 ]]
