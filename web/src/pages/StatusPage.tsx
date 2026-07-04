import { useCallback, useEffect, useState } from "react";
import { apiDelete, apiGet, apiPatch, apiPost } from "../api";

interface Monitor {
  id: number; name: string; kind: string; target: string;
  interval_seconds: number; enabled: boolean; public: boolean;
  last_ok: boolean | null; last_checked: string | null;
  last_latency_ms: number | null; last_detail: string; uptime_pct: number | null;
}

const blank = { name: "", kind: "http", target: "", interval_seconds: 60, enabled: true, public: true };

export default function StatusPage() {
  const [monitors, setMonitors] = useState<Monitor[]>([]);
  const [kinds, setKinds] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [form, setForm] = useState<typeof blank | null>(null);

  const load = useCallback(async () => {
    try {
      const d = await apiGet("/api/status/monitors");
      setMonitors(d.monitors);
      setKinds(d.kinds);
    } catch (e: any) { setError(e.message); }
  }, []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    const t = setInterval(() => apiGet("/api/status/monitors").then((d) => setMonitors(d.monitors)).catch(() => {}), 15000);
    return () => clearInterval(t);
  }, []);

  async function create() {
    if (!form) return;
    setError("");
    try { await apiPost("/api/status/monitors", form); setForm(null); await load(); }
    catch (e: any) { setError(e.message); }
  }
  async function check(m: Monitor) { await apiPost(`/api/status/monitors/${m.id}/check`); await load(); }
  async function patch(m: Monitor, body: any) { await apiPatch(`/api/status/monitors/${m.id}`, body); await load(); }
  async function remove(m: Monitor) { if (confirm(`Delete monitor "${m.name}"?`)) { await apiDelete(`/api/status/monitors/${m.id}`); await load(); } }

  const dot = (ok: boolean | null) => ok ? "s-good" : ok === null ? "s-muted" : "s-critical";
  const stateText = (ok: boolean | null) => ok ? "operational" : ok === null ? "pending" : "down";

  return (
    <div>
      <div className="row spread" style={{ marginBottom: 6, flexWrap: "wrap", gap: 8 }}>
        <div>
          <h1 className="page-title">Status Page</h1>
          <p className="page-sub" style={{ marginBottom: 0 }}>
            Monitor HTTP endpoints, TCP ports and services. Public monitors appear on your public status page.
          </p>
        </div>
        <div className="row" style={{ gap: 8 }}>
          <a className="btn" href="/api/status/page" target="_blank" rel="noreferrer" style={{ textDecoration: "none" }}>Open public page ↗</a>
          <button className="primary" onClick={() => setForm({ ...blank })}>New monitor</button>
        </div>
      </div>

      {error && <div className="error" style={{ marginBottom: 10 }}>{error}</div>}
      {monitors.length === 0 && <div className="card muted">No monitors yet.</div>}

      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(340px, 1fr))" }}>
        {monitors.map((m) => (
          <div key={m.id} className="card">
            <div className="row spread">
              <div className="row" style={{ gap: 8 }}>
                <span className={`s-dot ${dot(m.last_ok)}`} style={{ width: 10, height: 10, borderRadius: "50%" }} />
                <b style={{ fontSize: 15 }}>{m.name}</b>
              </div>
              <span className="badge">{stateText(m.last_ok)}</span>
            </div>
            <div className="mono" style={{ fontSize: 11.5, color: "var(--muted)", margin: "8px 0" }}>{m.kind} · {m.target}</div>
            <div className="row spread" style={{ fontSize: 12.5 }}>
              <span>{m.uptime_pct != null ? `${m.uptime_pct}% uptime` : "no data"}</span>
              <span className="muted">{m.last_latency_ms != null ? `${m.last_latency_ms} ms` : ""} {m.last_detail}</span>
            </div>
            <div className="row spread" style={{ marginTop: 10 }}>
              <label className="row" style={{ gap: 6, fontSize: 12, cursor: "pointer" }}>
                <input type="checkbox" checked={m.public} onChange={() => patch(m, { public: !m.public })} /> public
              </label>
              <div className="row" style={{ gap: 6 }}>
                <button className={`switch ${m.enabled ? "on" : ""}`} onClick={() => patch(m, { enabled: !m.enabled })} aria-label="toggle" />
                <button className="ghost" onClick={() => check(m)}>Check</button>
                <button className="ghost" onClick={() => remove(m)}>Delete</button>
              </div>
            </div>
          </div>
        ))}
      </div>

      {form && (
        <div className="modal-backdrop" onClick={() => setForm(null)}>
          <div className="card modal" onClick={(e) => e.stopPropagation()}>
            <div className="row spread"><h3 style={{ marginTop: 0 }}>New monitor</h3><button className="ghost" onClick={() => setForm(null)}>Close</button></div>
            <label className="field"><span>Name</span><input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="My website" /></label>
            <div className="row" style={{ gap: 8 }}>
              <label className="field" style={{ flex: 1 }}><span>Kind</span>
                <select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
                  {kinds.map((k) => <option key={k}>{k}</option>)}
                </select>
              </label>
              <label className="field" style={{ flex: 1 }}><span>Interval (s)</span>
                <input type="number" value={form.interval_seconds} onChange={(e) => setForm({ ...form, interval_seconds: Number(e.target.value) })} />
              </label>
            </div>
            <label className="field"><span>Target <span className="muted">{form.kind === "http" ? "(url)" : form.kind === "tcp" ? "(host:port)" : "(unit name)"}</span></span>
              <input className="mono" value={form.target} onChange={(e) => setForm({ ...form, target: e.target.value })} placeholder={form.kind === "http" ? "https://example.com" : form.kind === "tcp" ? "192.168.1.10:22" : "cloudflared"} />
            </label>
            <label className="row" style={{ gap: 8 }}>
              <input type="checkbox" checked={form.public} onChange={(e) => setForm({ ...form, public: e.target.checked })} /> <span>Show on the public status page</span>
            </label>
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button className="primary" disabled={!form.name.trim() || !form.target.trim()} onClick={create}>Create</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
