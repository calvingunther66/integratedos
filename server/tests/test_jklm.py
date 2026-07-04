"""Tests for categories J (automations), K (sensors), L (status), M (data backups).

All hardware/external drivers run in mock mode (conftest sets MOCK_DRIVERS),
so the whole surface is exercisable in-container.
"""


# ============================ J · Automations ============================


async def test_automations_meta(admin_client):
    r = await admin_client.get("/api/automations/meta")
    assert r.status_code == 200
    body = r.json()
    assert "cpu" in body["metrics"] and "disk" in body["metrics"]
    assert set(body["action_types"]) >= {"notify", "run_task", "service", "data_backup"}


async def test_automation_metric_rule(admin_client):
    r = await admin_client.post("/api/automations", json={
        "name": "Disk full alert",
        "trigger_type": "metric",
        "trigger": {"metric": "disk", "op": ">", "threshold": 90},
        "action_type": "notify",
        "action": {"message": "Disk is nearly full"},
    })
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    assert r.json()["trigger"]["metric"] == "disk"

    # Test-fire it (notifications disabled → skipped, but the action runs).
    r = await admin_client.post(f"/api/automations/{rid}/test")
    assert r.status_code == 200
    assert "notif" in r.json()["result"].lower()

    await admin_client.delete(f"/api/automations/{rid}")


async def test_automation_webhook_public_fire(admin_client, client):
    r = await admin_client.post("/api/automations", json={
        "name": "Inbound hook",
        "trigger_type": "webhook",
        "trigger": {},
        "action_type": "notify",
        "action": {"message": "hook hit"},
    })
    assert r.status_code == 200
    hook = r.json()["hook_path"]
    assert hook.startswith("/api/automations/hooks/")

    # Public, unauthenticated client can fire the hook.
    r = await client.post(hook)
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True

    # Unknown token 404s.
    assert (await client.post("/api/automations/hooks/nope-nope")).status_code == 404

    rid = (await admin_client.get("/api/automations")).json()["rules"][-1]["id"]
    await admin_client.delete(f"/api/automations/{rid}")


async def test_automation_schedule_and_validation(admin_client):
    r = await admin_client.post("/api/automations", json={
        "name": "Nightly",
        "trigger_type": "schedule",
        "trigger": {"cron": "0 3 * * *"},
        "action_type": "data_backup",
        "action": {},
    })
    assert r.status_code == 200
    rid = r.json()["id"]

    # Bad cron rejected.
    assert (await admin_client.post("/api/automations", json={
        "name": "Bad", "trigger_type": "schedule", "trigger": {"cron": "nope"},
        "action_type": "notify", "action": {"message": "x"},
    })).status_code == 400

    # Bad metric rejected.
    assert (await admin_client.post("/api/automations", json={
        "name": "Bad2", "trigger_type": "metric", "trigger": {"metric": "gpu", "op": ">", "threshold": 1},
        "action_type": "notify", "action": {"message": "x"},
    })).status_code == 400

    # Service action outside the allowlist rejected.
    assert (await admin_client.post("/api/automations", json={
        "name": "Bad3", "trigger_type": "metric", "trigger": {"metric": "cpu", "op": ">", "threshold": 1},
        "action_type": "service", "action": {"action": "restart", "unit": "not-allowed"},
    })).status_code == 400

    await admin_client.delete(f"/api/automations/{rid}")


async def test_automations_rbac_and_toggle(admin_client, member_client):
    assert (await member_client.get("/api/automations")).status_code == 403

    assert (await admin_client.post("/api/admin/modules/automations", json={"enabled": False})).status_code == 200
    assert (await admin_client.get("/api/automations")).status_code == 409
    assert (await admin_client.post("/api/admin/modules/automations", json={"enabled": True})).status_code == 200


# ============================ K · Sensors ============================


async def test_sensors_status_and_discover(admin_client):
    r = await admin_client.get("/api/sensors/status")
    assert r.status_code == 200
    assert r.json()["mock"] is True
    assert "cpu_temp" in r.json()["kinds"]

    r = await admin_client.get("/api/sensors/discover")
    assert r.status_code == 200
    assert len(r.json()["found"]) >= 1


async def test_sensor_add_read_history(admin_client):
    r = await admin_client.post("/api/sensors", json={"name": "Room temp", "kind": "mock"})
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    assert r.json()["channel"] == "value"

    # Read now → mock returns a value.
    r = await admin_client.post(f"/api/sensors/{sid}/read")
    assert r.status_code == 200
    assert r.json()["value"] is not None

    # It now appears in history.
    r = await admin_client.get(f"/api/sensors/{sid}/history")
    assert len(r.json()["history"]) >= 1

    # List embeds latest + history.
    s = next(x for x in (await admin_client.get("/api/sensors")).json()["sensors"] if x["id"] == sid)
    assert s["last_value"] is not None

    await admin_client.delete(f"/api/sensors/{sid}")


async def test_sensor_ds18b20_requires_address(admin_client):
    r = await admin_client.post("/api/sensors", json={"name": "Probe", "kind": "ds18b20"})
    assert r.status_code == 400
    r = await admin_client.post("/api/sensors", json={"name": "Probe", "kind": "ds18b20", "address": "28-abc"})
    assert r.status_code == 200
    await admin_client.delete(f"/api/sensors/{r.json()['id']}")


