import io


async def test_roots(member_client):
    r = await member_client.get("/api/files/roots")
    assert r.json()["roots"] == ["home", "shared"]


async def test_upload_list_download_delete(member_client):
    r = await member_client.post(
        "/api/files/upload",
        data={"path": "home"},
        files={"file": ("hello.txt", io.BytesIO(b"hello integratedos"), "text/plain")},
    )
    assert r.status_code == 200, r.text

    r = await member_client.get("/api/files/list", params={"path": "home"})
    names = [e["name"] for e in r.json()["entries"]]
    assert "hello.txt" in names

    r = await member_client.get("/api/files/download", params={"path": "home/hello.txt"})
    assert r.status_code == 200
    assert r.content == b"hello integratedos"

    r = await member_client.get("/api/files/read", params={"path": "home/hello.txt"})
    assert r.json()["content"] == "hello integratedos"

    r = await member_client.post("/api/files/delete", json={"paths": ["home/hello.txt"]})
    assert r.status_code == 200

    r = await member_client.get("/api/files/list", params={"path": "home"})
    assert "hello.txt" not in [e["name"] for e in r.json()["entries"]]


async def test_mkdir_rename_move(member_client):
    assert (await member_client.post("/api/files/mkdir", json={"path": "home/dir-a"})).status_code == 200
    assert (await member_client.post("/api/files/mkdir", json={"path": "home/dir-b"})).status_code == 200

    r = await member_client.post(
        "/api/files/upload",
        data={"path": "home/dir-a"},
        files={"file": ("f.txt", io.BytesIO(b"x"), "text/plain")},
    )
    assert r.status_code == 200

    r = await member_client.post(
        "/api/files/rename", json={"path": "home/dir-a/f.txt", "new_name": "g.txt"}
    )
    assert r.status_code == 200

    r = await member_client.post(
        "/api/files/move", json={"path": "home/dir-a/g.txt", "dest_dir": "home/dir-b"}
    )
    assert r.status_code == 200

    r = await member_client.get("/api/files/list", params={"path": "home/dir-b"})
    assert "g.txt" in [e["name"] for e in r.json()["entries"]]

    await member_client.post("/api/files/delete", json={"paths": ["home/dir-a", "home/dir-b"]})


async def test_path_traversal_blocked(member_client):
    for evil in ["home/../../etc/passwd", "home/../../../root", "../etc", "/etc/passwd", "etc/passwd"]:
        r = await member_client.get("/api/files/list", params={"path": evil})
        assert r.status_code in (400, 404), f"{evil} -> {r.status_code}"
        r = await member_client.get("/api/files/download", params={"path": evil})
        assert r.status_code in (400, 404), f"download {evil} -> {r.status_code}"


async def test_cannot_delete_root(member_client):
    r = await member_client.post("/api/files/delete", json={"paths": ["home"]})
    assert r.status_code == 400


async def test_users_are_isolated(member_client, admin_client):
    r = await member_client.post(
        "/api/files/upload",
        data={"path": "home"},
        files={"file": ("secret.txt", io.BytesIO(b"member secret"), "text/plain")},
    )
    assert r.status_code == 200
    # Admin's "home" is their own directory; the member's file is not there.
    r = await admin_client.get("/api/files/list", params={"path": "home"})
    assert "secret.txt" not in [e["name"] for e in r.json()["entries"]]
    await member_client.post("/api/files/delete", json={"paths": ["home/secret.txt"]})


async def test_shared_is_shared(member_client, admin_client):
    r = await admin_client.post(
        "/api/files/upload",
        data={"path": "shared"},
        files={"file": ("common.txt", io.BytesIO(b"for everyone"), "text/plain")},
    )
    assert r.status_code == 200
    r = await member_client.get("/api/files/download", params={"path": "shared/common.txt"})
    assert r.content == b"for everyone"
    await admin_client.post("/api/files/delete", json={"paths": ["shared/common.txt"]})
