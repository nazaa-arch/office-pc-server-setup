#!/usr/bin/env bash
# ==============================================================================
# Office PC -> Ubuntu/Debian 24/7 Local Server Bootstrap Script
# Usage: sudo bash scripts/ubuntu-bootstrap.sh [--enable-ssh-hardening] [--install-tailscale]
# ==============================================================================
set -euo pipefail

ENABLE_SSH_HARDENING=false
INSTALL_TAILSCALE=false
TIMEZONE="Asia/Jakarta"

for arg in "$@"; do
  case "$arg" in
    --enable-ssh-hardening) ENABLE_SSH_HARDENING=true ;;
    --install-tailscale) INSTALL_TAILSCALE=true ;;
    *) echo "Unknown option: $arg" >&2; exit 1 ;;
  esac
done

if [[ "${EUID}" -ne 0 ]]; then
  echo "Please run as root (e.g., sudo bash scripts/ubuntu-bootstrap.sh)" >&2
  exit 1
fi

TARGET_USER="${SUDO_USER:-$USER}"
echo "[1/7] Updating APT packages and installing base server utilities..."
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get upgrade -y
apt-get install -y \
  ca-certificates curl gnupg lsb-release git htop tmux ncdu jq ripgrep \
  unzip ufw fail2ban unattended-upgrades python3 python3-venv python3-pip \
  openssh-server net-tools

echo "[2/7] Configuring timezone (${TIMEZONE}) and NTP..."
timedatectl set-timezone "${TIMEZONE}" || true
timedatectl set-ntp true || true

echo "[3/7] Disabling sleep/suspend so the office PC runs 24/7..."
systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target || true

echo "[4/7] Installing Docker Engine and Docker Compose plugin..."
if ! command -v docker >/dev/null 2>&1; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg
  chmod a+r /etc/apt/keyrings/docker.gpg
  echo \
    "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu \
    $(. /etc/os-release && echo "${VERSION_CODENAME}") stable" | tee /etc/apt/sources.list.d/docker.list >/dev/null
  apt-get update -y
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
usermod -aG docker "${TARGET_USER}" || true
systemctl enable --now docker

echo "[5/7] Configuring UFW firewall and Fail2ban..."
ufw default deny incoming
ufw default allow outgoing
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable
systemctl enable --now fail2ban

echo "[6/7] Optional SSH key-only hardening..."
if [[ "${ENABLE_SSH_HARDENING}" == "true" ]]; then
  AUTH_KEYS="/home/${TARGET_USER}/.ssh/authorized_keys"
  if [[ -s "${AUTH_KEYS}" ]]; then
    cat > /etc/ssh/sshd_config.d/99-office-server-hardening.conf <<'EOF'
PermitRootLogin no
PasswordAuthentication no
KbdInteractiveAuthentication no
PubkeyAuthentication yes
MaxAuthTries 3
X11Forwarding no
EOF
    sshd -t && systemctl reload ssh || systemctl reload sshd
    echo "SSH hardened (key-only login enabled)."
  else
    echo "WARNING: ${AUTH_KEYS} is missing or empty. Skipping SSH password disable to avoid lockout!"
  fi
else
  echo "Skipped SSH password disable (add your SSH key first, then re-run with --enable-ssh-hardening)."
fi

echo "[7/7] Optional Tailscale installation..."
if [[ "${INSTALL_TAILSCALE}" == "true" ]]; then
  if ! command -v tailscale >/dev/null 2>&1; then
    curl -fsSL https://tailscale.com/install.sh | sh
  fi
  echo "Tailscale installed. Run 'sudo tailscale up' to connect to your tailnet."
else
  echo "Skipped Tailscale (re-run with --install-tailscale if needed)."
fi

echo ""
echo "Bootstrap complete! Log out and log back in so '${TARGET_USER}' can run docker without sudo."
echo "Next step: python3 -m server_setup preflight"
