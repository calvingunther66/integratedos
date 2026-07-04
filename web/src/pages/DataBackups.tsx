import { useCallback, useEffect, useState } from "react";
import { apiGet, apiPost } from "../api";
import JobConsole from "../components/JobConsole";

interface Config { repo: string; paths: string[]; enabled: boolean; cron: string; keep_last: number; keep_daily: number; }
interface Status { available: boolean; mock: boolean; config: Config; initialized: boolean; }
interface Snapshot { id: string; time: string; paths: string[]; hostname: string; }

export default function DataBackups() {
  const [status, setStatus] = useState<Status | null>(null);
  const [snaps, setSnaps] = useState<Snapshot[]>([]);
  const [error, setError] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);
  const [form, setForm] = useState<{ repo: string; paths: string; cron: string; enabled: boolean; keep_last: number; keep_daily: number } | null>(null);
  const [restore, setRestore] = useState<{ id: string; target: string } | null>(null);

  const load = useCallback(async () => {
    try {
      const st = await apiGet("/api/vault/status");
      setStatus(st);
      setSnaps((await apiGet("/api/vault/snapshots")).snapshots);
    } catch (e: any) { setError(e.message); }
  }, []);
  useEffect(() => { load(); }, [load]);

  function editConfig() {
    const c = status!.config;
    setForm({ repo: c.repo, paths: c.paths.join("\n"), cron: c.cron, enabled: c.enabled, keep_last: c.keep_last, keep_daily: c.keep_daily });
  }
  async function saveConfig() {
    if (!form) return;
    setError("");
    try {
      await apiPost("/api/vault/config", { ...form, paths: form.paths.split("\n").map((p) => p.trim()).filter(Boolean) });
      setForm(null);
      await load();
    } catch (e: any) { setError(e.message); }
  }
  async function run(fn: () => Promise<any>) {
    setError("");
    try { const d = await fn(); if (d?.job_id) setJobId(d.job_id); await load(); }
    catch (e: any) { setError(e.message); }
  }
  async function doRestore() {
    if (!restore) return;
    await run(() => apiPost("/api/vault/restore", { snapshot_id: restore.id, target: restore.target }));
    setRestore(null);
  }

  const c = status?.config;
  const configured = !!c?.repo && (c?.paths.length ?? 0) > 0;

  return (
    <div>
      <div className="row spread" style={{ marginBottom: 6, flexWrap: "wrap", gap: 8 }}>
        <div>
          <h1 className="page-title">Data Backups</h1>
          <p className="page-sub" style={{ marginBottom: 0 }}>
            Encrypted, deduplicated backups of your data trees with <b>restic</b> — to local disk, a NAS, or the cloud.
          </p>
        </div>
        {status && <span className="badge"><span className={`s-dot ${status.available ? "s-good" : "s-critical"}`} />{status.mock ? "restic (mock)" : status.available ? "restic ready" : "restic not installed"}</span>}
      </div>

      {error && <div className="error" style={{ marginBottom: 10 }}>{error}</div>}

      <div className="card" style={{ marginBottom: 14 }}>
        <div className="row spread">
          <h3 style={{ margin: 0 }}>Repository</h3>
          <button className="ghost" onClick={editConfig} disabled={!status}>Edit config</button>
        </div>
        {c && (
          <div style={{ marginTop: 10, fontSize: 13 }}>
            <div className="row spread"><span className="muted">Repository</span><span className="mono">{c.repo || "— not set —"}</span></div>
            <div className="row spread"><span className="muted">Paths</span><span className="mono">{c.paths.length ? c.paths.join(", ") : "— none —"}</span></div>
            <div className="row spread"><span className="muted">Schedule</span><span className="mono">{c.enabled ? c.cron : "disabled"}</span></div>
            <div className="row spread"><span className="muted">Retention</span><span className="mono">keep {c.keep_last} last · {c.keep_daily} daily</span></div>
            <div className="row spread"><span className="muted">Initialized</span><span>{status?.initialized ? "yes" : "no"}</span></div>
          </div>
        )}
        <div className="row" style={{ gap: 6, marginTop: 12, flexWrap: "wrap" }}>
          <button onClick={() => run(() => apiPost("/api/vault/init"))} disabled={!c?.repo}>Init repo</button>
          <button className="primary" onClick={() => run(() => apiPost("/api/vault/backup"))} disabled={!configured}>Back up now</button>
          <button className="ghost" onClick={() => run(() => apiPost("/api/vault/forget"))} disabled={!c?.repo}>Prune old snapshots</button>
        </div>
      </div>

      {jobId && (
        <div className="card" style={{ marginBottom: 14 }}>
          <h3 style={{ marginTop: 0 }}>Job output</h3>
          <JobConsole jobsBase="/api/vault/jobs" jobId={jobId} onDone={() => load()} />
        </div>
      )}

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Snapshots</h3>
        {snaps.length === 0 ? (
          <div className="muted" style={{ fontSize: 13 }}>No snapshots yet.</div>
        ) : (
          <table>
            <thead><tr><th>ID</th><th>Taken</th><th>Paths</th><th></th></tr></thead>
            <tbody>
              {snaps.map((s) => (
                <tr key={s.id}>
                  <td className="mono">{s.id}</td>
                  <td>{s.time ? new Date(s.time).toLocaleString() : "—"}</td>
                  <td className="mono" style={{ fontSize: 12 }}>{s.paths.join(", ")}</td>
                  <td className="num"><button className="ghost" onClick={() => setRestore({ id: s.id, target: "/tmp/restore" })}>Restore</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {form && (
        <div className="modal-backdrop" onClick={() => setForm(null)}>
          <div className="card modal" style={{ width: "min(560px, 94vw)" }} onClick={(e) => e.stopPropagation()}>
            <div className="row spread"><h3 style={{ marginTop: 0 }}>Backup configuration</h3><button className="ghost" onClick={() => setForm(null)}>Close</button></div>
            <label className="field"><span>restic repository <span className="muted">(path, or rclone:remote:path, sftp:…, s3:…)</span></span>
              <input className="mono" value={form.repo} onChange={(e) => setForm({ ...form, repo: e.target.value })} placeholder="/mnt/nas/restic" />
            </label>
            <label className="field"><span>Paths to back up <span className="muted">(one per line)</span></span>
              <textarea className="mono" style={{ height: 90 }} value={form.paths} onChange={(e) => setForm({ ...form, paths: e.target.value })} placeholder="/srv/integratedos/files&#10;/srv/integratedos/apps" />
            </label>
            <div className="row" style={{ gap: 8 }}>
              <label className="field" style={{ flex: 2 }}><span>Schedule (cron)</span><input className="mono" value={form.cron} onChange={(e) => setForm({ ...form, cron: e.target.value })} placeholder="0 2 * * *" /></label>
              <label className="field" style={{ flex: 1 }}><span>Keep last</span><input type="number" value={form.keep_last} onChange={(e) => setForm({ ...form, keep_last: Number(e.target.value) })} /></label>
              <label className="field" style={{ flex: 1 }}><span>Keep daily</span><input type="number" value={form.keep_daily} onChange={(e) => setForm({ ...form, keep_daily: Number(e.target.value) })} /></label>
            </div>
            <label className="row" style={{ gap: 8 }}>
              <input type="checkbox" checked={form.enabled} onChange={(e) => setForm({ ...form, enabled: e.target.checked })} /> <span>Run on the schedule above</span>
            </label>
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button className="primary" onClick={saveConfig}>Save</button>
            </div>
          </div>
        </div>
      )}

      {restore && (
        <div className="modal-backdrop" onClick={() => setRestore(null)}>
          <div className="card modal" onClick={(e) => e.stopPropagation()}>
            <div className="row spread"><h3 style={{ marginTop: 0 }}>Restore snapshot {restore.id}</h3><button className="ghost" onClick={() => setRestore(null)}>Close</button></div>
            <label className="field"><span>Restore into (target directory)</span><input className="mono" value={restore.target} onChange={(e) => setRestore({ ...restore, target: e.target.value })} /></label>
            <p className="muted" style={{ fontSize: 12.5 }}>Files are written under the target; restore to an empty dir and copy back to avoid overwriting live data.</p>
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button className="primary" onClick={doRestore}>Restore</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
