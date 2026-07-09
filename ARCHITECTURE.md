# IntegratedOS — Repository Architecture & Function Guide

> **Purpose of this file:** a complete mental model of the repository so a future
> coding session (human or AI) can make changes without re-reading everything.
> It covers what the project is, how every layer works, every convention the
> code follows, and the gotchas that are not obvious from any single file.

---

## 1. What this project is

IntegratedOS is a **self-hosted, all-in-one web control panel for a Raspberry
Pi 5**, intended to be served at `https://system.calvingunther.com` through a
Cloudflare Tunnel. It is one web app with multiple users, role-based
permissions, and ~19 feature **modules**: live dashboard, file manager, AI chat
(Ollama), web terminal, Docker app store / smart home, on-device dev
environment (with a Claude Code terminal), power/systemd control, GPIO,
cron tasks, network (Cloudflare hostnames / Tailscale / Wake-on-LAN), BLE +
Apple Find My device tracker, Minecraft server hosting, automations,
hardware sensors, a public status page, restic data backups, config backups,
live self-update, and an admin area.

Everything is designed to also **run fully off-Pi for development**: every
hardware/system integration sits behind a *driver* with a mock implementation
that activates automatically when the code isn't running on a Raspberry Pi.

## 2. Repository layout

```
integratedos/
├── README.md              # Feature table, stack, install & dev quickstart
├── ARCHITECTURE.md        # ← this file
├── server/                # Python backend (FastAPI)
│   ├── pyproject.toml     # package "integratedos" v0.1.0, extras: pi, findmy, dev
│   ├── integratedos/      # the application package (see §4)
│   │   ├── modules/       # one file per feature = one APIRouter
│   │   ├── drivers/       # hardware/system integrations, each with a mock
│   │   └── security/      # passwords, sessions, auth dependencies
│   └── tests/             # pytest (httpx ASGI client, mock drivers)
├── web/                   # React 18 + TypeScript + Vite SPA
│   └── src/
│       ├── pages/         # one page per module (mirrors server/modules)
│       └── components/    # JobConsole, Sparkline
├── deploy/                # install.sh, update.sh, systemd unit, sudoers,
│   │                      # cloudflared ingress script + example config
└── docs/                  # per-feature user docs (SETUP, CLOUDFLARE, SMARTHOME,
                           # DEVSTUDIO, NETWORK, TRACKER, GAMES, AUTOMATIONS,
                           # SENSORS, STATUS, DATA_BACKUPS, SECURITY)
```

**Tech stack:** Python 3.11+, FastAPI, SQLAlchemy 2 async + aiosqlite (SQLite),
APScheduler 3, httpx, psutil, argon2-cffi, pyotp · React 18, TypeScript,
react-router 6, @xterm/xterm, Vite 5 · systemd + cloudflared + Ollama + Docker
+ Tailscale + restic on the Pi.

## 3. Runtime topology

```
Browser ── HTTPS ──> Cloudflare edge ──> cloudflared (on Pi)
                                            │ http://localhost:8420
                                            ▼
                              uvicorn integratedos.main:app  (127.0.0.1:8420,
                              systemd unit, user "integratedos")
                                            │
              ┌──────────────┬──────────────┼───────────────┬──────────────┐
              ▼              ▼              ▼               ▼              ▼
        SQLite DB       Ollama :11434   docker compose   systemd/journal  BLE/GPIO/
   /var/lib/integratedos/                (apps, games)   (via sudo -n)    1-Wire/restic
        integratedos.db
```

- The backend binds **loopback only**; cloudflared provides TLS + public access.
  Real client IPs come from the `cf-connecting-ip` header (`security/deps.py:client_ip`).
- The same FastAPI app serves the **built SPA** from `web/dist` (mounted
  `/assets`, SPA catch-all route that falls back to `index.html`; `api/*` 404s
  instead of falling through). If `web/dist` is missing, `/` returns a 503
  telling you to build the frontend.
- In dev, Vite's dev server proxies `/api` (including WebSockets) to
  `127.0.0.1:8420` (`web/vite.config.ts`).
- It is a **single-process app**: sessions are in the DB, but the login
  throttle, job manager, driver singletons, and BLE observations are all
  in-memory. Don't scale to multiple workers without rethinking those.

## 4. Backend (`server/integratedos/`)

### 4.1 Application assembly — `main.py`

