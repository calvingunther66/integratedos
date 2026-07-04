"""Minecraft server driver (Java + Bedrock) over docker-compose.

Each :class:`~integratedos.models.GameServer` is its own compose project under
``settings.apps_data_dir/minecraft/<id>``. We use the well-established
``itzg/minecraft-server`` (Java) and ``itzg/minecraft-bedrock-server``
(Bedrock) images, which take all their configuration from environment
variables and accept the EULA via ``EULA=TRUE``.

The real driver shells out to ``docker``/``docker compose``; the mock keeps an
in-memory running table so the whole Game Servers UI is exercisable off-device.
"""

from __future__ import annotations

import asyncio
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from ..config import settings
from . import use_mock_drivers

if TYPE_CHECKING:
    from ..models import GameServer


JAVA_IMAGE = "itzg/minecraft-server:latest"
BEDROCK_IMAGE = "itzg/minecraft-bedrock-server:latest"
JAVA_INTERNAL_PORT = 25565
BEDROCK_INTERNAL_PORT = 19132


@dataclass
class ServerState:
    running: bool
    status: str  # human-readable


def container_name(server_id: int) -> str:
    return f"integratedos-mc-{server_id}"


def render_compose(server: "GameServer") -> str:
    """Render a docker-compose.yml for one Minecraft server.

    Values are JSON-quoted (JSON scalars are valid YAML), which safely escapes
    a user-supplied name/MOTD and stops YAML from coercing things like ``no``
    into a boolean.
    """
    name = container_name(server.id)
    restart = "unless-stopped" if server.autostart else "no"

    if server.edition == "bedrock":
        image = BEDROCK_IMAGE
        port_map = f"{server.port}:{BEDROCK_INTERNAL_PORT}/udp"
        env = {
            "EULA": "TRUE",
            "VERSION": server.version or "LATEST",
            "GAMEMODE": server.gamemode,
            "DIFFICULTY": server.difficulty,
            "SERVER_NAME": server.name,
            "LEVEL_NAME": server.name,
            "MAX_PLAYERS": str(server.max_players),
            "SERVER_PORT": str(BEDROCK_INTERNAL_PORT),
        }
    else:
        image = JAVA_IMAGE
        port_map = f"{server.port}:{JAVA_INTERNAL_PORT}"
        env = {
            "EULA": "TRUE",
            "TYPE": (server.server_type or "VANILLA").upper(),
            "VERSION": server.version or "LATEST",
            "MEMORY": f"{server.memory_mb}M",
            "MOTD": server.motd,
            "DIFFICULTY": server.difficulty,
            "MODE": server.gamemode,
            "MAX_PLAYERS": str(server.max_players),
            "SERVER_NAME": server.name,
            "ENABLE_RCON": "true",
            "RCON_PASSWORD": server.rcon_password,
            "OVERRIDE_SERVER_PROPERTIES": "true",
        }

    lines = [
        "services:",
        "  server:",
        f"    image: {image}",
        f"    container_name: {name}",
        "    ports:",
        f'      - "{port_map}"',
        "    environment:",
    ]
    lines += [f"      {k}: {json.dumps(str(v))}" for k, v in env.items()]
    lines += [
        "    volumes:",
        "      - ./data:/data",
        "    stdin_open: true",
        "    tty: true",
        f"    restart: {json.dumps(restart)}",
        "",
    ]
    return "\n".join(lines)


class MinecraftDriver:
    def available(self) -> bool:
        return shutil.which("docker") is not None

    def base_dir(self) -> Path:
        return settings.apps_data_dir / "minecraft"

    def project_dir(self, server_id: int) -> Path:
        return self.base_dir() / str(server_id)

    def is_installed(self, server_id: int) -> bool:
        return (self.project_dir(server_id) / "docker-compose.yml").exists()

    def write_compose(self, server: "GameServer") -> Path:
        proj = self.project_dir(server.id)
        (proj / "data").mkdir(parents=True, exist_ok=True)
        path = proj / "docker-compose.yml"
        path.write_text(render_compose(server))
        return path

    def _compose(self) -> list[str]:
        return settings.compose_command.split()

    async def _run(self, *args: str, cwd: Path | None = None, timeout: float = 60) -> tuple[int, str]:
        proc = await asyncio.create_subprocess_exec(
            *args,
            cwd=str(cwd) if cwd else None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout)
        except asyncio.TimeoutError:
            proc.kill()
            return 124, "timed out"
        return proc.returncode or 0, out.decode(errors="replace")

    def compose_command_for_job(self, action: str) -> list[str]:
        cmd = self._compose()
        if action == "up":
            return cmd + ["up", "-d", "--remove-orphans"]
        if action == "down":
            return cmd + ["down"]
        if action == "restart":
            return cmd + ["restart"]
        if action == "pull":
            return cmd + ["pull"]
        raise ValueError(action)

    async def state(self, server_id: int) -> ServerState:
        if not self.is_installed(server_id):
            return ServerState(False, "not created")
        code, out = await self._run(
            *self._compose(), "ps", "--format", "{{.Service}} {{.State}}",
            cwd=self.project_dir(server_id), timeout=20,
        )
        running = "running" in out.lower()
        status = out.strip().splitlines()[0] if out.strip() else "stopped"
        return ServerState(running, status)

    async def logs(self, server_id: int, tail: int = 200) -> str:
        code, out = await self._run(
            *self._compose(), "logs", "--tail", str(tail), "--no-color",
            cwd=self.project_dir(server_id), timeout=30,
        )
        return out

    async def console(self, server: "GameServer", command: str) -> str:
        """Send a command to a running server's console and return its output.

        Java uses RCON via ``rcon-cli`` (bundled in the image); Bedrock uses the
        image's ``send-command`` helper.
        """
        name = container_name(server.id)
        tool = "send-command" if server.edition == "bedrock" else "rcon-cli"
        code, out = await self._run(
            "docker", "exec", name, tool, *command.split(), timeout=20
        )
        return out

    async def destroy(self, server_id: int) -> None:
        """Stop and remove the container + volumes, then delete the project dir."""
        if self.is_installed(server_id):
            await self._run(
                *self._compose(), "down", "-v",
                cwd=self.project_dir(server_id), timeout=60,
            )
        shutil.rmtree(self.project_dir(server_id), ignore_errors=True)


class MockMinecraftDriver(MinecraftDriver):
    def __init__(self) -> None:
        self._running: dict[int, bool] = {}

    def available(self) -> bool:
        return True

    async def state(self, server_id: int) -> ServerState:
        if not self.is_installed(server_id):
            return ServerState(False, "not created")
        running = self._running.get(server_id, False)
        return ServerState(running, "running (mock)" if running else "stopped (mock)")

    async def logs(self, server_id: int, tail: int = 200) -> str:
        return (
            f"[mock] minecraft server {server_id} logs\n"
            "[INFO] Done! For help, type \"help\"\n"
            "-- no real docker on this host --"
        )

    async def console(self, server: "GameServer", command: str) -> str:
        return f"[mock] {server.edition} console <- {command}"

    async def destroy(self, server_id: int) -> None:
        self._running.pop(server_id, None)
        shutil.rmtree(self.project_dir(server_id), ignore_errors=True)

    async def run_mock_action(self, server_id: int, action: str) -> None:
        self._running[server_id] = action in ("up", "restart")


_driver: MinecraftDriver | None = None


def get_minecraft_driver() -> MinecraftDriver:
    global _driver
    if _driver is None:
        _driver = MockMinecraftDriver() if use_mock_drivers() else MinecraftDriver()
    return _driver
