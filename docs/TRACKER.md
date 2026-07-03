# Device Tracker: track a Flipper Zero (or anything BLE) like an AirTag

The **Device Tracker** module turns the Pi's Bluetooth radio into an AirTag-style
presence tracker. Register a device by MAC address and the Pi reports whether
it's in range, its signal strength / approximate distance, and when it was last
seen — with optional notifications when it arrives or leaves. Requires the
`tracker.use` permission.

## How it works

The Pi continuously scans for Bluetooth Low Energy (BLE) advertisements
(via BlueZ + `bleak`). For each registered MAC it tracks the most recent
signal (RSSI), converts that to a rough distance, and marks the device
**present** if it was seen in the last 45 seconds. A background monitor detects
present↔absent transitions and fires `tracker.arrived` / `tracker.left`
notifications (wire up a webhook in Admin → Notifications).

> Single-radio tracking gives **proximity**, not GPS coordinates: "immediate /
> near / far" relative to the Pi and "last seen 3m ago", the same signal an
> AirTag uses when your phone is nearby. For true location you'd need multiple
> scanners (planned: multi-Pi trilateration).

## Generate a MAC and track your Flipper Zero

1. **Device Tracker → Track a device**.
2. Click **Generate** to create a random, locally-administered MAC — or click a
   device in the **Nearby Bluetooth devices** list to auto-fill its MAC.
3. Name it, pick **Flipper Zero** as the type, choose arrive/leave
   notifications, and **Track**.

The card then shows live status: a green/grey presence dot, proximity band,
distance estimate, a 4-bar signal meter, and last-seen time — updating over a
WebSocket every couple of seconds.

### About the Flipper Zero's BLE address

The Flipper Zero advertises over BLE while its Bluetooth is on (Settings →
Bluetooth). Two ways to get its MAC into the tracker:

- **Easiest:** turn on the Flipper's Bluetooth, open **Track a device**, hit
  **Rescan**, and pick it from the nearby list (look for a "Flipper" name).
- **Generate + set:** generate a MAC here and set a matching BLE identity on the
  Flipper. Stock firmware doesn't expose MAC editing, but custom firmware
  (e.g. Unleashed/RogueMaster) lets you set the BLE device name/identity; match
  that to what you registered.

The **Generate** button produces a valid locally-administered unicast MAC
(the `x2/x6/xA/xE` first-octet form), which is the correct shape for a
software-assigned Bluetooth address.

## Requirements on the Pi

- A working Bluetooth adapter (the Pi 5 has one built in). `deploy/install.sh`
  installs `bluez`, enables the `bluetooth` service, and adds the service user
  to the `bluetooth` group.
- BLE range is typically ~10–30 m indoors; walls attenuate signal, which the
  distance estimate reflects.

Off a Pi (dev/testing) the tracker uses a **mock scanner** that synthesises a
few nearby devices and treats any registered MAC as present, so the whole UI
works without hardware.

## Live history

The tracker samples every registered device's presence and signal every ~10s
and keeps a rolling history. Each device card shows a **history strip** (green
bars = in range, taller = stronger signal; grey = out of range), and
`GET /api/tracker/devices/{id}/history` returns the raw samples.

---

# Find My (location history over Apple's network)

Local BLE tracking only tells you a device's *proximity to the Pi*. To get real
**map location history** for a Flipper Zero anywhere in the world, IntegratedOS
integrates the well-established **OpenHaystack / Find My** workflow: your Flipper
broadcasts an Apple Find My beacon, nearby iPhones relay its encrypted location
to Apple, and the Pi periodically fetches and decrypts those reports.

This is the **Find My** tab on the Device Tracker page.

## The pieces (and the repos)

| Piece | What it does | Project |
|---|---|---|
| **FindMyFlipper** | Flipper app that broadcasts an OpenHaystack/Find My beacon and generates the key pair | [MatthewKuKanich/FindMyFlipper](https://github.com/MatthewKuKanich/FindMyFlipper) |
| **Momentum firmware** | Runs the FindMyFlipper beacon automatically at boot; lets you set the broadcast MAC/payload | [momentum-fw.dev](https://momentum-fw.dev/) |
| **Anisette server** | Provides Apple attestation headers so a non-Apple device can query Find My | `dadoum/anisette-v3-server` (in the app catalog) |
| **FindMy.py** | Python library that logs into Apple and decrypts location reports | [malmeloo/FindMy.py](https://github.com/malmeloo/FindMy.py) |

IntegratedOS wires these together: it installs `findmy`, adds Anisette to the
one-click app catalog, stores your beacons + location history, polls every
`INTEGRATEDOS_FINDMY_POLL_MINUTES` (default 15), and draws the track on a map.

## Setup

1. **Anisette** — Smart Home & Apps → install **Anisette Server** (runs on
   `:6969`, the default `INTEGRATEDOS_FINDMY_ANISETTE_URL`).
2. **Flipper (Momentum)** — install FindMyFlipper (it's bundled/available on
   Momentum). Generate an **OpenHaystack key pair** in the app and enable the
   beacon; on Momentum it broadcasts automatically at boot. Export/note the
   **private key (base64)** — that's what decrypts your reports.
3. **Apple account session** — FindMy.py needs a logged-in Apple account to
   query the network. Generate the session file **once** (Apple ID + 2FA) using
   FindMy.py's login helper or the macless-haystack setup, and place it at
   `INTEGRATEDOS_FINDMY_ACCOUNT_FILE` (default
   `/var/lib/integratedos/findmy/account.json`). Use a secondary Apple ID if you
   prefer.
4. **Add the beacon** — Device Tracker → Find My → **Add beacon**, paste the
   private key, and **Fetch now**. The first Apple report can take up to ~30
   minutes after the Flipper starts broadcasting; after that the Pi polls
   automatically and builds a location history you can see as a track + timeline
   (with "open in map" links).

### Notes

- The private key is stored server-side and **never returned to the browser**.
- The location report shows latitude/longitude/accuracy/time exactly as Apple's
  network provides — accuracy depends on how many iPhones have seen your Flipper.
- Off-device (dev) a **mock** generates a wandering track so the map, timeline,
  polling, and dedup all work without Apple credentials.
- Because it uses your Apple account, treat the account session file as a
  secret; the `tracker.use` permission gates all of this.