`create_app()` builds the FastAPI app (docs/redoc disabled), includes every
module router, adds `/api/health`, and mounts the SPA. The **lifespan** handler
is the startup checklist:

1. `ensure_dirs()` + `init_db()` (`Base.metadata.create_all` — see §9 gotchas)
2. `seed_roles(db)` + `seed_modules(db)`
3. `gpio.restore_pins()` — re-applies persisted pin configs to hardware
4. `start_scheduler()` — APScheduler; re-registers cron jobs for all
   `ScheduledTask` rows
5. `backup.init_backup_schedule()`, `automations.init_automation_schedules()`,
   `vault.init_vault_schedule()` — cron jobs from `settings`-table config
6. Spawns four forever-loops as asyncio tasks (cancelled on shutdown):
   - `tracker.presence_monitor()` — BLE presence every 10 s, arrive/leave notifications, history samples
   - `automations.automation_monitor()` — metric-threshold rules every ~20 s
   - `sensors.sensor_monitor()` — samples enabled sensors every ~30 s
   - `status.status_monitor()` — uptime probes every 15 s tick (per-monitor interval)
   - plus `tracker.init_findmy_schedule()` — Find My polling on an interval trigger

All loops follow the same defensive pattern: `try/except Exception: continue`
so a transient failure never kills the loop; `asyncio.CancelledError` is re-raised.

### 4.2 Configuration — `config.py`

Pydantic `BaseSettings`, env prefix **`INTEGRATEDOS_`**, also reads `.env`.
On the Pi, `/etc/integratedos/config.env` is loaded by the systemd unit
(`EnvironmentFile`). Key settings (defaults suit the Pi deployment):

