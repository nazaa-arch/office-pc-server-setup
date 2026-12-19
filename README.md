# Office PC Server Setup Kit

[![CI](https://github.com/nazaa-arch/office-pc-server-setup/actions/workflows/ci.yml/badge.svg)](https://github.com/nazaa-arch/office-pc-server-setup/actions/workflows/ci.yml) ![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab.svg) ![Zero Dependencies](https://img.shields.io/badge/core%20deps-zero-16a34a.svg) ![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)

Paket persiapan siap pakai untuk mengubah **PC kantor baru** menjadi **server lokal 24/7** yang aman, terkelola, dan siap menjalankan layanan Docker + AI lokal (Ollama / Open WebUI).

---

## Fitur Utama

- **Bootstrap Otomatis Linux & Windows/WSL2 (`scripts/`):**
  - `ubuntu-bootstrap.sh`: Update Ubuntu 24.04/Debian, atur zona waktu `Asia/Jakarta`, matikan *sleep/suspend* untuk uptime 24/7, install Docker Engine + Compose, aktifkan firewall UFW & Fail2ban, opsi *SSH key-only hardening* (dengan proteksi anti-lockout), dan opsi Tailscale VPN.
  - `windows-wsl-prep.ps1`: Persiapan cepat jika PC datang dengan Windows 11 Pro (disable sleep AC, install WSL2 Ubuntu, Git, Python, Docker Desktop, Tailscale via `winget`).
  - `backup.sh` & `healthcheck.sh`: Backup harian otomatis dengan checksum SHA-256 + retensi otomatis, serta cek kesehatan server 1 perintah.
- **Modular Docker Compose Stack (`docker/`):**
  - `--profile core`: **Caddy** (reverse proxy), **Uptime Kuma** (uptime monitor), **Portainer** (manajemen kontainer).
  - `--profile ai`: **Ollama** + **Open WebUI** (asisten AI privat di jaringan kantor).
  - `--profile monitoring`: **Dozzle** (live log viewer ringan).
  - Seluruh image menggunakan versi terpin (*pinned tags*), kebijakan `restart: unless-stopped`, dan port admin diikat ke `127.0.0.1` secara default.
- **Zero-Dependency Python CLI (`server_setup/`):**
  - `preflight`: Cek OS, CPU, ruang disk, ketersediaan binary (`git`, `docker`, `tailscale`, `ssh`), dan konflik port TCP.
  - `generate-env`: Membuat `docker/.env` dari `.env.example` dengan secret acak kriptografis (`secrets.token_hex`).
  - `audit`: Audit statis `docker-compose.yml`, `.env`, dan `sshd_config` untuk mendeteksi secret default, `privileged: true`, image `:latest`, atau login root SSH.
  - `checklist`: Menampilkan checklist Hari-1 Bahasa Indonesia langsung di terminal.

---

## Struktur Repositori

```text
office-pc-server-setup/
├── docs/
│   └── DAY1_CHECKLIST.md         # Panduan lengkap Hari-1 saat PC kantor datang
├── scripts/
│   ├── ubuntu-bootstrap.sh       # Provisioning & hardening Ubuntu/Debian 24/7
│   ├── windows-wsl-prep.ps1      # Persiapan Windows 11 + WSL2
│   ├── backup.sh                 # Backup harian terkompresi + SHA-256 + pruning
│   └── healthcheck.sh            # Ringkasan CPU/RAM/Disk/Docker/Tailscale
├── docker/
│   ├── docker-compose.yml        # Stack modular (core, ai, monitoring)
│   ├── Caddyfile                 # Konfigurasi reverse proxy lokal
│   └── .env.example              # Template variabel lingkungan aman
├── server_setup/
│   ├── preflight.py              # Host & port preflight checker
│   ├── config_audit.py           # Auditor keamanan Docker/.env/SSH + generator secret
│   └── cli.py                    # CLI (`preflight`, `audit`, `generate-env`, `checklist`)
├── tests/                        # Unit tests (Python stdlib `unittest`)
├── .github/workflows/ci.yml      # CI otomatis: unit tests + config audit
└── pyproject.toml
```

---

## Quick Start Saat PC Kantor Datang

Lihat panduan lengkapnya di [docs/DAY1_CHECKLIST.md](docs/DAY1_CHECKLIST.md), atau jalankan langkah ringkas ini:

```bash
git clone https://github.com/nazaa-arch/office-pc-server-setup.git
cd office-pc-server-setup

# 1. Lihat checklist Hari-1
python3 -m server_setup checklist

# 2. (Ubuntu Server) Jalankan bootstrap & install Tailscale
sudo bash scripts/ubuntu-bootstrap.sh --install-tailscale

# 3. Cek kesiapan host & port
python3 -m server_setup preflight

# 4. Generate docker/.env dengan secret acak
python3 -m server_setup generate-env --output docker/.env

# 5. Audit keamanan konfigurasi
python3 -m server_setup audit --dir docker

# 6. Jalankan stack inti (+ opsional --profile ai --profile monitoring)
docker compose -f docker/docker-compose.yml --profile core up -d
```

---

## Menjalankan Unit Tests

```bash
python -m unittest discover -s tests -v
```

---

## License

MIT License — Copyright (c) 2026 Muhammad Naza Firmansyah. See [LICENSE](LICENSE).
