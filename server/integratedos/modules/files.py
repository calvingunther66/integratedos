from __future__ import annotations

import io
import shutil
import zipfile
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import audit
from ..config import settings
from ..db import get_db
from ..models import User
from ..security.deps import client_ip, require_permission

from ..modstate import require_module

router = APIRouter(prefix="/api/files", tags=["files"], dependencies=[require_module("files")])

# Virtual roots: "home" (per-user, private) and "shared" (all file users).
_FORBIDDEN_NAMES = {"", ".", ".."}


def _user_root(user: User) -> Path:
    root = settings.files_root / "users" / user.username
    root.mkdir(parents=True, exist_ok=True)
    return root


def _shared_root() -> Path:
    root = settings.files_root / "shared"
    root.mkdir(parents=True, exist_ok=True)
    return root


def resolve_path(user: User, virtual: str) -> Path:
    """Map a virtual path like 'home/docs/a.txt' to a real path, refusing escapes."""
    virtual = virtual.strip("/")
    if not virtual:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Empty path")
    top, _, rest = virtual.partition("/")
    if top == "home":
        base = _user_root(user)
    elif top == "shared":
        base = _shared_root()
    else:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown root: {top}")
    real = (base / rest).resolve() if rest else base.resolve()
    if real != base.resolve() and not real.is_relative_to(base.resolve()):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Path escapes storage root")
    return real


def _entry(p: Path) -> dict:
    st = p.stat()
    return {
        "name": p.name,
        "is_dir": p.is_dir(),
        "size": 0 if p.is_dir() else st.st_size,
        "mtime": st.st_mtime,
    }


class PathBody(BaseModel):
    path: str


class RenameBody(BaseModel):
    path: str
    new_name: str


class MoveBody(BaseModel):
    path: str
    dest_dir: str


class DeleteBody(BaseModel):
    paths: list[str]


@router.get("/roots", dependencies=[require_permission("files.read")])
async def roots():
    return {"roots": ["home", "shared"]}


@router.get("/list", dependencies=[require_permission("files.read")])
async def list_dir(path: str, user: Annotated[User, require_permission("files.read")]):
    real = resolve_path(user, path)
    if not real.is_dir():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not a directory")
    entries = sorted(
        (_entry(p) for p in real.iterdir()),
        key=lambda e: (not e["is_dir"], e["name"].lower()),
    )
    return {"path": path.strip("/"), "entries": entries}


@router.get("/download", dependencies=[require_permission("files.read")])
async def download(path: str, user: Annotated[User, require_permission("files.read")]):
    real = resolve_path(user, path)
    if not real.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not a file")
    return FileResponse(real, filename=real.name)


@router.get("/download-zip", dependencies=[require_permission("files.read")])
async def download_zip(path: str, user: Annotated[User, require_permission("files.read")]):
    real = resolve_path(user, path)
    if not real.is_dir():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not a directory")

    def build() -> io.BytesIO:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in real.rglob("*"):
                if f.is_file():
                    zf.write(f, f.relative_to(real))
        buf.seek(0)
        return buf

    import anyio

    buf = await anyio.to_thread.run_sync(build)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{real.name or "files"}.zip"'},
    )


@router.get("/read", dependencies=[require_permission("files.read")])
async def read_text(path: str, user: Annotated[User, require_permission("files.read")]):
    real = resolve_path(user, path)
    if not real.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not a file")
    if real.stat().st_size > 512 * 1024:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "File too large to preview")
    try:
        return {"content": real.read_text()}
    except UnicodeDecodeError:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Binary file")


@router.post("/mkdir")
async def mkdir(
    body: PathBody,
    user: Annotated[User, require_permission("files.write")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    real = resolve_path(user, body.path)
    real.mkdir(parents=True, exist_ok=True)
    await audit(db, "files.mkdir", body.path, user=user, ip=client_ip(request))
    return {"ok": True}


@router.post("/upload")
async def upload(
    user: Annotated[User, require_permission("files.write")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    file: UploadFile,
    path: Annotated[str, Form()] = "home",
):
    dest_dir = resolve_path(user, path)
    if not dest_dir.is_dir():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Destination is not a directory")
    name = Path(file.filename or "upload").name
    if name in _FORBIDDEN_NAMES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Bad filename")
    dest = dest_dir / name
    limit = settings.max_upload_mib * 1024 * 1024
    written = 0
    with dest.open("wb") as out:
        while chunk := await file.read(1024 * 1024):
            written += len(chunk)
            if written > limit:
                out.close()
                dest.unlink(missing_ok=True)
                raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "File too large")
            out.write(chunk)
    await audit(db, "files.upload", f"{path}/{name} ({written} bytes)", user=user, ip=client_ip(request))
    return {"ok": True, "name": name, "size": written}


@router.post("/rename")
async def rename(
    body: RenameBody,
    user: Annotated[User, require_permission("files.write")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    real = resolve_path(user, body.path)
    new_name = Path(body.new_name).name
    if new_name in _FORBIDDEN_NAMES or "/" in body.new_name:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Bad name")
    if not real.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    real.rename(real.parent / new_name)
    await audit(db, "files.rename", f"{body.path} -> {new_name}", user=user, ip=client_ip(request))
    return {"ok": True}


@router.post("/move")
async def move(
    body: MoveBody,
    user: Annotated[User, require_permission("files.write")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    src = resolve_path(user, body.path)
    dest_dir = resolve_path(user, body.dest_dir)
    if not src.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Source not found")
    if not dest_dir.is_dir():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Destination is not a directory")
    target = dest_dir / src.name
    if target.exists():
        raise HTTPException(status.HTTP_409_CONFLICT, "Target already exists")
    shutil.move(str(src), str(target))
    await audit(db, "files.move", f"{body.path} -> {body.dest_dir}", user=user, ip=client_ip(request))
    return {"ok": True}


@router.post("/delete")
async def delete(
    body: DeleteBody,
    user: Annotated[User, require_permission("files.write")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    for vpath in body.paths:
        real = resolve_path(user, vpath)
        # Never delete the roots themselves.
        if real in (_user_root(user).resolve(), _shared_root().resolve()):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot delete a root folder")
        if real.is_dir():
            shutil.rmtree(real)
        elif real.exists():
            real.unlink()
    await audit(db, "files.delete", ", ".join(body.paths)[:1000], user=user, ip=client_ip(request))
    return {"ok": True}
