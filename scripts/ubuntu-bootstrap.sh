#!/usr/bin/env bash
# ==============================================================================
# Office PC -> Ubuntu / Debian 24/7 Local Server Bootstrap Script
# Automatically detects WSL2 and skips bare-metal-only steps (UFW, Fail2ban, sleep mask, SSH).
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

IS_WSL=false
if grep -qiE '(microsoft|wsl)' /proc/version 2>/dev/null; then
  IS_WSL=true
  echo "Detected WSL2 environment — will skip bare-metal sleep/UFW/Fail2ban/SSH steps."
fi

# Detect distro ID & codename cleanly for both Ubuntu and Debian
# shellcheck source=/dev/null
source /etc/os-release
OS_ID="${ID:-ubuntu}"
OS_CODENAME="${VERSION_CODENAME:-}"
if [[ "${OS_ID}" != "ubuntu" && "${OS_ID}" != "debian" ]]; then
  echo "WARNING: Untested distro '${OS_ID}'. Proceeding with Docker repo '${OS_ID}'." >&2
fi
if [[ -z "${OS_CODENAME}" ]]; then
  OS_CODENAME="$(lsb_release -cs 2>/dev/null || echo stable)"
fi

TARGET_USER="${SUDO_USER:-root}"
TARGET_HOME="$(getent passwd "${TARGET_USER}" | cut -d: -f6)"
if [[ -z "${TARGET_HOME}" ]]; then
  echo "ERROR: Could not resolve home directory for user '${TARGET_USER}'." >&2
  exit 1
fi

echo "[1/8] Updating APT packages (non-interactive) and installing base utilities..."
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get upgrade -y \
  -o Dpkg::Options::="--force-confdef" \
  -o Dpkg::Options::="--force-confold"

BASE_PKGS=(
  ca-certificates curl gnupg lsb-release git htop tmux ncdu jq ripgrep
  unzip python3 python3-venv python3-pip net-tools
)
if [[ "${IS_WSL}" == "false" ]]; then
  BASE_PKGS+=(ufw fail2ban unattended-upgrades openssh-server)
fi
apt-get install -y "${BASE_PKGS[@]}"

echo "[2/8] Configuring automatic security updates..."
if [[ "${IS_WSL}" == "false" ]]; then
  cat > /etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
APT::Periodic::AutocleanInterval "7";
EOF
  systemctl enable --now unattended-upgrades 2>/dev/null || true
else
  echo "Skipped unattended-upgrades inside WSL2."
fi

echo "[3/8] Configuring timezone (${TIMEZONE}) and NTP..."
if [[ "${IS_WSL}" == "false" ]]; then
  timedatectl set-timezone "${TIMEZONE}" || true
  timedatectl set-ntp true || true
else
  ln -snf "/usr/share/zoneinfo/${TIMEZONE}" /etc/localtime && echo "${TIMEZONE}" > /etc/timezone || true
fi

echo "[4/8] Power management (disable sleep/suspend on bare-metal desktop PC)..."
if [[ "${IS_WSL}" == "false" ]]; then
  systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target || true
else
  echo "Skipped systemd sleep mask inside WSL2 (managed by Windows powercfg & .wslconfig)."
fi

echo "[5/8] Installing Docker Engine, Compose plugin, and log rotation..."
if ! command -v docker >/dev/null 2>&1; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL "https://download.docker.com/linux/${OS_ID}/gpg" | gpg --dearmor -o /etc/apt/keyrings/docker.gpg
  chmod a+r /etc/apt/keyrings/docker.gpg
  echo \
    "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/${OS_ID} \
    ${OS_CODENAME} stable" | tee /etc/apt/sources.list.d/docker.list >/dev/null
  apt-get update -y
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi

mkdir -p /etc/docker
if [[ ! -f /etc/docker/daemon.json ]]; then
  cat > /etc/docker/daemon.json <<'EOF'
{
  "log-driver": "json-file",
  "log-opts": {
    "max-size": "10m",
    "max-file": "3"
  }
}
EOF
  systemctl restart docker 2>/dev/null || true
else
  echo "Note: /etc/docker/daemon.json already exists; verify json-file log rotation (max-size=10m, max-file=3)."
fi

if [[ "${TARGET_USER}" != "root" ]]; then
  usermod -aG docker "${TARGET_USER}" || true
fi
systemctl enable --now docker 2>/dev/null || service docker start || true

echo "[6/8] Configuring UFW firewall and Fail2ban..."
if [[ "${IS_WSL}" == "false" ]]; then
  ufw default deny incoming
  ufw default allow outgoing
  ufw allow OpenSSH
  ufw allow 80/tcp
  ufw allow 443/tcp
  ufw allow 443/udp
  ufw --force enable
  systemctl enable --now fail2ban
else
  echo "Skipped UFW and Fail2ban inside WSL2 (managed by Windows/Hyper-V firewall)."
fi

echo "[7/8] Optional SSH key-only hardening (00-office-server-hardening.conf)..."
HARDENING_FILE="/etc/ssh/sshd_config.d/00-office-server-hardening.conf"
if [[ "${IS_WSL}" == "true" ]]; then
  echo "Skipped OpenSSH hardening inside WSL2."
elif [[ "${ENABLE_SSH_HARDENING}" == "true" ]]; then
  AUTH_KEYS="${TARGET_HOME}/.ssh/authorized_keys"
  if [[ -s "${AUTH_KEYS}" ]]; then
    mkdir -p /etc/ssh/sshd_config.d /run/sshd
    chmod 0755 /run/sshd
    cat > "${HARDENING_FILE}" <<'EOF'
# Named 00-* so it takes precedence over 50-cloud-init.conf (sshd uses first-match)
PermitRootLogin no
PasswordAuthentication no
KbdInteractiveAuthentication no
PubkeyAuthentication yes
MaxAuthTries 3
X11Forwarding no
EOF
    if sshd -t; then
      systemctl reload ssh 2>/dev/null || systemctl reload sshd
      echo "SSH hardened successfully. Effective settings:"
      sshd -T | grep -iE '^(permitrootlogin|passwordauthentication|kbdinteractiveauthentication) ' || true
    else
      echo "ERROR: sshd -t failed! Removing ${HARDENING_FILE} to prevent lockout." >&2
      rm -f "${HARDENING_FILE}"
      exit 1
    fi
  else
    echo "WARNING: ${AUTH_KEYS} is missing or empty. Skipping SSH password disable to avoid lockout!" >&2
  fi
else
  echo "Skipped SSH password disable (add your SSH key first, then re-run with --enable-ssh-hardening)."
fi

echo "[8/8] Optional Tailscale installation..."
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
echo "Next steps:"
echo "  python3 -m server_setup preflight"
if [[ "${IS_WSL}" == "false" ]]; then
  echo "  sudo python3 -m server_setup audit --ssh"
fi
