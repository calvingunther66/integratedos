#!/usr/bin/env bash
# IntegratedOS installer for Raspberry Pi OS (64-bit, Bookworm or later).
# Idempotent: safe to re-run after `git pull` (or just use deploy/update.sh).
#
#   sudo bash deploy/install.sh              # full install
#   sudo bash deploy/install.sh --skip-ollama    # skip Ollama install/model pull
#
# The Cloudflare Tunnel needs a one-time interactive login; this script
# installs cloudflared and prints the exact commands (see docs/CLOUDFLARE.md).

set -euo pipefail

APP_DIR=/opt/integratedos
DATA_DIR=/var/lib/integratedos
FILES_DIR=/srv/integratedos/files
APPS_DIR=/srv/integratedos/apps
WORKSPACE_DIR=/var/lib/integratedos/workspace
CONF_DIR=/etc/integratedos
SERVICE_USER=integratedos
DEFAULT_MODEL="llama3.1:8b"
SKIP_OLLAMA=0
SKIP_DOCKER=0
SKIP_CLAUDE=0
SKIP_TAILSCALE=0

for arg in "$@"; do
  case "$arg" in
    --skip-ollama) SKIP_OLLAMA=1 ;;
    --skip-docker) SKIP_DOCKER=1 ;;
    --skip-claude) SKIP_CLAUDE=1 ;;
    --skip-tailscale) SKIP_TAILSCALE=1 ;;
    *) echo "Unknown option: $arg" >&2; exit 1 ;;
  esac
done

if [[ $EUID -ne 0 ]]; then
  echo "Run with sudo: sudo bash deploy/install.sh" >&2
  exit 1
fi

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

step() { echo -e "\n\033[1;34m==> $*\033[0m"; }

step "Installing system packages"
apt-get update -qq
apt-get install -y -qq git curl python3 python3-venv python3-dev python3-yaml \
  build-essential libffi-dev nodejs npm bluez restic >/dev/null
# The service user needs the bluetooth group to run BLE scans (Device Tracker).
getent group bluetooth >/dev/null && systemctl enable --now bluetooth 2>/dev/null || true

step "Creating service user and directories"
if ! id "$SERVICE_USER" &>/dev/null; then
  useradd --system --create-home --home-dir "$DATA_DIR" --shell /bin/bash "$SERVICE_USER"
fi
# Shell access for the web terminal runs as this user; give it a real shell.
usermod --shell /bin/bash "$SERVICE_USER"
# GPIO access on Raspberry Pi OS.
getent group gpio >/dev/null && usermod -aG gpio "$SERVICE_USER" || true
# Bluetooth access for the Device Tracker (BLE scanning).
getent group bluetooth >/dev/null && usermod -aG bluetooth "$SERVICE_USER" || true
mkdir -p "$DATA_DIR" "$FILES_DIR/users" "$FILES_DIR/shared" "$APPS_DIR" "$WORKSPACE_DIR" "$CONF_DIR"
chown -R "$SERVICE_USER:$SERVICE_USER" "$DATA_DIR" "$(dirname "$FILES_DIR")"

# restic repository password (Data Backups). Generate once; keep a copy to be
# able to restore. Owned by the service user, readable only by them.
RESTIC_PASS_FILE="$DATA_DIR/restic.pass"
if [[ ! -f "$RESTIC_PASS_FILE" ]]; then
  (umask 077; head -c 32 /dev/urandom | base64 > "$RESTIC_PASS_FILE")
  chown "$SERVICE_USER:$SERVICE_USER" "$RESTIC_PASS_FILE"
  chmod 600 "$RESTIC_PASS_FILE"
fi

step "Syncing application to $APP_DIR"
if [[ "$REPO_ROOT" != "$APP_DIR" ]]; then
  mkdir -p "$APP_DIR"
  # Keep .git so the System Update module can `git pull` in place; exclude only
  # build/runtime dirs.
  command -v rsync >/dev/null || apt-get install -y -qq rsync >/dev/null
  rsync -a --delete \
    --exclude 'server/.venv' --exclude 'web/node_modules' --exclude 'web/dist' \
    "$REPO_ROOT/" "$APP_DIR/"
fi

step "Building the Python backend"
cd "$APP_DIR/server"
if [[ ! -d .venv ]]; then
  python3 -m venv .venv
