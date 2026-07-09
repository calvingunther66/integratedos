"""Raw Docker control driver for the Container Manager (F).

Where ``docker.py`` manages IntegratedOS's own compose *projects*, this driver
gives a Portainer-lite view of **every** container and image on the host —
start/stop/restart/remove containers, view logs, pull and remove images.

The real driver shells out to the ``docker`` CLI (tab-separated formats, easy to
parse); the mock keeps an in-memory table so the whole UI works off-device.
"""

from __future__ import annotations

import asyncio
import shutil
from dataclasses import dataclass

from ..config import settings


@dataclass
class Container:
    id: str
    name: str
    image: str
    state: str  # running | exited | created | paused | ...
    status: str  # human-readable ("Up 3 hours")
    ports: str


@dataclass
class Image:
    id: str
    repository: str
    tag: str
    size: str


class DockerControlDriver:
    def available(self) -> bool:
        return shutil.which("docker") is not None

    async def _run(self, *args: str, timeout: float = 30) -> tuple[int, str]:
        proc = await asyncio.create_subprocess_exec(
            "docker", *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
        )
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout)
        except asyncio.TimeoutError:
            proc.kill()
            return 124, "timed out"
        return proc.returncode or 0, out.decode(errors="replace")

    async def containers(self) -> list[Container]:
        code, out = await self._run(
            "ps", "-a", "--no-trunc",
            "--format", "{{.ID}}\t{{.Names}}\t{{.Image}}\t{{.State}}\t{{.Status}}\t{{.Ports}}",
            timeout=20,
        )
        if code != 0:
            return []
        result = []
        for line in out.strip().splitlines():
            parts = line.split("\t")
            if len(parts) < 5:
                continue
            result.append(Container(
                id=parts[0][:12], name=parts[1], image=parts[2],
                state=parts[3], status=parts[4], ports=parts[5] if len(parts) > 5 else "",
            ))
        return result

    async def images(self) -> list[Image]:
        code, out = await self._run(
            "images", "--format", "{{.ID}}\t{{.Repository}}\t{{.Tag}}\t{{.Size}}", timeout=20
        )
        if code != 0:
            return []
        result = []
        for line in out.strip().splitlines():
            parts = line.split("\t")
            if len(parts) < 4:
                continue
            result.append(Image(id=parts[0][:12], repository=parts[1], tag=parts[2], size=parts[3]))
        return result

    async def action(self, action: str, container_id: str) -> tuple[int, str]:
        if action == "remove":
            return await self._run("rm", "-f", container_id)
        assert action in {"start", "stop", "restart"}
        return await self._run(action, container_id)

    async def logs(self, container_id: str, tail: int = 200) -> str:
        code, out = await self._run("logs", "--tail", str(tail), container_id, timeout=30)
        return out

    async def remove_image(self, image_id: str) -> tuple[int, str]:
        return await self._run("rmi", image_id)

    def pull_argv(self, image: str) -> list[str]:
        return ["docker", "pull", image]


class MockDockerControlDriver(DockerControlDriver):
    def __init__(self) -> None:
        self._containers: dict[str, Container] = {
            "a1b2c3d4e5f6": Container("a1b2c3d4e5f6", "integratedos-homeassistant", "ghcr.io/home-assistant/home-assistant:stable", "running", "Up 2 hours", "0.0.0.0:8123->8123/tcp"),
            "b2c3d4e5f6a1": Container("b2c3d4e5f6a1", "integratedos-pihole", "pihole/pihole:latest", "running", "Up 5 hours (healthy)", "0.0.0.0:8453->80/tcp"),
            "c3d4e5f6a1b2": Container("c3d4e5f6a1b2", "integratedos-mc-1", "itzg/minecraft-server:latest", "exited", "Exited (0) 10 minutes ago", ""),
        }
        self._images: list[Image] = [
            Image("f6a1b2c3d4e5", "ghcr.io/home-assistant/home-assistant", "stable", "1.4GB"),
            Image("e5f6a1b2c3d4", "pihole/pihole", "latest", "312MB"),
            Image("d4e5f6a1b2c3", "itzg/minecraft-server", "latest", "689MB"),
        ]

    def available(self) -> bool:
        return True

    async def containers(self) -> list[Container]:
        return list(self._containers.values())

    async def images(self) -> list[Image]:
        return list(self._images)

    async def action(self, action: str, container_id: str) -> tuple[int, str]:
        c = self._containers.get(container_id)
        if c is None:
            return 1, "no such container"
        if action == "remove":
            self._containers.pop(container_id, None)
        elif action == "stop":
            c.state, c.status = "exited", "Exited (0) just now"
        else:  # start | restart
            c.state, c.status = "running", "Up just now"
        return 0, f"mock: {action} {container_id}"

    async def logs(self, container_id: str, tail: int = 200) -> str:
        c = self._containers.get(container_id)
        return f"[mock] logs for {c.name if c else container_id}\n-- no real docker on this host --"

    async def remove_image(self, image_id: str) -> tuple[int, str]:
        self._images = [i for i in self._images if i.id != image_id]
        return 0, f"mock: removed image {image_id}"


_driver: DockerControlDriver | None = None


def get_dockerctl_driver() -> DockerControlDriver:
    global _driver
    if _driver is None:
        from . import use_mock_drivers

        _driver = MockDockerControlDriver() if use_mock_drivers() else DockerControlDriver()
    return _driver
