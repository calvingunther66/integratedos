"""Tests for the OpenClaw module (mock driver, tmp data dir from conftest)."""

import json


async def test_status_before_install(admin_client):
    r = await admin_client.get("/api/openclaw/status")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["installed"] is False
    assert body["version"] is None
    assert body["service"] is None
    assert body["node"]["supported"] is True
    assert body["gateway_port"] == 18789
    assert body["config_exists"] is False


async def test_service_actions_require_install(admin_client):
    assert (await admin_client.post("/api/openclaw/service/start")).status_code == 409
    assert (await admin_client.post("/api/openclaw/update")).status_code == 409
    assert (await admin_client.post("/api/openclaw/uninstall")).status_code == 409


async def test_models_endpoint_degrades_offline(admin_client):
    # No Ollama in the test container — the endpoint reports offline, not 5xx.
    r = await admin_client.get("/api/openclaw/models")
    assert r.status_code == 200
    assert r.json() == {"online": False, "models": []}


async def test_install_flow_and_service_control(admin_client):
    r = await admin_client.post("/api/openclaw/install")
    assert r.status_code == 200, r.text
    assert r.json()["job_id"]

    r = await admin_client.get("/api/openclaw/jobs")
    assert any(j["kind"] == "openclaw" for j in r.json()["jobs"])

    # Mock driver flips to installed as soon as the install command is built.
    st = (await admin_client.get("/api/openclaw/status")).json()
    assert st["installed"] is True
    assert st["version"].startswith("2026")
    assert st["service"] is not None

    # Service control now works (mock systemd).
    assert (await admin_client.post("/api/openclaw/service/start")).status_code == 200
    assert (await admin_client.post("/api/openclaw/service/enable")).status_code == 200
    st = (await admin_client.get("/api/openclaw/status")).json()
    assert st["service"]["enabled"] is True
    assert (await admin_client.post("/api/openclaw/service/disable")).status_code == 200
    assert (await admin_client.post("/api/openclaw/service/bogus")).status_code == 400

    r = await admin_client.get("/api/openclaw/logs")
    assert r.status_code == 200
    assert "openclaw" in r.json()["logs"]


async def test_config_generate_wires_ollama(admin_client):
    r = await admin_client.post("/api/openclaw/config/generate", json={"model": "llama3.1:8b"})
    assert r.status_code == 200, r.text
    assert r.json()["default_model"] == "ollama/llama3.1:8b"

    r = await admin_client.get("/api/openclaw/config")
    assert r.status_code == 200
    body = r.json()
    assert body["exists"] is True
    cfg = json.loads(body["content"])
    provider = cfg["models"]["providers"]["ollama"]
    # Native Ollama API — the /v1 OpenAI-compatible URL breaks tool calling.
    assert not provider["baseUrl"].endswith("/v1")
    assert provider["api"] == "ollama"
    assert provider["models"][0]["id"] == "llama3.1:8b"
    assert cfg["agents"]["defaults"]["model"]["primary"] == "ollama/llama3.1:8b"
    assert cfg["gateway"]["port"] == 18789

    # Bad model names rejected.
    r = await admin_client.post("/api/openclaw/config/generate", json={"model": "bad name!"})
    assert r.status_code == 400

    st = (await admin_client.get("/api/openclaw/status")).json()
    assert st["config_exists"] is True
    assert st["default_model"] == "ollama/llama3.1:8b"


async def test_config_save_roundtrip_and_validation(admin_client):
    r = await admin_client.put(
        "/api/openclaw/config", json={"content": '{\n  "agents": {}\n}\n'}
    )
    assert r.status_code == 200, r.text
    assert (await admin_client.get("/api/openclaw/config")).json()["content"].startswith("{")

    r = await admin_client.put("/api/openclaw/config", json={"content": "not json {"})
    assert r.status_code == 400


async def test_rbac_and_module_toggle(admin_client, member_client, viewer_client):
    # Members/viewers have no openclaw permissions.
    assert (await member_client.get("/api/openclaw/status")).status_code == 403
    assert (await viewer_client.get("/api/openclaw/status")).status_code == 403
    assert (await member_client.post("/api/openclaw/install")).status_code == 403
    assert (await member_client.get("/api/openclaw/config")).status_code == 403

    # Disabling the module 409s its API.
    assert (await admin_client.post("/api/admin/modules/openclaw", json={"enabled": False})).status_code == 200
    assert (await admin_client.get("/api/openclaw/status")).status_code == 409
    assert (await admin_client.post("/api/admin/modules/openclaw", json={"enabled": True})).status_code == 200
    assert (await admin_client.get("/api/openclaw/status")).status_code == 200
