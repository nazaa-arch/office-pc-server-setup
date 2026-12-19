# Panduan Restore Backup Server

Dokumen ini menjelaskan langkah memverifikasi dan mengembalikan (*restore*) backup yang dibuat oleh `scripts/backup.sh` (mencakup file konfigurasi `docker/` serta seluruh Docker named volumes: `uptime_kuma_data`, `open_webui_data`, `portainer_data`, `caddy_data`, dan `caddy_config`).

---

## 1. Verifikasi Integritas Arsip Backup

Sebelum melakukan restore, pastikan checksum SHA-256 cocok dan arsip tidak korup:

```bash
cd /var/backups/office-server
sha256sum -c office-server-backup-YYYYMMDD-HHMMSS.tar.gz.sha256
tar -tzf office-server-backup-YYYYMMDD-HHMMSS.tar.gz | head -n 20
```

Pastikan keluaran menampilkan `OK` tanpa error.

---

## 2. Ekstrak ke Direktori Sementara yang Aman

```bash
umask 077
RESTORE_TMP="$(mktemp -d)"
tar -xzf /var/backups/office-server/office-server-backup-YYYYMMDD-HHMMSS.tar.gz -C "${RESTORE_TMP}"
ls -la "${RESTORE_TMP}/config" "${RESTORE_TMP}/volumes"
```

---

## 3. Hentikan Container yang Sedang Berjalan

```bash
cd /opt/office-pc-server-setup
docker compose -f docker/docker-compose.yml --profile core --profile ai --profile monitoring --profile admin down
```

---

## 4. Restore Konfigurasi & Docker Named Volumes

1. **Restore config & `.env`:**
   ```bash
   cp -a "${RESTORE_TMP}/config/." ./docker/
   chmod 600 ./docker/.env
   ```

2. **Restore tiap Docker volume yang ada di `${RESTORE_TMP}/volumes/`:**
   ```bash
   for archive in "${RESTORE_TMP}"/volumes/*.tar.gz; do
     vol_name="$(basename "${archive}" .tar.gz)"
     echo "Restoring volume: ${vol_name}"
     docker volume create "${vol_name}" >/dev/null
     docker run --rm \
       -v "${vol_name}:/volume" \
       -v "${RESTORE_TMP}/volumes:/in:ro" \
       alpine:3.21 \
       sh -c "rm -rf /volume/* /volume/.[!.]* /volume/..?* && tar -xzf /in/${vol_name}.tar.gz -C /volume"
   done
   ```

---

## 5. Nyalakan Kembali Stack & Verifikasi

```bash
docker compose -f docker/docker-compose.yml --profile core --profile ai up -d
./scripts/healthcheck.sh
```

Hapus direktori sementara setelah verifikasi berhasil:

```bash
rm -rf "${RESTORE_TMP}"
```
