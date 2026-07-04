import pytest

# (path, method) -> permission needed; viewer only has dashboard.view
PROTECTED = [
    ("get", "/api/files/list?path=home"),
    ("get", "/api/ai/status"),
    ("get", "/api/tasks"),
    ("get", "/api/gpio/pins"),
    ("get", "/api/power/services"),
    ("post", "/api/power/reboot"),
    ("get", "/api/admin/users"),
    ("get", "/api/admin/audit"),
]


@pytest.mark.parametrize("method,path", PROTECTED)
async def test_viewer_forbidden(viewer_client, method, path):
    r = await getattr(viewer_client, method)(path)
    assert r.status_code == 403, f"{method} {path} -> {r.status_code}"


async def test_viewer_can_view_dashboard(viewer_client):
    r = await viewer_client.get("/api/dashboard/stats")
    assert r.status_code == 200
    assert "cpu_percent" in r.json()


@pytest.mark.parametrize("method,path", PROTECTED)
async def test_anonymous_unauthorized(client, method, path):
    r = await getattr(client, method)(path)
    assert r.status_code == 401


async def test_member_has_files_but_not_admin(member_client):
    r = await member_client.get("/api/files/list?path=home")
    assert r.status_code == 200
    r = await member_client.get("/api/admin/users")
    assert r.status_code == 403
