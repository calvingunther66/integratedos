"""Application configuration.

Settings are read from environment variables prefixed with ``INTEGRATEDOS_``.
On a deployed Pi, /etc/integratedos/config.env is loaded by the systemd unit
(EnvironmentFile), so the same variables work in both dev and prod.
"""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="INTEGRATEDOS_", env_file=".env", extra="ignore")

    host: str = "127.0.0.1"
    port: int = 8420

    # Storage locations. Defaults suit a systemd deployment; override in dev.
    data_dir: Path = Path("/var/lib/integratedos")
    files_root: Path = Path("/srv/integratedos/files")

    database_url: str = ""  # derived from data_dir when empty

    # Cookies: secure=True is correct behind the Cloudflare tunnel (HTTPS).
    cookie_secure: bool = True
    session_ttl_hours: int = 24 * 7

    # Ollama
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_default_model: str = "llama3.1:8b"

    # Terminal
    terminal_shell: str = ""  # empty = user's login shell

    # systemd units users may manage from the UI (services.manage permission).
    # Comma-separated. "*" allows every unit — not recommended.
    service_allowlist: str = "integratedos,cloudflared,ollama,openclaw,ssh"

    # GPIO chip. Empty = auto-detect (looks for the Pi header pinctrl chip).
    gpio_chip: str = ""

    # Force mock hardware drivers (auto-enabled off-Pi).
    mock_drivers: bool = False

    # Max upload size in MiB for the file manager.
    max_upload_mib: int = 2048

    # --- System update / Dev Studio ---
    # Deployed source tree (git checkout). Updates and Dev Studio operate here.
    repo_dir: Path = Path("/opt/integratedos")
    git_default_branch: str = "main"
    # Command used to restart the service after an update (via sudo). The
    # .service suffix matches the sudoers grant for `systemctl restart *.service`.
    restart_command: str = "sudo -n systemctl restart integratedos.service"
    # Dev Studio workspace: an editable clone where Claude Code and tests run
    # before changes are pushed. Kept separate from the running deployment.
    dev_workspace: Path = Path("/var/lib/integratedos/workspace")
    dev_repo_url: str = ""  # git remote for the workspace clone
    claude_bin: str = "claude"  # Claude Code CLI, if installed

    # --- Apps / Smart Home (Docker) ---
    apps_data_dir: Path = Path("/srv/integratedos/apps")
    compose_command: str = "docker compose"

    # --- Find My location tracking (FindMy.py) ---
    # Anisette server providing Apple attestation headers (run one from the app
    # catalog: "Anisette"). Apple account session file generated once offline.
    findmy_anisette_url: str = "http://127.0.0.1:6969"
    findmy_account_file: Path = Path("/var/lib/integratedos/findmy/account.json")
    findmy_poll_minutes: int = 15

    # --- Sensors (K) ---
    sensor_poll_seconds: int = 30

    # --- Automations (J) ---
    # How often metric-threshold rules are evaluated against live system stats.
    automation_poll_seconds: int = 20

    # --- OpenClaw (personal AI assistant gateway on local Ollama models) ---
    openclaw_bin: str = "openclaw"
    openclaw_gateway_port: int = 18789
    # Config directory. Empty = <data_dir>/.openclaw — the service user's
    # ~/.openclaw, where the openclaw.service unit (HOME=data_dir) reads it.
    openclaw_dir: str = ""

    # --- Data backups / restic (M) ---
    restic_bin: str = "restic"
    # File holding the restic repository password (mode 600, owned by the service user).
    restic_password_file: Path = Path("/var/lib/integratedos/restic.pass")

    @property
    def db_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite+aiosqlite:///{self.data_dir / 'integratedos.db'}"

    @property
    def openclaw_config_dir(self) -> Path:
        return Path(self.openclaw_dir) if self.openclaw_dir else self.data_dir / ".openclaw"

    @property
    def service_allowlist_set(self) -> set[str]:
        return {s.strip() for s in self.service_allowlist.split(",") if s.strip()}


settings = Settings()
