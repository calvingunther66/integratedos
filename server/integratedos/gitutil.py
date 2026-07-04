"""Small async git helpers shared by the update and dev modules."""

from __future__ import annotations

import asyncio
from pathlib import Path


async def git(cwd: Path, *args: str, timeout: float = 60) -> tuple[int, str]:
    try:
        proc = await asyncio.create_subprocess_exec(
            "git",
            *args,
            cwd=str(cwd),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
        return proc.returncode or 0, out.decode(errors="replace")
    except (asyncio.TimeoutError, OSError) as exc:
        return 1, str(exc)


async def status(cwd: Path) -> dict:
    if not (cwd / ".git").exists():
        return {"is_repo": False}
    _, branch = await git(cwd, "rev-parse", "--abbrev-ref", "HEAD")
    _, sha = await git(cwd, "rev-parse", "--short", "HEAD")
    _, subject = await git(cwd, "log", "-1", "--pretty=%s")
    _, porcelain = await git(cwd, "status", "--porcelain")
    changed = [line[3:] for line in porcelain.splitlines() if line.strip()]
    _, ahead_behind = await git(cwd, "rev-list", "--left-right", "--count", "HEAD...@{upstream}")
    ahead = behind = 0
    parts = ahead_behind.split()
    if len(parts) == 2 and parts[0].lstrip("-").isdigit():
        ahead, behind = int(parts[0]), int(parts[1])
    return {
        "is_repo": True,
        "branch": branch.strip(),
        "sha": sha.strip(),
        "subject": subject.strip(),
        "dirty": bool(changed),
        "changed_files": changed[:200],
        "ahead": ahead,
        "behind": behind,
    }
