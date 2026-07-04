# Sensors: I²C / 1-Wire / SoC dashboards (K)

The **Sensors** module samples hardware sensors on a background loop and keeps a
rolling history you can chart. Requires `sensors.use` to view and
`sensors.manage` to add/remove sensors.

## Supported sensor kinds

| Kind | Bus | Channels | Notes |
|---|---|---|---|
| **cpu_temp** | — | temperature | The Pi's SoC thermal zone; always available. |
| **ds18b20** | 1-Wire | temperature | The classic waterproof temperature probe. Needs the 1-Wire overlay. |
| **bme280** | I²C | temperature, humidity, pressure | One sensor per channel; add three to see all three. |
| **dht22** | GPIO | temperature, humidity | |
| **mock** | — | value | Synthetic trace for testing. |

Each **channel** is its own sensor row (a BME280 → add temperature, humidity, and
pressure separately). The **Add sensor** dialog runs a **discovery** scan first
and offers any detected 1-Wire devices and the SoC sensor as one-click presets.

## Enabling the buses on the Pi

- **1-Wire (DS18B20)**: enable the overlay in `/boot/firmware/config.txt`:
  ```
  dtoverlay=w1-gpio
  ```
  Reboot, then your probes appear under `/sys/bus/w1/devices/28-*` and in the
  discovery scan.
- **I²C (BME280 etc.)**: enable I²C with `sudo raspi-config` (Interface Options →
  I²C) or `dtparam=i2c_arm=on`. Wire SDA/SCL, then the chip answers at its
  address (commonly `0x76`/`0x77`).

## How sampling works

Every `INTEGRATEDOS_SENSOR_POLL_SECONDS` (default 30s) the Pi reads each enabled
sensor, stores a reading, and updates the card's current value + history
sparkline. **Read now** takes an immediate sample. History is capped per sensor;
`GET /api/sensors/{id}/history` returns the raw points.

Off a Pi (dev/testing) a **mock** driver produces smooth synthetic traces for
every channel, so the dashboard, history, add/remove, and discovery all work
without hardware.