async def test_sensor_bme280_channel(admin_client):
    r = await admin_client.post("/api/sensors", json={"name": "Humidity", "kind": "bme280", "address": "0x76", "channel": "humidity"})
    assert r.status_code == 200
    assert r.json()["unit"] == "%"
    # Bad channel rejected.
    assert (await admin_client.post("/api/sensors", json={"name": "X", "kind": "bme280", "address": "0x76", "channel": "lumens"})).status_code == 400
    await admin_client.delete(f"/api/sensors/{r.json()['id']}")


async def test_sensors_rbac_and_toggle(admin_client, member_client):
    assert (await member_client.get("/api/sensors")).status_code == 403
    assert (await admin_client.post("/api/admin/modules/sensors", json={"enabled": False})).status_code == 200
    assert (await admin_client.get("/api/sensors")).status_code == 409
    assert (await admin_client.post("/api/admin/modules/sensors", json={"enabled": True})).status_code == 200


# ============================ L · Status page ============================


async def test_status_service_monitor(admin_client):
    r = await admin_client.post("/api/status/monitors", json={"name": "IntegratedOS", "kind": "service", "target": "integratedos"})
    assert r.status_code == 200, r.text
    mid = r.json()["id"]
    # Mock systemd reports the unit active → ok.
    assert r.json()["last_ok"] is True
    assert r.json()["uptime_pct"] is not None
    await admin_client.delete(f"/api/status/monitors/{mid}")


async def test_status_http_down(admin_client):
    r = await admin_client.post("/api/status/monitors", json={"name": "Nowhere", "kind": "http", "target": "http://127.0.0.1:1/nope"})
    assert r.status_code == 200
    mid = r.json()["id"]
    assert r.json()["last_ok"] is False

    r = await admin_client.post(f"/api/status/monitors/{mid}/check")
    assert r.status_code == 200 and r.json()["last_ok"] is False
    await admin_client.delete(f"/api/status/monitors/{mid}")


async def test_status_public_page(admin_client, client):
    r = await admin_client.post("/api/status/monitors", json={"name": "Public Svc", "kind": "service", "target": "ssh", "public": True})
    mid = r.json()["id"]

    # Public JSON (no auth).
    pub = await client.get("/api/status/public")
    assert pub.status_code == 200
    assert any(m["name"] == "Public Svc" for m in pub.json()["monitors"])

    # Public HTML page (no auth) contains the monitor name.
    page = await client.get("/api/status/page")
    assert page.status_code == 200
    assert "Public Svc" in page.text
    assert "IntegratedOS Status" in page.text

    # Hide it → drops off the public page.
    await admin_client.patch(f"/api/status/monitors/{mid}", json={"public": False})
    pub = await client.get("/api/status/public")
    assert not any(m["name"] == "Public Svc" for m in pub.json()["monitors"])

    await admin_client.delete(f"/api/status/monitors/{mid}")


async def test_status_rbac_and_toggle(admin_client, member_client):
    assert (await member_client.get("/api/status/monitors")).status_code == 403
    assert (await admin_client.post("/api/admin/modules/status", json={"enabled": False})).status_code == 200
    assert (await admin_client.get("/api/status/monitors")).status_code == 409
    assert (await admin_client.post("/api/admin/modules/status", json={"enabled": True})).status_code == 200


# ============================ M · Data backups (restic) ============================


async def test_vault_requires_config(admin_client):
    # With no repo/paths, backup is refused.
    await admin_client.post("/api/vault/config", json={"repo": "", "paths": [], "enabled": False, "cron": "0 2 * * *", "keep_last": 7, "keep_daily": 7})
    assert (await admin_client.post("/api/vault/backup")).status_code == 400


async def test_vault_full_flow(admin_client):
    # Configure a repo + paths.
    r = await admin_client.post("/api/vault/config", json={
        "repo": "/srv/backups/restic-repo", "paths": ["/srv/integratedos/files"],
        "enabled": True, "cron": "0 2 * * *", "keep_last": 5, "keep_daily": 7,
    })
    assert r.status_code == 200, r.text

    # Invalid cron rejected.
    assert (await admin_client.post("/api/vault/config", json={
        "repo": "/x", "paths": ["/y"], "enabled": False, "cron": "nope", "keep_last": 5, "keep_daily": 7,
    })).status_code == 400

    # Re-set good config (previous line may have overwritten some fields on failure? it 400s before saving).
    await admin_client.post("/api/vault/config", json={
        "repo": "/srv/backups/restic-repo", "paths": ["/srv/integratedos/files"],
        "enabled": True, "cron": "0 2 * * *", "keep_last": 5, "keep_daily": 7,
    })

    # Init the repo (mock).
    assert (await admin_client.post("/api/vault/init")).json()["job_id"]
    assert (await admin_client.get("/api/vault/status")).json()["initialized"] is True

    # Back up → produces a snapshot.
    assert (await admin_client.post("/api/vault/backup")).json()["job_id"]
    snaps = (await admin_client.get("/api/vault/snapshots")).json()["snapshots"]
    assert len(snaps) >= 1
    assert snaps[0]["paths"] == ["/srv/integratedos/files"]

    # Restore + forget run as jobs.
    assert (await admin_client.post("/api/vault/restore", json={"snapshot_id": snaps[0]["id"], "target": "/tmp/restore"})).json()["job_id"]
    assert (await admin_client.post("/api/vault/forget")).json()["job_id"]


async def test_vault_rbac_and_toggle(admin_client, member_client):
    assert (await member_client.get("/api/vault/status")).status_code == 403
    assert (await admin_client.post("/api/admin/modules/vault", json={"enabled": False})).status_code == 200
    assert (await admin_client.get("/api/vault/status")).status_code == 409
    assert (await admin_client.post("/api/admin/modules/vault", json={"enabled": True})).status_code == 200
