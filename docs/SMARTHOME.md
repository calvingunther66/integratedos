# Smart Home: bridge Google Nest to Apple HomeKit

IntegratedOS hosts smart-home software in Docker and manages it from the
**Smart Home & Apps** page. The hub is **Home Assistant**, which speaks to both
the Google (Nest) ecosystem and Apple HomeKit — so you can expose Google Nest
cameras, thermostats, doorbells and sensors to Apple Home and control them
natively from iPhone/iPad/Mac and Siri.

> Home Assistant runs with **host networking** (set in its compose file) because
> HomeKit and mDNS/Bonjour discovery require the container to share the host's
> network. This is configured for you on install.

## 1. Install Home Assistant

Smart Home & Apps → **Home Assistant** → **Install**. The install job streams
live; when it finishes, the card shows "running" and a link to `:8123`.

Open `http://<pi-ip>:8123` (or expose it through a second Cloudflare Tunnel
hostname) and complete the initial Home Assistant onboarding — create the owner
account and name your home.

## 2. Connect Google Nest (the "Google" side)

The Nest integration uses Google's Smart Device Management (SDM) API. One-time
Google setup (Home Assistant walks you through it too):

1. In the **Google Cloud Console**, create a project and enable the
   **Smart Device Management API**.
2. Register for the **Device Access** program
   (https://developers.google.com/nest/device-access) — there's a one-time
   US$5 fee — and create a project to get a **Project ID**.
3. Create **OAuth client credentials** (Web application) and add the Home
   Assistant redirect URL.
4. In Home Assistant: **Settings → Devices & Services → Add Integration →
   Google Nest**, and paste the Project ID + OAuth client ID/secret.
5. Authorize with your Google account; your Nest cameras, doorbell, thermostat,
   and sensors appear as Home Assistant entities.

You can edit Home Assistant's `configuration.yaml` directly from the app card's
**Config** button if you prefer YAML setup.

## 3. Expose everything to Apple HomeKit (the "Apple" side)

1. In Home Assistant: **Settings → Devices & Services → Add Integration →
   HomeKit Bridge**.
2. Choose which entities to include — select your Nest cameras and devices (and
   anything else Home Assistant manages).
3. Home Assistant shows a **HomeKit pairing QR code / setup code**.
4. On your iPhone: **Home app → Add Accessory → scan the code**. The bridge and
   all selected devices are added to Apple Home.

Now your Google Nest camera shows up as a native HomeKit camera: live view in
the Home app, notifications, and "Hey Siri, show me the front door." Because the
bridge is generic, the same flow exposes Zigbee/Z-Wave/MQTT devices, Node-RED
automations, and anything else Home Assistant controls.

### Notes & limitations

- HomeKit Secure Video for Nest cameras works through Home Assistant's camera
  proxy; performance depends on the Pi and your network.
- Both the Nest integration and the HomeKit Bridge need the container on the
  host network — already configured. Keep the Pi and your Apple devices on the
  same LAN for pairing.
- Companion services in the catalog help here: **Mosquitto** (MQTT broker for
  Zigbee/Z-Wave gateways and many DIY sensors) and **Node-RED** (visual
  automations). Install them the same one-click way.

## Managing apps

Each app card supports Start / Stop / Restart, live **Logs**, and (where
applicable) an editable **Config** file. Under the hood each app is an isolated
`docker compose` project in `INTEGRATEDOS_APPS_DATA_DIR`
(`/srv/integratedos/apps/<app>`), so you can also manage them from the Terminal
with `docker compose` if you want.
