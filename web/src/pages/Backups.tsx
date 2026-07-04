import { useCallback, useEffect, useState } from "react";
import { apiDelete, apiGet, apiPost } from "../api";
import { fmtBytes } from "../types";

export default function Backups() {
  const [backups, setBackups] = useState<any[]>([]);
  const [config, setConfig] = useState<any>(null);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const data = await apiGet("/api/backup");
      setBackups(data.backups);
      setConfig(data.config);
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function backupNow() {
    setBusy(true);
    setError("");
    setMsg("");
    try {
      const res = await apiPost("/api/backup/run");
      setMsg(`Created ${res.name}`);
      await load();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function remove(name: string) {
    if (!confirm(`Delete backup ${name}?`)) return;
    try {
      await apiDelete(`/api/backup/${encodeURIComponent(name)}`);
      await load();
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function saveConfig(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setMsg("");
    try {
      await apiPost("/api/backup/config", config);
      setMsg("Schedule saved");
    } catch (err: any) {
      setError(err.message);
    }
  }

  return (
    <div>
      <div className="row spread" style={{ marginBottom: 12, flexWrap: "wrap", gap: 10 }}>
        <div>
          <h1 className="page-title">Backups</h1>
          <p className="page-sub" style={{ marginBottom: 0 }}>
            Snapshots of the database, config, and app definitions. Download them off-device.
          </p>
        </div>
        <button className="primary" onClick={backupNow} disabled={busy}>
          {busy ? "Backing up…" : "Back up now"}
        </button>
      </div>

      {error && <div className="error" style={{ marginBottom: 10 }}>{error}</div>}
      {msg && <div className="success" style={{ marginBottom: 10 }}>{msg}</div>}

      {config && (
        <form className="card" style={{ marginBottom: 14 }} onSubmit={saveConfig}>
          <div className="row" style={{ gap: 16, flexWrap: "wrap", alignItems: "flex-end" }}>
            <label className="field" style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
              <button
                type="button"
                className={`switch ${config.enabled ? "on" : ""}`}
                aria-label="Toggle scheduled backups"
                onClick={() => setConfig({ ...config, enabled: !config.enabled })}
              />
              Scheduled backups
            </label>
            <label className="field">
              Cron schedule
              <input
                className="mono"
                style={{ width: 140 }}
                value={config.cron}
                onChange={(e) => setConfig({ ...config, cron: e.target.value })}
              />
            </label>
            <label className="field">
              Keep last
              <input
                type="number"
                style={{ width: 80 }}
                min={1}
                max={365}
                value={config.keep}
                onChange={(e) => setConfig({ ...config, keep: Number(e.target.value) })}
              />
            </label>
            <button className="primary">Save</button>
          </div>
        </form>
      )}

      <div className="card" style={{ padding: 0 }}>
        <table>
          <thead>
            <tr>
              <th>Archive</th>
              <th className="num">Size</th>
              <th className="num">Created</th>
              <th style={{ width: 180 }} />
            </tr>
          </thead>
          <tbody>
            {backups.length === 0 && (
              <tr>
                <td colSpan={4} className="empty">
                  No backups yet — click "Back up now".
                </td>
              </tr>
            )}
            {backups.map((b) => (
              <tr key={b.name}>
                <td className="mono">{b.name}</td>
                <td className="num">{fmtBytes(b.size)}</td>
                <td className="num muted">{new Date(b.mtime * 1000).toLocaleString()}</td>
                <td style={{ textAlign: "right" }}>
                  <div className="row" style={{ justifyContent: "flex-end", gap: 6 }}>
                    <a className="btn" href={`/api/backup/download?name=${encodeURIComponent(b.name)}`}>
                      Download
                    </a>
                    <button className="ghost" onClick={() => remove(b.name)}>
                      ✕
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <p className="muted" style={{ fontSize: 12.5, marginTop: 12 }}>
        Backups include the SQLite database (users, roles, pins, tasks, audit log), the service
        config, and each installed app's compose + config files. Bulk data (your uploaded files, app
        volumes like Home Assistant history) should be backed up separately — e.g. a scheduled task
        with rsync to a NAS.
      </p>
    </div>
  );
}
