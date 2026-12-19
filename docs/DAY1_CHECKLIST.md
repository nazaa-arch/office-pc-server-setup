# Panduan Hari-1: Persiapan & Setup PC Kantor Menjadi Server 24/7

Panduan langkah demi langkah saat PC kantor baru tiba minggu depan agar langsung siap dipakai sebagai server internal yang aman, stabil, dan mudah dikelola.

---

## Fase 1: Pengaturan Hardware & BIOS/UEFI (10 Menit)

Sebelum install OS, masuk ke BIOS/UEFI (`Del`, `F2`, atau `F10` saat boot):

1. **Restore on AC Power Loss -> `Power On`:** Wajib aktif agar PC otomatis menyala sendiri setelah listrik kantor padam.
2. **Virtualization (`Intel VT-x` / `AMD-V`):** Aktifkan agar Docker / WSL2 / VM berjalan penuh.
3. **Wake-on-LAN (opsional):** Aktifkan jika ingin bisa membangunkan PC dari jaringan LAN.
4. **Kabel LAN Ethernet:** Sambungkan PC ke router/switch lewat kabel LAN (hindari Wi-Fi untuk server).

---

## Fase 2: Pilihan Sistem Operasi

### Opsi A — Ubuntu Server 24.04 LTS (Direkomendasikan untuk Server 24/7)
1. Install Ubuntu Server 24.04 LTS (centang **Install OpenSSH Server** saat instalasi).
2. Clone repositori ini di PC kantor:
   ```bash
   git clone https://github.com/nazaa-arch/office-pc-server-setup.git
   cd office-pc-server-setup
   ```
3. Jalankan skrip bootstrap:
   ```bash
   sudo bash scripts/ubuntu-bootstrap.sh --install-tailscale
   ```
4. Tambahkan SSH public key dari laptop kerja Anda:
   ```bash
   # Jalankan dari laptop Anda:
   ssh-keygen -t ed25519 -C "office-server"
   ssh-copy-id <user>@<ip-pc-kantor>
   ```
5. Uji login SSH tanpa password. Setelah berhasil, kunci akses password:
   ```bash
   sudo bash scripts/ubuntu-bootstrap.sh --enable-ssh-hardening
   ```
6. Hubungkan ke Tailscale (akses privat aman dari luar kantor tanpa *port-forwarding*):
   ```bash
   sudo tailscale up
   ```

### Opsi B — Tetap Windows 11 Pro + WSL2
Jika PC kantor wajib tetap memakai Windows:
1. Buka **PowerShell as Administrator**, lalu jalankan:
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\windows-wsl-prep.ps1
   ```
2. Restart PC, buka **Ubuntu 24.04 (WSL2)**, lalu lanjutkan ke Fase 3.

---

## Fase 3: Preflight, Generate Secret & Jalankan Docker Stack

1. Cek kesiapan hardware, binary, disk, dan port:
   ```bash
   python3 -m server_setup preflight
   ```
2. Generate `docker/.env` dengan secret acak yang aman (file ini otomatis diabaikan oleh `.gitignore`):
   ```bash
   python3 -m server_setup generate-env --output docker/.env
   ```
3. Audit konfigurasi sebelum deploy:
   ```bash
   python3 -m server_setup audit --dir docker
   ```
4. Jalankan layanan sesuai kebutuhan:
   ```bash
   # Core (Caddy reverse proxy + Uptime Kuma + Portainer)
   docker compose -f docker/docker-compose.yml --profile core up -d

   # Tambah AI Lokal (Ollama + Open WebUI)
   docker compose -f docker/docker-compose.yml --profile core --profile ai up -d

   # Tambah Monitoring Log (Dozzle)
   docker compose -f docker/docker-compose.yml --profile core --profile monitoring up -d
   ```

---

## Fase 4: Backup Otomatis & Monitoring Harian

1. Pasang jadwal cron backup harian pukul 02.30 WIB (retensi 14 hari):
   ```bash
   crontab -e
   # Tambahkan baris berikut:
   30 2 * * * /path/to/office-pc-server-setup/scripts/backup.sh /path/to/data /path/to/backups 14 >> /var/log/office-backup.log 2>&1
   ```
2. Cek kesehatan server kapan saja:
   ```bash
   bash scripts/healthcheck.sh
   ```