fi
.venv/bin/pip install --quiet --upgrade pip
.venv/bin/pip install --quiet -e ".[pi,findmy]"

step "Building the web frontend"
cd "$APP_DIR/web"
npm install --no-audit --no-fund --loglevel=error
npm run build
chown -R "$SERVICE_USER:$SERVICE_USER" "$APP_DIR"

step "Writing configuration"
if [[ ! -f "$CONF_DIR/config.env" ]]; then
  cat > "$CONF_DIR/config.env" <<EOF
# IntegratedOS configuration — restart the service after editing:
#   sudo systemctl restart integratedos
INTEGRATEDOS_HOST=127.0.0.1
INTEGRATEDOS_PORT=8420
INTEGRATEDOS_DATA_DIR=$DATA_DIR
INTEGRATEDOS_FILES_ROOT=$FILES_DIR
INTEGRATEDOS_COOKIE_SECURE=true
INTEGRATEDOS_OLLAMA_URL=http://127.0.0.1:11434
INTEGRATEDOS_OLLAMA_DEFAULT_MODEL=$DEFAULT_MODEL
# systemd units manageable from the web UI (comma-separated)
INTEGRATEDOS_SERVICE_ALLOWLIST=integratedos,cloudflared,ollama,openclaw,ssh,docker,tailscaled
# System Update + Dev Studio
INTEGRATEDOS_REPO_DIR=$APP_DIR
INTEGRATEDOS_DEV_WORKSPACE=$WORKSPACE_DIR
INTEGRATEDOS_CLAUDE_BIN=claude
# Apps / Smart Home (Docker)
INTEGRATEDOS_APPS_DATA_DIR=$APPS_DIR
INTEGRATEDOS_COMPOSE_COMMAND=docker compose
# Device Tracker → Find My (install the "Anisette Server" app, then set up an
# Apple account session at the path below — see docs/TRACKER.md)
INTEGRATEDOS_FINDMY_ANISETTE_URL=http://127.0.0.1:6969
INTEGRATEDOS_FINDMY_ACCOUNT_FILE=$DATA_DIR/findmy/account.json
INTEGRATEDOS_FINDMY_POLL_MINUTES=15
# Sensors (K): how often registered sensors are sampled.
#   For DS18B20 add "dtoverlay=w1-gpio" to /boot/firmware/config.txt; for I²C
#   enable it via raspi-config. See docs/SENSORS.md.
INTEGRATEDOS_SENSOR_POLL_SECONDS=30
# Automations (J): how often metric-threshold rules are evaluated.
INTEGRATEDOS_AUTOMATION_POLL_SECONDS=20
# OpenClaw (personal AI assistant on local Ollama) — installed on demand from
# the OpenClaw page in the web UI, nothing runs until then. See docs/OPENCLAW.md.
INTEGRATEDOS_OPENCLAW_GATEWAY_PORT=18789
# Data Backups (M): restic binary + repository password file (keep a copy!).
INTEGRATEDOS_RESTIC_BIN=restic
INTEGRATEDOS_RESTIC_PASSWORD_FILE=$DATA_DIR/restic.pass
EOF
  chmod 640 "$CONF_DIR/config.env"
  chown root:"$SERVICE_USER" "$CONF_DIR/config.env"
fi

step "Installing sudoers policy and systemd unit"
install -m 0440 "$APP_DIR/deploy/sudoers.d-integratedos" /etc/sudoers.d/integratedos
visudo -cf /etc/sudoers.d/integratedos >/dev/null
install -m 0644 "$APP_DIR/deploy/integratedos.service" /etc/systemd/system/integratedos.service
systemctl daemon-reload

# The service user must trust the root-owned git checkout (System Update module).
sudo -u "$SERVICE_USER" git config --global --add safe.directory "$APP_DIR" || true

if [[ "$SKIP_DOCKER" == "0" ]]; then
  step "Installing Docker (Apps & Smart Home)"
  if ! command -v docker &>/dev/null; then
    curl -fsSL https://get.docker.com | sh
  fi
  systemctl enable --now docker || true
  usermod -aG docker "$SERVICE_USER"
  chown -R "$SERVICE_USER:$SERVICE_USER" "$APPS_DIR"
fi

