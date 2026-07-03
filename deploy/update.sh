#!/usr/bin/env bash
# Update a deployed IntegratedOS from the repo checkout this script lives in.
#   cd <repo> && git pull && sudo bash deploy/update.sh
set -euo pipefail

APP_DIR=/opt/integratedos
SERVICE_USER=integratedos

if [[ $EUID -ne 0 ]]; then
  echo "Run with sudo: sudo bash deploy/update.sh" >&2
  exit 1
fi

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [[ "$REPO_ROOT" != "$APP_DIR" ]]; then
  rsync -a --delete \
    --exclude '.git' --exclude 'server/.venv' --exclude 'web/node_modules' \
    --exclude 'web/dist' "$REPO_ROOT/" "$APP_DIR/"
fi

cd "$APP_DIR/server"
.venv/bin/pip install --quiet -e ".[pi]"

cd "$APP_DIR/web"
npm install --no-audit --no-fund --loglevel=error
npm run build

chown -R "$SERVICE_USER:$SERVICE_USER" "$APP_DIR"

install -m 0440 "$APP_DIR/deploy/sudoers.d-integratedos" /etc/sudoers.d/integratedos
visudo -cf /etc/sudoers.d/integratedos >/dev/null
install -m 0644 "$APP_DIR/deploy/integratedos.service" /etc/systemd/system/integratedos.service
systemctl daemon-reload
systemctl restart integratedos
echo "Updated and restarted."
