#!/usr/bin/env bash
# Quick terminal healthcheck for the office server
set -euo pipefail

echo "=== Office Server Healthcheck ($(date '+%Y-%m-%d %H:%M:%S %Z')) ==="
echo "Hostname : $(hostname)"
echo "Uptime   : $(uptime -p 2>/dev/null || uptime)"
echo ""
echo "--- Memory ---"
free -h 2>/dev/null || true
echo ""
echo "--- Disk Usage ---"
df -h / 2>/dev/null || true
echo ""
echo "--- Docker Containers ---"
if command -v docker >/dev/null 2>&1; then
  docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}" || true
else
  echo "Docker not installed."
fi
echo ""
echo "--- Tailscale ---"
if command -v tailscale >/dev/null 2>&1; then
  tailscale status --peers=false 2>/dev/null || echo "Tailscale installed (not connected)."
else
  echo "Tailscale not installed."
fi
