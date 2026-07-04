# Status Page: uptime monitors + a public page (L)

The **Status Page** module checks that your services are up and publishes a
read-only status page anyone can view without logging in. Requires the
`status.manage` permission to configure monitors.

## Monitor kinds

| Kind | Target | "Up" means |
|---|---|---|
| **http** | a URL (`https://example.com`) | responds with HTTP < 400 |
| **tcp** | `host:port` | the TCP port accepts a connection |
| **service** | a systemd unit name | the unit's `ActiveState` is `active` |

Each monitor is checked on its own interval (15–3600s) on a background loop, and
a rolling history feeds the **uptime %**. **Check** runs an immediate probe. When
a monitor transitions up→down or down→up, a `status.down` / `status.up`
notification fires (wire a webhook under Admin → Notifications).

## The public status page

Monitors flagged **public** appear on a login-free page:

- **HTML page**: `https://system.calvingunther.com/api/status/page` — a clean,
  auto-refreshing page showing each public monitor's state and uptime, plus an
  overall banner (operational / degraded / down). Link customers or housemates
  straight to it.
- **JSON**: `GET /api/status/public` — the same data for programmatic use.

Because these two endpoints are intentionally unauthenticated, only monitors you
explicitly mark **public** are exposed — internal monitors stay private to the
dashboard. To publish the page at its own hostname, add a Cloudflare Tunnel
route (Network module) pointing a subdomain at `…/api/status/page`.

## Notes

- Uptime % is computed over the most recent checks per monitor, so it warms up
  as history accumulates.
- Disabling the whole Status module (Admin → Modules) also takes the public page
  offline (it returns 409).
