# IntegratedOS

A self-hosted, all-in-one control panel for a Raspberry Pi 5, designed to be
served at **https://system.calvingunther.com** through a Cloudflare Tunnel.
One web app, multiple users, per-feature permissions.

## Features

| Module | What it does | Permission |
|---|---|---|
| **Dashboard** | Live CPU / memory / disk / temperature / network stats over WebSocket, top processes | `dashboard.view` |
| **Files** | Per-user private storage + shared area: upload (drag & drop), download, zip folders, rename, move, delete | `files.read` / `files.write` |
| **AI Chat** | Streamed chat with on-device models via [Ollama](https://ollama.com) (default `llama3.1:8b`), pull/delete models from the UI | `ai.use` / `ai.manage` |
| **OpenClaw** | One-click install of the [OpenClaw](https://openclaw.ai) personal AI assistant, running fully on-device against Ollama — installed dormant, started only when you're ready (e.g. once an AI HAT is fitted) | `openclaw.use` / `openclaw.manage` |
| **Terminal** | Full xterm.js shell on the device over WebSocket, audit-logged | `terminal.use` |
| **Smart Home & Apps** | One-click self-hosted apps in Docker (Home Assistant, Mosquitto, Node-RED, Pi-hole, Uptime Kuma) with install/start/stop/logs/config. Home Assistant **bridges Google Nest to Apple HomeKit** | `apps.use` / `apps.manage` |
| **Dev Studio** | Edit IntegratedOS on the device in a workspace clone, run tests/build, and push to git — includes an on-device **Claude Code** terminal | `dev.use` |
| **Power & Services** | Reboot/shutdown; start/stop/restart allowlisted systemd services and read their journals | `power.use` / `services.manage` |
| **GPIO** | Name pins on the 40-pin header, toggle outputs / read inputs (libgpiod v2, Pi 5 ready) | `gpio.use` |
| **Scheduled Tasks** | Cron-scheduled shell commands with captured output history and run-now | `tasks.manage` |
| **Network** | Publish local services at public Cloudflare hostnames, Tailscale VPN, and Wake-on-LAN for your other machines | `network.manage` |
| **Device Tracker** | Track a Flipper Zero or any Bluetooth device AirTag-style: generate a MAC, live presence, signal/distance, last-seen, and arrive/leave alerts | `tracker.use` |
| **Game Servers** | Host one or many Minecraft servers — **Java and/or Bedrock** — in Docker (itzg images): create, start/stop/restart, live RCON console, per-server version/memory/gamemode | `games.use` / `games.manage` |
| **Automations** | Event→action rules: trigger on a metric threshold (CPU/mem/disk/temp), a cron schedule, or an inbound webhook; act by notifying, running a task, controlling a service, or firing a data backup | `automations.manage` |
| **Sensors** | I²C / 1-Wire / SoC sensor dashboards (DS18B20, BME280, SoC temp) sampled on a loop with rolling-history sparklines | `sensors.use` / `sensors.manage` |
| **Status Page** | Uptime monitors for HTTP endpoints, TCP ports and services, with a read-only **public status page** (no login) and up/down notifications | `status.manage` |
| **Data Backups** | Full-data backups with **restic** — encrypted, deduplicated snapshots of your data trees to local disk / NAS / cloud, with browse + restore | `datavault.manage` |
| **Containers** | Portainer-lite management of **all** Docker containers and images: start/stop/restart/remove, logs, and image pull/remove | `containers.use` / `containers.manage` |
| **Backups** | On-demand + scheduled snapshots of the DB, config and app definitions, with retention and off-device download | `backups.manage` |
| **System Update** | Live self-update: check git, pull, rebuild, and restart with streamed output | `system.update` |
| **Admin** | User & role management (custom permission sets), **module enable/disable**, audit log, active-session revocation | `admin.users` / `admin.audit` / `admin.modules` |

Authentication is built in: argon2-hashed passwords, server-side revocable
sessions, optional TOTP two-factor, login throttling. Roles are named
permission sets (seeded: **Admin**, **Member**, **Viewer**) and fully editable.
Every feature is a **module** an admin can toggle on or off at runtime from
Admin → Modules; disabled modules vanish from the UI and their APIs stop
responding. Optional **webhook notifications** (ntfy / Discord / JSON) fire on
failed logins, task failures, updates, and power events.

## Stack

- **Backend** — Python 3.11+, FastAPI, SQLAlchemy 2 (SQLite), WebSockets, APScheduler
- **Frontend** — React 18 + TypeScript + Vite, xterm.js; dark dashboard UI
- **Runtime** — native systemd services on Raspberry Pi OS; `cloudflared` tunnel; Ollama for AI

## Install (Raspberry Pi 5)

```bash
git clone https://github.com/calvingunther66/integratedos.git
cd integratedos
sudo bash deploy/install.sh
```

The installer sets up the service user, Python venv, frontend build, systemd
unit, sudoers policy, Ollama (+ default model), and cloudflared, then prompts
for the first admin user. Finish with the one-time tunnel login — the exact
commands are printed at the end and documented in
[docs/CLOUDFLARE.md](docs/CLOUDFLARE.md).

Updating later:

```bash
cd integratedos && git pull && sudo bash deploy/update.sh
```

## Development (any Linux/macOS machine)

Hardware drivers mock themselves automatically off-Pi.

```bash
# backend
cd server
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
INTEGRATEDOS_DATA_DIR=/tmp/ios-data INTEGRATEDOS_FILES_ROOT=/tmp/ios-files \
INTEGRATEDOS_COOKIE_SECURE=false \
  .venv/bin/python -m integratedos create-admin -u admin
INTEGRATEDOS_DATA_DIR=/tmp/ios-data INTEGRATEDOS_FILES_ROOT=/tmp/ios-files \
INTEGRATEDOS_COOKIE_SECURE=false \
  .venv/bin/uvicorn integratedos.main:app --port 8420 --reload

# frontend (separate shell) — dev server proxies /api to :8420
cd web && npm install && npm run dev

# tests
cd server && .venv/bin/python -m pytest
```

## Docs

- [docs/SETUP.md](docs/SETUP.md) — step-by-step Pi installation
- [docs/CLOUDFLARE.md](docs/CLOUDFLARE.md) — tunnel + DNS for system.calvingunther.com
- [docs/SMARTHOME.md](docs/SMARTHOME.md) — Home Assistant + bridging Google Nest to Apple HomeKit
- [docs/OPENCLAW.md](docs/OPENCLAW.md) — the OpenClaw assistant on on-device Ollama models
- [docs/DEVSTUDIO.md](docs/DEVSTUDIO.md) — on-device editing, testing, and Claude Code
- [docs/NETWORK.md](docs/NETWORK.md) — Cloudflare hostnames, Tailscale VPN, Wake-on-LAN
- [docs/TRACKER.md](docs/TRACKER.md) — track a Flipper Zero / BLE device like an AirTag
- [docs/GAMES.md](docs/GAMES.md) — host Minecraft Java/Bedrock servers
- [docs/AUTOMATIONS.md](docs/AUTOMATIONS.md) — event→action rules and inbound webhooks
- [docs/SENSORS.md](docs/SENSORS.md) — I²C / 1-Wire / SoC sensor dashboards
- [docs/STATUS.md](docs/STATUS.md) — uptime monitors and the public status page
- [docs/DATA_BACKUPS.md](docs/DATA_BACKUPS.md) — full-data backups with restic
- [docs/CONTAINERS.md](docs/CONTAINERS.md) — manage all Docker containers and images
- [docs/SECURITY.md](docs/SECURITY.md) — threat model, permission catalogue, hardening notes
