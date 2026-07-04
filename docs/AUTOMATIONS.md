# Automations: event → action rules (J)

The **Automations** module is the glue between everything else. A rule pairs a
**trigger** with an **action**; when the trigger fires, the action runs. Requires
the `automations.manage` permission.

## Triggers

| Trigger | Fires when | Config |
|---|---|---|
| **metric** | a live system metric crosses a threshold | metric (`cpu`/`memory`/`disk`/`temp`), op (`>`/`<`), threshold |
| **schedule** | a cron expression matches | standard 5-field cron |
| **webhook** | a secret inbound URL is called | (a token is generated on save) |

Metric rules are evaluated on a background loop (every
`INTEGRATEDOS_AUTOMATION_POLL_SECONDS`, default 20s) and fire on the **crossing**
— the moment the value goes over/under — not on every tick, so you get one alert
per event, not a storm. Schedule rules run through the same APScheduler used by
Scheduled Tasks and Backups.

## Actions

| Action | Does |
|---|---|
| **notify** | send the configured webhook notification (ntfy / Discord / JSON) with your message |
| **run_task** | run one of your Scheduled Tasks immediately |
| **service** | start / stop / restart an allowlisted systemd service |
| **data_backup** | kick a restic data backup (see docs/DATA_BACKUPS.md) |

The classic recipe — *"if disk > 90% then notify"* — is a metric trigger on
`disk > 90` with a notify action. Pair a second rule (`disk > 95` → data_backup)
to snapshot before you run out of room.

## Inbound webhooks

A **webhook** rule gets a secret URL like
`/api/automations/hooks/<token>`. Anything that can make an HTTP request can
fire it — a shell script, another app, an IFTTT/Node-RED flow:

```bash
curl -X POST https://system.calvingunther.com/api/automations/hooks/<token>
```

The token in the URL is the secret; the endpoint needs no login. Disable the
rule (or the whole Automations module) to turn the hook off.

## Notes

- The **notify** action always sends (if a notification webhook is configured),
  regardless of the per-event subscription list under Admin → Notifications — the
  whole point of the rule is to send.
- **service** actions honor the same `INTEGRATEDOS_SERVICE_ALLOWLIST` as the
  Power & Services module; a unit outside the allowlist is rejected at save time.
- **Test** on a rule runs its action once immediately, so you can confirm the
  wiring without waiting for the trigger.
