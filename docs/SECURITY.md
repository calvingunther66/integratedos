# Security notes

## Model

- The app is reachable **only** via the Cloudflare Tunnel
  (`https://system.calvingunther.com`); it binds to `127.0.0.1:8420`.
- Every API route requires an authenticated session; every module route
  additionally requires a specific permission (see catalogue below). WebSocket
  endpoints authenticate the session cookie during the handshake and enforce
  the same permissions.
- Sessions are opaque random tokens stored **hashed** (SHA-256) server-side,
  revocable individually (Admin → Sessions) and expired automatically.
  Cookies are `HttpOnly`, `Secure`, `SameSite=Lax`.
- Passwords are hashed with **argon2id**. Logins are throttled (8 attempts /
  5 min per IP+username). Optional **TOTP 2FA** per user.
- Sensitive actions (logins, terminal sessions, power/service actions, file
  deletions, GPIO writes, task changes, admin changes) are written to the
  audit log with username and originating IP (`CF-Connecting-IP`).

## What each permission really grants

Treat the starred rows as admin-equivalent — a user with any of them can
likely take over the device:

| Permission | Effective power |
|---|---|
| `dashboard.view` | Read-only system metrics |
| `files.read` | Read own files + the shared folder |
| `files.write` | Modify own files + the shared folder |
| `ai.use` | Chat with local models |
| `ai.manage` | Download/delete models (disk + bandwidth) |
| `terminal.use` ★ | **Arbitrary shell** as the service user |
| `tasks.manage` ★ | **Arbitrary commands** on a schedule as the service user |
| `dev.use` ★ | **Edit code + arbitrary shell/Claude Code** in the workspace, push to git |
| `apps.use` | View self-hosted apps and smart-home status |
| `apps.manage` ★ | Install/run Docker apps → effectively root via the Docker socket |
| `system.update` ★ | Pull + run the update script as root and restart the service |
| `network.manage` | Edit tunnel hostnames (public exposure), control Tailscale, send WOL packets |
| `backups.manage` | Create/download/delete backups (the DB dump contains password hashes) |
| `power.use` | Reboot / shutdown |
| `services.manage` | Start/stop allowlisted systemd units, read their logs |
| `gpio.use` | Drive physical pins (relays etc.) |
| `admin.users` ★ | Create users/roles → can grant themselves anything |
| `admin.modules` | Enable/disable feature modules for everyone |
| `admin.audit` | Read audit log, revoke sessions |

## OS-level containment

- The service runs as the unprivileged `integratedos` user.
- Root access is limited to the sudoers grants in
  `deploy/sudoers.d-integratedos`: `systemctl start/stop/restart *.service`,
  `reboot`, `poweroff`, and `journalctl -u`. The app further restricts service
  control to `INTEGRATEDOS_SERVICE_ALLOWLIST`.
- The web terminal, scheduled tasks, and Dev Studio execute as the service
  user — they are intentionally powerful; grant `terminal.use` / `tasks.manage`
  / `dev.use` only to people you'd hand SSH access to.
- `apps.manage` uses the Docker socket (the service user is in the `docker`
  group). Membership in `docker` is root-equivalent by design — treat
  `apps.manage` as an admin-level grant.
- `system.update` runs `deploy/update.sh` via a single, specific sudoers grant
  (not general sudo) and restarts only the `integratedos` unit. Dev Studio
  works in a **separate** workspace clone so in-progress edits never touch the
  live service until an explicit update.
- `network.manage` can publish local services to the public internet via new
  tunnel hostnames — treat it as a sensitive grant and consider Cloudflare
  Access on anything exposed. Tailscale `up`/`down` and the WOL/ingress scripts
  are gated by specific sudoers entries, not general sudo.
- Backup archives contain the SQLite database, which includes **argon2 password
  hashes and TOTP secrets**. Store downloaded backups securely; the backups
  directory lives under the service data dir and downloads require
  `backups.manage`.
- File storage is sandboxed: every path is resolved and verified to stay under
  `INTEGRATEDOS_FILES_ROOT` (symlink escapes are neutralised by resolution),
  and per-user directories are separate from `shared/`.

## Recommendations

1. Enable **2FA** for every account with a ★ permission.
2. Keep the tunnel as the only entry; don't port-forward 8420.
3. Consider Cloudflare **Access** in front of the hostname for defense in depth.
4. Back up `/var/lib/integratedos/integratedos.db` — it contains the user table
   and audit history.
5. Review Admin → Audit log occasionally; failed logins appear as
   `auth.login_failed`.
