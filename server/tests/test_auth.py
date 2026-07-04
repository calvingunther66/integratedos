from httpx import ASGITransport, AsyncClient


async def test_login_bad_password(client):
    r = await client.post("/api/auth/login", json={"username": "admin", "password": "wrong-pass"})
    assert r.status_code == 401


async def test_login_unknown_user(client):
    r = await client.post("/api/auth/login", json={"username": "ghost", "password": "whatever123"})
    assert r.status_code == 401


async def test_login_and_me(admin_client):
    r = await admin_client.get("/api/auth/me")
    assert r.status_code == 200
    data = r.json()
    assert data["user"]["username"] == "admin"
    assert "*" in data["user"]["permissions"]


async def test_me_requires_auth(client):
    r = await client.get("/api/auth/me")
    assert r.status_code == 401


async def test_logout_revokes_session(app):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        r = await c.post("/api/auth/login", json={"username": "admin", "password": "admin-pass-123"})
        assert r.status_code == 200
        r = await c.post("/api/auth/logout")
        assert r.status_code == 200
        # httpx keeps the (now deleted server-side) cookie unless the server
        # clears it; either way the session must be invalid.
        r = await c.get("/api/auth/me")
        assert r.status_code == 401


async def test_totp_flow(app):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        r = await c.post("/api/auth/login", json={"username": "member", "password": "member-pass-123"})
        assert r.status_code == 200

        r = await c.post("/api/auth/totp/setup")
        assert r.status_code == 200
        secret = r.json()["secret"]

        import pyotp

        code = pyotp.TOTP(secret).now()
        r = await c.post("/api/auth/totp/enable", json={"code": code})
        assert r.status_code == 200

    # New login now requires TOTP.
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        r = await c.post("/api/auth/login", json={"username": "member", "password": "member-pass-123"})
        assert r.status_code == 200
        assert r.json().get("totp_required") is True

        import pyotp

        code = pyotp.TOTP(secret).now()
        r = await c.post(
            "/api/auth/login",
            json={"username": "member", "password": "member-pass-123", "totp_code": code},
        )
        assert r.status_code == 200
        assert r.json()["user"]["username"] == "member"

        # Clean up: disable TOTP so other tests can log in without it.
        r = await c.post("/api/auth/totp/disable", json={"password": "member-pass-123"})
        assert r.status_code == 200
