# Security Policy

## Supported Versions

Only the latest `main` branch and latest tagged release receive security fixes.

## Hardening Guarantees & Non-Goals

- **Never commit secrets:** `docker/.env`, SSH private keys (`id_ed25519*`, `*.key`, `*.pem`), and backup archives are excluded via `.gitignore` and generated with `0600` permissions on Unix.
- **Docker vs. UFW:** Docker manipulates `iptables` directly and bypasses UFW for ports published on `0.0.0.0`. All administrative and internal service ports in `docker/docker-compose.yml` are bound to `127.0.0.1` by default and audited by `COMPOSE-005`.
- **SSH Hardening:** `scripts/ubuntu-bootstrap.sh` writes `/etc/ssh/sshd_config.d/00-office-server-hardening.conf` (first-match precedence over `50-cloud-init.conf`), validates with `sshd -t` before reloading, and can be verified live via `sudo python3 -m server_setup audit --ssh`.
- **Docker Socket Isolation:** `portainer` is isolated in an opt-in `--profile admin` profile because read-write `/var/run/docker.sock` access is equivalent to host root.

## Reporting a Vulnerability

If you discover a security flaw in the provisioning scripts, Docker configuration, or Python auditor, please open a private security advisory on GitHub or contact the maintainer directly rather than posting exploit details publicly.
