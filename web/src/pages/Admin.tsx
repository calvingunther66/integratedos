import { useCallback, useEffect, useState } from "react";
import { apiDelete, apiGet, apiPatch, apiPost } from "../api";
import { useAuth } from "../auth";
import { hasPerm } from "../types";

interface AdminUser {
  id: number;
  username: string;
  display_name: string;
  role_id: number;
  role: string;
  disabled: boolean;
  totp_enabled: boolean;
  created_at: string | null;
}

interface AdminRole {
  id: number;
  name: string;
  permissions: string[];
  user_count: number;
}

export default function Admin() {
  const { user, refresh } = useAuth();
  const canUsers = hasPerm(user, "admin.users");
  const canAudit = hasPerm(user, "admin.audit");
  const canModules = hasPerm(user, "admin.modules");
  const tabs = [
    ...(canUsers ? [{ id: "users", label: "Users" }, { id: "roles", label: "Roles" }] : []),
    ...(canModules ? [{ id: "modules", label: "Modules" }] : []),
    ...(canUsers ? [{ id: "notifications", label: "Notifications" }] : []),
    ...(canAudit ? [{ id: "audit", label: "Audit log" }, { id: "sessions", label: "Sessions" }] : []),
  ];
  const [tab, setTab] = useState(tabs[0]?.id ?? "users");

  return (
    <div>
      <h1 className="page-title">Admin</h1>
      <p className="page-sub">Users, roles, and system activity.</p>
      <div className="tabs">
        {tabs.map((t) => (
          <button key={t.id} className={tab === t.id ? "active" : ""} onClick={() => setTab(t.id)}>
            {t.label}
          </button>
        ))}
      </div>
      {tab === "users" && canUsers && <UsersTab />}
      {tab === "roles" && canUsers && <RolesTab />}
      {tab === "modules" && canModules && <ModulesTab onChange={refresh} />}
      {tab === "notifications" && canUsers && <NotificationsTab />}
      {tab === "audit" && canAudit && <AuditTab />}
      {tab === "sessions" && canAudit && <SessionsTab />}
    </div>
  );
}

