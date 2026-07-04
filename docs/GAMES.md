# Game Servers: host Minecraft (Java and/or Bedrock)

The **Game Servers** module runs Minecraft servers on your Pi in Docker. You
can host a **Java** server, a **Bedrock** server, or several of each at once —
every server is an independent docker-compose project on its own port. Requires
the `games.use` permission to view/console and `games.manage` to create,
start/stop and delete servers.

## How it works

Each server uses the well-established [`itzg`](https://docker-minecraft-server.readthedocs.io/)
Docker images, the de-facto standard for containerised Minecraft:

| Edition | Image | Default port |
|---|---|---|
| **Java** | [`itzg/minecraft-server`](https://github.com/itzg/docker-minecraft-server) | `25565/tcp` |
| **Bedrock** | [`itzg/minecraft-bedrock-server`](https://github.com/itzg/docker-minecraft-bedrock-server) | `19132/udp` |

IntegratedOS renders a `docker-compose.yml` per server under
`apps_data_dir/minecraft/<id>/`, passing your settings (version, memory,
gamemode, difficulty, MOTD, max players) as environment variables. The Minecraft
EULA is accepted automatically (`EULA=TRUE`) — by creating a server you agree to
[Mojang's EULA](https://www.minecraft.net/eula). World data lives in each
project's `./data` volume, so it survives restarts and image updates.

## Create a server

1. **Game Servers → New server**.
2. Pick the **edition** (Java or Bedrock).
   - **Java** lets you also choose a server *type* — `VANILLA`, `PAPER`,
     `FABRIC`, `FORGE`, `SPIGOT`, or `PURPUR` (for plugins/mods) — and a memory
     limit.
   - **Bedrock** is what phones, consoles, and Windows 10/11 "Bedrock" clients
     connect to.
3. Set the **version** (`LATEST` or a pin like `1.20.4`), **port** (blank = the
   edition default), gamemode, difficulty, and max players.
4. **Create**, then hit **Start**. The first start pulls the image and generates
   the world, streamed live in the job output panel — give it a minute.

Run several side by side by giving each a unique **name** and **port** (e.g. a
Java survival world on `25565` and a Bedrock creative world on `19132`).

## Console

Each server card has a **Console**: it shows recent server logs and lets you
send in-game commands. Java uses RCON (`rcon-cli`); Bedrock uses the image's
`send-command`. Try `list`, `say hello`, `op <player>`, `weather clear`, `time
set day`, `difficulty peaceful`. The RCON password is generated per-server,
stored only on the Pi, and never sent to the browser.

## Connecting to your server

Minecraft is a raw TCP (Java) / UDP (Bedrock) protocol, **not** HTTP — so the
Cloudflare Tunnel that serves the web UI does **not** carry game traffic. To let
friends join, expose the game port by one of:

- **Tailscale** (recommended for friends you trust): everyone installs
  Tailscale, then connects to the Pi's Tailscale IP + port. No router changes,
  no public exposure. (Enable the Network module's Tailscale integration.)
- **Router port-forward**: forward the server's TCP (Java) / UDP (Bedrock) port
  to the Pi's LAN IP. This exposes it publicly — set a whitelist/allowlist and
  keep the server updated.
- **Cloudflare Spectrum** (paid) or a `cloudflared` TCP tunnel if you want it
  behind Cloudflare.

On the same LAN you can always connect directly at `‹pi-ip›:‹port›`.

## Requirements & performance on the Pi

- **Docker** — installed by `deploy/install.sh` (the same engine the Apps module
  uses). Off a Pi (dev/testing) a **mock** driver runs so the whole UI works
  without Docker.
- **Memory** — a Pi 5 (16 GB) comfortably runs a couple of small Java servers.
  Vanilla Java wants ~1–2 GB each; Bedrock is lighter. Set the Java memory field
  to fit your player count and leave headroom for the OS and other modules.
- **ARM images** — the `itzg` images are multi-arch and run natively on the Pi's
  ARM64 CPU. `FORGE`/`FABRIC` modded servers work but are heavier than vanilla.
- **Storage** — worlds grow over time; keep them on fast storage (an SSD/NVMe HAT
  is ideal) and use the **Backups** module or `itzg`'s built-in backup options.
