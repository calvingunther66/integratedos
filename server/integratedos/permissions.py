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
    "power.use": "Reboot or shut down the device",
    "services.manage": "Start/stop/restart system services and read logs",
    "gpio.use": "Read and toggle GPIO pins",
    "tasks.manage": "Create and manage scheduled tasks",
    "admin.users": "Manage users and roles",
    "admin.audit": "View the audit log and active sessions",
}

WILDCARD = "*"

SEED_ROLES: dict[str, list[str]] = {
    "Admin": [WILDCARD],
    "Member": ["dashboard.view", "files.read", "files.write", "ai.use"],
    "Viewer": ["dashboard.view"],
}


def role_has(permissions: list[str], perm: str) -> bool:
    return WILDCARD in permissions or perm in permissions
