"""Tests for the Container Manager module (mock docker control driver)."""


async def test_status(admin_client):
    r = await admin_client.get("/api/containers/status")
    assert r.status_code == 200
    assert r.json()["mock"] is True


async def test_list_containers_and_images(admin_client):
    r = await admin_client.get("/api/containers")
    assert r.status_code == 200
    names = [c["name"] for c in r.json()["containers"]]
    assert any("homeassistant" in n for n in names)

    r = await admin_client.get("/api/containers/images")
    assert r.status_code == 200
    assert len(r.json()["images"]) >= 1


async def test_container_lifecycle(admin_client):
    cs = (await admin_client.get("/api/containers")).json()["containers"]
    running = next(c for c in cs if c["state"] == "running")

    # Stop it.
    r = await admin_client.post(f"/api/containers/{running['id']}/action", json={"action": "stop"})
    assert r.status_code == 200
    cs = (await admin_client.get("/api/containers")).json()["containers"]
    assert next(c for c in cs if c["id"] == running["id"])["state"] == "exited"

    # Start it again.
    r = await admin_client.post(f"/api/containers/{running['id']}/action", json={"action": "start"})
    assert r.status_code == 200
    cs = (await admin_client.get("/api/containers")).json()["containers"]
    assert next(c for c in cs if c["id"] == running["id"])["state"] == "running"


async def test_logs_and_pull(admin_client):
    cs = (await admin_client.get("/api/containers")).json()["containers"]
    r = await admin_client.get(f"/api/containers/{cs[0]['id']}/logs")
    assert r.status_code == 200 and r.json()["logs"]

    r = await admin_client.post("/api/containers/pull", json={"image": "nginx:latest"})
    assert r.status_code == 200 and r.json()["job_id"]

    # Bad image ref rejected by validation.
    assert (await admin_client.post("/api/containers/pull", json={"image": "bad image!"})).status_code == 422


async def test_remove_image(admin_client):
    imgs = (await admin_client.get("/api/containers/images")).json()["images"]
    before = len(imgs)
    r = await admin_client.delete(f"/api/containers/images/{imgs[0]['id']}")
    assert r.status_code == 200
    assert len((await admin_client.get("/api/containers/images")).json()["images"]) == before - 1


async def test_bad_action(admin_client):
    assert (await admin_client.post("/api/containers/abc/action", json={"action": "nuke"})).status_code == 422


async def test_containers_rbac_and_toggle(admin_client, member_client):
    assert (await member_client.get("/api/containers")).status_code == 403
    assert (await admin_client.post("/api/admin/modules/containers", json={"enabled": False})).status_code == 200
    assert (await admin_client.get("/api/containers")).status_code == 409
    assert (await admin_client.post("/api/admin/modules/containers", json={"enabled": True})).status_code == 200
