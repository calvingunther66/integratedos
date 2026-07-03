#!/usr/bin/env bash
# Manage Cloudflare Tunnel ingress hostnames. Invoked by IntegratedOS via a
# narrow sudoers grant (see deploy/sudoers.d-integratedos).
#
#   cloudflared-ingress.sh list
#   cloudflared-ingress.sh add <hostname> <port>
#   cloudflared-ingress.sh remove <hostname>
#
# `add` also creates the DNS route (CNAME) for the hostname and restarts
# cloudflared; `remove` restarts cloudflared.
set -euo pipefail

CONFIG=/etc/cloudflared/config.yml
CMD="${1:-}"

[[ -f "$CONFIG" ]] || { echo "ERROR: $CONFIG not found — set up the tunnel first (docs/CLOUDFLARE.md)"; exit 1; }

py() {
  python3 - "$@" <<'PY'
import sys
import yaml

config_path = "/etc/cloudflared/config.yml"
cmd = sys.argv[1]

with open(config_path) as f:
    cfg = yaml.safe_load(f) or {}
ingress = cfg.get("ingress") or []

if cmd == "list":
    for rule in ingress:
        host = rule.get("hostname")
        svc = str(rule.get("service", ""))
        if host and svc.startswith("http"):
            port = svc.rsplit(":", 1)[-1]
            print(f"{host} {port}")
    sys.exit(0)

if cmd == "add":
    host, port = sys.argv[2], int(sys.argv[3])
    if any(r.get("hostname") == host for r in ingress):
        print(f"ERROR: {host} already configured")
        sys.exit(1)
    entry = {"hostname": host, "service": f"http://localhost:{port}"}
    # Insert before the catch-all (last rule without a hostname).
    insert_at = len(ingress)
    for i, rule in enumerate(ingress):
        if "hostname" not in rule:
            insert_at = i
            break
    ingress.insert(insert_at, entry)
    cfg["ingress"] = ingress
    with open(config_path, "w") as f:
        yaml.safe_dump(cfg, f, sort_keys=False)
    print(cfg.get("tunnel", ""))
    sys.exit(0)

if cmd == "remove":
    host = sys.argv[2]
    new = [r for r in ingress if r.get("hostname") != host]
    if len(new) == len(ingress):
        print(f"ERROR: {host} not found")
        sys.exit(1)
    cfg["ingress"] = new
    with open(config_path, "w") as f:
        yaml.safe_dump(cfg, f, sort_keys=False)
    sys.exit(0)

print(f"ERROR: unknown command {cmd}")
sys.exit(1)
PY
}

case "$CMD" in
  list)
    py list
    ;;
  add)
    HOST="${2:?hostname required}"
    PORT="${3:?port required}"
    [[ "$HOST" =~ ^[a-zA-Z0-9.-]+$ ]] || { echo "ERROR: bad hostname"; exit 1; }
    [[ "$PORT" =~ ^[0-9]+$ ]] || { echo "ERROR: bad port"; exit 1; }
    TUNNEL=$(py add "$HOST" "$PORT")
    echo "Added $HOST -> http://localhost:$PORT"
    if [[ -n "$TUNNEL" ]]; then
      cloudflared tunnel route dns "$TUNNEL" "$HOST" || echo "WARNING: DNS route failed — add the CNAME in the Cloudflare dashboard"
    fi
    systemctl restart cloudflared
    echo "cloudflared restarted"
    ;;
  remove)
    HOST="${2:?hostname required}"
    [[ "$HOST" =~ ^[a-zA-Z0-9.-]+$ ]] || { echo "ERROR: bad hostname"; exit 1; }
    py remove "$HOST"
    echo "Removed $HOST (the DNS CNAME is left in place; delete it in the Cloudflare dashboard if unused)"
    systemctl restart cloudflared
    echo "cloudflared restarted"
    ;;
  *)
    echo "Usage: $0 {list|add <hostname> <port>|remove <hostname>}" >&2
    exit 1
    ;;
esac
