# Changelog

All notable changes to **office-pc-server-setup** are documented in this file.

## [0.1.0] - 2026-12-19

### Added
- Day-1 provisioning scripts for Ubuntu/Debian (`scripts/ubuntu-bootstrap.sh`) and Windows 11/WSL2 (`scripts/windows-wsl-prep.ps1`).
- Automated SHA-256 backup script (`scripts/backup.sh`) and server healthcheck (`scripts/healthcheck.sh`).
- Modular Docker Compose stack (`core`, `ai`, `monitoring`) with Caddy reverse proxy, Uptime Kuma, Portainer, Dozzle, Ollama, and Open WebUI.
- Zero-dependency Python CLI (`server_setup`) with `preflight`, `audit`, `generate-env`, and `checklist` commands.
- Bahasa Indonesia Day-1 arrival playbook (`docs/DAY1_CHECKLIST.md`) and GitHub Actions CI.
