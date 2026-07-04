import asyncio


async def test_dashboard_info(admin_client):
    r = await admin_client.get("/api/dashboard/info")
    assert r.status_code == 200
    assert "hostname" in r.json()


async def test_dashboard_processes(admin_client):
    r = await admin_client.get("/api/dashboard/processes")
    assert r.status_code == 200
    assert isinstance(r.json()["processes"], list)


async def test_services_list_and_control(admin_client):
    r = await admin_client.get("/api/power/services")
    assert r.status_code == 200
    names = [s["name"] for s in r.json()["services"]]
    assert "ssh" in names

    r = await admin_client.post("/api/power/services/action", json={"unit": "ssh", "action": "restart"})
    assert r.status_code == 200

    r = await admin_client.post("/api/power/services/action", json={"unit": "not-allowed", "action": "stop"})
    assert r.status_code == 403


async def test_service_logs(admin_client):
    r = await admin_client.get("/api/power/services/logs", params={"unit": "ssh"})
    assert r.status_code == 200
    assert "ssh" in r.json()["unit"]


async def test_power_mocked(admin_client):
    r = await admin_client.post("/api/power/reboot")
    assert r.status_code == 200  # mock driver: no real reboot


async def test_gpio_crud(admin_client):
    r = await admin_client.post("/api/gpio/pins", json={"name": "Test LED", "line": 17, "direction": "out"})
    assert r.status_code == 200, r.text
    pin_id = r.json()["id"]

    r = await admin_client.post(f"/api/gpio/pins/{pin_id}/set", json={"state": True})
    assert r.status_code == 200
    assert r.json()["state"] is True

    r = await admin_client.get("/api/gpio/pins")
    pin = next(p for p in r.json()["pins"] if p["id"] == pin_id)
    assert pin["state"] is True

    r = await admin_client.post("/api/gpio/pins", json={"name": "dup", "line": 17, "direction": "in"})
    assert r.status_code == 409

    r = await admin_client.post("/api/gpio/pins", json={"name": "bad", "line": 99, "direction": "in"})
    assert r.status_code == 400

    r = await admin_client.delete(f"/api/gpio/pins/{pin_id}")
    assert r.status_code == 200


async def test_scheduled_task_lifecycle(admin_client):
    r = await admin_client.post(
        "/api/tasks",
        json={"name": "echo test", "cron": "*/5 * * * *", "command": "echo hello-from-task"},
    )
    assert r.status_code == 200, r.text
    task_id = r.json()["id"]

    r = await admin_client.post("/api/tasks", json={"name": "bad", "cron": "not a cron", "command": "true"})
    assert r.status_code == 400

    r = await admin_client.post(f"/api/tasks/{task_id}/run")
    assert r.status_code == 200
    assert r.json()["run_id"] is not None

    # The run executes synchronously in run_now.
    r = await admin_client.get(f"/api/tasks/{task_id}/runs")
    runs = r.json()["runs"]
    assert runs and runs[0]["exit_code"] == 0
    assert "hello-from-task" in runs[0]["output"]

    r = await admin_client.patch(f"/api/tasks/{task_id}", json={"enabled": False})
    assert r.status_code == 200

    r = await admin_client.delete(f"/api/tasks/{task_id}")
    assert r.status_code == 200


async def test_ai_status_offline_ok(admin_client):
    # No Ollama in CI: endpoint must degrade gracefully, not 500.
    r = await admin_client.get("/api/ai/status")
    assert r.status_code == 200
    assert r.json()["online"] in (True, False)


async def test_admin_user_lifecycle(admin_client):
    r = await admin_client.get("/api/admin/roles")
    roles = {x["name"]: x for x in r.json()["roles"]}
    member_role_id = roles["Member"]["id"]

    r = await admin_client.post(
        "/api/admin/users",
        json={"username": "temp-user", "password": "temp-pass-123", "role_id": member_role_id},
    )
    assert r.status_code == 200, r.text
    uid = r.json()["id"]

    r = await admin_client.patch(f"/api/admin/users/{uid}", json={"disabled": True})
    assert r.status_code == 200

    r = await admin_client.delete(f"/api/admin/users/{uid}")
    assert r.status_code == 200


async def test_cannot_delete_last_admin(admin_client):
    r = await admin_client.get("/api/admin/users")
    admin_row = next(u for u in r.json()["users"] if u["username"] == "admin")
    r = await admin_client.delete(f"/api/admin/users/{admin_row['id']}")
    assert r.status_code == 400  # can't delete yourself / last admin


async def test_role_crud(admin_client):
    r = await admin_client.post(
        "/api/admin/roles", json={"name": "TestRole", "permissions": ["dashboard.view", "ai.use"]}
    )
    assert r.status_code == 200
    role_id = r.json()["id"]

    r = await admin_client.post("/api/admin/roles", json={"name": "BadRole", "permissions": ["nope"]})
    assert r.status_code == 400

    r = await admin_client.patch(
        f"/api/admin/roles/{role_id}", json={"name": "TestRole2", "permissions": ["files.read"]}
    )
    assert r.status_code == 200

    r = await admin_client.delete(f"/api/admin/roles/{role_id}")
    assert r.status_code == 200


async def test_audit_log_populated(admin_client):
    r = await admin_client.get("/api/admin/audit")
    assert r.status_code == 200
    actions = [e["action"] for e in r.json()["entries"]]
    assert "auth.login" in actions


async def test_sessions_listing(admin_client):
    r = await admin_client.get("/api/admin/sessions")
    assert r.status_code == 200
    assert any(s["username"] == "admin" for s in r.json()["sessions"])
