"""Catalog of one-click self-hosted apps (docker-compose templates).

Home Assistant is the smart-home hub: it natively supports both the Google
(Nest) ecosystem and Apple HomeKit, so exposing Google Nest cameras/devices to
Apple devices is done by running Home Assistant with the Nest integration and
the HomeKit Bridge enabled — see docs/SMARTHOME.md. It runs with host
networking because HomeKit and mDNS discovery require it.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AppSpec:
    key: str
    name: str
    category: str
    description: str
    default_port: int | None
    compose: str
    # Optional editable text config (path relative to the project dir).
    config_file: str | None = None
    docs: str = ""


HOME_ASSISTANT_COMPOSE = """\
services:
  homeassistant:
    image: ghcr.io/home-assistant/home-assistant:stable
    container_name: integratedos-homeassistant
    # Host networking is required for HomeKit and mDNS/Nest discovery.
    network_mode: host
    privileged: true
    volumes:
      - ./config:/config
      - /run/dbus:/run/dbus:ro
    environment:
      - TZ=Etc/UTC
    restart: unless-stopped
"""

PIHOLE_COMPOSE = """\
services:
  pihole:
    image: pihole/pihole:latest
    container_name: integratedos-pihole
    ports:
      - "8453:80/tcp"
      - "5353:53/tcp"
      - "5353:53/udp"
    environment:
      - TZ=Etc/UTC
      - WEBPASSWORD=changeme
    volumes:
      - ./etc-pihole:/etc/pihole
      - ./etc-dnsmasq.d:/etc/dnsmasq.d
    restart: unless-stopped
"""

UPTIME_KUMA_COMPOSE = """\
services:
  uptime-kuma:
    image: louislam/uptime-kuma:1
    container_name: integratedos-uptime-kuma
    ports:
      - "3001:3001"
    volumes:
      - ./data:/app/data
    restart: unless-stopped
"""

MOSQUITTO_COMPOSE = """\
services:
  mosquitto:
    image: eclipse-mosquitto:2
    container_name: integratedos-mosquitto
    ports:
      - "1883:1883"
    volumes:
      - ./config:/mosquitto/config
      - ./data:/mosquitto/data
    restart: unless-stopped
"""

NODE_RED_COMPOSE = """\
services:
  node-red:
    image: nodered/node-red:latest
    container_name: integratedos-node-red
    ports:
      - "1880:1880"
    volumes:
      - ./data:/data
    restart: unless-stopped
"""

ANISETTE_COMPOSE = """\
services:
  anisette:
    image: dadoum/anisette-v3-server:latest
    container_name: integratedos-anisette
    ports:
      - "6969:6969"
    volumes:
      - ./data:/home/Alcoholic/.config/anisette-v3/lib/
    restart: unless-stopped
"""

NTFY_COMPOSE = """\
services:
  ntfy:
    image: binwiederhier/ntfy:latest
    container_name: integratedos-ntfy
    command: serve
    environment:
      - NTFY_BASE_URL=http://localhost:2586
      - NTFY_LISTEN_HTTP=:2586
    ports:
      - "2586:2586"
    volumes:
      - ./cache:/var/cache/ntfy
      - ./etc:/etc/ntfy
    restart: unless-stopped
"""

GOTIFY_COMPOSE = """\
services:
  gotify:
    image: gotify/server:latest
    container_name: integratedos-gotify
    ports:
      - "2587:80"
    environment:
      - GOTIFY_DEFAULTUSER_PASS=changeme
    volumes:
      - ./data:/app/data
    restart: unless-stopped
"""

CONDUIT_COMPOSE = """\
services:
  conduit:
    image: matrixconduit/matrix-conduit:latest
    container_name: integratedos-conduit
    ports:
      - "6167:6167"
    environment:
      - CONDUIT_SERVER_NAME=matrix.localhost
      - CONDUIT_DATABASE_BACKEND=rocksdb
      - CONDUIT_DATABASE_PATH=/var/lib/matrix-conduit/
      - CONDUIT_PORT=6167
      - CONDUIT_ALLOW_REGISTRATION=true
      - CONDUIT_MAX_REQUEST_SIZE=20000000
    volumes:
      - ./data:/var/lib/matrix-conduit/
    restart: unless-stopped
"""

MOSQUITTO_CONF = """\
listener 1883
allow_anonymous true
persistence true
persistence_location /mosquitto/data/
"""

CATALOG: tuple[AppSpec, ...] = (
    AppSpec(
        key="homeassistant",
        name="Home Assistant",
        category="Smart Home",
        description=(
            "Open-source smart-home hub. Bridges ecosystems: use the Google Nest "
            "integration and the HomeKit Bridge to expose Nest cameras and devices "
            "to Apple Home natively."
        ),
        default_port=8123,
        compose=HOME_ASSISTANT_COMPOSE,
        config_file="config/configuration.yaml",
        docs="docs/SMARTHOME.md",
    ),
    AppSpec(
        key="mosquitto",
        name="Mosquitto MQTT",
        category="Smart Home",
        description="Lightweight MQTT broker for IoT devices and Home Assistant.",
        default_port=1883,
        compose=MOSQUITTO_COMPOSE,
        config_file="config/mosquitto.conf",
    ),
    AppSpec(
        key="node-red",
        name="Node-RED",
        category="Smart Home",
        description="Flow-based automation and wiring for smart-home devices.",
        default_port=1880,
        compose=NODE_RED_COMPOSE,
    ),
    AppSpec(
        key="anisette",
        name="Anisette Server",
        category="Smart Home",
        description="Apple attestation server used by the Device Tracker's Find My integration (locate a Flipper Zero via Apple's network).",
        default_port=6969,
        compose=ANISETTE_COMPOSE,
        docs="docs/TRACKER.md",
    ),
    AppSpec(
        key="pihole",
        name="Pi-hole",
        category="Network",
        description="Network-wide ad blocking and local DNS.",
        default_port=8453,
        compose=PIHOLE_COMPOSE,
    ),
    AppSpec(
        key="uptime-kuma",
        name="Uptime Kuma",
        category="Monitoring",
        description="Self-hosted uptime monitor with status pages.",
        default_port=3001,
        compose=UPTIME_KUMA_COMPOSE,
    ),
    AppSpec(
        key="ntfy",
        name="ntfy",
        category="Communication",
        description="Self-hosted push notifications over pub/sub topics — point IntegratedOS notifications at your own server.",
        default_port=2586,
        compose=NTFY_COMPOSE,
    ),
    AppSpec(
        key="gotify",
        name="Gotify",
        category="Communication",
        description="Self-hosted push notification server with a web UI and mobile apps.",
        default_port=2587,
        compose=GOTIFY_COMPOSE,
    ),
    AppSpec(
        key="conduit",
        name="Matrix (Conduit)",
        category="Communication",
        description="Lightweight single-binary Matrix homeserver — run your own chat that federates with the Matrix network.",
        default_port=6167,
        compose=CONDUIT_COMPOSE,
    ),
)

CATALOG_BY_KEY: dict[str, AppSpec] = {a.key: a for a in CATALOG}

# Seed config files written on install (path relative to project dir -> content).
SEED_FILES: dict[str, dict[str, str]] = {
    "mosquitto": {"config/mosquitto.conf": MOSQUITTO_CONF},
}
