"""Feature-module registry.

Every user-facing capability is a *module* with a stable key. Modules can be
enabled/disabled at runtime by an admin (persisted in the ``modules`` table);
the SPA hides disabled modules and their API routers reject requests with 409
when disabled. Some core modules are not toggleable so an admin can never lock
themselves out.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModuleSpec:
    key: str
    name: str
    description: str
    # Any one of these permissions grants access (OR semantics), matching the
    # SPA nav. Empty means "any authenticated user".
    permissions: tuple[str, ...]
    # Core modules cannot be disabled (auth/admin/dashboard/settings).
    toggleable: bool = True
    default_enabled: bool = True


MODULES: tuple[ModuleSpec, ...] = (
    ModuleSpec("dashboard", "Dashboard", "Live system stats and processes", ("dashboard.view",), toggleable=False),
    ModuleSpec("files", "Files", "Personal and shared file storage", ("files.read",)),
    ModuleSpec("ai", "AI Chat", "On-device AI models via Ollama", ("ai.use",)),
    ModuleSpec("openclaw", "OpenClaw", "Personal AI assistant (OpenClaw) on local Ollama models", ("openclaw.use", "openclaw.manage")),
    ModuleSpec("terminal", "Terminal", "Remote shell on the device", ("terminal.use",)),
    ModuleSpec("apps", "Smart Home & Apps", "Self-hosted apps and smart-home hubs in Docker", ("apps.use", "apps.manage")),
    ModuleSpec("dev", "Dev Studio", "Edit IntegratedOS on device, test, and push to git", ("dev.use",)),
    ModuleSpec("power", "Power & Services", "Reboot/shutdown and systemd services", ("power.use", "services.manage")),
    ModuleSpec("gpio", "GPIO", "Control the 40-pin header", ("gpio.use",)),
    ModuleSpec("tasks", "Scheduled Tasks", "Cron-scheduled commands", ("tasks.manage",)),
    ModuleSpec("network", "Network", "Cloudflare hostnames, Tailscale VPN, Wake-on-LAN", ("network.manage",)),
    ModuleSpec("tracker", "Device Tracker", "Track Bluetooth devices like an AirTag", ("tracker.use",)),
    ModuleSpec("games", "Game Servers", "Host Minecraft (Java/Bedrock) servers", ("games.use", "games.manage")),
    ModuleSpec("automations", "Automations", "Event→action rules: thresholds, schedules, webhooks", ("automations.manage",)),
    ModuleSpec("sensors", "Sensors", "I²C / 1-Wire / SoC sensor dashboards with history", ("sensors.use", "sensors.manage")),
    ModuleSpec("status", "Status Page", "Uptime monitors and a public status page", ("status.manage",)),
    ModuleSpec("vault", "Data Backups", "Full-data backups with restic (snapshots, restore)", ("datavault.manage",)),
    ModuleSpec("containers", "Containers", "Manage all Docker containers and images", ("containers.use", "containers.manage")),
    ModuleSpec("backup", "Backups", "Scheduled and on-demand system backups", ("backups.manage",)),
    ModuleSpec("update", "System Update", "Update IntegratedOS itself", ("system.update",)),
    ModuleSpec("admin", "Admin", "Users, roles, modules, audit", ("admin.users", "admin.audit", "admin.modules"), toggleable=False),
)

MODULES_BY_KEY: dict[str, ModuleSpec] = {m.key: m for m in MODULES}
