#Requires -RunAsAdministrator
# ==============================================================================
# Office PC -> Windows 11 Pro + WSL2 24/7 Server Prep Script
# Uses native Docker Engine inside WSL2 (no Docker Desktop license or GUI login needed).
# Run in elevated PowerShell (Run as Administrator) on Day 1 if keeping Windows.
# ==============================================================================
$ErrorActionPreference = "Stop"

function Invoke-CheckedCommand {
  param(
    [Parameter(Mandatory = $true)][string]$FilePath,
    [Parameter(Mandatory = $true)][string[]]$Arguments,
    [int[]]$AllowedExitCodes = @(0)
  )
  & $FilePath @Arguments
  if ($AllowedExitCodes -notcontains $LASTEXITCODE) {
    throw "Command failed with exit code ${LASTEXITCODE}: $FilePath $($Arguments -join ' ')"
  }
}

Write-Host "[1/6] Setting 24/7 Power Plan (disable sleep, hibernate & disk timeout on AC power)..."
Invoke-CheckedCommand -FilePath "powercfg" -Arguments @("/change", "standby-timeout-ac", "0")
Invoke-CheckedCommand -FilePath "powercfg" -Arguments @("/change", "hibernate-timeout-ac", "0")
Invoke-CheckedCommand -FilePath "powercfg" -Arguments @("/change", "disk-timeout-ac", "0")

Write-Host "[2/6] Configuring Windows Update active hours (07:00-23:00) to avoid daytime reboots..."
$uxKey = "HKLM:\SOFTWARE\Microsoft\WindowsUpdate\UX\Settings"
if (-not (Test-Path $uxKey)) {
  New-Item -Path $uxKey -Force | Out-Null
}
Set-ItemProperty -Path $uxKey -Name "ActiveHoursStart" -Type DWord -Value 7
Set-ItemProperty -Path $uxKey -Name "ActiveHoursEnd" -Type DWord -Value 23

Write-Host "[3/6] Writing %USERPROFILE%\.wslconfig (vmIdleTimeout=-1, networkingMode=mirrored)..."
$wslConfigPath = Join-Path $env:USERPROFILE ".wslconfig"
$wslConfigContent = @"
[wsl2]
vmIdleTimeout=-1
networkingMode=mirrored
autoMemoryReclaim=gradual
"@
Set-Content -Path $wslConfigPath -Value $wslConfigContent -Encoding UTF8

Write-Host "[4/6] Enabling WSL2 + Ubuntu-24.04..."
# Exit code 0 = installed, -1978335189 or 1 may occur if already installed; check explicitly
& wsl --install -d Ubuntu-24.04 --no-launch
if ($LASTEXITCODE -ne 0) {
  Write-Warning "wsl --install returned exit code $LASTEXITCODE (Ubuntu-24.04 may already be installed). Verifying..."
  & wsl --list --quiet
  if ($LASTEXITCODE -ne 0) {
    throw "WSL verification failed with exit code $LASTEXITCODE."
  }
}

Write-Host "[5/6] Installing Git, Python 3.13, and Tailscale via winget (Docker Engine runs inside WSL2)..."
$packages = @(
  "Git.Git",
  "Python.Python.3.13",
  "Tailscale.Tailscale"
)
# winget returns -1978335189 (0x8A15002B) when package is already installed & up to date
$wingetOk = @(0, -1978335189)
foreach ($pkg in $packages) {
  Write-Host "  Installing $pkg..."
  Invoke-CheckedCommand -FilePath "winget" -Arguments @(
    "install", "--id", $pkg, "--exact",
    "--accept-package-agreements", "--accept-source-agreements", "--silent"
  ) -AllowedExitCodes $wingetOk
}

Write-Host "[6/6] Registering startup Scheduled Task so WSL2 boots automatically at system startup..."
$taskName = "OfficeServerWSL2Boot"
$action = New-ScheduledTaskAction -Execute "wsl.exe" -Argument "-d Ubuntu-24.04 --exec /bin/true"
$trigger = New-ScheduledTaskTrigger -AtStartup
$principal = New-ScheduledTaskPrincipal -UserId "NT AUTHORITY\SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null

Write-Host ""
Write-Host "Windows/WSL2 preparation complete!"
Write-Host "Next steps after reboot:"
Write-Host "  1. Open Ubuntu-24.04, enable systemd in /etc/wsl.conf ([boot] systemd=true), then run 'wsl --shutdown'."
Write-Host "  2. Inside Ubuntu-24.04, install native Docker Engine via:"
Write-Host "     sudo bash scripts/ubuntu-bootstrap.sh"
Write-Host "  3. Verify readiness: python3 -m server_setup preflight"
