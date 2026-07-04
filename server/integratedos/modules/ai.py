"""On-device AI via Ollama.

Chat responses are proxied as streaming NDJSON, matching Ollama's own wire
format, so the browser reads incremental tokens with a fetch reader.
"""

from __future__ import annotations

import json
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import audit
from ..config import settings
from ..db import get_db
from ..models import User
from ..security.deps import client_ip, require_permission

from ..modstate import require_module

router = APIRouter(prefix="/api/ai", tags=["ai"], dependencies=[require_module("ai")])


class ChatMessage(BaseModel):
    role: str = Field(pattern="^(system|user|assistant)$")
    content: str


class ChatRequest(BaseModel):
    model: str = ""
    messages: list[ChatMessage]


class PullRequestBody(BaseModel):
    model: str


@router.get("/status", dependencies=[require_permission("ai.use")])
async def ai_status():
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            r = await client.get(f"{settings.ollama_url}/api/version")
            r.raise_for_status()
            return {"online": True, "version": r.json().get("version", "?"), "default_model": settings.ollama_default_model}
    except (httpx.HTTPError, json.JSONDecodeError):
        return {"online": False, "version": None, "default_model": settings.ollama_default_model}


@router.get("/models", dependencies=[require_permission("ai.use")])
async def models():
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(f"{settings.ollama_url}/api/tags")
            r.raise_for_status()
            data = r.json()
    except httpx.HTTPError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Ollama is not reachable")
    return {
        "models": [
            {
                "name": m["name"],
                "size": m.get("size", 0),
                "parameter_size": (m.get("details") or {}).get("parameter_size", ""),
            }
            for m in data.get("models", [])
        ]
    }


@router.post("/chat")
async def chat(
    body: ChatRequest,
    user: Annotated[User, require_permission("ai.use")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    model = body.model or settings.ollama_default_model
    await audit(db, "ai.chat", f"model={model}", user=user, ip=client_ip(request))
    payload = {
        "model": model,
        "messages": [m.model_dump() for m in body.messages],
        "stream": True,
    }

    async def stream():
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(300, connect=5)) as client:
                async with client.stream(
                    "POST", f"{settings.ollama_url}/api/chat", json=payload
                ) as resp:
                    if resp.status_code != 200:
                        detail = (await resp.aread()).decode(errors="replace")[:500]
                        yield json.dumps({"error": f"Ollama error {resp.status_code}: {detail}"}) + "\n"
                        return
                    async for line in resp.aiter_lines():
                        if line.strip():
                            yield line + "\n"
        except httpx.HTTPError as exc:
            yield json.dumps({"error": f"Ollama is not reachable: {exc}"}) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@router.post("/models/pull")
async def pull_model(
    body: PullRequestBody,
    user: Annotated[User, require_permission("ai.manage")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await audit(db, "ai.model_pull", body.model, user=user, ip=client_ip(request))

    async def stream():
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(3600, connect=5)) as client:
                async with client.stream(
                    "POST", f"{settings.ollama_url}/api/pull", json={"model": body.model, "stream": True}
                ) as resp:
                    async for line in resp.aiter_lines():
                        if line.strip():
                            yield line + "\n"
        except httpx.HTTPError as exc:
            yield json.dumps({"error": f"Ollama is not reachable: {exc}"}) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@router.post("/models/delete")
async def delete_model(
    body: PullRequestBody,
    user: Annotated[User, require_permission("ai.manage")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.request(
                "DELETE", f"{settings.ollama_url}/api/delete", json={"model": body.model}
            )
    except httpx.HTTPError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Ollama is not reachable")
    if r.status_code not in (200, 404):
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Ollama error {r.status_code}")
    await audit(db, "ai.model_delete", body.model, user=user, ip=client_ip(request))
    return {"ok": True}
