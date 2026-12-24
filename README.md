# Office PC Server Setup Kit

[![CI](https://github.com/nazaa-arch/office-pc-server-setup/actions/workflows/ci.yml/badge.svg)](https://github.com/nazaa-arch/office-pc-server-setup/actions/workflows/ci.yml) ![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab.svg) ![Zero Dependencies](https://img.shields.io/badge/core%20deps-zero-16a34a.svg) ![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)

Paket persiapan siap pakai untuk mengubah **PC kantor baru** menjadi **server lokal 24/7** yang aman, terkelola, dan siap menjalankan layanan Docker + AI lokal (Ollama / Open WebUI).

---

## Fitur Utama

- **Bootstrap Otomatis Ubuntu/Debian & Windows/WSL2 (`scripts/`):**
  - `ubuntu-bootstrap.sh`: Mendukung **Ubuntu & Debian** (`$ID` dari `/etc/os-release`), update non-interaktif (`--force-confold`), konfigurasi otomatis `unattended-upgrades`, zona waktu `Asia/Jakarta`, matikan *sleep/suspend*, Docker Engine + rotasi log (`10m × 3` di `/etc/docker/daemon.json`), UFW + Fail2ban, SSH hardening `00-office-server-hardening.conf` (menang atas `50-cloud-init.conf` + validasi aman `if sshd -t`), dan opsi Tailscale.
  - `windows-wsl-prep.ps1`: Persiapan Windows 11 Pro tanpa Docker Desktop (menggunakan **Docker Engine native di WSL2** + `vmIdleTimeout=-1` + `networkingMode=mirrored` + Scheduled Task boot otomatis + jam aktif Windows Update).
  - `backup.sh`, `healthcheck.sh`, & `watchdog.sh`: Backup **config + Docker named volumes** dengan `umask 077`, pause container SQLite sementara demi konsistensi data, verifikasi nyata (`tar -tzf` + `sha256sum -c`), serta **watchdog 24/7 + ring-buffer pruner** (`scripts/watchdog.sh`) untuk auto-recovery container/unit systemd dan pemangkasan otomatis klip rekaman CCTV agar disk tidak pernah penuh.
- **Modular Docker Compose Stack (`docker/`):**
  - `--profile core`: **Caddy** (HTTPS `tls internal` via subdomain `ai.*` & `status.*`, HTTP/3 UDP 443), **Uptime Kuma** (built-in v2 healthcheck).
  - `--profile ai`: **Ollama** (`mem_limit` + healthcheck) + **Open WebUI** (`condition: service_healthy`, `ENABLE_SIGNUP=false` default).
  - `--profile edge-media`: **MediaMTX** (router RTSP/HLS ringan untuk CCTV motion recording & audio bridge, terikat `127.0.0.1` dengan batas memori & rotasi log).
  - `--profile monitoring`: **Dozzle** (log viewer lokal, tidak diekspos ke LAN).
  - `--profile admin`: **Portainer** (opsional terpisah karena akses `docker.sock` setara root).
- **Zero-Dependency Python CLI (`server_setup/`):**
  - `preflight`: Cek OS, CPU, **RAM**, **NVIDIA GPU VRAM** (`nvidia-smi` opsional untuk Ollama/Whisper/Studio AI), **disk headroom & retensi** (`--min-disk-gb`, `--max-disk-pct`), binary, `docker compose version`, konektivitas daemon Docker, dan status port (`EACCES` *privileged* vs `EADDRINUSE`), dengan exit code non-0 jika skor di bawah `--min-score`.
  - `generate-env`: Membuat `docker/.env` (izin `0600`) dengan secret acak kriptografis.
  - `audit`: Audit statis/Docker Compose (`docker compose config --format json` atau parser YAML bawaan) untuk 8 aturan keamanan & stabilitas (`COMPOSE-001`–`008` termasuk rotasi log), `.env`, **`audit --ssh`** (`sshd -T`), serta **`audit --watchdog`** (cek rotasi log Docker daemon, batas `journald`, dan timer watchdog).
  - `checklist`: Menampilkan [docs/DAY1_CHECKLIST.md](docs/DAY1_CHECKLIST.md) (satu sumber kebenaran).

---

## Struktur Repositori

```text
office-pc-server-setup/
├── docs/
│   ├── DAY1_CHECKLIST.md         # Panduan lengkap Hari-1 saat PC kantor datang
│   ├── POWER_RESILIENCE.md       # BIOS AC Power On, UPS NUT/apcupsd & cold-boot test
│   ├── RESTORE.md                # Panduan teruji verifikasi & restore backup
│   └── SYSTEMD_WATCHDOG.md       # Systemd watchdog timer, audio bridge & ring-buffer pruning
├── scripts/
│   ├── ubuntu-bootstrap.sh       # Provisioning & hardening Ubuntu/Debian 24/7
│   ├── windows-wsl-prep.ps1      # Persiapan Windows 11 + WSL2 (tanpa Docker Desktop)
│   ├── backup.sh                 # Backup config + Docker volumes + SHA-256 + tar verify
│   ├── healthcheck.sh            # Ringkasan CPU/RAM/Disk/Docker/Tailscale
│   └── watchdog.sh               # Auto-recovery container/systemd + ring-buffer pruner
├── docker/
│   ├── docker-compose.yml        # Stack modular (core, ai, edge-media, monitoring, admin)
│   ├── Caddyfile                 # Reverse proxy HTTPS subdomain (`tls internal`)
│   └── .env.example              # Template variabel lingkungan aman
├── server_setup/
│   ├── preflight.py              # Host, RAM, Docker daemon & port preflight checker
│   ├── config_audit.py           # Auditor Docker/.env/SSH (`sshd -T`) + generator secret
│   └── cli.py                    # CLI (`preflight`, `audit`, `generate-env`, `checklist`)
├── tests/                        # Unit tests (Python stdlib `unittest`)
├── .github/
│   ├── dependabot.yml            # Pembaruan otomatis mingguan compose & GitHub Actions
│   └── workflows/ci.yml          # unittest + audit + shellcheck + ruff + PSScriptAnalyzer
├── SECURITY.md
└── pyproject.toml
```

---

## Quick Start Saat PC Kantor Datang

Lihat panduan lengkapnya di [docs/DAY1_CHECKLIST.md](docs/DAY1_CHECKLIST.md) dan panduan restore di [docs/RESTORE.md](docs/RESTORE.md):

```bash
git clone https://github.com/nazaa-arch/office-pc-server-setup.git
cd office-pc-server-setup

# 1. Lihat checklist Hari-1
python3 -m server_setup checklist

# 2. (Ubuntu/Debian Server) Jalankan bootstrap & install Tailscale
sudo bash scripts/ubuntu-bootstrap.sh --install-tailscale

# 3. Cek kesiapan host, RAM, GPU VRAM, disk headroom, Docker daemon & port
python3 -m server_setup preflight --min-disk-gb 20

# 4. Generate docker/.env (mode 0600) dengan secret acak
python3 -m server_setup generate-env --output docker/.env

# 5. Audit keamanan konfigurasi, SSH aktif, dan watchdog/log-rotation
python3 -m server_setup audit --dir docker
sudo python3 -m server_setup audit --ssh
sudo python3 -m server_setup audit --watchdog

# 6. Jalankan stack inti (+ opsional --profile ai --profile edge-media --profile monitoring --profile admin)
docker compose -f docker/docker-compose.yml --profile core up -d
```

> **Catatan Akses Layanan Lokal (`127.0.0.1`):** Port yang diikat ke `127.0.0.1` tidak otomatis dapat diakses melalui IP Tailscale (dan sengaja tidak diikat ke `0.0.0.0` karena Docker melewati UFW). Gunakan subdomain Caddy HTTPS (`https://ai.office.home.arpa`, `https://status.office.home.arpa` — lengkapi entri DNS/hosts & pasang Root CA dari `caddy_data/caddy/pki/authorities/local/root.crt` sesuai [docs/DAY1_CHECKLIST.md](docs/DAY1_CHECKLIST.md)), `tailscale serve --bg http://127.0.0.1:<port>`, atau SSH port-forwarding.

---

## Menjalankan Unit Tests

```bash
python -m unittest discover -s tests -v
```

---

## License

MIT License — Copyright (c) 2026 Muhammad Naza Firmansyah. See [LICENSE](LICENSE).


---

## Auto-Update GitHub & Pertahanan Antivirus / Anti-Sabotase (`v0.4.0`)

- **Auto-Check & Auto-Test GitHub Updater (`scripts/github-auto-updater.sh`, [docs/AUTO_UPDATE_GITHUB.md](docs/AUTO_UPDATE_GITHUB.md))**:
  - Memeriksa pembaruan repo GitHub secara terjadwal (`systemd timer` mingguan), menjalankan tes otomatis sebelum restart, dan **otomatis rollback** bila tes gagal.
- **Expert Antivirus, File Integrity Monitor (FIM), & Active Intrusion Guard (`server_setup/security_guard.py`, `scripts/security-guard.sh`, [docs/SECURITY_DEFENSE.md](docs/SECURITY_DEFENSE.md))**:
  - `office-server guard scan --dir /opt --quarantine /var/quarantine/office-server`: deteksi cryptominer, reverse shell, webshell, dropper, `LD_PRELOAD`, wiper sabotase, binary ELF di `/tmp`, + integrasi ClamAV + karantina otomatis beserta bukti forensik JSON.
  - `office-server guard fim-init` & `fim-verify`: deteksi perubahan/penambahan/penghapusan ilegal pada file konfigurasi sistem & kunci SSH (anti-sabotase internal).
  - `sudo bash scripts/security-guard.sh lock-usb`: kunci port USB storage untuk mencegah malware fisik via flashdisk.
