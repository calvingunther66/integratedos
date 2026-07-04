# Setting up IntegratedOS on a Raspberry Pi 5

## Prerequisites

- Raspberry Pi 5 (16 GB recommended for the default 8B AI model) with
  Raspberry Pi OS **64-bit** (Bookworm or later)
- Internet access on the Pi
- A Cloudflare account managing your domain (for the tunnel — see
  [CLOUDFLARE.md](CLOUDFLARE.md))

## 1. Install

```bash
git clone https://github.com/calvingunther66/integratedos.git
cd integratedos
sudo bash deploy/install.sh
```

What the installer does (idempotent — re-running is safe):

1. Installs apt packages (Python, Node.js, build tools).
2. Creates the `integratedos` system user (member of `gpio`, shell `/bin/bash`
   — the web terminal runs as this user) and the data directories:
   - `/var/lib/integratedos` — SQLite database, service home
   - `/srv/integratedos/files` — file storage (`users/<name>` + `shared`)
   - `/etc/integratedos/config.env` — configuration
3. Copies the app to `/opt/integratedos`, builds the Python venv and the
   web frontend.
4. Installs `/etc/sudoers.d/integratedos` (narrow systemctl/journalctl grants)
   and the `integratedos` systemd service on `127.0.0.1:8420`.
5. Prompts for the first **admin user** (only when no users exist yet).
6. Installs **Ollama** and pulls `llama3.1:8b` (skip with `--skip-ollama`).
7. Installs **cloudflared** and prints the tunnel setup commands.

## 2. Connect the Cloudflare Tunnel

Follow [CLOUDFLARE.md](CLOUDFLARE.md) — a one-time interactive login, then the
tunnel runs as a systemd service and `https://system.calvingunther.com` is live.

## 3. First login

Open the site, sign in with the admin account, then:

- **Settings → Set up 2FA** — strongly recommended for the admin.
- **Admin → Users** — create accounts for other people.
- **Admin → Roles** — the seeded roles are Admin (everything), Member
  (dashboard, files, AI) and Viewer (dashboard only); create custom roles with
  any permission mix.

## Configuration

Edit `/etc/integratedos/config.env` and restart
(`sudo systemctl restart integratedos`):

| Variable | Default | Meaning |
|---|---|---|
| `INTEGRATEDOS_PORT` | `8420` | Local port (tunnel ingress must match) |
| `INTEGRATEDOS_FILES_ROOT` | `/srv/integratedos/files` | File-storage root (point at a USB SSD for more space) |
| `INTEGRATEDOS_OLLAMA_DEFAULT_MODEL` | `llama3.1:8b` | Preselected chat model |
| `INTEGRATEDOS_SERVICE_ALLOWLIST` | `integratedos,cloudflared,ollama,ssh` | systemd units controllable from the UI |
| `INTEGRATEDOS_GPIO_CHIP` | auto | Override GPIO chip (e.g. `gpiochip4`) if auto-detect fails |
| `INTEGRATEDOS_SESSION_TTL_HOURS` | `168` | Login session lifetime |

## Operations

```bash
sudo systemctl status integratedos      # service health
sudo journalctl -u integratedos -f      # live logs
cd /path/to/repo && git pull && sudo bash deploy/update.sh   # upgrade
```

The SQLite database lives at `/var/lib/integratedos/integratedos.db`; backing
up that file plus `/srv/integratedos/files` captures all state.

## Troubleshooting

- **Frontend 503 "not built"** — run `cd /opt/integratedos/web && sudo npm run build`
  and restart the service.
- **AI page says "Ollama offline"** — `sudo systemctl start ollama`, or check
  `ollama list` for installed models.
- **GPIO error about the chip** — set `INTEGRATEDOS_GPIO_CHIP=gpiochip0` (newer
  kernels) or `gpiochip4` (older Pi 5 kernels) in the config.
- **Terminal won't open** — the user needs the `terminal.use` permission; check
  the audit log for denied attempts.
