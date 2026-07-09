"""Permission catalogue and seeded roles.

A permission is a fixed string checked by ``require_permission``. Roles are
named sets of permissions stored in the DB; the special permission ``*``
grants everything.
"""

ALL_PERMISSIONS: dict[str, str] = {
    "dashboard.view": "View system dashboard and live stats",
    "files.read": "Browse and download files",
    "files.write": "Upload, move, rename and delete files",
    "terminal.use": "Open a remote shell on the device",
    "ai.use": "Chat with on-device AI models",
    "ai.manage": "Pull and delete AI models",
    "openclaw.use": "View OpenClaw assistant status and logs",
    "openclaw.manage": "Install, configure and control the OpenClaw assistant gateway",
    "power.use": "Reboot or shut down the device",
    "services.manage": "Start/stop/restart system services and read logs",
    "gpio.use": "Read and toggle GPIO pins",
    "tasks.manage": "Create and manage scheduled tasks",
    "apps.use": "View self-hosted apps and smart-home status",
    "apps.manage": "Install, start/stop and configure apps and smart-home services",
    "dev.use": "Use the Dev Studio: edit code on device, run tests, push to git",
    "system.update": "Update IntegratedOS itself and restart the service",
    "network.manage": "Manage Cloudflare hostnames, Tailscale VPN and Wake-on-LAN",
    "backups.manage": "Create, download and manage system backups",
    "tracker.use": "Track Bluetooth devices (e.g. a Flipper Zero) like an AirTag",
    "games.use": "View game servers, read logs and send console commands",
    "games.manage": "Create, start/stop, configure and delete game servers",
    "automations.manage": "Create and manage automation rules (triggers and actions)",
    "sensors.use": "View sensor readings and history",
    "sensors.manage": "Add, configure and remove hardware sensors",
    "status.manage": "Configure uptime monitors and the public status page",
    "datavault.manage": "Manage full-data backups (restic): repo, snapshots, restore",
    "containers.use": "View Docker containers and images and read logs",
    "containers.manage": "Start/stop/remove containers, pull and remove images",
    "admin.users": "Manage users and roles",
    "admin.audit": "View the audit log and active sessions",
    "admin.modules": "Enable or disable feature modules",
}

WILDCARD = "*"

SEED_ROLES: dict[str, list[str]] = {
    "Admin": [WILDCARD],
    "Member": ["dashboard.view", "files.read", "files.write", "ai.use", "apps.use"],
    "Viewer": ["dashboard.view"],
}


def role_has(permissions: list[str], perm: str) -> bool:
    return WILDCARD in permissions or perm in permissions
