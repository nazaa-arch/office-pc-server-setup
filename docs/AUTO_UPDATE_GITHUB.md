# Auto-Check & Auto-Test GitHub Updater (Ubuntu 24/7)

Panduan ini membuat server Ubuntu secara otomatis memeriksa pembaruan repositori GitHub setiap minggu (atau sesuai jadwal), menjalankan **tes otomatis sebelum deploy**, dan **otomatis rollback** bila ada *breaking change* atau tes gagal — tanpa perlu membuka laptop/IDE.

## 1. Buat Manifest Repositori (`/etc/office-server/repos.conf`)

Format tiap baris: `PATH_REPO|BRANCH|PERINTAH_TEST|PERINTAH_RESTART`

```ini
# Contoh manifest repositori produksi
/opt/indoslang-nlp|main|/opt/cctv-bridge/venv/bin/pytest -q|sudo /opt/cctv-bridge/venv/bin/pip install --no-deps . && sudo systemctl restart cctv-bridge
/opt/cctv-human-anomaly-guard|main|/opt/cctv-bridge/venv/bin/pytest -q|sudo /opt/cctv-bridge/venv/bin/pip install --no-deps . && sudo systemctl restart cctv-bridge
```

## 2. Pasang `systemd` Service & Timer Mingguan

`/etc/systemd/system/office-github-updater.service`:

```ini
[Unit]
Description=Office Server Auto-Check & Auto-Test GitHub Updater
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
Environment=ALERT_WEBHOOK_URL=
ExecStart=/usr/local/bin/github-auto-updater.sh /etc/office-server/repos.conf
```

`/etc/systemd/system/office-github-updater.timer`:

```ini
[Unit]
Description=Weekly GitHub Auto-Update & Auto-Test (Sun 03:00 WIB)

[Timer]
OnCalendar=Sun *-*-* 03:00:00
RandomizedDelaySec=300
Persistent=true

[Install]
WantedBy=timers.target
```

Aktifkan:

```bash
sudo cp scripts/github-auto-updater.sh /usr/local/bin/github-auto-updater.sh
sudo chmod +x /usr/local/bin/github-auto-updater.sh
sudo systemctl daemon-reload
sudo systemctl enable --now office-github-updater.timer
```

Uji dry-run kapan saja tanpa mengubah produksi:

```bash
DRY_RUN=1 sudo /usr/local/bin/github-auto-updater.sh /etc/office-server/repos.conf
```
