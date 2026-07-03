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
