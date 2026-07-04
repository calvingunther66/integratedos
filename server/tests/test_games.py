"""Tests for the Game Servers module (Minecraft Java/Bedrock, mock docker)."""


async def _create(client, **overrides):
    body = {"name": "Survival", "edition": "java"}
    body.update(overrides)
    return await client.post("/api/games", json=body)


async def test_status(admin_client):
    r = await admin_client.get("/api/games/status")
    assert r.status_code == 200
    body = r.json()
    assert body["docker_available"] is True
    assert body["mock"] is True


async def test_create_java_defaults(admin_client):
    r = await _create(admin_client, name="JavaWorld")
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["edition"] == "java"
    assert s["port"] == 25565  # default Java port
    assert s["protocol"] == "tcp"
    # RCON password must never be exposed to clients.
    assert "rcon_password" not in s
    await admin_client.delete(f"/api/games/{s['id']}")


async def test_create_bedrock_defaults(admin_client):
    r = await _create(admin_client, name="BedrockWorld", edition="bedrock")
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["edition"] == "bedrock"
    assert s["port"] == 19132  # default Bedrock port
    assert s["protocol"] == "udp"
    await admin_client.delete(f"/api/games/{s['id']}")


async def test_compose_file_rendered(admin_client):
    from integratedos.config import settings

    r = await _create(admin_client, name="ComposeCheck", edition="java", port=25570, memory_mb=1024)
    sid = r.json()["id"]
    compose = (settings.apps_data_dir / "minecraft" / str(sid) / "docker-compose.yml").read_text()
    assert "itzg/minecraft-server" in compose
    assert 'EULA: "TRUE"' in compose
    assert "25570:25565" in compose
    assert '"1024M"' in compose
    assert f"integratedos-mc-{sid}" in compose
    # No secret leaks into the world here, but the RCON password is present server-side.
    assert "RCON_PASSWORD" in compose
    await admin_client.delete(f"/api/games/{sid}")


async def test_bedrock_compose_udp(admin_client):
    from integratedos.config import settings

    r = await _create(admin_client, name="BedrockCompose", edition="bedrock", port=19140)
    sid = r.json()["id"]
    compose = (settings.apps_data_dir / "minecraft" / str(sid) / "docker-compose.yml").read_text()
    assert "itzg/minecraft-bedrock-server" in compose
    assert "19140:19132/udp" in compose
    await admin_client.delete(f"/api/games/{sid}")


async def test_multiple_servers_and_port_conflict(admin_client):
    a = await _create(admin_client, name="ServerA", port=25580)
    b = await _create(admin_client, name="ServerB", port=25581)
    assert a.status_code == 200 and b.status_code == 200

    # Same port rejected.
    dup = await _create(admin_client, name="ServerC", port=25580)
    assert dup.status_code == 400

    # Same name rejected.
    dupname = await _create(admin_client, name="ServerA", port=25582)
    assert dupname.status_code == 400

    r = await admin_client.get("/api/games")
    names = [s["name"] for s in r.json()["servers"]]
    assert "ServerA" in names and "ServerB" in names

    await admin_client.delete(f"/api/games/{a.json()['id']}")
    await admin_client.delete(f"/api/games/{b.json()['id']}")


async def test_lifecycle_actions_and_console(admin_client):
    r = await _create(admin_client, name="Lifecycle", port=25590)
    sid = r.json()["id"]

    # Start (mock driver marks it running).
    r = await admin_client.post(f"/api/games/{sid}/action", json={"action": "up"})
    assert r.status_code == 200 and r.json()["job_id"]

    r = await admin_client.get("/api/games")
    s = next(x for x in r.json()["servers"] if x["id"] == sid)
    assert s["running"] is True

    # Console command works against a running server.
    r = await admin_client.post(f"/api/games/{sid}/console", json={"command": "say hello"})
    assert r.status_code == 200
    assert "say hello" in r.json()["output"]

    # Logs endpoint.
    r = await admin_client.get(f"/api/games/{sid}/logs")
    assert r.status_code == 200 and r.json()["logs"]

    # Stop.
    r = await admin_client.post(f"/api/games/{sid}/action", json={"action": "down"})
    assert r.status_code == 200
    r = await admin_client.get("/api/games")
    s = next(x for x in r.json()["servers"] if x["id"] == sid)
    assert s["running"] is False

    await admin_client.delete(f"/api/games/{sid}")


async def test_update_rewrites_compose(admin_client):
    from integratedos.config import settings

    r = await _create(admin_client, name="Updatable", port=25595, memory_mb=1024)
    sid = r.json()["id"]

    r = await admin_client.patch(f"/api/games/{sid}", json={"memory_mb": 3072, "gamemode": "creative"})
    assert r.status_code == 200
    assert r.json()["memory_mb"] == 3072
    assert r.json()["gamemode"] == "creative"

    compose = (settings.apps_data_dir / "minecraft" / str(sid) / "docker-compose.yml").read_text()
    assert '"3072M"' in compose
    assert 'MODE: "creative"' in compose

    await admin_client.delete(f"/api/games/{sid}")


async def test_delete_removes_server(admin_client):
    r = await _create(admin_client, name="Deletable", port=25599)
    sid = r.json()["id"]
    r = await admin_client.delete(f"/api/games/{sid}")
    assert r.status_code == 200
    r = await admin_client.get(f"/api/games/{sid}/logs")
    assert r.status_code == 404


async def test_validation(admin_client):
    # Bad edition.
    r = await _create(admin_client, name="BadEdition", edition="pocket")
    assert r.status_code == 400
    # Bad gamemode.
    r = await _create(admin_client, name="BadMode", gamemode="hardcore")
    assert r.status_code == 400
    # Bad name characters.
    r = await _create(admin_client, name="bad/name")
    assert r.status_code == 422


async def test_requires_permission(member_client):
    assert (await member_client.get("/api/games")).status_code == 403
    r = await member_client.post("/api/games", json={"name": "Nope", "edition": "java"})
    assert r.status_code == 403


async def test_module_toggle(admin_client):
    r = await _create(admin_client, name="ToggleWorld", port=25601)
    sid = r.json()["id"]

    # Disable the games module -> API 409.
    assert (await admin_client.post("/api/admin/modules/games", json={"enabled": False})).status_code == 200
    assert (await admin_client.get("/api/games")).status_code == 409

    # Re-enable.
    assert (await admin_client.post("/api/admin/modules/games", json={"enabled": True})).status_code == 200
    assert (await admin_client.get("/api/games")).status_code == 200

    await admin_client.delete(f"/api/games/{sid}")
