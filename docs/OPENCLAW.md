# OpenClaw — a personal AI assistant on your own hardware

[OpenClaw](https://openclaw.ai) is a self-hosted AI assistant gateway: it
connects chat channels you already use (WhatsApp, Telegram, Discord, Signal,
iMessage, …) to an AI model, with memory, scheduled tasks and tool use. The
OpenClaw module lets you install it on the Pi with one click and run it
**entirely on-device** against Ollama — no cloud API key, no data leaving the
box.

The module is designed to be *dormant until needed*: installing IntegratedOS
does **not** install OpenClaw, and installing OpenClaw does **not** start it.
That makes it ideal to set up now and switch on later — for example once an
AI accelerator (like the Raspberry Pi AI HAT+) or a beefier model is in
place.

## How it fits together

```
WhatsApp / Telegram / …  ⇄  openclaw.service (gateway, 127.0.0.1:18789)
                                   │
                                   ▼
                        Ollama (127.0.0.1:11434)
                        on-device model, e.g. llama3.1:8b
```

- `deploy/openclaw-setup.sh` (sudo-gated, streamed to the UI as a job)
  installs Node 22+ (from NodeSource if the distro Node is older), the
  `openclaw` npm package, and writes `/etc/systemd/system/openclaw.service`.
- The service runs as the `integratedos` user with
  `HOME=/var/lib/integratedos`, so OpenClaw's config and state live at
  `/var/lib/integratedos/.openclaw/` — which is why the web UI can read and
  edit `openclaw.json` directly, and why the Data Backups module can snapshot
  it.
- The unit sets `OLLAMA_API_KEY=ollama-local` (any non-empty value unlocks
  the local Ollama provider) and is created **stopped and disabled**.

## Setting it up

1. **Install** — OpenClaw page → *Install OpenClaw*. Watch the streamed log;
   this is safe to do today even if you won't run it for months.
2. **Pick a model** — pull one from the AI Chat page first if needed. The
   picker lists whatever Ollama has. Until faster hardware is fitted, prefer
   a small model (`llama3.2:3b`, `qwen3:4b`); with an accelerator or more
   headroom, `llama3.1:8b` and up become comfortable.
3. **Generate config** — writes `openclaw.json` wired to Ollama and sets
   `ollama/<model>` as the default agent model. An existing config is backed
   up to `openclaw.json.bak`. You can hand-edit the JSON in the same card
   (strict JSON here; restart the service to apply changes).

   > The generated provider uses Ollama's **native API URL** (no `/v1`
   > suffix) on purpose — OpenClaw's docs warn that the OpenAI-compatible
   > `/v1` endpoint breaks tool calling.

4. **Start** — *Start* runs it now; *Start on boot* enables the unit for
   after reboots. Leave both off until you actually want it running.

## Talking to it

- **Control UI / dashboard** — the gateway listens on
  `127.0.0.1:18789`. Reach it privately over Tailscale (Network page), or
  publish it at a hostname via *Network → Cloudflare Tunnel hostnames*
  (port `18789`). If you expose it publicly, set a gateway auth token in the
  config first.
- **Chat channels** — channel logins are interactive (QR codes, pairing
  codes), so run them from the Terminal page as the service user, e.g.:

  ```bash
  openclaw channels login whatsapp
  ```

  See [docs.openclaw.ai](https://docs.openclaw.ai) for per-channel setup and
  DM allowlist/pairing options — keep those restrictive.

## Day-2 operations

| Task | Where |
|---|---|
| Update OpenClaw | OpenClaw page → *Update* (restarts the service if it was running) |
| Start/stop/restart, logs | OpenClaw page, or Power & Services (`openclaw` is allowlisted) |
| Edit config | OpenClaw page → Model & config card |
| Uninstall | OpenClaw page → *Uninstall* — removes the package and unit, **keeps** `~/.openclaw` |

## Permissions

- `openclaw.use` — view status and logs
- `openclaw.manage` — install/update/uninstall, edit config, control the service

## Settings

Environment variables (in `/etc/integratedos/config.env`):

| Variable | Default | Meaning |
|---|---|---|
| `INTEGRATEDOS_OPENCLAW_GATEWAY_PORT` | `18789` | Gateway port baked into the unit and generated config |
| `INTEGRATEDOS_OPENCLAW_BIN` | `openclaw` | CLI binary name/path |
| `INTEGRATEDOS_OPENCLAW_DIR` | `<data_dir>/.openclaw` | Where `openclaw.json` is read/written |

If you installed IntegratedOS before this module existed, re-run
`sudo bash deploy/update.sh` once so the updated sudoers policy (which lets
the web UI run `openclaw-setup.sh`) is installed.
