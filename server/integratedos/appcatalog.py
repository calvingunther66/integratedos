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
)

CATALOG_BY_KEY: dict[str, AppSpec] = {a.key: a for a in CATALOG}

# Seed config files written on install (path relative to project dir -> content).
SEED_FILES: dict[str, dict[str, str]] = {
    "mosquitto": {"config/mosquitto.conf": MOSQUITTO_CONF},
}
