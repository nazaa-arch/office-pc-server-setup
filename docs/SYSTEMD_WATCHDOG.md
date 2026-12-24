# Systemd Watchdog & Ring-Buffer Pruning Guide (24/7 Edge Server)

Panduan ini menyiapkan **auto-recovery** berbasis `systemd` untuk PC server kantor yang berjalan 24/7 — khususnya untuk beban kerja **CCTV motion recording (klip 5 detik), audio bridge, Studio AI, dan local LLM (Ollama)** — agar layanan otomatis pulih jika hang dan disk tidak pernah penuh oleh rekaman.

---

## 1. Konfigurasi Environment Watchdog

Buat file konfigurasi `/etc/default/office-watchdog` (sesuaikan path & unit Anda):

```bash
sudo tee /etc/default/office-watchdog >/dev/null <<'EOF'
# Kosongkan WATCHDOG_CONTAINERS untuk otomatis memantau semua container `office-*`
WATCHDOG_CONTAINERS=""

# Opsional: unit systemd host-native yang harus selalu aktif (pisahkan dengan koma)
# Contoh: WATCHDOG_SYSTEMD_UNITS="audio-bridge.service,studio-ai.service"
WATCHDOG_SYSTEMD_UNITS=""

# Opsional: endpoint health lokal untuk diverifikasi setiap siklus
WATCHDOG_ENDPOINTS="http://127.0.0.1:80/health"

# Direktori rekaman CCTV / klip motion (aktifkan ring-buffer pruning)
WATCHDOG_RECORDINGS_DIR="/var/lib/office-media/recordings"
WATCHDOG_RETENTION_DAYS="7"
WATCHDOG_MAX_DISK_PCT="85"
WATCHDOG_MIN_FREE_GB="10"
WATCHDOG_MAX_PRUNE_PER_RUN="500"
EOF
sudo chmod 600 /etc/default/office-watchdog
```

Uji terlebih dahulu secara aman menggunakan `--dry-run`:

```bash
sudo bash -c 'set -a; source /etc/default/office-watchdog; set +a; /opt/office-pc-server-setup/scripts/watchdog.sh --dry-run'
```

---

## 2. Pasang `office-watchdog.service` & `office-watchdog.timer`

Buat service unit `/etc/systemd/system/office-watchdog.service`:

```ini
[Unit]
Description=Office PC Edge Server Watchdog & Ring-Buffer Pruner
After=network-online.target docker.service
Wants=network-online.target

[Service]
Type=oneshot
EnvironmentFile=-/etc/default/office-watchdog
ExecStart=/opt/office-pc-server-setup/scripts/watchdog.sh
Nice=10
IOSchedulingClass=best-effort
IOSchedulingPriority=7
```

Buat timer unit `/etc/systemd/system/office-watchdog.timer` (berjalan setiap 2 menit):

```ini
[Unit]
Description=Run Office PC Edge Server Watchdog every 2 minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=2min
AccuracySec=15s
Persistent=true

[Install]
WantedBy=timers.target
```

Aktifkan dan verifikasi:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now office-watchdog.timer
sudo systemctl list-timers office-watchdog.timer
sudo journalctl -u office-watchdog.service -n 30 --no-pager
```

---

## 3. Template Systemd untuk Audio Bridge / Studio AI Worker (Host-Native)

Jika Anda menjalankan layanan host-native (misalnya audio bridge RTSP/ALSA, Whisper worker, atau Studio AI API) di luar Docker, bungkus dengan unit `systemd` yang memiliki `Restart=always` dan batas memori agar kebocoran RAM tidak menjatuhkan server:

```ini
# /etc/systemd/system/edge-audio-bridge.service
[Unit]
Description=24/7 Edge Audio Bridge Worker
After=network-online.target sound.target
Wants=network-online.target

[Service]
Type=simple
User=office-svc
WorkingDirectory=/opt/edge-audio-bridge
ExecStart=/opt/edge-audio-bridge/.venv/bin/python -m audio_bridge
Restart=always
RestartSec=5
StartLimitIntervalSec=300
StartLimitBurst=10
MemoryMax=2G
CPUQuota=150%
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
```

Lalu tambahkan `edge-audio-bridge.service` ke `WATCHDOG_SYSTEMD_UNITS` di `/etc/default/office-watchdog`.

---

## 4. Batasi Ukuran Log `journald` & Docker

Agar log sistem 24/7 tidak menghabiskan SSD bersama klip CCTV:

```bash
sudo mkdir -p /etc/systemd/journald.conf.d
sudo tee /etc/systemd/journald.conf.d/00-office-server.conf >/dev/null <<'EOF'
[Journal]
SystemMaxUse=500M
RuntimeMaxUse=100M
MaxRetentionSec=14day
EOF
sudo systemctl restart systemd-journald
```

Verifikasi bahwa Docker log rotation dan watchdog sudah aktif melalui CLI:

```bash
sudo python3 -m server_setup audit --watchdog
```
