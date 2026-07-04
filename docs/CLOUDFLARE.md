# Cloudflare Tunnel: system.calvingunther.com → the Pi

The app listens only on `127.0.0.1:8420`; the tunnel is the sole way in from
the internet, so the Pi needs **no open inbound ports** and TLS is terminated
by Cloudflare.

`cloudflared` is installed by `deploy/install.sh`. The rest is a one-time
setup (run on the Pi):

## 1. Authenticate

```bash
sudo cloudflared tunnel login
```

Opens a browser URL — pick the **calvingunther.com** zone. This stores a
certificate under `/root/.cloudflared/`.

## 2. Create the tunnel and DNS route

```bash
sudo cloudflared tunnel create integratedos
# → prints a tunnel UUID and writes /root/.cloudflared/<UUID>.json

sudo cloudflared tunnel route dns integratedos system.calvingunther.com
# → creates the CNAME in Cloudflare DNS automatically
```

## 3. Configure ingress

```bash
sudo mkdir -p /etc/cloudflared
sudo cp /opt/integratedos/deploy/cloudflared-config.example.yml /etc/cloudflared/config.yml
sudo nano /etc/cloudflared/config.yml   # replace TUNNEL_ID with the UUID (2 places)
```

## 4. Run as a service

```bash
sudo cloudflared service install
sudo systemctl enable --now cloudflared
sudo systemctl status cloudflared
```

Open **https://system.calvingunther.com** — you should see the IntegratedOS
login screen.

## Notes

- The app reads the visitor's real IP from the `CF-Connecting-IP` header for
  its audit log.
- Login cookies are `Secure`; they require the HTTPS hostname (they will not
  work over plain `http://<pi-ip>:8420` — use `INTEGRATEDOS_COOKIE_SECURE=false`
  temporarily if you need LAN access without the tunnel).
- Optional hardening: put Cloudflare **Access** (Zero Trust) in front of the
  hostname for an extra identity check before the app's own login.
- WebSockets (terminal, live dashboard) work through the tunnel out of the box.
