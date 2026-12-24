# Server Antivirus, Anti-Sabotage & Intrusion Defense (`security_guard`)

Panduan pertahanan berlapis (*defense-in-depth*) untuk melindungi private server Ubuntu 24/7 dari **virus/malware, cryptominer, webshell, reverse shell, maupun sabotase internal/fisik** (mis. seseorang sengaja menyisipkan skrip berbahaya, kunci SSH liar, atau mencolok flashdisk bervirus).

## Lapisan Perlindungan

1. **Multi-Engine Malware & Virus Scanner (`office-server guard scan`)**
   - **ClamAV + `freshclam`** (tanda tangan virus harian otomatis).
   - **Heuristic Threat Engine (Python stdlib, nol dependensi)**: mendeteksi cryptominer (`xmrig`, `stratum+tcp`), reverse shell (`/dev/tcp`, `nc -e`, Python `dup2`), dropper (`curl | sh`, `base64 -d | sh`), webshell PHP/Node, pembajakan `LD_PRELOAD`, wiper destruktif (`rm -rf /`), dan binary ELF mencurigakan di `/tmp` atau `/dev/shm`.
2. **File Integrity Monitoring — FIM (`fim-init` / `fim-verify`)**
   - Menyimpan sidik jari SHA-256 + izin file dari `/etc/passwd`, `/etc/sudoers`, `/etc/ssh/sshd_config`, `/etc/crontab`, dan folder aplikasi.
   - Langsung mendeteksi bila ada file yang **diubah**, **ditambah**, atau **dihapus** diam-diam.
3. **Auto-Quarantine & Bukti Forensik (`--quarantine`)**
   - File berbahaya otomatis dipindah ke `/var/quarantine/office-server` (izin direktori `0700`, file dikunci `000` sehingga tidak bisa dieksekusi lagi) beserta file `.json` berisi path asli, hash SHA-256, dan aturan yang terpicu.
4. **Kunci USB Fisik (`lock-usb`)**
   - Memblokir modul kernel `usb-storage` agar tidak ada yang bisa menyalin data keluar atau memasukkan malware lewat flashdisk fisik ke PC server.

## Cara Penggunaan di Ubuntu Server

```bash
# 1. Pasang ClamAV, rkhunter, Fail2ban, & auditd
sudo bash scripts/security-guard.sh install

# 2. (Opsional tapi sangat disarankan) Kunci port USB storage
sudo bash scripts/security-guard.sh lock-usb

# 3. Buat baseline integritas file (FIM) setelah konfigurasi final
sudo bash scripts/security-guard.sh fim-init /opt

# 4. Jalankan scan manual (atau mode karantina otomatis)
sudo bash scripts/security-guard.sh scan /opt
sudo bash scripts/security-guard.sh quarantine /opt
```
