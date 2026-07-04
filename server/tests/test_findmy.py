"""Tests for BLE history + Find My location tracking (mock drivers)."""


# ---------------- BLE presence/signal history ----------------


async def test_device_history_endpoint(admin_client):
    mac = (await admin_client.get("/api/tracker/generate-mac")).json()["mac"]
    dev = (await admin_client.post("/api/tracker/devices", json={"name": "Hist", "mac": mac, "kind": "tag"})).json()
    r = await admin_client.get(f"/api/tracker/devices/{dev['id']}/history")
    assert r.status_code == 200
    assert "samples" in r.json()  # may be empty until the monitor ticks
    await admin_client.delete(f"/api/tracker/devices/{dev['id']}")


async def test_device_history_404(admin_client):
    r = await admin_client.get("/api/tracker/devices/99999/history")
    assert r.status_code == 404


# ---------------- Find My ----------------


async def test_findmy_status_mock(admin_client):
    r = await admin_client.get("/api/tracker/findmy/status")
    assert r.status_code == 200
    body = r.json()
    assert body["mock"] is True
    assert body["account_configured"] is True


async def test_findmy_beacon_lifecycle(admin_client):
    r = await admin_client.post("/api/tracker/findmy/beacons", json={"name": "My Flipper", "private_key": "dGVzdC1rZXktYmFzZTY0LXZhbHVl"})
    assert r.status_code == 200, r.text
    bid = r.json()["id"]

    # No locations until we fetch.
    r = await admin_client.get("/api/tracker/findmy/beacons")
    beacon = next(b for b in r.json()["beacons"] if b["id"] == bid)
    assert beacon["report_count"] == 0
    assert beacon["latest"] is None

    # Fetch pulls a mock track and stores it as history.
    r = await admin_client.post(f"/api/tracker/findmy/beacons/{bid}/fetch")
    assert r.status_code == 200
    assert r.json()["new_reports"] > 0

    r = await admin_client.get("/api/tracker/findmy/beacons")
    beacon = next(b for b in r.json()["beacons"] if b["id"] == bid)
    assert beacon["report_count"] > 0
    assert beacon["latest"] is not None
    assert -90 <= beacon["latest"]["lat"] <= 90
    assert -180 <= beacon["latest"]["lon"] <= 180

    # History endpoint returns the track with a distance stat.
    r = await admin_client.get(f"/api/tracker/findmy/beacons/{bid}/history")
    body = r.json()
    assert len(body["locations"]) > 0
    assert body["distance_m"] >= 0

    # Fetching again is idempotent (dedup by timestamp) — no duplicates.
    before = beacon["report_count"]
    await admin_client.post(f"/api/tracker/findmy/beacons/{bid}/fetch")
    r = await admin_client.get("/api/tracker/findmy/beacons")
    beacon = next(b for b in r.json()["beacons"] if b["id"] == bid)
    assert beacon["report_count"] == before  # same mock track, deduped

    r = await admin_client.delete(f"/api/tracker/findmy/beacons/{bid}")
    assert r.status_code == 200


async def test_findmy_private_key_never_returned(admin_client):
    secret = "c3VwZXItc2VjcmV0LXByaXZhdGUta2V5"
    r = await admin_client.post("/api/tracker/findmy/beacons", json={"name": "Secret", "private_key": secret})
    bid = r.json()["id"]
    body = (await admin_client.get("/api/tracker/findmy/beacons")).json()
    assert secret not in str(body)
    for b in body["beacons"]:
        assert "private_key" not in b
    await admin_client.delete(f"/api/tracker/findmy/beacons/{bid}")


async def test_findmy_requires_permission(member_client):
    assert (await member_client.get("/api/tracker/findmy/beacons")).status_code == 403
    assert (await member_client.get("/api/tracker/findmy/status")).status_code == 403
