import { useCallback, useEffect, useState } from "react";
import { apiDelete, apiGet, apiPatch, apiPost } from "../api";
import Sparkline from "../components/Sparkline";

interface Reading { ts: string; value: number; }
interface Sensor {
  id: number; name: string; kind: string; address: string; channel: string;
  unit: string; enabled: boolean; last_value: number | null; last_read: string | null;
  history: Reading[];
}
interface KindSpec { label: string; channels: Record<string, string>; needs_address: boolean; }
interface Status { available: boolean; mock: boolean; poll_seconds: number; kinds: Record<string, KindSpec>; }

export default function Sensors() {
  const [sensors, setSensors] = useState<Sensor[]>([]);
  const [status, setStatus] = useState<Status | null>(null);
  const [error, setError] = useState("");
  const [form, setForm] = useState<{ name: string; kind: string; address: string; channel: string } | null>(null);
  const [found, setFound] = useState<{ kind: string; address: string; label: string }[]>([]);

  const load = useCallback(async () => {
    try {
      const [ls, st] = await Promise.all([apiGet("/api/sensors"), apiGet("/api/sensors/status")]);
      setSensors(ls.sensors);
      setStatus(st);
    } catch (e: any) { setError(e.message); }
  }, []);
  useEffect(() => { load(); }, [load]);

  // Light polling so cards fill in as the background sampler runs.
  useEffect(() => {
    const t = setInterval(() => apiGet("/api/sensors").then((d) => setSensors(d.sensors)).catch(() => {}), 8000);
    return () => clearInterval(t);
  }, []);

  const kinds = status?.kinds ?? {};

  async function openForm() {
    const first = Object.keys(kinds)[0] ?? "mock";
    setForm({ name: "", kind: first, address: "", channel: Object.keys(kinds[first]?.channels ?? { value: "" })[0] });
    try { setFound((await apiGet("/api/sensors/discover")).found); } catch { setFound([]); }
  }

  async function add() {
    if (!form) return;
    setError("");
    try {
      await apiPost("/api/sensors", form);
      setForm(null);
      await load();
    } catch (e: any) { setError(e.message); }
  }
  async function readNow(s: Sensor) { await apiPost(`/api/sensors/${s.id}/read`); await load(); }
  async function toggle(s: Sensor) { await apiPatch(`/api/sensors/${s.id}`, { enabled: !s.enabled }); await load(); }
  async function remove(s: Sensor) { if (confirm(`Remove "${s.name}"?`)) { await apiDelete(`/api/sensors/${s.id}`); await load(); } }

  return (
    <div>
      <div className="row spread" style={{ marginBottom: 6, flexWrap: "wrap", gap: 8 }}>
        <div>
          <h1 className="page-title">Sensors</h1>
          <p className="page-sub" style={{ marginBottom: 0 }}>
            1-Wire, I²C and SoC sensors, sampled every {status?.poll_seconds ?? 30}s with rolling history.
          </p>
        </div>
        <div className="row" style={{ gap: 8 }}>
          {status && <span className="badge"><span className={`s-dot ${status.available ? "s-good" : "s-muted"}`} />{status.mock ? "mock (not on device)" : "sensors ready"}</span>}
          <button className="primary" onClick={openForm}>Add sensor</button>
        </div>
      </div>

      {error && <div className="error" style={{ marginBottom: 10 }}>{error}</div>}
      {sensors.length === 0 && <div className="card muted">No sensors yet.</div>}

      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(320px, 1fr))" }}>
        {sensors.map((s) => (
          <div key={s.id} className="card">
            <div className="row spread">
              <div>
                <b style={{ fontSize: 15 }}>{s.name}</b>
                <div className="mono" style={{ fontSize: 11.5, color: "var(--muted)" }}>{s.kind} · {s.channel}{s.address ? ` · ${s.address}` : ""}</div>
              </div>
              <button className={`switch ${s.enabled ? "on" : ""}`} onClick={() => toggle(s)} aria-label="toggle" />
            </div>
            <div style={{ margin: "10px 0 4px", display: "flex", alignItems: "baseline", gap: 6 }}>
              <span style={{ fontSize: 26, fontWeight: 700 }}>{s.last_value != null ? s.last_value : "—"}</span>
              <span className="muted" style={{ fontSize: 13 }}>{s.unit}</span>
            </div>
            {s.history.length > 1 ? (
              <Sparkline
                series={[{ name: s.channel, color: "var(--series-1)", values: s.history.map((h) => h.value) }]}
                format={(v) => `${v.toFixed(1)}${s.unit}`}
                height={54}
              />
            ) : (
              <div className="muted" style={{ fontSize: 12, padding: "10px 0" }}>Collecting history…</div>
            )}
            <div className="row spread" style={{ marginTop: 8 }}>
              <span className="muted" style={{ fontSize: 11.5 }}>{s.last_read ? `read ${new Date(s.last_read).toLocaleTimeString()}` : "never read"}</span>
              <div className="row" style={{ gap: 6 }}>
                <button className="ghost" onClick={() => readNow(s)}>Read now</button>
                <button className="ghost" onClick={() => remove(s)}>Remove</button>
              </div>
            </div>
          </div>
        ))}
      </div>

      {form && (
        <div className="modal-backdrop" onClick={() => setForm(null)}>
          <div className="card modal" onClick={(e) => e.stopPropagation()}>
            <div className="row spread"><h3 style={{ marginTop: 0 }}>Add sensor</h3><button className="ghost" onClick={() => setForm(null)}>Close</button></div>

            {found.length > 0 && (
              <div>
                <div className="label" style={{ fontSize: 11, textTransform: "uppercase", letterSpacing: "0.08em", color: "var(--muted)", marginBottom: 6 }}>Detected</div>
                <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
                  {found.map((f, i) => (
                    <button key={i} className="ghost" onClick={() => setForm({ ...form, kind: f.kind, address: f.address, channel: Object.keys(kinds[f.kind]?.channels ?? { value: "" })[0] })}>{f.label}</button>
                  ))}
                </div>
              </div>
            )}

            <label className="field"><span>Name</span><input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Living room temp" /></label>
            <div className="row" style={{ gap: 8 }}>
              <label className="field" style={{ flex: 1 }}><span>Kind</span>
                <select value={form.kind} onChange={(e) => { const k = e.target.value; setForm({ ...form, kind: k, channel: Object.keys(kinds[k]?.channels ?? { value: "" })[0] }); }}>
                  {Object.entries(kinds).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
                </select>
              </label>
              <label className="field" style={{ flex: 1 }}><span>Channel</span>
                <select value={form.channel} onChange={(e) => setForm({ ...form, channel: e.target.value })}>
                  {Object.keys(kinds[form.kind]?.channels ?? { value: "" }).map((c) => <option key={c}>{c}</option>)}
                </select>
              </label>
            </div>
            {kinds[form.kind]?.needs_address && (
              <label className="field"><span>Address <span className="muted">(1-Wire id or I²C address)</span></span><input className="mono" value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} placeholder="28-00000a1b2c3d" /></label>
            )}
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button className="primary" disabled={!form.name.trim()} onClick={add}>Add</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
