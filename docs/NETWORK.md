# Network: hostnames, VPN, and Wake-on-LAN

The **Network** page has three tools for reaching your Pi and your other
machines. All require the `network.manage` permission.

## Cloudflare Tunnel hostnames

Publish any local service at its own public HTTPS hostname on your domain,
reusing the tunnel that already serves `system.calvingunther.com` — no extra
ports, TLS handled by Cloudflare.

Typical use: expose Home Assistant. Install it from Smart Home & Apps, then on
the Network page add `home.calvingunther.com → 8123`. IntegratedOS edits the
tunnel's ingress, creates the DNS CNAME, and restarts `cloudflared`. Within a
few seconds `https://home.calvingunther.com` reaches Home Assistant.

Under the hood this calls `deploy/cloudflared-ingress.sh` through a narrow
sudoers grant; it edits `/etc/cloudflared/config.yml` (inserting rules before
the catch-all) and runs `cloudflared tunnel route dns`. The base
`system.calvingunther.com` rule is protected from removal in the UI.

> Requires the tunnel to be set up first (docs/CLOUDFLARE.md). Consider putting
> Cloudflare **Access** in front of sensitive hostnames.

## Tailscale VPN

For things you don't want on the public internet — SSH, a database UI, a
staging server — Tailscale gives you a private encrypted network between your
own devices. **Connect** runs `tailscale up` as a streamed job; the first time,
it prints a login URL — open it to authorize the Pi on your tailnet. Once up,
the page shows the Pi's Tailscale IP and your other online devices.

Installed by `deploy/install.sh` (skip with `--skip-tailscale`). The service
user can read status directly; `up`/`down` are sudo-gated.

## Wake-on-LAN

Register a machine by name + MAC address; **Wake** has the Pi broadcast a
magic packet on your LAN to power it on. Combined with Tailscale or a tunnel
hostname, you can wake your desktop from anywhere, then RDP/SSH in.

Requirements on the target machine:
- Enable "Wake on LAN" / "Power on by PCI-E" in its BIOS/UEFI.
- Enable WoL on its OS network adapter.
- The Pi and the target must share a broadcast domain (same LAN/VLAN); set the
  broadcast address per-host if you've subnetted (default `255.255.255.255`).

Magic packets are sent from the app process itself (UDP port 9), so no extra
privileges are needed.
