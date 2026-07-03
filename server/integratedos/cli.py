from __future__ import annotations

import argparse
import asyncio
import getpass
import sys

from .bootstrap import create_admin_user, ensure_dirs
from .config import settings
from .db import db_session, init_db


async def _create_admin(username: str, password: str) -> None:
    ensure_dirs()
    await init_db()
    async with db_session() as db:
        await create_admin_user(db, username, password)
    print(f"Admin user '{username}' created.")


async def _init_db() -> None:
    ensure_dirs()
    await init_db()
    print(f"Database initialised at {settings.db_url}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="integratedos")
    sub = parser.add_subparsers(dest="command", required=True)

    p_admin = sub.add_parser("create-admin", help="Create an admin user")
    p_admin.add_argument("--username", "-u", required=True)
    p_admin.add_argument("--password", "-p", help="Omit to be prompted")

    sub.add_parser("init-db", help="Create database tables and directories")

    p_serve = sub.add_parser("serve", help="Run the server")
    p_serve.add_argument("--host", default=settings.host)
    p_serve.add_argument("--port", type=int, default=settings.port)

    args = parser.parse_args(argv)

    if args.command == "create-admin":
        password = args.password or getpass.getpass("Password for new admin: ")
        if len(password) < 8:
            print("Password must be at least 8 characters.", file=sys.stderr)
            return 1
        try:
            asyncio.run(_create_admin(args.username, password))
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        return 0

    if args.command == "init-db":
        asyncio.run(_init_db())
        return 0

    if args.command == "serve":
        import uvicorn

        uvicorn.run("integratedos.main:app", host=args.host, port=args.port, log_level="info")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
