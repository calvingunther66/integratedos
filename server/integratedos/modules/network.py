"""Network module: Cloudflare Tunnel hostnames, Tailscale VPN, Wake-on-LAN."""

from __future__ import annotations

import re
import socket
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import audit
from ..db import get_db
from ..drivers.network import get_tailscale_driver, get_tunnel_driver
from ..jobs import jobs
from ..jobstream import add_job_ws
from ..models import User, WolHost
from ..modstate import require_module
from ..security.deps import client_ip, require_permission

router = APIRouter(prefix="/api/network", tags=["network"], dependencies=[require_module("network")])

_PERM = "network.manage"

_HOSTNAME_RE = re.compile(r"^(?=.{4,253}$)([a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,}$")
_MAC_RE = re.compile(r"^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")


# ---------------- Cloudflare Tunnel hostnames ----------------


class HostnameBody(BaseModel):
    hostname: str = Field(max_length=253)
    port: int = Field(ge=1, le=65535)


@router.get("/tunnel", dependencies=[require_permission(_PERM)])
async def tunnel_status():
    drv = get_tunnel_driver()
    if not drv.available():
        return {"available": False, "rules": []}
    try:
        rules = await drv.list()
    except RuntimeError as exc:
        return {"available": True, "error": str(exc), "rules": []}
    return {"available": True, "rules": [r.__dict__ for r in rules]}


@router.post("/tunnel/hostnames")
async def add_hostname(
    body: HostnameBody,
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if not _HOSTNAME_RE.match(body.hostname):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid hostname")
    try:
        out = await get_tunnel_driver().add(body.hostname, body.port)
    except RuntimeError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc))
    await audit(db, "network.hostname_added", f"{body.hostname} -> :{body.port}", user=user, ip=client_ip(request))
    return {"ok": True, "output": out[-2000:]}


@router.delete("/tunnel/hostnames/{hostname}")
async def remove_hostname(
    hostname: str,
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if not _HOSTNAME_RE.match(hostname):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid hostname")
    try:
        out = await get_tunnel_driver().remove(hostname)
    except RuntimeError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc))
    await audit(db, "network.hostname_removed", hostname, user=user, ip=client_ip(request))
    return {"ok": True, "output": out[-2000:]}


# ---------------- Tailscale ----------------


@router.get("/tailscale", dependencies=[require_permission(_PERM)])
async def tailscale_status():
    st = await get_tailscale_driver().status()
    return st.__dict__


@router.post("/tailscale/up")
async def tailscale_up(
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    drv = get_tailscale_driver()
    if not drv.available():
        raise HTTPException(status.HTTP_409_CONFLICT, "Tailscale is not installed (re-run deploy/install.sh)")
    await audit(db, "network.tailscale_up", user=user, ip=client_ip(request))
    job = await jobs.start("tailscale up", drv.up_command(), kind="network")
    return {"job_id": job.id}


@router.post("/tailscale/down")
async def tailscale_down(
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    drv = get_tailscale_driver()
    await audit(db, "network.tailscale_down", user=user, ip=client_ip(request))
    job = await jobs.start("tailscale down", drv.down_command(), kind="network")
    return {"job_id": job.id}


# ---------------- Wake-on-LAN ----------------


class WolBody(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    mac: str = Field(max_length=17)
    broadcast: str = Field(default="255.255.255.255", max_length=64)


def _send_magic_packet(mac: str, broadcast: str) -> None:
    mac_bytes = bytes.fromhex(mac.replace(":", "").replace("-", ""))
    packet = b"\xff" * 6 + mac_bytes * 16
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.sendto(packet, (broadcast, 9))


@router.get("/wol", dependencies=[require_permission(_PERM)])
async def list_wol_hosts(db: Annotated[AsyncSession, Depends(get_db)]):
    hosts = (await db.scalars(select(WolHost).order_by(WolHost.name))).all()
    return {"hosts": [{"id": h.id, "name": h.name, "mac": h.mac, "broadcast": h.broadcast} for h in hosts]}


@router.post("/wol")
async def add_wol_host(
    body: WolBody,
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if not _MAC_RE.match(body.mac):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid MAC address (aa:bb:cc:dd:ee:ff)")
    host = WolHost(name=body.name, mac=body.mac.lower(), broadcast=body.broadcast)
    db.add(host)
    await db.commit()
    await audit(db, "network.wol_added", f"{body.name} {body.mac}", user=user, ip=client_ip(request))
    return {"id": host.id, "name": host.name, "mac": host.mac, "broadcast": host.broadcast}


@router.delete("/wol/{host_id}")
async def delete_wol_host(
    host_id: int,
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    host = await db.get(WolHost, host_id)
    if host is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Host not found")
    await db.delete(host)
    await db.commit()
    await audit(db, "network.wol_deleted", host.name, user=user, ip=client_ip(request))
    return {"ok": True}


@router.post("/wol/{host_id}/wake")
async def wake_host(
    host_id: int,
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    host = await db.get(WolHost, host_id)
    if host is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Host not found")
    try:
        _send_magic_packet(host.mac, host.broadcast)
    except (OSError, ValueError) as exc:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, f"Failed to send packet: {exc}")
    await audit(db, "network.wol_wake", f"{host.name} ({host.mac})", user=user, ip=client_ip(request))
    return {"ok": True}


@router.get("/jobs", dependencies=[require_permission(_PERM)])
async def list_jobs():
    return {"jobs": [j.snapshot() for j in jobs.list("network")]}


add_job_ws(router, "/jobs/{job_id}/ws", _PERM)
