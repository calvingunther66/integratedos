#!/usr/bin/env bash
# OpenClaw (https://openclaw.ai) lifecycle for IntegratedOS. Run as root —
# invoked by the OpenClaw module through the sudoers grant, or manually:
#
#   sudo bash deploy/openclaw-setup.sh install [gateway-port]
#   sudo bash deploy/openclaw-setup.sh update
#   sudo bash deploy/openclaw-setup.sh enable|disable|uninstall
#
# install: ensures Node 22+ (NodeSource if the distro node is too old),
# installs the openclaw npm package globally, and writes a system-level
# openclaw.service that runs the gateway as the service user with
# HOME=/var/lib/integratedos — so its config lives at
# /var/lib/integratedos/.openclaw/openclaw.json, where the web UI edits it.
# The unit is created *disabled and stopped*: nothing runs until you start it
# from the OpenClaw page (or enable it for boot).
set -euo pipefail

SERVICE_USER=integratedos
DATA_DIR=/var/lib/integratedos
UNIT=/etc/systemd/system/openclaw.service
VERB="${1:-}"
PORT="${2:-18789}"

if [[ $EUID -ne 0 ]]; then
  echo "Run with sudo: sudo bash deploy/openclaw-setup.sh <install|update|enable|disable|uninstall>" >&2
  exit 1
fi

node_ok() {
  command -v node >/dev/null || return 1
  local ver major minor
  ver="$(node --version)"           # e.g. v22.19.0
  ver="${ver#v}"
  major="${ver%%.*}"
  minor="$(echo "$ver" | cut -d. -f2)"
  # OpenClaw needs Node 22.19+, 23.11+, or 24+.
  if (( major >= 24 )); then return 0; fi
  if (( major == 23 && minor >= 11 )); then return 0; fi
  if (( major == 22 && minor >= 19 )); then return 0; fi
  return 1
}

write_unit() {
  local bin
  bin="$(command -v openclaw)"
  cat > "$UNIT" <<EOF
[Unit]
Description=OpenClaw personal AI assistant gateway
Documentation=https://docs.openclaw.ai
After=network-online.target ollama.service
Wants=network-online.target

[Service]
Type=simple
User=$SERVICE_USER
WorkingDirectory=$DATA_DIR
Environment=HOME=$DATA_DIR
# Any non-empty value unlocks the local Ollama provider (no cloud key needed).
Environment=OLLAMA_API_KEY=ollama-local
Environment=OPENCLAW_GATEWAY_PORT=$PORT
ExecStart=$bin gateway
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
}

case "$VERB" in
  install)
    if [[ ! "$PORT" =~ ^[0-9]+$ ]] || (( PORT < 1 || PORT > 65535 )); then
      echo "Invalid gateway port: $PORT" >&2
      exit 1
    fi
    if ! node_ok; then
      echo "==> Node $(command -v node >/dev/null && node --version || echo '(none)') is too old for OpenClaw — installing Node 22 from NodeSource"
      curl -fsSL https://deb.nodesource.com/setup_22.x | bash -
      apt-get install -y -qq nodejs
    fi
    echo "==> Installing openclaw (npm, global)"
    npm install -g openclaw@latest
    echo "==> Writing $UNIT (runs as $SERVICE_USER, gateway port $PORT)"
    write_unit
    # Config dir owned by the service user so the web UI can manage it.
    mkdir -p "$DATA_DIR/.openclaw"
    chown -R "$SERVICE_USER:$SERVICE_USER" "$DATA_DIR/.openclaw"
    echo "==> Installed: $(openclaw --version 2>/dev/null | head -n1 || echo openclaw)"
    echo "The service is NOT started or enabled — generate a config on the"
    echo "OpenClaw page, then start it when you're ready."
    ;;
  update)
    [[ -f "$UNIT" ]] || { echo "openclaw.service not installed — run install first" >&2; exit 1; }
    echo "==> Updating openclaw (npm, global)"
    npm install -g openclaw@latest
    write_unit
    if systemctl is-active --quiet openclaw.service; then
      echo "==> Restarting openclaw.service"
      systemctl restart openclaw.service
    fi
    echo "==> Now at: $(openclaw --version 2>/dev/null | head -n1 || echo openclaw)"
    ;;
  enable)
    systemctl enable openclaw.service
    echo "openclaw.service will start on boot."
    ;;
  disable)
    systemctl disable openclaw.service
    echo "openclaw.service will no longer start on boot."
    ;;
  uninstall)
    systemctl disable --now openclaw.service 2>/dev/null || true
    rm -f "$UNIT"
    systemctl daemon-reload
    npm rm -g openclaw 2>/dev/null || true
    echo "OpenClaw removed. Config and state kept at $DATA_DIR/.openclaw"
    ;;
  *)
    echo "Usage: openclaw-setup.sh <install [port]|update|enable|disable|uninstall>" >&2
    exit 1
    ;;
esac
