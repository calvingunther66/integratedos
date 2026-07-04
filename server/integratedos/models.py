from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    # JSON list of permission strings; "*" means everything.
    permissions_json: Mapped[str] = mapped_column(Text, default="[]")

    users: Mapped[list[User]] = relationship(back_populates="role")

    @property
    def permissions(self) -> list[str]:
        return json.loads(self.permissions_json)

    @permissions.setter
    def permissions(self, value: list[str]) -> None:
        self.permissions_json = json.dumps(value)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    display_name: Mapped[str] = mapped_column(String(128), default="")
    password_hash: Mapped[str] = mapped_column(String(256))
    totp_secret: Mapped[str | None] = mapped_column(String(64), default=None)
    totp_enabled: Mapped[bool] = mapped_column(default=False)
    disabled: Mapped[bool] = mapped_column(default=False)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    role: Mapped[Role] = relationship(back_populates="users", lazy="joined")
    sessions: Mapped[list[Session]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Session(Base):
    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    # sha256 hex of the opaque cookie token — the raw token is never stored.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ip: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(256), default="")

    user: Mapped[User] = relationship(back_populates="sessions", lazy="joined")


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, default=None)
    username: Mapped[str] = mapped_column(String(64), default="")
    action: Mapped[str] = mapped_column(String(64), index=True)
    detail: Mapped[str] = mapped_column(Text, default="")
    ip: Mapped[str] = mapped_column(String(64), default="")


class Setting(Base):
    """System-wide key/value settings (JSON values), e.g. notification config."""

    __tablename__ = "settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    value_json: Mapped[str] = mapped_column(Text, default="{}")


class WolHost(Base):
    """A machine that can be woken with a Wake-on-LAN magic packet."""

    __tablename__ = "wol_hosts"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    mac: Mapped[str] = mapped_column(String(17))  # aa:bb:cc:dd:ee:ff
    broadcast: Mapped[str] = mapped_column(String(64), default="255.255.255.255")


class TrackedDevice(Base):
    """A Bluetooth device tracked by MAC, AirTag-style."""

    __tablename__ = "tracked_devices"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    mac: Mapped[str] = mapped_column(String(17), unique=True, index=True)
    kind: Mapped[str] = mapped_column(String(24), default="generic")  # flipper | phone | tag | generic
    notify_arrive: Mapped[bool] = mapped_column(default=False)
    notify_leave: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Last-known presence, used for arrive/leave transition detection.
    last_present: Mapped[bool] = mapped_column(default=False)
    last_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)


class TrackerSample(Base):
    """A periodic presence/signal sample for a tracked BLE device (history)."""

    __tablename__ = "tracker_samples"

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(
        ForeignKey("tracked_devices.id", ondelete="CASCADE"), index=True
    )
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    present: Mapped[bool] = mapped_column(default=False)
    rssi: Mapped[int | None] = mapped_column(Integer, default=None)


class FindMyBeacon(Base):
    """An Apple Find My beacon (e.g. a Flipper Zero running FindMyFlipper)."""

    __tablename__ = "findmy_beacons"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    # Base64 private key from FindMyFlipper / OpenHaystack. Never returned to clients.
    private_key: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_polled: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    locations: Mapped[list[FindMyLocation]] = relationship(
        back_populates="beacon", cascade="all, delete-orphan"
    )


class FindMyLocation(Base):
    """A decrypted location report fetched from Apple's Find My network."""

    __tablename__ = "findmy_locations"
    __table_args__ = (UniqueConstraint("beacon_id", "ts"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    beacon_id: Mapped[int] = mapped_column(
        ForeignKey("findmy_beacons.id", ondelete="CASCADE"), index=True
    )
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    lat: Mapped[float] = mapped_column()
    lon: Mapped[float] = mapped_column()
    accuracy: Mapped[int] = mapped_column(Integer, default=0)

    beacon: Mapped[FindMyBeacon] = relationship(back_populates="locations")


class GameServer(Base):
    """A self-hosted Minecraft server (Java or Bedrock) run in Docker.

    Each server is its own docker-compose project under
    ``apps_data_dir/minecraft/<id>`` using the itzg/minecraft-server (Java) or
    itzg/minecraft-bedrock-server (Bedrock) images. Multiple servers can run
    side by side on different ports.
    """

    __tablename__ = "game_servers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(48), unique=True)
    edition: Mapped[str] = mapped_column(String(8), default="java")  # java | bedrock
    # Java only: the server flavour passed to itzg's TYPE (VANILLA/PAPER/FABRIC/FORGE).
    server_type: Mapped[str] = mapped_column(String(16), default="VANILLA")
    version: Mapped[str] = mapped_column(String(24), default="LATEST")
    port: Mapped[int] = mapped_column(Integer, unique=True)
    memory_mb: Mapped[int] = mapped_column(Integer, default=2048)
    motd: Mapped[str] = mapped_column(String(128), default="An IntegratedOS Minecraft server")
    difficulty: Mapped[str] = mapped_column(String(12), default="normal")
    gamemode: Mapped[str] = mapped_column(String(12), default="survival")
    max_players: Mapped[int] = mapped_column(Integer, default=10)
    autostart: Mapped[bool] = mapped_column(default=True)  # docker restart policy
    # RCON password for the Java console (never returned to clients).
    rcon_password: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Module(Base):
    __tablename__ = "modules"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    enabled: Mapped[bool] = mapped_column(default=True)


class GpioPin(Base):
    __tablename__ = "gpio_pins"
    __table_args__ = (UniqueConstraint("line"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    line: Mapped[int] = mapped_column(Integer)  # BCM line number
    direction: Mapped[str] = mapped_column(String(8), default="out")  # in | out
    # For outputs: last requested state, restored on startup.
    state: Mapped[bool] = mapped_column(default=False)


class ScheduledTask(Base):
    __tablename__ = "scheduled_tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    cron: Mapped[str] = mapped_column(String(64))  # standard 5-field cron
    command: Mapped[str] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(default=True)
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=300)
    created_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    runs: Mapped[list[TaskRun]] = relationship(back_populates="task", cascade="all, delete-orphan")


class TaskRun(Base):
    __tablename__ = "task_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("scheduled_tasks.id", ondelete="CASCADE"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    exit_code: Mapped[int | None] = mapped_column(Integer, default=None)
    # Combined stdout/stderr, truncated to a sane size.
    output: Mapped[str] = mapped_column(Text, default="")

    task: Mapped[ScheduledTask] = relationship(back_populates="runs")
