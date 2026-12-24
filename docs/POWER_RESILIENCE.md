# Power-Outage Auto-Boot & UPS Resilience Runbook

Panduan ringkas agar PC server kantor tetap selamat saat listrik padam mendadak dan **otomatis menyala kembali + memulihkan seluruh layanan** tanpa campur tangan manual.

---

## 1. BIOS / UEFI: Restore on AC Power Loss

Masuk ke BIOS/UEFI (`Del` / `F2` / `F10` saat boot) dan atur opsi pemulihan daya menjadi **Power On** (bukan *Last State*, karena jika UPS melakukan shutdown bersih, *Last State* membuat PC tetap mati saat listrik PLN kembali menyala!):

| Vendor / Motherboard | Lokasi Menu Umum | Nilai yang Dipilih |
| --- | --- | --- |
| **ASUS** | `Advanced` → `APM Configuration` → `Restore AC Power Loss` | `Power On` |
| **MSI** | `Settings` → `Advanced` → `Power Management Setup` → `Restore after AC Power Loss` | `Power On` |
| **Gigabyte** | `Settings` → `Platform Power` → `AC BACK` | `Always On` |
| **ASRock** | `Advanced` → `South Bridge Configuration` → `Restore on AC/Power Loss` | `Power On` |
| **Dell OptiPlex** | `Power Management` → `AC Recovery` | `Power On` |
| **HP ProDesk/EliteDesk** | `Advanced` → `Power Management Options` → `After Power Loss` | `Power On` |
| **Lenovo ThinkCentre** | `Power` → `After Power Loss` | `Power On` |

Tips tambahan di BIOS:
- Matikan **Fast Boot** jika perangkat USB (UPS / dongle audio / kamera) sering gagal terdeteksi setelah cold-boot.
- Pastikan tidak ada prompt `Press F1 to continue` (set `Wait For 'F1' If Error` → `Disabled` pada server headless).

---

## 2. Graceful Shutdown dengan UPS

Menghubungkan UPS via USB mencegah korupsi database SQLite (Uptime Kuma / Open WebUI), korupsi filesystem ext4, dan file rekaman CCTV yang terpotong.

### Opsi A — NUT (Network UPS Tools, Direkomendasikan untuk Multi-Merek)

```bash
sudo apt-get update && sudo apt-get install -y nut
lsusb                      # Pastikan USB UPS terdeteksi
sudo nut-scanner -U        # Deteksi driver otomatis (mis. usbhid-ups / nutdrv_qx)
```

Konfigurasi minimal mode `standalone`:
1. `/etc/nut/nut.conf`:
   ```ini
   MODE=standalone
   ```
2. `/etc/nut/ups.conf`:
   ```ini
   [office-ups]
       driver = usbhid-ups
       port = auto
       desc = "Office Server UPS"
   ```
3. `/etc/nut/upsd.users`:
   ```ini
   [upsmon]
       password = CHANGE_ME_STRONG_LOCAL_PASS
       upsmon primary
   ```
4. `/etc/nut/upsmon.conf` (tambahkan monitor + perintah shutdown bersih):
   ```ini
   MONITOR office-ups@localhost 1 upsmon CHANGE_ME_STRONG_LOCAL_PASS primary
   SHUTDOWNCMD "/usr/sbin/shutdown -h +0 'UPS battery low — graceful shutdown'"
   FINALDELAY 5
   ```
5. Aktifkan & cek status baterai:
   ```bash
   sudo systemctl enable --now nut-driver.target nut-server nut-monitor
   upsc office-ups@localhost
   ```

### Opsi B — `apcupsd` (Khusus APC Back-UPS / Smart-UPS via USB)

```bash
sudo apt-get update && sudo apt-get install -y apcupsd
```

Edit `/etc/apcupsd/apcupsd.conf`:
```ini
UPSCABLE usb
UPSTYPE usb
DEVICE
BATTERYLEVEL 15
MINUTES 5
TIMEOUT 0
```
Edit `/etc/default/apcupsd` → set `ISCONFIGURED=yes`, lalu jalankan:
```bash
sudo systemctl enable --now apcupsd
apcaccess status
```

---

## 3. Verifikasi Cold-Reboot Recovery (Wajib Diuji Sebelum Produksi)

Lakukan simulasi **sekali di jam non-operasional** sebelum meninggalkan PC tanpa pengawasan:

1. **Simulasi mati listrik:** Cabut kabel AC dari UPS (atau matikan MCB uji) dan biarkan UPS memicu graceful shutdown saat baterai mencapai ambang batas, **atau** jalankan `sudo poweroff`, cabut kabel power 15 detik, lalu colok kembali.
2. **Verifikasi auto-boot BIOS:** PC harus menyala otomatis dalam 5–10 detik tanpa menekan tombol power.
3. **Verifikasi layanan setelah boot (tunggu ±60 detik):**
   ```bash
   # Cek semua container Docker menyala & healthy
   docker ps --format "table {{.Names}}\t{{.Status}}"

   # Cek Tailscale & SSH aktif
   tailscale status --peers=false
   systemctl is-active ssh docker office-watchdog.timer

   # Cek preflight & watchdog
   python3 -m server_setup preflight --min-disk-gb 20
   sudo python3 -m server_setup audit --watchdog
   ```
4. **Verifikasi media & AI:** Pastikan endpoint `http://127.0.0.1:80/health` merespons `office-server-ok`, Ollama menjawab `ollama list`, dan kamera/audio bridge kembali menulis klip ke direktori rekaman.