| Setting (env var minus prefix) | Default | Used by |
|---|---|---|
| `HOST` / `PORT` | `127.0.0.1` / `8420` | CLI `serve` |
| `DATA_DIR` | `/var/lib/integratedos` | DB, backups, restic pass, findmy account |
| `FILES_ROOT` | `/srv/integratedos/files` | Files module (`users/<name>`, `shared/`) |
| `DATABASE_URL` | derived: `sqlite+aiosqlite:///<data_dir>/integratedos.db` | db.py |
| `COOKIE_SECURE` | `true` (**set `false` in local dev**) | session cookie |
| `SESSION_TTL_HOURS` | 168 (7 days) | sessions |
| `OLLAMA_URL` / `OLLAMA_DEFAULT_MODEL` | `http://127.0.0.1:11434` / `llama3.1:8b` | ai module |
| `TERMINAL_SHELL` | "" (login shell) | terminal |
| `SERVICE_ALLOWLIST` | `integratedos,cloudflared,ollama,ssh` (installer writes a longer list; `*` = all) | power + automations service actions |
| `GPIO_CHIP` | "" (auto-detect by chip label) | gpio driver |
| `MOCK_DRIVERS` | `false` (mocks auto-enable off-Pi anyway) | drivers/`use_mock_drivers()` |
| `MAX_UPLOAD_MIB` | 2048 | files upload |
| `REPO_DIR` | `/opt/integratedos` | update module (deployed checkout) |
| `GIT_DEFAULT_BRANCH` | `main` | update |
| `RESTART_COMMAND` | `sudo -n systemctl restart integratedos.service` | update restart |
| `DEV_WORKSPACE` | `/var/lib/integratedos/workspace` | Dev Studio clone (separate from REPO_DIR) |
| `DEV_REPO_URL` | "" (falls back to REPO_DIR's origin) | Dev Studio setup |
| `CLAUDE_BIN` | `claude` | Dev Studio Claude terminal |
| `APPS_DATA_DIR` | `/srv/integratedos/apps` | apps + games compose projects |
| `COMPOSE_COMMAND` | `docker compose` | docker/minecraft drivers |
| `FINDMY_ANISETTE_URL` / `FINDMY_ACCOUNT_FILE` / `FINDMY_POLL_MINUTES` | `http://127.0.0.1:6969` / `<data_dir>/findmy/account.json` / 15 | findmy driver |
| `SENSOR_POLL_SECONDS` | 30 | sensor loop |
| `AUTOMATION_POLL_SECONDS` | 20 | metric-rule loop |
| `RESTIC_BIN` / `RESTIC_PASSWORD_FILE` | `restic` / `<data_dir>/restic.pass` | restic driver |

### 4.3 Database — `db.py`, `models.py`

- Async engine + `SessionLocal` sessionmaker (`expire_on_commit=False`).
- Two access paths: `get_db` (FastAPI `Depends`) and `db_session()` (async
  context manager for schedulers/WebSockets/CLI/background loops).
- **No migrations.** `init_db()` runs `create_all`; new tables appear
  automatically, but **new columns on existing tables require manual ALTERs or
  deleting the DB** — keep this in mind when changing models.
- SQLite may round-trip timezone-aware datetimes as **naive**; code that
  compares them re-attaches UTC (`sessions.resolve_session`, `tracker._ts_key`).

**Tables** (all in `models.py`): `roles` (permissions as JSON text),
`users` (argon2 hash, optional TOTP secret, disabled flag, role FK),
`sessions` (sha256 of the cookie token — the raw token is never stored),
`audit_log`, `settings` (generic key → JSON value store used for
notifications/backup/vault configs via `sysconfig.py`),
`wol_hosts`, `tracked_devices` + `tracker_samples`,
`findmy_beacons` (private key stored, never returned) + `findmy_locations`
(unique per beacon+ts for dedup), `game_servers` (RCON password stored, never
returned), `modules` (enabled flags), `gpio_pins` (restored on boot),
`scheduled_tasks` + `task_runs`, `automation_rules` (trigger/action JSON,
`hook_token` for webhook rules, `last_state` edge memory),
`sensors` + `sensor_readings`, `status_monitors` + `status_checks`.

Rolling history tables are pruned in code, not by TTL: tracker samples keep the
newest 5000 overall, sensor readings 500 per sensor, status checks 300 per
monitor.

### 4.4 AuthN/AuthZ — `security/`, `permissions.py`

- **Passwords:** argon2 (`security/passwords.py`).
- **Sessions:** opaque `secrets.token_urlsafe(32)` in an `integratedos_session`
  HttpOnly SameSite=Lax cookie; DB stores sha256(token) so sessions are
  server-side revocable. Expired sessions are deleted on resolve; disabled
  users resolve to None.
- **Login** (`modules/auth.py`): in-memory throttle (8 attempts / 5 min per
  `ip:username`), optional TOTP (`{"totp_required": true}` response tells the
  client to prompt for a code), audit + notification on failures. Password
  change / disable / demote revoke the user's sessions.
- **Permissions** are flat strings (catalogue + descriptions in
  `permissions.py:ALL_PERMISSIONS`); a role is a named list of them; `"*"` is
  the admin wildcard. Seeded roles: **Admin** (`*`), **Member**, **Viewer**.
  `role_has(perms, p)` = wildcard or exact match — no hierarchy/globbing.
- **HTTP guard:** `require_permission("x.y")` returns a `Depends` usable either
  as a route dependency (`dependencies=[...]`) or as an annotated parameter
  that yields the `User`. **WebSocket guard:** `ws_current_user(ws, db, perm)`
  authenticates via the same cookie and raises `WebSocketException` (1008).
- **Admin safety rails** (`modules/admin.py`): cannot delete yourself, cannot
  demote/disable/delete the *last* enabled wildcard admin, cannot strip the
  wildcard from the only role that has live admin users, cannot delete a role
  with users.

### 4.5 Module system — `registry.py`, `modstate.py`

Every feature is declared in `registry.py:MODULES` as a `ModuleSpec(key, name,
description, permissions, toggleable, default_enabled)`. The `permissions`
tuple has **OR semantics** (any one grants UI access) and mirrors the SPA nav.
`dashboard` and `admin` are `toggleable=False` so an admin can't lock
themselves out.

Runtime state lives in the `modules` DB table (`modstate.py`):
- `require_module("key")` — router-level dependency that returns **409** when
  the module is disabled (WebSocket endpoints check `is_enabled()` manually and
  close with code **4409**).
- `enabled_map()` is returned by `/api/auth/me`, and the SPA hides disabled
  modules' nav entries.
- Admin toggles via `POST /api/admin/modules/{key}`.

**To add a new module:** add a `ModuleSpec` to `registry.py`; add permission
strings to `permissions.py`; create `modules/<key>.py` with
`router = APIRouter(prefix="/api/<key>", dependencies=[require_module("<key>")])`;
import + include it in `main.py` (both the import block and the
`create_app()` loop, plus lifespan wiring if it has background work); create
`web/src/pages/<Name>.tsx` and add a NAV entry in `web/src/App.tsx`; add tests.

### 4.6 Driver layer — `drivers/`

The hardware/system abstraction. `drivers/__init__.py` provides
`is_raspberry_pi()` (reads `/proc/device-tree/model`) and
`use_mock_drivers()` (mock when `INTEGRATEDOS_MOCK_DRIVERS=true` **or**
not on a Pi). Every driver follows the same pattern:

```
class RealDriver: ...            # shells out / touches hardware
class MockDriver(RealDriver): ...# in-memory state, always "available"
_driver = None
def get_x_driver():              # lazy singleton, picks mock vs real once
```

| Driver | Real implementation | Mock behaviour |
|---|---|---|
| `system.py` | psutil snapshot (CPU/mem/swap/disk/net rates/load/uptime) + `/sys/class/thermal` temp; `top_processes()` | n/a (works everywhere) |
| `systemd.py` | `systemctl show` for status; `sudo -n systemctl start/stop/restart <unit>.service`; `sudo -n journalctl`; `sudo -n systemctl reboot/poweroff` | in-memory unit state table |
| `docker.py` | per-app compose project in `apps_data_dir/<key>`; `compose ps/logs`; `compose_command_for_job()` builds argv for the job runner | in-memory running map |
| `minecraft.py` | renders a compose file per `GameServer` under `apps_data_dir/minecraft/<id>` using `itzg/minecraft-server` (Java, RCON enabled) / `itzg/minecraft-bedrock-server`; console via `docker exec … rcon-cli` (Java) or `send-command` (Bedrock); `destroy()` = `compose down -v` + rmtree. Env values JSON-quoted to be YAML-safe | in-memory running map, canned logs |
| `gpio.py` | libgpiod **v2** (`gpiod` package, "pi" extra); finds the header chip by label (`pinctrl-rp1` on Pi 5, also bcm2711/2835) unless `GPIO_CHIP` set; keeps line requests per line | dict of line values |
| `ble.py` | `bleak` continuous scan (30 s cycles), keeps latest `Observation(mac, name, rssi, last_seen)` per MAC, drops entries >120 s; `rssi_to_distance()` (log-distance path loss, −59 dBm @ 1 m, n=2.2), `proximity_band()` (immediate/near/far), `generate_mac()` (locally-administered) | seeded fake devices + any registered MAC made visible via `mock_set_visible()` (synced from DB by the tracker module) |
| `findmy.py` | `findmy` library (malmeloo/FindMy.py) + anisette server + saved Apple account session file → decrypts location reports for OpenHaystack keys (FindMyFlipper). Defensive lazy imports; raises `FindMyError` with actionable messages | deterministic wandering track per key, timestamps quantised so re-fetch dedup works |
| `restic.py` | builds argv + env (`RESTIC_REPOSITORY`, `RESTIC_PASSWORD_FILE`) for the job runner; parses `restic snapshots --json` | in-memory repo/snapshot store with `mock_init/mock_backup/mock_forget` |
| `network.py` | TunnelDriver: `sudo -n bash /opt/integratedos/deploy/cloudflared-ingress.sh list/add/remove`; TailscaleDriver: `tailscale status --json`, `sudo -n tailscale up/down` (streamed as job — up prints the login URL) | in-memory rules / fake tailnet |
| `sensors.py` | `SENSOR_KINDS` registry (cpu_temp, ds18b20, bme280, dht22, mock) with channels+units; reads `/sys/class/thermal` and 1-Wire `w1_slave`; **bme280/dht22 real reads are not implemented** (return None); `discover()` finds thermal zone + `28-*` 1-Wire ids | smooth sine + jitter traces per channel |

Modules that run docker/restic actions check `isinstance(drv, MockXDriver)`
and, in mock mode, mutate the mock and start an `echo` job so the UI's job
console still gets a stream.

### 4.7 Streaming jobs — `jobs.py`, `jobstream.py`

The shared mechanism for every long-running shell command (update, dev
test/build/push, app/game compose actions, restic, tailscale):

- `jobs.start(label, argv, cwd, kind, env)` → `Job` with a 12-hex id; runs the
  process (`start_new_session=True`, stdout+stderr merged), buffers up to 5000
  lines in a deque, fans lines out to subscriber queues. Retains the 40 most
  recent finished jobs, in memory only (lost on restart).
- `jobs.cancel(id)` SIGTERMs the process group.
- `add_job_ws(router, "/jobs/{job_id}/ws", perm)` mounts a standard WebSocket
  that authenticates, **replays history**, then streams
  `{"type":"line","data":…}` messages and a final
  `{"type":"end","status":…,"exit_code":…}`.
- Each module namespaces its jobs with `kind` ("update", "dev", "apps",
  "games", "vault", "network") and exposes `GET …/jobs` listing snapshots.
- Frontend counterpart: `components/JobConsole.tsx` (give it `jobsBase` +
  `jobId`).

### 4.8 Scheduler — `scheduler.py`

One global `AsyncIOScheduler`. User cron tasks are `ScheduledTask` rows;
`schedule_job(task)` (id `task-<id>`) is called on create/update, and
`start_scheduler()` re-registers everything on boot. `run_task()` executes via
`create_subprocess_shell` with timeout (exit 124 on timeout, 127 on OSError),
records a `TaskRun` (output capped 64 KiB), and fires a `tasks.failed`
notification on nonzero exit. Other features piggyback on the same scheduler:
config backups (`system-backup`), data backups (`data-backup`), automation
schedule rules (`automation-<id>`), Find My polling (`findmy-poll`).

### 4.9 Notifications — `notify.py`

System-wide webhook config in the `settings` table (key `notifications`):
`{enabled, url, format: ntfy|discord|json, events: [...]}`. `notify(event,
msg)` is fire-and-forget (creates a task on the running loop, 5 s timeout,
never raises, no-op outside a loop) and only sends for subscribed events.
`send_direct(title, msg)` bypasses the event filter (used by automation
"notify" actions). Event catalogue in `EVENT_LABELS` — add new events there so
the Admin UI can offer them. Admin endpoints: get/set config + send test.

### 4.10 Audit — `audit.py`

`audit(db, action, detail, user=…, ip=…)` inserts an `audit_log` row (detail
capped at 4000 chars). Every mutating endpoint calls it; the convention for
action names is `<module>.<verb>` (e.g. `files.upload`, `games.create`,
`admin.module_toggle`). Some call sites pass `commit=False` to batch with the
surrounding transaction. Viewable at `GET /api/admin/audit` (filter by action
prefix).

### 4.11 The modules (routers) at a glance

All prefixes are `/api/<name>`; unless noted, module routers carry
`dependencies=[require_module(<key>)]`, mutating endpoints audit, and
permission names are in §4.4's catalogue.

| Module | Highlights |
|---|---|
| **auth** | login/logout/me/change-password/TOTP setup-enable-disable. `/me` returns user + `ALL_PERMISSIONS` + module enabled map. No `require_module` (core). |
| **dashboard** | `/info`, `/stats`, `/processes`, and `WS /api/dashboard/ws` pushing a `system.snapshot()` every 2 s. |
| **files** | Virtual roots `home/` (per-user, auto-created under `files_root/users/<username>`) and `shared/`. `resolve_path()` blocks escapes. list/download/download-zip (zips in a worker thread)/read (text preview ≤512 KiB)/mkdir/upload (streamed, size-capped)/rename/move/delete (refuses roots). |
| **terminal** | `WS /api/terminal/ws`: openpty + user's login shell (`-l`), reads via `loop.add_reader`, JSON messages `{"type":"input"|"resize"}` in, raw text out. SIGHUPs the process group on disconnect. Audits open/close. |
| **ai** | Proxy to Ollama: `/status`, `/models`, `/chat` (streaming **NDJSON** passthrough of Ollama's chat stream), `/models/pull` (streaming), `/models/delete`. Errors are yielded as `{"error": …}` lines inside the stream. |
| **apps** | The Docker app store. Catalogue is **static** in `appcatalog.py` (Home Assistant with host networking for HomeKit/Nest, Mosquitto, Node-RED, Anisette, Pi-hole, Uptime Kuma, ntfy, Gotify, Matrix Conduit) — compose YAML as string constants, optional editable `config_file`, `SEED_FILES` written on install. install/action(up|down|restart|pull)/uninstall run as jobs; logs; config get/set. |
| **dev** | Dev Studio. Everything happens in the **workspace clone** (`dev_workspace`), never the running deployment. setup (clone)/pull/tree/file read+write (path-escape + `.git` protected)/test (pytest in workspace venv)/build (npm)/install-deps/commit (author = web user, `integratedos@localhost`)/push/diff — heavy ops as jobs. `WS /api/dev/terminal/ws?mode=shell|claude` is a PTY in the workspace; `mode=claude` execs `settings.claude_bin`. |
| **power** | reboot/shutdown (`power.use`); systemd service list/action/logs (`services.manage`) gated by `_check_unit()` against `SERVICE_ALLOWLIST` plus a unit-name sanity check. |
| **gpio** | Named pins (BCM lines 0–27) persisted in DB; create claims the line via the driver; set writes outputs; list returns live reads; `restore_pins()` re-applies at boot. Driver failure → 503. |
| **tasks** | CRUD for cron tasks (cron validated with `CronTrigger.from_crontab`), run-now, last-20 runs with output. |
| **network** | Cloudflare tunnel hostname list/add/remove (via the sudo'd ingress script, which also creates the DNS route and restarts cloudflared); Tailscale status/up/down (jobs); Wake-on-LAN host CRUD + wake (crafts the magic packet inline). |
| **tracker** | Two halves. **BLE:** status/scan (nearby devices)/generate-mac/device CRUD/history + `WS /api/tracker/ws` (full device status every 2 s) + `presence_monitor()` loop (samples + arrive/leave notify). **Find My:** beacon CRUD (b64 private key), fetch-now, history (with haversine total distance), `poll_findmy_once` on a schedule. |
| **games** | Minecraft server CRUD (validated editions/types/difficulties/gamemodes; unique name + port; RCON password generated with `secrets`, never serialized), compose re-rendered on update, actions as jobs, logs, console (RCON/send-command; requires running unless mock). |
| **automations** | Rules = trigger (`metric`/`schedule`/`webhook`) + action (`notify`/`run_task`/`service`/`data_backup`), both stored as JSON. Metric rules fire on **edge crossings** only (`last_state`); schedule rules go through APScheduler; webhook rules expose an **unauthenticated** `POST /api/automations/hooks/{token}` where the 24-char token is the secret. `/meta` feeds the UI's dropdowns. `execute_action()` never raises. `/test` fires manually. |
| **sensors** | Sensor CRUD against the driver's `SENSOR_KINDS`, background sampling loop, per-sensor rolling history (500 kept, 120 returned), discover, read-now. |
| **status** | Monitor CRUD (http/tcp/service probes, per-monitor interval ≥15 s), background checker, uptime % over last 100 checks, up/down transition notifications. **Public, unauthenticated:** `GET /api/status/public` (JSON) and `GET /api/status/page` (self-contained dark-theme HTML, auto-refreshing). |
| **vault** | "Data Backups" — restic. Config (repo, paths, cron, keep_last/keep_daily) in the settings table; init/backup/restore/forget as jobs with `RESTIC_*` env; snapshot listing; `run_data_backup()` reused by automations. |
| **backup** | "Backups" — small tar.gz snapshots of DB + `/etc/integratedos/config.env` + each installed app's compose/config into `data_dir/backups/`, with retention, download, and a cron schedule. Names validated against a strict regex before any path use. |
| **update** | Self-update of the deployment: git status/check (fetch + behind count), `/run` executes `sudo -n bash deploy/update.sh` as a job (refuses a second concurrent run), `/restart` runs `settings.restart_command`. |
| **admin** | Users CRUD, roles CRUD (permission validation, last-admin protections), module toggles, notification config, audit log, session list + revoke. Core (not toggleable). |

### 4.12 CLI & misc

- `python -m integratedos` (`cli.py`): `create-admin -u NAME [-p]` (min 8
  chars), `init-db`, `serve`.
- `bootstrap.py`: role seeding, `create_admin_user`, `ensure_dirs`.
- `gitutil.py`: `git()` subprocess helper + `status()` dict (branch, sha,
  dirty, ahead/behind) shared by update + dev.
- `sysconfig.py`: `get_setting`/`set_setting` — JSON values in the `settings`
  table (used for keys `notifications`, `backup`, `datavault`).

## 5. Frontend (`web/`)

- **Entry:** `main.tsx` → `BrowserRouter` → `AuthProvider` → `App`.
- **Auth (`auth.tsx`):** context holding `user`, `modules`, `loading`;
  bootstraps from `GET /api/auth/me`; `login()` handles the two-step TOTP flow
  (returns `"totp"` when a code is needed); any 401 anywhere dispatches a
  window event `integratedos:unauthorized` which clears the user (→ Login page).
- **App.tsx:** the single source of nav truth — a `NAV` array mapping path →
  label/icon → **perm string** (pipe `|` = OR, matching backend module specs) →
  **module key** → page element. Entries are filtered by both the user's
  permissions (`hasPerm`, wildcard-aware) and the module enabled map; routes
  are generated from the same filtered list, unknown paths redirect to the
  first allowed page. Sidebar + main layout, dark theme (`styles.css`).
- **api.ts:** `apiGet/apiPost/apiPatch/apiDelete/apiUpload` (cookie-based,
  same-origin), `ApiError(status, detail)`, `apiStream()` (NDJSON reader used
  by AI chat / model pulls), `wsUrl()` (ws/wss based on page protocol).
- **types.ts:** `UserInfo`, `hasPerm`, `Stats`, `FileEntry`, `fmtBytes`,
  `fmtUptime`.
- **components:** `JobConsole` (job WS streamer with status badge, described in
  §4.7), `Sparkline` (inline SVG history chart used by Sensors/Tracker).
- **pages/**: one per module + `Login` + `Settings` (self-service password/TOTP).
  Terminal pages use `@xterm/xterm` + fit addon over the terminal WebSockets.
- Build: `npm run build` = `tsc -b && vite build` → `web/dist` (gitignored),
  served by FastAPI.

## 6. Deployment (`deploy/`)

- **install.sh** (idempotent, run as root on Raspberry Pi OS Bookworm+):
  installs apt packages (incl. bluez, restic, nodejs), creates the
  `integratedos` system user (home = data dir, real shell for the web
  terminal, added to `gpio`/`bluetooth`/`docker` groups), generates
  `restic.pass`, rsyncs the repo to `/opt/integratedos` (keeping `.git` so
  self-update can pull), builds the venv (`pip install -e ".[pi,findmy]"`) and
  the frontend, writes `/etc/integratedos/config.env` (only if absent),
  installs the sudoers policy + systemd unit, optionally installs Docker /
  Claude Code CLI / Tailscale / Ollama (+ pulls the default model) /
  cloudflared (flags: `--skip-ollama|docker|claude|tailscale`), inits the DB,
  prompts for the first admin if no users exist, starts the service, and
  prints the one-time cloudflared tunnel login steps.
- **update.sh:** what the System Update module streams — `git pull --ff-only`
  in `/opt/integratedos` (or rsync from an external checkout), reinstall deps,
  rebuild frontend, refresh sudoers/unit, `systemctl restart integratedos`.
- **integratedos.service:** uvicorn on 127.0.0.1:8420 as user `integratedos`,
  `EnvironmentFile=-/etc/integratedos/config.env`, restart on failure.
- **sudoers.d-integratedos:** the *complete* list of what the service user may
  run as root: `systemctl start|stop|restart *.service`, `systemctl
  reboot|poweroff`, `journalctl -u *.service -n * --no-pager`, `bash
  /opt/integratedos/deploy/update.sh`, `bash
  /opt/integratedos/deploy/cloudflared-ingress.sh *`, `tailscale up|down`.
  The app additionally enforces the unit allowlist before any systemctl call.
- **cloudflared-ingress.sh:** edits `/etc/cloudflared/config.yml` ingress rules
  via an embedded Python/PyYAML script (list/add/remove; add inserts before the
  catch-all, creates the DNS route, restarts cloudflared).
- **cloudflared-config.example.yml:** tunnel template routing
  `system.calvingunther.com → http://localhost:8420`.

Filesystem map on the Pi: code `/opt/integratedos`, mutable data
`/var/lib/integratedos` (DB, backups, workspace, findmy, restic.pass), user
files `/srv/integratedos/files`, app/game compose projects
`/srv/integratedos/apps`, config `/etc/integratedos/config.env`.

## 7. Development workflow

```bash
# backend (mock drivers auto-activate off-Pi)
cd server
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
INTEGRATEDOS_DATA_DIR=/tmp/ios-data INTEGRATEDOS_FILES_ROOT=/tmp/ios-files \
INTEGRATEDOS_COOKIE_SECURE=false \
  .venv/bin/python -m integratedos create-admin -u admin
INTEGRATEDOS_DATA_DIR=/tmp/ios-data INTEGRATEDOS_FILES_ROOT=/tmp/ios-files \
INTEGRATEDOS_COOKIE_SECURE=false \
  .venv/bin/uvicorn integratedos.main:app --port 8420 --reload

# frontend (proxies /api → :8420)
cd web && npm install && npm run dev

# tests
cd server && .venv/bin/python -m pytest
```

**Tests** (`server/tests/`): `conftest.py` sets all `INTEGRATEDOS_*` env vars
to a temp dir **before importing the app** (import order matters — settings
are read at import time), forces `MOCK_DRIVERS=true` and
`COOKIE_SECURE=false`, seeds admin/member/viewer users, and builds the app
**without lifespan** (no scheduler/loops in tests). Fixtures: `client`,
`admin_client`, `viewer_client`, `member_client` (httpx `ASGITransport`).
Test files map to feature waves: `test_auth`, `test_files`, `test_modules`
(v1), `test_modules_v2` (apps/dev/admin-modules), `test_modules_v3`
(network/backup/notify), `test_tracker`, `test_findmy`, `test_games`,
`test_jklm` (automations/sensors/status/vault), `test_rbac`.
pytest-asyncio is in **auto** mode.

## 8. Conventions checklist (follow these when changing code)

1. **Guard every route** with `require_permission(...)` and every toggleable
   module router with `require_module(...)`; WebSockets use `ws_current_user`
   and manual `is_enabled` checks (close code 4409 when disabled).
2. **Audit every mutation** (`<module>.<verb>` action names, include the
   client IP via `client_ip(request)`).
3. **New hardware/system integration → new driver** with a mock subclass and a
   `get_x_driver()` lazy singleton keyed off `use_mock_drivers()`. Modules must
   stay fully exercisable off-Pi.
4. **Long-running shell work goes through `jobs.start()`** + `add_job_ws`, with
   a module-specific `kind`; the UI uses `JobConsole`.
5. **Never return secrets** (RCON passwords, Find My private keys, full hook
   tokens are write-only).
6. Validate user input with Pydantic `Field` constraints + explicit whitelist
   sets; validate cron strings with `CronTrigger.from_crontab`; validate paths
   with resolve + `is_relative_to` (files, dev) or strict name regexes (backup).
7. Background loops must swallow exceptions (keep running) but re-raise
   `CancelledError`.
8. Persistent per-feature config that isn't worth a table goes in the
   `settings` key/value store via `sysconfig.py`.
9. Frontend: new module page + `NAV` entry (perm string with `|` OR) — nav,
   routing, and permission gating all flow from that one array.

## 9. Gotchas & sharp edges

- **No DB migrations.** `create_all` only. Model column changes silently do
  nothing to existing databases.
- **Single worker assumption.** Login throttle, JobManager, driver singletons,
  BLE observations, and scheduler are process-local.
- **Jobs are ephemeral** — a service restart loses job history (matters for
  the self-update flow: the restart at the end kills its own job stream; the
  UI just sees the socket drop).
- **`COOKIE_SECURE` defaults to `true`** — local HTTP logins fail unless you
  export `INTEGRATEDOS_COOKIE_SECURE=false`.
- **Settings are read at import time** (`config.settings` is a module-level
  singleton). Tests must set env vars before importing anything from the
  package; the same applies to ad-hoc scripts.
- **SQLite naive datetimes**: always be prepared to re-attach
  `timezone.utc` when comparing stored datetimes (see existing helpers).
- **Two git checkouts on the Pi**: `/opt/integratedos` (deployment, updated by
  update.sh) vs `/var/lib/integratedos/workspace` (Dev Studio clone). Dev
  Studio changes only reach the live service after push + System Update.
- **Unauthenticated surfaces** (by design): `/api/health`,
  `/api/status/public`, `/api/status/page`, `/api/automations/hooks/{token}`,
  and the SPA static files. Everything else requires the session cookie.
- **bme280/dht22 real reads are stubs** (return None) — only cpu_temp and
  ds18b20 have real implementations; mocks cover everything.
- **`appcatalog.py` compose templates are static strings**; app config
  ports/passwords (e.g. Pi-hole `WEBPASSWORD=changeme`) are defaults the user
  is expected to edit via the config editor.
- The registry key for Data Backups is **`vault`** (permission
  `datavault.manage`, UI label "Data Backups") while plain "Backups" is
  **`backup`** (`backups.manage`) — easy to confuse.
- Mock BLE/tracker: registered devices are *always* visible in mock mode
  (`_sync_mock_visibility`), so presence is effectively always true off-Pi.