function UsersTab() {
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [roles, setRoles] = useState<AdminRole[]>([]);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<Partial<AdminUser & { password: string }> | null>(null);

  const load = useCallback(async () => {
    try {
      const [u, r] = await Promise.all([apiGet("/api/admin/users"), apiGet("/api/admin/roles")]);
      setUsers(u.users);
      setRoles(r.roles);
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!editing) return;
    setError("");
    try {
      if (editing.id) {
        await apiPatch(`/api/admin/users/${editing.id}`, {
          display_name: editing.display_name,
          role_id: editing.role_id,
          ...(editing.password ? { password: editing.password } : {}),
        });
      } else {
        await apiPost("/api/admin/users", {
          username: editing.username,
          display_name: editing.display_name ?? "",
          password: editing.password,
          role_id: editing.role_id ?? roles[0]?.id,
        });
      }
      setEditing(null);
      await load();
    } catch (err: any) {
      setError(err.message);
    }
  }

  async function toggleDisabled(u: AdminUser) {
    try {
      await apiPatch(`/api/admin/users/${u.id}`, { disabled: !u.disabled });
      await load();
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function remove(u: AdminUser) {
    if (!confirm(`Delete user ${u.username}? Their private files stay on disk.`)) return;
    try {
      await apiDelete(`/api/admin/users/${u.id}`);
      await load();
    } catch (e: any) {
      setError(e.message);
    }
  }

  return (
    <div>
      <div className="row spread" style={{ marginBottom: 10 }}>
        {error ? <div className="error">{error}</div> : <span />}
        <button className="primary" onClick={() => setEditing({ role_id: roles.find((r) => r.name === "Member")?.id ?? roles[0]?.id })}>
          New user
        </button>
      </div>
      <div className="card" style={{ padding: 0 }}>
        <table>
          <thead>
            <tr>
              <th>User</th>
              <th>Role</th>
              <th>2FA</th>
              <th>Status</th>
              <th style={{ width: 220 }} />
            </tr>
          </thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.id}>
                <td>
                  <b style={{ color: "var(--ink)" }}>{u.username}</b>
                  <div className="muted" style={{ fontSize: 11.5 }}>
                    {u.display_name}
                  </div>
                </td>
                <td>{u.role}</td>
                <td>{u.totp_enabled ? "✓" : "—"}</td>
                <td>
                  <span className="badge">
                    <span className={`s-dot ${u.disabled ? "s-critical" : "s-good"}`} />
                    {u.disabled ? "disabled" : "active"}
                  </span>
                </td>
                <td>
                  <div className="row" style={{ justifyContent: "flex-end", gap: 6 }}>
                    <button className="ghost" onClick={() => setEditing({ ...u, password: "" })}>
                      Edit
                    </button>
                    <button className="ghost" onClick={() => toggleDisabled(u)}>
                      {u.disabled ? "Enable" : "Disable"}
                    </button>
                    <button className="ghost" onClick={() => remove(u)}>
                      ✕
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {editing && (
        <div className="modal-backdrop" onClick={() => setEditing(null)}>
          <form className="card modal" onClick={(e) => e.stopPropagation()} onSubmit={save}>
            <h3>{editing.id ? `Edit ${editing.username}` : "New user"}</h3>
            {!editing.id && (
              <label className="field">
                Username
                <input
                  value={editing.username ?? ""}
                  onChange={(e) => setEditing({ ...editing, username: e.target.value })}
                  autoFocus
                />
              </label>
            )}
            <label className="field">
              Display name
              <input
                value={editing.display_name ?? ""}
                onChange={(e) => setEditing({ ...editing, display_name: e.target.value })}
              />
            </label>
            <label className="field">
              {editing.id ? "New password (leave blank to keep)" : "Password (min 8 chars)"}
              <input
                type="password"
                value={editing.password ?? ""}
                onChange={(e) => setEditing({ ...editing, password: e.target.value })}
                autoComplete="new-password"
              />
            </label>
            <label className="field">
              Role
              <select
                value={editing.role_id ?? ""}
                onChange={(e) => setEditing({ ...editing, role_id: Number(e.target.value) })}
              >
                {roles.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
              </select>
            </label>
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button type="button" className="ghost" onClick={() => setEditing(null)}>
                Cancel
              </button>
              <button className="primary" disabled={!editing.id && (!editing.username || (editing.password ?? "").length < 8)}>
                Save
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}

function RolesTab() {
  const [roles, setRoles] = useState<AdminRole[]>([]);
  const [allPerms, setAllPerms] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<Partial<AdminRole> | null>(null);

  const load = useCallback(async () => {
    try {
      const data = await apiGet("/api/admin/roles");
      setRoles(data.roles);
      setAllPerms(data.all_permissions);
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!editing) return;
    setError("");
    try {
      const body = { name: editing.name, permissions: editing.permissions ?? [] };
      if (editing.id) await apiPatch(`/api/admin/roles/${editing.id}`, body);
      else await apiPost("/api/admin/roles", body);
      setEditing(null);
      await load();
    } catch (err: any) {
      setError(err.message);
    }
  }

  async function remove(role: AdminRole) {
    if (!confirm(`Delete role ${role.name}?`)) return;
    try {
      await apiDelete(`/api/admin/roles/${role.id}`);
      await load();
    } catch (e: any) {
      setError(e.message);
    }
  }

  function togglePerm(perm: string) {
    if (!editing) return;
    const perms = new Set(editing.permissions ?? []);
    perms.has(perm) ? perms.delete(perm) : perms.add(perm);
    setEditing({ ...editing, permissions: Array.from(perms) });
  }

  return (
    <div>
      <div className="row spread" style={{ marginBottom: 10 }}>
        {error ? <div className="error">{error}</div> : <span />}
        <button className="primary" onClick={() => setEditing({ permissions: [] })}>
          New role
        </button>
      </div>
      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))" }}>
        {roles.map((r) => (
          <div key={r.id} className="card">
            <div className="row spread">
              <b>{r.name}</b>
              <span className="muted" style={{ fontSize: 12 }}>
                {r.user_count} user{r.user_count === 1 ? "" : "s"}
              </span>
            </div>
            <div style={{ margin: "8px 0", display: "flex", flexWrap: "wrap", gap: 5 }}>
              {r.permissions.includes("*") ? (
                <span className="badge">all permissions</span>
              ) : (
                r.permissions.map((p) => (
                  <span key={p} className="badge mono" style={{ fontSize: 10.5 }}>
                    {p}
                  </span>
                ))
              )}
            </div>
            <div className="row" style={{ justifyContent: "flex-end", gap: 6 }}>
              <button className="ghost" onClick={() => setEditing(r)}>
                Edit
              </button>
              {r.user_count === 0 && (
                <button className="ghost" onClick={() => remove(r)}>
                  ✕
                </button>
              )}
            </div>
          </div>
        ))}
      </div>

      {editing && (
        <div className="modal-backdrop" onClick={() => setEditing(null)}>
          <form className="card modal" onClick={(e) => e.stopPropagation()} onSubmit={save}>
            <h3>{editing.id ? `Edit ${editing.name}` : "New role"}</h3>
            <label className="field">
              Name
              <input value={editing.name ?? ""} onChange={(e) => setEditing({ ...editing, name: e.target.value })} />
            </label>
            <div className="field">
              Permissions
              <label className="row" style={{ gap: 8, fontSize: 13 }}>
                <input
                  type="checkbox"
                  checked={(editing.permissions ?? []).includes("*")}
                  onChange={() =>
                    setEditing({
                      ...editing,
                      permissions: (editing.permissions ?? []).includes("*") ? [] : ["*"],
                    })
                  }
                />
                <b>Everything (admin)</b>
              </label>
              {!(editing.permissions ?? []).includes("*") &&
                Object.entries(allPerms).map(([perm, desc]) => (
                  <label key={perm} className="row" style={{ gap: 8, fontSize: 12.5, alignItems: "flex-start" }}>
                    <input
                      type="checkbox"
                      checked={(editing.permissions ?? []).includes(perm)}
                      onChange={() => togglePerm(perm)}
                      style={{ marginTop: 3 }}
                    />
                    <span>
                      <span className="mono">{perm}</span>
                      <span className="muted"> — {desc}</span>
                    </span>
                  </label>
                ))}
            </div>
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button type="button" className="ghost" onClick={() => setEditing(null)}>
                Cancel
              </button>
              <button className="primary" disabled={!editing.name}>
                Save
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}

function AuditTab() {
  const [entries, setEntries] = useState<any[]>([]);
  const [filter, setFilter] = useState("");

  useEffect(() => {
    apiGet(`/api/admin/audit?limit=200${filter ? `&action=${encodeURIComponent(filter)}` : ""}`)
      .then((d) => setEntries(d.entries))
      .catch(() => {});
  }, [filter]);

  return (
    <div>
      <div className="row" style={{ marginBottom: 10 }}>
        <select value={filter} onChange={(e) => setFilter(e.target.value)}>
          <option value="">All actions</option>
          {["auth", "files", "terminal", "ai", "power", "services", "gpio", "tasks", "admin"].map((a) => (
            <option key={a} value={a}>
              {a}.*
            </option>
          ))}
        </select>
      </div>
      <div className="card" style={{ padding: 0 }}>
        <table>
          <thead>
            <tr>
              <th>Time</th>
              <th>User</th>
              <th>Action</th>
              <th>Detail</th>
              <th>IP</th>
            </tr>
          </thead>
          <tbody>
            {entries.map((e) => (
              <tr key={e.id}>
                <td className="muted" style={{ whiteSpace: "nowrap" }}>
                  {e.ts ? new Date(e.ts).toLocaleString() : ""}
                </td>
                <td>{e.username || "—"}</td>
                <td className="mono">{e.action}</td>
                <td style={{ maxWidth: 340, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {e.detail}
                </td>
                <td className="mono muted">{e.ip}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function SessionsTab() {
  const [sessions, setSessions] = useState<any[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    apiGet("/api/admin/sessions")
      .then((d) => setSessions(d.sessions))
      .catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function revoke(id: number) {
    try {
      await apiDelete(`/api/admin/sessions/${id}`);
      load();
    } catch (e: any) {
      setError(e.message);
    }
  }

  return (
    <div>
      {error && <div className="error" style={{ marginBottom: 10 }}>{error}</div>}
      <div className="card" style={{ padding: 0 }}>
        <table>
          <thead>
            <tr>
              <th>User</th>
              <th>Signed in</th>
              <th>Expires</th>
              <th>IP</th>
              <th>Client</th>
              <th style={{ width: 90 }} />
            </tr>
          </thead>
          <tbody>
            {sessions.map((s) => (
              <tr key={s.id}>
                <td>
                  <b style={{ color: "var(--ink)" }}>{s.username}</b>
                </td>
                <td className="muted">{s.created_at ? new Date(s.created_at).toLocaleString() : ""}</td>
                <td className="muted">{s.expires_at ? new Date(s.expires_at).toLocaleString() : ""}</td>
                <td className="mono muted">{s.ip}</td>
                <td className="muted" style={{ maxWidth: 240, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {s.user_agent}
                </td>
                <td>
                  <button className="danger" onClick={() => revoke(s.id)}>
                    Revoke
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function NotificationsTab() {
  const [config, setConfig] = useState<any>(null);
  const [events, setEvents] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");

  useEffect(() => {
    apiGet("/api/admin/notifications")
      .then((d) => {
        setConfig(d.config);
        setEvents(d.events);
      })
      .catch((e) => setError(e.message));
  }, []);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setMsg("");
    try {
      await apiPost("/api/admin/notifications", config);
      setMsg("Saved");
    } catch (err: any) {
      setError(err.message);
    }
  }

  async function sendTest() {
    setError("");
    setMsg("");
    try {
      await apiPost("/api/admin/notifications/test");
      setMsg("Test sent — check your webhook");
    } catch (err: any) {
      setError(err.message);
    }
  }

  function toggleEvent(ev: string) {
    const set = new Set<string>(config.events);
    set.has(ev) ? set.delete(ev) : set.add(ev);
    setConfig({ ...config, events: Array.from(set) });
  }

  if (!config) return <div className="empty">{error || "Loading…"}</div>;

  return (
    <form className="card" style={{ maxWidth: 620 }} onSubmit={save}>
      <p className="muted" style={{ marginTop: 0 }}>
        Push events to a webhook — works with <a href="https://ntfy.sh" target="_blank" rel="noreferrer">ntfy</a> (phone
        push), Discord, Slack-compatible, or any JSON endpoint.
      </p>
      <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <label className="field" style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
          <button
            type="button"
            className={`switch ${config.enabled ? "on" : ""}`}
            aria-label="Toggle notifications"
            onClick={() => setConfig({ ...config, enabled: !config.enabled })}
          />
          Notifications enabled
        </label>
        <label className="field">
          Webhook URL
          <input
            placeholder="https://ntfy.sh/your-secret-topic"
            value={config.url}
            onChange={(e) => setConfig({ ...config, url: e.target.value })}
          />
        </label>
        <label className="field">
          Format
          <select value={config.format} onChange={(e) => setConfig({ ...config, format: e.target.value })}>
            <option value="ntfy">ntfy (plain text + title)</option>
            <option value="discord">Discord webhook</option>
            <option value="json">Generic JSON</option>
          </select>
        </label>
        <div className="field">
          Events
          {Object.entries(events).map(([ev, label]) => (
            <label key={ev} className="row" style={{ gap: 8, fontSize: 13 }}>
              <input type="checkbox" checked={config.events.includes(ev)} onChange={() => toggleEvent(ev)} />
              {label} <span className="mono muted" style={{ fontSize: 11 }}>{ev}</span>
            </label>
          ))}
        </div>
        {error && <div className="error">{error}</div>}
        {msg && <div className="success">{msg}</div>}
        <div className="row">
          <button className="primary">Save</button>
          <button type="button" onClick={sendTest} disabled={!config.url}>
            Send test
          </button>
        </div>
      </div>
    </form>
  );
}

function ModulesTab({ onChange }: { onChange: () => void }) {
  const [modules, setModules] = useState<any[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const data = await apiGet("/api/admin/modules");
      setModules(data.modules);
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function toggle(m: any) {
    try {
      await apiPost(`/api/admin/modules/${m.key}`, { enabled: !m.enabled });
      await load();
      onChange(); // refresh auth context so nav updates immediately
    } catch (e: any) {
      setError(e.message);
    }
  }

  return (
    <div>
      <p className="muted" style={{ marginTop: 0 }}>
        Turn features on or off for everyone. Disabled modules disappear from the sidebar and
        their APIs stop responding. Core modules can't be disabled.
      </p>
      {error && <div className="error" style={{ marginBottom: 10 }}>{error}</div>}
      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(300px, 1fr))" }}>
        {modules.map((m) => (
          <div key={m.key} className="card">
            <div className="row spread">
              <b>{m.name}</b>
              {m.toggleable ? (
                <button className={`switch ${m.enabled ? "on" : ""}`} aria-label={`Toggle ${m.name}`} onClick={() => toggle(m)} />
              ) : (
                <span className="badge">
                  <span className="s-dot s-good" />
                  core
                </span>
              )}
            </div>
            <p className="muted" style={{ fontSize: 12.5, margin: "6px 0 0" }}>
              {m.description}
            </p>
          </div>
        ))}
      </div>
    </div>
  );
}
