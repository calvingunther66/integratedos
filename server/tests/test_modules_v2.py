"""Tests for the v2 modules: registry/toggle, update, dev studio, apps."""

import pytest


# ---------------- module registry ----------------


async def test_me_includes_modules(admin_client):
    r = await admin_client.get("/api/auth/me")
    data = r.json()
    assert "modules" in data
    assert data["modules"]["apps"] is True
    assert data["modules"]["dashboard"] is True


async def test_module_toggle_disables_api_and_nav(admin_client):
    # Apps works while enabled.
    assert (await admin_client.get("/api/apps/status")).status_code == 200

    # Disable it.
    r = await admin_client.post("/api/admin/modules/apps", json={"enabled": False})
    assert r.status_code == 200

    # /me reflects it, and the API now 409s.
    me = (await admin_client.get("/api/auth/me")).json()
    assert me["modules"]["apps"] is False
    assert (await admin_client.get("/api/apps/status")).status_code == 409

    # Re-enable and confirm it works again.
    r = await admin_client.post("/api/admin/modules/apps", json={"enabled": True})
    assert r.status_code == 200
    assert (await admin_client.get("/api/apps/status")).status_code == 200


async def test_core_module_cannot_be_disabled(admin_client):
    r = await admin_client.post("/api/admin/modules/dashboard", json={"enabled": False})
    assert r.status_code == 400


async def test_unknown_module_404(admin_client):
    r = await admin_client.post("/api/admin/modules/nope", json={"enabled": False})
    assert r.status_code == 404


async def test_modules_admin_requires_permission(member_client):
    assert (await member_client.get("/api/admin/modules")).status_code == 403


# ---------------- system update ----------------


async def test_update_status(admin_client):
    r = await admin_client.get("/api/update/status")
    assert r.status_code == 200
    body = r.json()
    assert "version" in body and "git" in body


async def test_update_requires_permission(member_client):
    assert (await member_client.get("/api/update/status")).status_code == 403


# ---------------- dev studio ----------------


async def test_dev_status_before_setup(admin_client):
    r = await admin_client.get("/api/dev/status")
    assert r.status_code == 200
    body = r.json()
    assert body["exists"] is False
    assert "claude_available" in body


async def test_dev_requires_permission(member_client):
    assert (await member_client.get("/api/dev/status")).status_code == 403


async def test_dev_file_sandbox(admin_client, tmp_path_factory):
    # Create a workspace dir with a file so tree/file endpoints work.
    from integratedos.config import settings

    ws = settings.dev_workspace
    ws.mkdir(parents=True, exist_ok=True)
    (ws / "hello.txt").write_text("hi")

    r = await admin_client.get("/api/dev/tree?path=")
    assert r.status_code == 200
    assert "hello.txt" in [e["name"] for e in r.json()["entries"]]

    r = await admin_client.get("/api/dev/file?path=hello.txt")
    assert r.json()["content"] == "hi"

    # Path traversal is rejected.
    for evil in ["../../etc/passwd", "/etc/passwd", "../secret"]:
        r = await admin_client.get(f"/api/dev/file?path={evil}")
        assert r.status_code in (400, 404), f"{evil} -> {r.status_code}"


async def test_dev_write_file(admin_client):
    from integratedos.config import settings

    settings.dev_workspace.mkdir(parents=True, exist_ok=True)
    r = await admin_client.post("/api/dev/file", json={"path": "notes/todo.md", "content": "# todo"})
    assert r.status_code == 200
    assert (settings.dev_workspace / "notes" / "todo.md").read_text() == "# todo"


# ---------------- apps / smart home ----------------


async def test_apps_catalog(admin_client):
    r = await admin_client.get("/api/apps/catalog")
    assert r.status_code == 200
    keys = [a["key"] for a in r.json()["apps"]]
    assert "homeassistant" in keys
    ha = next(a for a in r.json()["apps"] if a["key"] == "homeassistant")
    assert ha["category"] == "Smart Home"
    assert ha["installed"] is False


async def test_apps_install_and_control_mock(admin_client):
    # Install (mock docker driver marks it running).
    r = await admin_client.post("/api/apps/uptime-kuma/install")
    assert r.status_code == 200, r.text
    assert r.json()["job_id"]

    r = await admin_client.get("/api/apps/catalog")
    app = next(a for a in r.json()["apps"] if a["key"] == "uptime-kuma")
    assert app["installed"] is True
    assert app["running"] is True

    # Stop it.
    r = await admin_client.post("/api/apps/uptime-kuma/action", json={"action": "down"})
    assert r.status_code == 200

    r = await admin_client.get("/api/apps/catalog")
    app = next(a for a in r.json()["apps"] if a["key"] == "uptime-kuma")
    assert app["running"] is False

    # Logs endpoint works.
    r = await admin_client.get("/api/apps/uptime-kuma/logs")
    assert r.status_code == 200

    # Uninstall.
    r = await admin_client.delete("/api/apps/uptime-kuma")
    assert r.status_code == 200


async def test_apps_config_roundtrip(admin_client):
    await admin_client.post("/api/apps/mosquitto/install")
    r = await admin_client.get("/api/apps/mosquitto/config")
    assert r.status_code == 200
    assert "listener" in r.json()["content"]

    r = await admin_client.post("/api/apps/mosquitto/config", json={"content": "listener 1884\n"})
    assert r.status_code == 200
    r = await admin_client.get("/api/apps/mosquitto/config")
    assert "1884" in r.json()["content"]
    await admin_client.delete("/api/apps/mosquitto")


async def test_apps_use_vs_manage(member_client):
    # Member has apps.use (can view) but not apps.manage (cannot install).
    assert (await member_client.get("/api/apps/catalog")).status_code == 200
    r = await member_client.post("/api/apps/uptime-kuma/install")
    assert r.status_code == 403


async def test_apps_unknown_app(admin_client):
    r = await admin_client.post("/api/apps/nonexistent/install")
    assert r.status_code == 404
