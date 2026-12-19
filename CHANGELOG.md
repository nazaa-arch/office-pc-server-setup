# Changelog

All notable changes to **office-pc-server-setup** are documented in this file.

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