if [[ "$SKIP_CLAUDE" == "0" ]]; then
  step "Installing Claude Code CLI (Dev Studio)"
  npm install -g @anthropic-ai/claude-code >/dev/null 2>&1 \
    || echo "Claude Code install failed — install later with: sudo npm install -g @anthropic-ai/claude-code"
  chown -R "$SERVICE_USER:$SERVICE_USER" "$WORKSPACE_DIR"
fi

if [[ "$SKIP_TAILSCALE" == "0" ]]; then
  step "Installing Tailscale (Network module)"
  if ! command -v tailscale &>/dev/null; then
    curl -fsSL https://tailscale.com/install.sh | sh
  fi
  systemctl enable --now tailscaled || true
  # Let the service user read status without sudo (up/down stay sudo-gated).
  tailscale set --operator="$SERVICE_USER" 2>/dev/null || true
fi

step "Initialising database"
cd "$APP_DIR/server"
sudo -u "$SERVICE_USER" env $(grep -v '^#' "$CONF_DIR/config.env" | xargs) \
  .venv/bin/python -m integratedos init-db

USER_COUNT=$(sudo -u "$SERVICE_USER" env $(grep -v '^#' "$CONF_DIR/config.env" | xargs) \
  .venv/bin/python - <<'PY'
import asyncio
from sqlalchemy import select, func
from integratedos.db import db_session
from integratedos.models import User

async def main():
    async with db_session() as db:
        print(await db.scalar(select(func.count(User.id))) or 0)

asyncio.run(main())
PY
)
if [[ "$USER_COUNT" == "0" ]]; then
  step "Creating the first admin user"
  read -rp "Admin username: " ADMIN_USER
  sudo -u "$SERVICE_USER" env $(grep -v '^#' "$CONF_DIR/config.env" | xargs) \
    .venv/bin/python -m integratedos create-admin --username "$ADMIN_USER"
fi

if [[ "$SKIP_OLLAMA" == "0" ]]; then
  step "Installing Ollama (on-device AI)"
  if ! command -v ollama &>/dev/null; then
    curl -fsSL https://ollama.com/install.sh | sh
  fi
  systemctl enable --now ollama
  echo "Pulling default model $DEFAULT_MODEL (several GB — this can take a while)…"
  ollama pull "$DEFAULT_MODEL" || echo "Model pull failed — pull it later with: ollama pull $DEFAULT_MODEL"
fi

step "Installing cloudflared"
if ! command -v cloudflared &>/dev/null; then
  curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg \
    | tee /usr/share/keyrings/cloudflare-main.gpg >/dev/null
  echo "deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main" \
    > /etc/apt/sources.list.d/cloudflared.list
  apt-get update -qq && apt-get install -y -qq cloudflared >/dev/null
fi

step "Starting IntegratedOS"
systemctl enable --now integratedos
sleep 2
systemctl --no-pager --lines=5 status integratedos || true

cat <<'EOF'

──────────────────────────────────────────────────────────────
IntegratedOS is running on http://127.0.0.1:8420

Finish by connecting the Cloudflare Tunnel (one-time, interactive):

  sudo cloudflared tunnel login
  sudo cloudflared tunnel create integratedos
  sudo cloudflared tunnel route dns integratedos system.calvingunther.com
  sudo cp /opt/integratedos/deploy/cloudflared-config.example.yml /etc/cloudflared/config.yml
  #   → edit /etc/cloudflared/config.yml: replace TUNNEL_ID with the UUID above
  sudo cloudflared service install
  sudo systemctl enable --now cloudflared

Then open https://system.calvingunther.com
Full walkthrough: docs/CLOUDFLARE.md

Optional next steps inside the web UI:
  • Smart Home & Apps → install Home Assistant, then follow docs/SMARTHOME.md
    to bridge Google Nest devices to Apple HomeKit.
  • Game Servers → host Minecraft Java/Bedrock servers in Docker (docs/GAMES.md).
    Open the game port (Tailscale or a router port-forward) so friends can join.
  • OpenClaw → one-click install of the OpenClaw personal AI assistant running
    on the on-device Ollama (docs/OPENCLAW.md). Nothing is installed until you
    click Install — ideal if you're waiting on faster AI hardware.
  • Dev Studio → "Set up workspace", then use the Claude Code terminal to edit
    and test on device before pushing (run `claude login` once as the service
    user, or `sudo -u integratedos claude login`). See docs/DEVSTUDIO.md.
  • Admin → Modules to enable/disable features per your needs.
──────────────────────────────────────────────────────────────
EOF
