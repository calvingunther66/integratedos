"""Tests for the Device Tracker module (mock BLE scanner)."""


async def test_tracker_status(admin_client):
    r = await admin_client.get("/api/tracker/status")
    assert r.status_code == 200
    body = r.json()
    assert body["available"] is True
    assert body["mock"] is True


async def test_generate_mac_is_locally_administered(admin_client):
    r = await admin_client.get("/api/tracker/generate-mac")
    assert r.status_code == 200
    mac = r.json()["mac"]
    parts = mac.split(":")
    assert len(parts) == 6
    first = int(parts[0], 16)
    assert first & 0x02  # locally administered bit set
    assert not (first & 0x01)  # unicast (multicast bit clear)


async def test_scan_lists_nearby(admin_client):
    r = await admin_client.get("/api/tracker/scan")
    assert r.status_code == 200
    devices = r.json()["devices"]
    assert len(devices) >= 1
    assert all("rssi" in d and "distance_m" in d for d in devices)


async def test_track_device_lifecycle(admin_client):
    mac = (await admin_client.get("/api/tracker/generate-mac")).json()["mac"]
    r = await admin_client.post(
        "/api/tracker/devices",
        json={"name": "My Flipper", "mac": mac, "kind": "flipper", "notify_leave": True},
    )
    assert r.status_code == 200, r.text
    dev_id = r.json()["id"]

    # The mock scanner makes every registered device visible → present with RSSI.
    r = await admin_client.get("/api/tracker/devices")
    dev = next(d for d in r.json()["devices"] if d["id"] == dev_id)
    assert dev["mac"] == mac.lower()
    assert dev["present"] is True
    assert dev["rssi"] is not None
    assert dev["distance_m"] is not None
    assert dev["proximity"] in ("immediate", "near", "far")

    # It also shows as "tracked" in a nearby scan.
    r = await admin_client.get("/api/tracker/scan")
    tracked = next(d for d in r.json()["devices"] if d["mac"] == mac.lower())
    assert tracked["tracked"] is True

    # Update notification prefs.
    r = await admin_client.patch(f"/api/tracker/devices/{dev_id}", json={"notify_arrive": True})
    assert r.status_code == 200

    r = await admin_client.delete(f"/api/tracker/devices/{dev_id}")
    assert r.status_code == 200


async def test_track_bad_mac(admin_client):
    r = await admin_client.post("/api/tracker/devices", json={"name": "x", "mac": "not-a-mac", "kind": "flipper"})
    assert r.status_code == 400


async def test_track_duplicate_mac(admin_client):
    mac = "aa:11:bb:22:cc:33"
    r = await admin_client.post("/api/tracker/devices", json={"name": "A", "mac": mac, "kind": "tag"})
    assert r.status_code == 200
    r = await admin_client.post("/api/tracker/devices", json={"name": "B", "mac": mac, "kind": "tag"})
    assert r.status_code == 409
    # cleanup
    devs = (await admin_client.get("/api/tracker/devices")).json()["devices"]
    did = next(d["id"] for d in devs if d["mac"] == mac)
    await admin_client.delete(f"/api/tracker/devices/{did}")


async def test_tracker_requires_permission(member_client):
    assert (await member_client.get("/api/tracker/devices")).status_code == 403
    assert (await member_client.get("/api/tracker/generate-mac")).status_code == 403
