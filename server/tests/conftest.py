import os
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="integratedos-test-")
os.environ.update(
    {
        "INTEGRATEDOS_DATA_DIR": str(Path(_tmp) / "data"),
        "INTEGRATEDOS_FILES_ROOT": str(Path(_tmp) / "files"),
        "INTEGRATEDOS_APPS_DATA_DIR": str(Path(_tmp) / "apps"),
        "INTEGRATEDOS_DEV_WORKSPACE": str(Path(_tmp) / "workspace"),
        "INTEGRATEDOS_REPO_DIR": str(Path(_tmp) / "repo"),
        "INTEGRATEDOS_COOKIE_SECURE": "false",
        "INTEGRATEDOS_MOCK_DRIVERS": "true",
        "INTEGRATEDOS_SERVICE_ALLOWLIST": "integratedos,ssh",
    }
)

import pytest
from httpx import ASGITransport, AsyncClient

from integratedos.bootstrap import create_admin_user, ensure_dirs
from integratedos.db import db_session, init_db
from integratedos.main import create_app
from integratedos.models import Role, User
from integratedos.modstate import seed_modules
from integratedos.security.passwords import hash_password

from sqlalchemy import select


@pytest.fixture(scope="session")
async def app():
    ensure_dirs()
    await init_db()
    async with db_session() as db:
        await create_admin_user(db, "admin", "admin-pass-123")
        await seed_modules(db)
        viewer_role = await db.scalar(select(Role).where(Role.name == "Viewer"))
        member_role = await db.scalar(select(Role).where(Role.name == "Member"))
        db.add(
            User(
                username="viewer",
                display_name="Viewer",
                password_hash=hash_password("viewer-pass-123"),
                role_id=viewer_role.id,
            )
        )
        db.add(
            User(
                username="member",
                display_name="Member",
                password_hash=hash_password("member-pass-123"),
                role_id=member_role.id,
            )
        )
        await db.commit()
    # Build the app without running lifespan (no scheduler in tests).
    return create_app()


@pytest.fixture
async def client(app):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def login(client: AsyncClient, username: str, password: str) -> None:
    r = await client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text


@pytest.fixture
async def admin_client(app):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        await login(c, "admin", "admin-pass-123")
        yield c


@pytest.fixture
async def viewer_client(app):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        await login(c, "viewer", "viewer-pass-123")
        yield c


@pytest.fixture
async def member_client(app):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        await login(c, "member", "member-pass-123")
        yield c
