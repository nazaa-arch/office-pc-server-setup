# Panduan Hari-1: Persiapan & Setup PC Kantor Menjadi Server 24/7

Panduan langkah demi langkah saat PC kantor baru tiba agar langsung siap dipakai sebagai server internal yang aman, stabil, dan mudah dikelola.

---

## Fase 1: Pengaturan Hardware & BIOS/UEFI (10 Menit)

Sebelum install OS, masuk ke BIOS/UEFI (`Del`, `F2`, atau `F10` saat boot):

1. **Restore on AC Power Loss -> `Power On`:** Wajib aktif agar PC otomatis menyala sendiri setelah listrik kantor padam.
2. **Virtualization (`Intel VT-x` / `AMD-V`):** Aktifkan agar Docker / WSL2 / VM berjalan penuh.
3. **Wake-on-LAN (opsional):** Aktifkan jika ingin membangunkan PC dari jaringan LAN.
4. **Kabel LAN Ethernet:** Sambungkan PC ke router/switch lewat kabel LAN dan atur **DHCP Reservation / Static IP** di router kantor.

---

## Fase 2: Pilihan Sistem Operasi

### Opsi A — Ubuntu Server 24.04 LTS / Debian 12+ (Direkomendasikan untuk 24/7)
1. Install Ubuntu Server 24.04 LTS (centang **Install OpenSSH Server** saat instalasi).
2. Clone repositori ini di PC kantor:
   ```bash
   git clone https://github.com/nazaa-arch/office-pc-server-setup.git
   cd office-pc-server-setup
   ```
3. Jalankan skrip bootstrap (otomatis mendeteksi Ubuntu/Debian, memasang Docker + rotasi log 10MB×3, UFW, Fail2ban, `unattended-upgrades`, dan Tailscale):
   ```bash
   sudo bash scripts/ubuntu-bootstrap.sh --install-tailscale
   ```
4. Tambahkan SSH public key dari laptop kerja Anda:
   ```bash
   # Jalankan dari laptop Anda:
   ssh-keygen -t ed25519 -C "office-server"
   ssh-copy-id <user>@<ip-pc-kantor>
   ```
5. Uji login SSH tanpa password. Setelah berhasil, kunci akses password (membuat `/etc/ssh/sshd_config.d/00-office-server-hardening.conf` agar menang atas `50-cloud-init.conf`):
   ```bash
   sudo bash scripts/ubuntu-bootstrap.sh --enable-ssh-hardening
   sudo python3 -m server_setup audit --ssh
   ```
6. Hubungkan ke Tailscale:
   ```bash
   sudo tailscale up
   ```

### Opsi B — Tetap Windows 11 Pro + WSL2 (Tanpa Docker Desktop)
> **Catatan:** Docker Desktop tidak disarankan untuk server kantor 24/7 karena butuh sesi login GUI dan memiliki ketentuan lisensi berbayar untuk perusahaan >250 karyawan atau omzet >\$10 juta. Skrip di bawah menggunakan **Docker Engine native di dalam WSL2** dengan Scheduled Task saat boot.

1. Buka **PowerShell as Administrator**, lalu jalankan:
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\windows-wsl-prep.ps1
   ```
2. Restart PC, buka **Ubuntu-24.04 (WSL2)**, aktifkan systemd:
   ```bash
   printf "[boot]\nsystemd=true\n" | sudo tee /etc/wsl.conf
   ```
   Lalu jalankan `wsl --shutdown` dari PowerShell dan buka kembali Ubuntu-24.04.
3. Di dalam Ubuntu-24.04, jalankan `sudo bash scripts/ubuntu-bootstrap.sh` untuk memasang Docker Engine native.
4. **Uji boot tanpa login:** Restart PC Windows, **jangan login**, lalu dari perangkat lain cek `curl http://<IP-PC-KANTOR>/health`. Jika sesi `S4U` gagal memulai WSL (sering terjadi pada akun Microsoft), ubah `-LogonType S4U` pada task `OfficeServerWSL2Boot` menjadi `-LogonType Password`.

> **Tip Pra-Kedatangan (Uji di VM):** Sebelum PC kantor tiba, sangat disarankan menguji `ubuntu-bootstrap.sh --enable-ssh-hardening`, `sudo python3 -m server_setup audit --ssh`, `backup.sh`, dan [docs/RESTORE.md](RESTORE.md) sekali di VM Ubuntu 24.04 (misalnya dengan Multipass).

---

## Fase 3: Preflight, Generate Secret & Jalankan Docker Stack

1. Cek kesiapan hardware, RAM, binary, Docker daemon, disk, dan port:
   ```bash
   python3 -m server_setup preflight
   ```
   *(Port `<1024` akan tampil `PRIVILEGED` jika dijalankan tanpa root—itu normal dan bukan berarti sedang dipakai.)*
2. Generate `docker/.env` dengan secret acak (izin file otomatis `0600` di Linux):
   ```bash
   python3 -m server_setup generate-env --output docker/.env
   ```
