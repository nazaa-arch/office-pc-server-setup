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

Write-Output "[1/7] Setting 24/7 Power Plan (disable sleep, hibernate & disk timeout on AC power)..."
Invoke-CheckedCommand -FilePath "powercfg" -Arguments @("/change", "standby-timeout-ac", "0")
Invoke-CheckedCommand -FilePath "powercfg" -Arguments @("/change", "hibernate-timeout-ac", "0")
Invoke-CheckedCommand -FilePath "powercfg" -Arguments @("/change", "disk-timeout-ac", "0")

Write-Output "[2/7] Configuring Windows Update active hours (07:00-23:00) to avoid daytime reboots..."
$uxKey = "HKLM:\SOFTWARE\Microsoft\WindowsUpdate\UX\Settings"
if (-not (Test-Path $uxKey)) {
  New-Item -Path $uxKey -Force | Out-Null
}
Set-ItemProperty -Path $uxKey -Name "ActiveHoursStart" -Type DWord -Value 7
Set-ItemProperty -Path $uxKey -Name "ActiveHoursEnd" -Type DWord -Value 23

Write-Output "[3/7] Writing %USERPROFILE%\.wslconfig (vmIdleTimeout=-1, networkingMode=mirrored)..."
$wslConfigPath = Join-Path $env:USERPROFILE ".wslconfig"
$wslConfigContent = @"
[wsl2]
vmIdleTimeout=-1
networkingMode=mirrored
autoMemoryReclaim=gradual
"@
Set-Content -Path $wslConfigPath -Value $wslConfigContent -Encoding UTF8

Write-Output "[4/7] Enabling WSL2 + Ubuntu-24.04..."
& wsl --install -d Ubuntu-24.04 --no-launch
if ($LASTEXITCODE -ne 0) {
  Write-Warning "wsl --install returned exit code $LASTEXITCODE (Ubuntu-24.04 may already be installed). Verifying..."
  & wsl --list --quiet
  if ($LASTEXITCODE -ne 0) {
    throw "WSL verification failed with exit code $LASTEXITCODE."
  }
}

Write-Output "[5/7] Installing Git, Python 3.13, and Tailscale via winget (Docker Engine runs inside WSL2)..."
$packages = @(
  "Git.Git",
  "Python.Python.3.13",
  "Tailscale.Tailscale"
)
# winget returns -1978335189 (0x8A15002B) when package is already installed & up to date
$wingetOk = @(0, -1978335189)
foreach ($pkg in $packages) {
  Write-Output "  Installing $pkg..."
  Invoke-CheckedCommand -FilePath "winget" -Arguments @(
    "install", "--id", $pkg, "--exact",
    "--accept-package-agreements", "--accept-source-agreements", "--silent"
  ) -AllowedExitCodes $wingetOk
}

Write-Output "[6/7] Registering startup Scheduled Task under current user (S4U + sleep infinity)..."
$taskName = "OfficeServerWSL2Boot"
$currentUser = "$env:USERDOMAIN\$env:USERNAME"
$action = New-ScheduledTaskAction -Execute "wsl.exe" -Argument "-d Ubuntu-24.04 --exec sleep infinity"
$trigger = New-ScheduledTaskTrigger -AtStartup
# S4U runs under the distro-owning user without requiring an interactive desktop login
$principal = New-ScheduledTaskPrincipal -UserId $currentUser -LogonType S4U -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet `
  -AllowStartIfOnBatteries `
  -DontStopIfGoingOnBatteries `
  -ExecutionTimeLimit ([TimeSpan]::Zero) `
  -RestartCount 3 `
  -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null

Write-Output "[7/7] Checking Hyper-V Firewall for mirrored networking (inbound HTTP/HTTPS 80 & 443)..."
if (Get-Command New-NetFirewallHyperVRule -ErrorAction SilentlyContinue) {
  $wslVmCreatorId = "{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}"
  foreach ($port in @(80, 443)) {
    $ruleName = "OfficeServer-WSL-Port-$port"
    if (-not (Get-NetFirewallHyperVRule -Name $ruleName -ErrorAction SilentlyContinue)) {
      New-NetFirewallHyperVRule `
        -Name $ruleName `
        -DisplayName "Office Server WSL2 Inbound TCP $port" `
        -Direction Inbound `
        -VMCreatorId $wslVmCreatorId `
        -Protocol TCP `
        -LocalPorts $port `
        -Action Allow | Out-Null
    }
  }
} else {
  Write-Output "  Hyper-V Firewall cmdlets not available on this Windows build; configure inbound 80/443 in Windows Firewall if needed."
}

Write-Output ""
Write-Output "Windows/WSL2 preparation complete!"
Write-Output "Next steps after reboot:"
Write-Output "  1. Open Ubuntu-24.04, enable systemd in /etc/wsl.conf ([boot] systemd=true), then run 'wsl --shutdown'."
Write-Output "  2. Inside Ubuntu-24.04, install native Docker Engine via:"
Write-Output "     sudo bash scripts/ubuntu-bootstrap.sh"
Write-Output "  3. Verify readiness: python3 -m server_setup preflight"
