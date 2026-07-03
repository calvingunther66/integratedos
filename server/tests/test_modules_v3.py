"""Tests for the v3 modules: network (tunnel/tailscale/WOL), backups, notifications."""


# ---------------- Cloudflare tunnel hostnames (mock driver) ----------------


async def test_tunnel_list(admin_client):
    r = await admin_client.get("/api/network/tunnel")
    assert r.status_code == 200
    body = r.json()
    assert body["available"] is True
    assert any(rule["hostname"] == "system.calvingunther.com" for rule in body["rules"])


async def test_tunnel_add_remove(admin_client):
    r = await admin_client.post(
        "/api/network/tunnel/hostnames", json={"hostname": "home.calvingunther.com", "port": 8123}
    )
    assert r.status_code == 200, r.text

    r = await admin_client.get("/api/network/tunnel")
    assert any(rule["hostname"] == "home.calvingunther.com" for rule in r.json()["rules"])

    # Duplicate rejected.
    r = await admin_client.post(
        "/api/network/tunnel/hostnames", json={"hostname": "home.calvingunther.com", "port": 8123}
    )
    assert r.status_code == 502

    r = await admin_client.delete("/api/network/tunnel/hostnames/home.calvingunther.com")
    assert r.status_code == 200

    r = await admin_client.get("/api/network/tunnel")
    assert not any(rule["hostname"] == "home.calvingunther.com" for rule in r.json()["rules"])


async def test_tunnel_bad_hostname(admin_client):
    r = await admin_client.post("/api/network/tunnel/hostnames", json={"hostname": "bad host!", "port": 80})
    assert r.status_code == 400


# ---------------- Tailscale (mock driver) ----------------


async def test_tailscale_up_down(admin_client):
    r = await admin_client.get("/api/network/tailscale")
    assert r.status_code == 200
    assert r.json()["installed"] is True

    r = await admin_client.post("/api/network/tailscale/up")
    assert r.status_code == 200
    assert r.json()["job_id"]

    r = await admin_client.get("/api/network/tailscale")
    assert r.json()["running"] is True
    assert r.json()["ip"]

    r = await admin_client.post("/api/network/tailscale/down")
    assert r.status_code == 200
    r = await admin_client.get("/api/network/tailscale")
    assert r.json()["running"] is False


# ---------------- Wake-on-LAN ----------------


async def test_wol_lifecycle(admin_client):
    r = await admin_client.post(
        "/api/network/wol", json={"name": "Desktop", "mac": "AA:BB:CC:DD:EE:FF", "broadcast": "127.0.0.1"}
    )
    assert r.status_code == 200, r.text
    host_id = r.json()["id"]
    assert r.json()["mac"] == "aa:bb:cc:dd:ee:ff"

    r = await admin_client.get("/api/network/wol")
    assert any(h["id"] == host_id for h in r.json()["hosts"])

    # Wake sends a UDP packet to loopback — must succeed.
    r = await admin_client.post(f"/api/network/wol/{host_id}/wake")
    assert r.status_code == 200

    r = await admin_client.delete(f"/api/network/wol/{host_id}")
    assert r.status_code == 200


async def test_wol_bad_mac(admin_client):
    r = await admin_client.post("/api/network/wol", json={"name": "x", "mac": "not-a-mac"})
    assert r.status_code == 400


async def test_network_requires_permission(member_client):
    for path in ["/api/network/tunnel", "/api/network/tailscale", "/api/network/wol"]:
        assert (await member_client.get(path)).status_code == 403


# ---------------- Backups ----------------


async def test_backup_lifecycle(admin_client):
    r = await admin_client.post("/api/backup/run")
    assert r.status_code == 200, r.text
    name = r.json()["name"]
    assert name.startswith("integratedos-backup-")

    r = await admin_client.get("/api/backup")
    names = [b["name"] for b in r.json()["backups"]]
    assert name in names

    r = await admin_client.get(f"/api/backup/download?name={name}")
    assert r.status_code == 200
    body = await r.aread() if hasattr(r, "aread") else r.content
    assert len(r.content) > 20  # a real gzip archive

    r = await admin_client.delete(f"/api/backup/{name}")
    assert r.status_code == 200


async def test_backup_download_traversal_blocked(admin_client):
    r = await admin_client.get("/api/backup/download?name=../../etc/passwd")
    assert r.status_code == 400
    r = await admin_client.get("/api/backup/download?name=integratedos-backup-99999999-999999.tar.gz")
    assert r.status_code == 404


async def test_backup_config(admin_client):
    r = await admin_client.post("/api/backup/config", json={"enabled": True, "cron": "0 4 * * *", "keep": 7})
    assert r.status_code == 200
    r = await admin_client.get("/api/backup")
    assert r.json()["config"]["cron"] == "0 4 * * *"

    r = await admin_client.post("/api/backup/config", json={"enabled": True, "cron": "nope", "keep": 7})
    assert r.status_code == 400


async def test_backup_requires_permission(member_client):
    assert (await member_client.get("/api/backup")).status_code == 403


# ---------------- Notifications ----------------


async def test_notifications_config_roundtrip(admin_client):
    r = await admin_client.get("/api/admin/notifications")
    assert r.status_code == 200
    assert r.json()["config"]["enabled"] is False

    r = await admin_client.post(
        "/api/admin/notifications",
        json={"enabled": True, "url": "https://ntfy.sh/test-topic", "format": "ntfy", "events": ["auth.login_failed"]},
    )
    assert r.status_code == 200

    r = await admin_client.get("/api/admin/notifications")
    cfg = r.json()["config"]
    assert cfg["enabled"] is True and cfg["events"] == ["auth.login_failed"]

    # Unknown event rejected.
    r = await admin_client.post(
        "/api/admin/notifications",
        json={"enabled": True, "url": "https://x", "format": "ntfy", "events": ["nope"]},
    )
    assert r.status_code == 400

    # Disable again so other tests never fire real webhooks.
    r = await admin_client.post(
        "/api/admin/notifications",
        json={"enabled": False, "url": "", "format": "ntfy", "events": []},
    )
    assert r.status_code == 200


async def test_notifications_require_admin(member_client):
    assert (await member_client.get("/api/admin/notifications")).status_code == 403