3. Audit keamanan konfigurasi sebelum deploy:
   ```bash
   python3 -m server_setup audit --dir docker
   ```
4. Jalankan layanan sesuai kebutuhan:
   ```bash
   # Core (Caddy HTTPS reverse proxy + Uptime Kuma)
   docker compose -f docker/docker-compose.yml --profile core up -d

   # Tambah AI Lokal (Ollama + Open WebUI)
   docker compose -f docker/docker-compose.yml --profile core --profile ai up -d

   # Tambah Monitoring Log (Dozzle)
   docker compose -f docker/docker-compose.yml --profile core --profile monitoring up -d

   # Opsional: Portainer (akses docker.sock setara root; buat akun admin dalam 5 menit!)
   docker compose -f docker/docker-compose.yml --profile core --profile admin up -d
   ```
   *(Untuk pendaftaran admin pertama Open WebUI, ubah sementara `OPEN_WEBUI_ENABLE_SIGNUP=true` di `docker/.env`, buat akun admin, lalu kembalikan ke `false` dan restart `open-webui`.)*

---

## Fase 4: Peringatan Firewall (Docker vs UFW) & Akses Aman

> **PENTING — Docker melewati UFW!**  
> Docker memodifikasi `iptables` secara langsung, sehingga port yang di-publish ke `0.0.0.0` (atau tanpa prefix IP seperti `9000:9000`) **tetap terbuka ke jaringan meskipun UFW aktif**. Jangan pernah mengubah binding `127.0.0.1:` pada port admin menjadi `0.0.0.0`.

> **PENTING — `127.0.0.1` tidak otomatis bisa diakses lewat Tailscale!**  
> Layanan yang diikat ke `127.0.0.1` (Uptime Kuma `:3001`, Dozzle `:8080`, Portainer `:9000`, Open WebUI `:3000`) hanya bisa diakses secara lokal. Pilih salah satu cara aman berikut:
>
> **Cara 1 — Caddy HTTPS Subdomain (LAN / DNS Internal):**
> 1. Tambahkan entri DNS lokal di router kantor, Pi-hole, atau file `hosts` klien (`/etc/hosts` di Linux/macOS atau `C:\Windows\System32\drivers\etc\hosts` di Windows):
>    ```text
>    <IP-PC-KANTOR>  ai.office.home.arpa status.office.home.arpa
>    ```
>    *(Domain `.home.arpa` mengikuti RFC 8375 agar tidak bentrok dengan mDNS `.local`. Request HTTP di port 80 otomatis di-redirect ke HTTPS.)*
> 2. Agar browser tidak menampilkan peringatan sertifikat dari `tls internal`, ekspor Root CA Caddy dan pasang di perangkat klien (Trusted Root Certification Authorities):
>    ```bash
>    docker cp office-caddy:/data/caddy/pki/authorities/local/root.crt ./office-server-root-ca.crt
>    ```
> 3. Akses `https://ai.office.home.arpa` dan `https://status.office.home.arpa`.
>
> **Cara 2 — Tailscale Serve (Direkomendasikan: akses privat + HTTPS otomatis tanpa install CA manual):**
> ```bash
> sudo tailscale serve --bg --https=8443 http://127.0.0.1:3001  # Uptime Kuma
> sudo tailscale serve --bg --https=8444 http://127.0.0.1:8080  # Dozzle
> ```
>
> **Cara 3 — SSH Port Forwarding (sementara untuk admin):**
> ```bash
> ssh -L 9000:127.0.0.1:9000 -L 8080:127.0.0.1:8080 <user>@<ip-server>
> ```
>
> *(Khusus jalur Windows/WSL2 `networkingMode=mirrored`: trafik LAN masuk melewati Hyper-V Firewall; `scripts/windows-wsl-prep.ps1` otomatis menambahkan rule inbound TCP 80/443 jika cmdlet `New-NetFirewallHyperVRule` tersedia.)*

---

## Fase 5: Backup Otomatis (Root Cron) & Uji Restore

Skrip `scripts/backup.sh` membekukan sementara container SQLite, mem-backup **config + seluruh Docker named volumes**, mengatur izin `0600` (`umask 077`), lalu memverifikasi arsip dengan `tar -tzf` dan `sha256sum -c`.

1. Pasang jadwal cron **root** (`sudo crontab -e`) agar bisa mengakses Docker volumes dan menulis ke `/var/log/office-backup.log`:
   ```bash
   sudo crontab -e
   # Backup harian pukul 02.30 WIB, retensi 14 hari:
   30 2 * * * /opt/office-pc-server-setup/scripts/backup.sh /opt/office-pc-server-setup/docker /var/backups/office-server 14 >> /var/log/office-backup.log 2>&1
   ```
2. Uji proses restore minimal 1 kali mengikuti panduan di [docs/RESTORE.md](RESTORE.md).
3. Cek kesehatan server kapan saja:
   ```bash
   ./scripts/healthcheck.sh
   ```
