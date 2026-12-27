# Changelog

All notable changes to **office-pc-server-setup** are documented in this file.

## [1.0.0] - 2026-12-27 (`update`)

### Stable Release
- Promoted to stable `v1.0.0` release.

## [0.3.0] - 2026-12-24

### Added
- **24/7 Edge Media / CCTV & Watchdog Stack:**
  - Added optional `--profile edge-media` (`mediamtx` RTSP/HLS router bound to `127.0.0.1` with memory limit and log rotation) to `docker/docker-compose.yml` and `docker/.env.example`.
  - Added explicit `json-file` log rotation (`max-size: "10m"`, `max-file: "3"`) to all Compose services.
  - Added `scripts/watchdog.sh` (LF endings, executable, ShellCheck-clean) for auto-recovering unhealthy/stopped Docker containers, host systemd units, HTTP health endpoints, and FIFO disk ring-buffer pruning of CCTV motion clips/recordings.
  - Added `docs/SYSTEMD_WATCHDOG.md` with production `office-watchdog.service`, `office-watchdog.timer`, host-native audio-bridge/Studio AI service template, and `journald` disk-cap configuration.
- **Upgraded Preflight & Audit CLI (`server_setup/`):**
  - Added `--min-disk-gb` (preserving `--min-gb` alias), `--max-disk-pct`, disk headroom reporting (`disk_used_pct`, `disk_headroom_gb`), and graceful NVIDIA GPU/VRAM detection (`nvidia-smi`, `--min-vram-gb`, `--skip-gpu`) to `preflight`.
  - Added `COMPOSE-008` (per-service container log rotation audit) and `audit --watchdog` (`audit_watchdog_and_logs` checking `/etc/docker/daemon.json`, `journald` `SystemMaxUse=`, `scripts/watchdog.sh`, and `office-watchdog.timer`).
- **Power-Outage Auto-Boot & UPS Runbook:** Added `docs/POWER_RESILIENCE.md` covering BIOS "Restore on AC Power Loss", NUT (`usbhid-ups`) and `apcupsd` graceful shutdown, and cold-reboot recovery verification.

## [0.2.1] - 2026-12-19

### Fixed
- **CI Lint & Reproducibility:** Pinned `ruff==0.11.12` with explicit `[tool.ruff.lint]` config in `pyproject.toml`, resolved all ruff lint findings, and replaced `Write-Host` with `Write-Output` in `scripts/windows-wsl-prep.ps1` for clean `PSScriptAnalyzer`.
- **Docker CLI Audit:** Added `--profile "*"` to `docker compose config --format json` in `config_audit.py` and added `COMPOSE-000` when 0 services are parsed.
- **WSL2 Startup Task & Hyper-V Firewall:** Switched Scheduled Task to current user (`-LogonType S4U`), `--exec sleep infinity`, unlimited execution time, and added Hyper-V Firewall rules for ports 80/443 under `networkingMode=mirrored`.
- **Caddy HTTPS & DNS:** Switched default host from `.local` to RFC 8375 `office.home.arpa`, added `:80` HTTP-to-HTTPS redirect (`308`), and documented DNS/hosts + Caddy Root CA trust steps.
- **Line Endings & Bash Hardening:** Added `.gitattributes` (`*.sh text eol=lf`), `mkdir -p /run/sshd` before `sshd -t` (Ubuntu 24.04 socket activation), WSL2 auto-detection in `ubuntu-bootstrap.sh`, and `docker inspect` + Compose project volume filtering in `backup.sh`.

## [0.2.0] - 2026-12-19

### Fixed
- **SSH Hardening Precedence & Safe Reload:** Renamed drop-in to `00-office-server-hardening.conf` (wins first-match over `50-cloud-init.conf`), replaced unsafe `&& ... ||` reload with guarded `if sshd -t; then ... else rm -f ...; fi`, and verified active config via `sshd -T`.
- **Caddy Routing & Security:** Removed unauthenticated `/logs` Dozzle LAN route and broken `/status` Uptime Kuma subpath; switched to `tls internal` HTTPS subdomains (`ai.*`, `status.*`).
- **Backup Consistency & Verification:** Added `umask 077` (`0600` archives), Docker named volume backups (`uptime_kuma_data`, `open_webui_data`, `portainer_data`, `caddy_*`) with automatic SQLite container stop/restart trap, and real `tar -tzf` + `sha256sum -c` verification.
- **Debian & Root Home Support:** `ubuntu-bootstrap.sh` now reads `$ID` from `/etc/os-release` and resolves home via `getent passwd`.
- **Preflight Port Accuracy:** Distinguished `EACCES`/`EPERM` (`privileged`) from `EADDRINUSE` (`in_use`) on ports `<1024`.
- **Env Auditor Regex:** Caught empty secret values (`ENV-002`) without false-positiving on real secrets starting with `"secret"`.

### Added
- **24/7 Reliability:** Docker JSON log rotation (`10m × 3`), `unattended-upgrades` config, non-interactive `apt-get upgrade` flags, `mem_limit` & `healthcheck` in Compose, `TZ` propagation, `OPEN_WEBUI_ENABLE_SIGNUP=false`, and opt-in `--profile admin` for Portainer.
- **Windows/WSL2 Native Docker Path:** Replaced Docker Desktop with WSL2 native Docker Engine, `.wslconfig` (`vmIdleTimeout=-1`, `networkingMode=mirrored`), startup Scheduled Task, Windows Update active hours, `#Requires -RunAsAdministrator`, and `$LASTEXITCODE` checks.
- **Expanded Python CLI:** RAM & Docker daemon/compose checks, `--min-score` exit gating, Compose rules `COMPOSE-004`–`007` + per-service `COMPOSE-003`, `audit --ssh` (`sshd -T`), `chmod 0600` on `generate-env`, and single-source version/checklist loading.
- **Repo Hygiene & CI:** `docs/RESTORE.md`, `SECURITY.md`, `.github/dependabot.yml`, SHA-pinned GitHub Actions with `permissions: contents: read`, `shellcheck`, `ruff`, `docker compose config -q`, and `PSScriptAnalyzer`.

## [0.1.0] - 2026-12-19

### Added
- Initial release of `office-pc-server-setup`.
