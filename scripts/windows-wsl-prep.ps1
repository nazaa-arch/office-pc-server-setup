# ==============================================================================
# Office PC -> Windows 11 Pro + WSL2 Server Prep Script
# Run in elevated PowerShell (Run as Administrator) on Day 1 if keeping Windows.
# ==============================================================================
$ErrorActionPreference = "Stop"

Write-Host "[1/4] Setting 24/7 Power Plan (disable sleep & standby on AC power)..."
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
powercfg /change disk-timeout-ac 0

Write-Host "[2/4] Enabling WSL2 + Ubuntu 24.04..."
wsl --install -d Ubuntu-24.04

Write-Host "[3/4] Installing core tools via winget (Git, Python 3.13, Docker Desktop, Tailscale)..."
$packages = @(
  "Git.Git",
  "Python.Python.3.13",
  "Docker.DockerDesktop",
  "Tailscale.Tailscale"
)
foreach ($pkg in $packages) {
  Write-Host "  Installing $pkg..."
  winget install --id $pkg --exact --accept-package-agreements --accept-source-agreements --silent
}

Write-Host "[4/4] Done! Reboot the PC, open Ubuntu (WSL2), and run:"
Write-Host "  python3 -m server_setup preflight"
