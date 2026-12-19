"""Command-line interface for Office PC Server Setup."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from .config_audit import audit_directory, generate_secure_env
from .preflight import run_preflight

DAY1_CHECKLIST_ID = """=== Checklist Hari-1 Saat PC Kantor Datang ===
1. [BIOS/UEFI] Aktifkan 'Restore on AC Power Loss -> Power On' agar PC otomatis menyala setelah mati listrik.
2. [BIOS/UEFI] Aktifkan Virtualization (Intel VT-x / AMD-V) & Wake-on-LAN (opsional).
3. [Jaringan] Gunakan kabel LAN Ethernet + atur DHCP Reservation / Static IP di router kantor.
4. [OS] Install Ubuntu Server 24.04 LTS (rekomendasi) ATAU jalankan scripts/windows-wsl-prep.ps1 jika tetap Windows 11.
5. [Bootstrap] Jalankan: sudo bash scripts/ubuntu-bootstrap.sh --install-tailscale
6. [SSH Key] Salin public key (ssh-copy-id), uji login tanpa password, lalu jalankan ulang dengan --enable-ssh-hardening.
7. [Preflight] Jalankan: python3 -m server_setup preflight
8. [Secrets] Buat docker/.env aman: python3 -m server_setup generate-env --output docker/.env
9. [Audit] Audit konfigurasi: python3 -m server_setup audit --dir docker
10. [Deploy] Jalankan stack: docker compose -f docker/docker-compose.yml --profile core up -d
11. [Backup] Pasang cron harian untuk scripts/backup.sh dan uji restore minimal 1x.
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="office-server",
        description="Preflight checker, security config auditor, and secret generator for your Office PC server.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    pre = sub.add_parser("preflight", help="Check OS, hardware, required binaries, disk space, and server ports.")
    pre.add_argument("--disk", default=".", help="Path to check free disk space (default: .)")
    pre.add_argument("--min-gb", type=float, default=20.0, help="Minimum recommended free GB (default: 20)")
    pre.add_argument("--skip-ports", action="store_true", help="Skip local TCP port availability checks")
    pre.add_argument("--json", action="store_true", help="Output report as JSON")

    aud = sub.add_parser("audit", help="Audit Docker Compose, .env, and SSH configs for security pitfalls.")
    aud.add_argument("--dir", default="docker", help="Directory to scan (default: docker)")
    aud.add_argument("--json", action="store_true", help="Output audit report as JSON")

    gen = sub.add_parser("generate-env", help="Generate a secure .env file from .env.example with random secrets.")
    gen.add_argument("--template", default="docker/.env.example", help="Source template path")
    gen.add_argument("--output", default="docker/.env", help="Destination .env path")
    gen.add_argument("--force", action="store_true", help="Overwrite existing .env file")

    sub.add_parser("checklist", help="Print the Day-1 Office PC arrival checklist (Bahasa Indonesia).")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "checklist":
        print(DAY1_CHECKLIST_ID)
        return 0

    if args.command == "preflight":
        report = run_preflight(
            disk_path=args.disk,
            min_free_gb=args.min_gb,
            check_ports=not args.skip_ports,
        )
        if args.json:
            print(json.dumps(report.to_dict(), indent=2))
            return 0
        print(f"Host: {report.hostname} ({report.os_name} {report.os_release} / {report.architecture})")
        print(f"Python: {report.python_version} | CPU Cores: {report.cpu_cores}")
        print(f"Disk ({report.disk_path}): {report.disk_free_gb} GB free / {report.disk_total_gb} GB total")
        print(f"Readiness Score: {report.readiness_score}/100")
        print("\nTools:")
        for t in report.tools:
            mark = "OK" if t.installed else "MISSING"
            print(f"  - {t.name:10s}: {mark}")
        if report.ports:
            print("\nPorts:")
            for p in report.ports:
                mark = "FREE" if p.available else "IN USE"
                print(f"  - :{p.port:<5d} -> {mark}")
        if report.recommendations:
            print("\nRecommendations:")
            for rec in report.recommendations:
                print(f"  * {rec}")
        return 0

    if args.command == "audit":
        report = audit_directory(args.dir)
        if args.json:
            print(json.dumps(report.to_dict(), indent=2))
        else:
            status = "PASS" if report.passed else "FAIL"
            print(f"Config Audit [{status}] — scanned {report.files_scanned} file(s) in {report.target_dir}")
            for f in report.findings:
                print(f"  [{f.severity}] {f.rule_id} ({Path(f.file).name}:{f.line}): {f.message}")
                print(f"     Fix: {f.remediation}")
            if not report.findings:
                print("  No security or hygiene issues found.")
        return 0 if report.passed else 1

    if args.command == "generate-env":
        try:
            out = generate_secure_env(args.template, args.output, overwrite=args.force)
        except (FileNotFoundError, FileExistsError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        print(f"Generated secure environment file at {out} (never commit this file to Git).")
        return 0

    return 1
