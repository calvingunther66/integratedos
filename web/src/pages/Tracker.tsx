import { useCallback, useEffect, useState } from "react";
import { apiDelete, apiGet, apiPost, wsUrl } from "../api";

interface Device {
  id: number;
  name: string;
  mac: string;
  kind: string;
  present: boolean;
  rssi: number | null;
  distance_m: number | null;
  proximity: string | null;
  last_seen: string | null;
  notify_arrive: boolean;
  notify_leave: boolean;
}

const KIND_ICON: Record<string, string> = { flipper: "🐬", phone: "📱", tag: "🏷️", generic: "📡" };

function signalBars(rssi: number | null): number {
  if (rssi == null) return 0;
  if (rssi >= -55) return 4;
  if (rssi >= -67) return 3;
  if (rssi >= -78) return 2;
  return 1;
}

function ago(iso: string | null): string {
  if (!iso) return "never";
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return `${Math.round(s)}s ago`;
  if (s < 3600) return `${Math.round(s / 60)}m ago`;
  if (s < 86400) return `${Math.round(s / 3600)}h ago`;
  return `${Math.round(s / 86400)}d ago`;
}

export default function Tracker() {
  const [tab, setTab] = useState<"live" | "findmy">("live");
  return (
    <div>
      <h1 className="page-title">Device Tracker</h1>
      <p className="page-sub">
        Live Bluetooth proximity, plus Apple Find My location history for a Flipper Zero (FindMyFlipper).
      </p>
      <div className="tabs">
        <button className={tab === "live" ? "active" : ""} onClick={() => setTab("live")}>
          Live (Bluetooth)
        </button>
        <button className={tab === "findmy" ? "active" : ""} onClick={() => setTab("findmy")}>
          Find My (location)
        </button>
      </div>
      {tab === "live" ? <LiveTab /> : <FindMyTab />}
    </div>
  );
}

/* ---------------- Live Bluetooth tab ---------------- */

function LiveTab() {
  const [status, setStatus] = useState<any>(null);
  const [devices, setDevices] = useState<Device[]>([]);
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);

  useEffect(() => {
    apiGet("/api/tracker/status").then(setStatus).catch(() => {});
    apiGet("/api/tracker/devices").then((d) => setDevices(d.devices)).catch(() => {});
    let closed = false;
    let ws: WebSocket;
    function connect() {
      ws = new WebSocket(wsUrl("/api/tracker/ws"));
      ws.onmessage = (e) => setDevices(JSON.parse(e.data).devices);
      ws.onclose = () => !closed && setTimeout(connect, 3000);
    }
    connect();
    return () => {
      closed = true;
      ws?.close();
    };
  }, []);

  const refresh = () => apiGet("/api/tracker/devices").then((d) => setDevices(d.devices)).catch(() => {});

  async function remove(id: number, name: string) {
    if (!confirm(`Stop tracking "${name}"?`)) return;
    try {
      await apiDelete(`/api/tracker/devices/${id}`);
      await refresh();
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function toggle(dev: Device, field: "notify_arrive" | "notify_leave") {
    try {
      await apiPost(`/api/tracker/devices/${dev.id}`, { [field]: !dev[field] });
      await refresh();
    } catch (e: any) {
      setError(e.message);
    }
  }

  return (
    <div>
      <div className="row spread" style={{ marginBottom: 12 }}>
        {status && (
          <span className="badge">
            <span className={`s-dot ${status.available ? "s-good" : "s-critical"}`} />
            {status.mock ? "BLE (mock — not on device)" : status.available ? "Bluetooth scanning" : "no BLE adapter"}
          </span>
        )}
        <button className="primary" onClick={() => setAdding(true)}>
          Track a device
        </button>
      </div>
      {error && <div className="error" style={{ marginBottom: 10 }}>{error}</div>}
      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(320px, 1fr))" }}>
        {devices.length === 0 && <div className="empty card">No devices tracked yet.</div>}
        {devices.map((dev) => (
          <DeviceCard key={dev.id} dev={dev} onRemove={remove} onToggle={toggle} />
        ))}
      </div>
      {adding && <AddDevice onClose={() => setAdding(false)} onAdded={refresh} />}
    </div>
  );
}

function DeviceCard({ dev, onRemove, onToggle }: { dev: Device; onRemove: (id: number, n: string) => void; onToggle: (d: Device, f: "notify_arrive" | "notify_leave") => void }) {
  const [history, setHistory] = useState<{ present: boolean; rssi: number | null }[]>([]);
  const bars = signalBars(dev.rssi);

  useEffect(() => {
    const load = () =>
      apiGet(`/api/tracker/devices/${dev.id}/history?limit=80`).then((d) => setHistory(d.samples)).catch(() => {});
    load();
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, [dev.id]);

  return (
    <div className="card" style={{ borderColor: dev.present ? "color-mix(in srgb, var(--good) 45%, transparent)" : undefined }}>
      <div className="row spread">
        <div className="row" style={{ gap: 10 }}>
          <span style={{ fontSize: 26 }}>{KIND_ICON[dev.kind] ?? "📡"}</span>
          <div>
            <b style={{ fontSize: 15 }}>{dev.name}</b>
            <div className="mono muted" style={{ fontSize: 11 }}>{dev.mac}</div>
          </div>
        </div>
        <button className="ghost" style={{ padding: "2px 8px" }} onClick={() => onRemove(dev.id, dev.name)}>✕</button>
      </div>

      <div className="row spread" style={{ marginTop: 14, alignItems: "flex-end" }}>
        <div>
          <span className="badge">
            <span className={`s-dot ${dev.present ? "s-good" : "s-muted"}`} />
            {dev.present ? (dev.proximity ?? "in range") : "out of range"}
          </span>
          <div className="muted" style={{ fontSize: 12, marginTop: 6 }}>
            {dev.present && dev.distance_m != null ? `≈ ${dev.distance_m} m · ${dev.rssi} dBm` : `last seen ${ago(dev.last_seen)}`}
          </div>
        </div>
        <div className="row" style={{ gap: 3, alignItems: "flex-end", height: 28 }}>
          {[1, 2, 3, 4].map((n) => (
            <span key={n} style={{ width: 6, height: 6 + n * 5, borderRadius: 2, background: n <= bars ? "var(--good)" : "var(--grid)" }} />
          ))}
        </div>
      </div>

      <HistoryStrip samples={history} />

      <div className="row" style={{ gap: 14, marginTop: 12, fontSize: 12.5 }}>
        <label className="row" style={{ gap: 6, cursor: "pointer" }}>
          <button type="button" className={`switch ${dev.notify_arrive ? "on" : ""}`} onClick={() => onToggle(dev, "notify_arrive")} aria-label="Notify on arrive" />
          Notify arrive
        </label>
        <label className="row" style={{ gap: 6, cursor: "pointer" }}>
          <button type="button" className={`switch ${dev.notify_leave ? "on" : ""}`} onClick={() => onToggle(dev, "notify_leave")} aria-label="Notify on leave" />
          Notify leave
        </label>
      </div>
    </div>
  );
}

/** A compact presence/signal history bar: green = in range (taller = stronger), grey = absent. */
function HistoryStrip({ samples }: { samples: { present: boolean; rssi: number | null }[] }) {
  if (samples.length === 0) return null;
  return (
    <div style={{ marginTop: 12 }}>
      <div className="muted" style={{ fontSize: 11, marginBottom: 4 }}>History (recent samples)</div>
      <div style={{ display: "flex", alignItems: "flex-end", gap: 1, height: 30 }}>
        {samples.map((s, i) => {
          const strength = s.rssi == null ? 0 : Math.max(0.15, Math.min(1, (s.rssi + 100) / 55));
          return (
            <span
              key={i}
              title={s.present ? `${s.rssi} dBm` : "out of range"}
              style={{
                flex: 1,
                minWidth: 2,
                height: `${s.present ? 15 + strength * 15 : 4}px`,
                background: s.present ? "var(--good)" : "var(--grid)",
                borderRadius: 1,
              }}
            />
          );
        })}
      </div>
    </div>
  );
}

/* ---------------- Find My tab ---------------- */

interface Beacon {
  id: number;
  name: string;
  last_polled: string | null;
  report_count: number;
  latest: { ts: string; lat: number; lon: number; accuracy: number } | null;
}

function FindMyTab() {
  const [status, setStatus] = useState<any>(null);
  const [beacons, setBeacons] = useState<Beacon[]>([]);
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);
  const [selected, setSelected] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      const [st, bs] = await Promise.all([apiGet("/api/tracker/findmy/status"), apiGet("/api/tracker/findmy/beacons")]);
      setStatus(st);
      setBeacons(bs.beacons);
      if (selected == null && bs.beacons.length) setSelected(bs.beacons[0].id);
    } catch (e: any) {
      setError(e.message);
    }
  }, [selected]);

  useEffect(() => {
    load();
  }, [load]);

  async function fetchNow(id: number) {
    setError("");
    try {
      const res = await apiPost(`/api/tracker/findmy/beacons/${id}/fetch`);
      await load();
      if (res.new_reports === 0) setError("No new location reports yet (Apple can take up to ~30 min for the first).");
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function remove(id: number, name: string) {
    if (!confirm(`Delete beacon "${name}" and its location history?`)) return;
    try {
      await apiDelete(`/api/tracker/findmy/beacons/${id}`);
      if (selected === id) setSelected(null);
      await load();
    } catch (e: any) {
      setError(e.message);
    }
  }

  return (
    <div>
      <div className="row spread" style={{ marginBottom: 12, flexWrap: "wrap", gap: 8 }}>
        {status && (
          <span className="badge">
            <span className={`s-dot ${status.mock ? "s-warning" : status.account_configured ? "s-good" : "s-critical"}`} />
            {status.mock
              ? "Find My (mock — not on device)"
              : status.account_configured
                ? "Find My ready"
                : status.library_available
                  ? "needs Apple account setup"
                  : "findmy library not installed"}
          </span>
        )}
        <button className="primary" onClick={() => setAdding(true)}>
          Add beacon
        </button>
      </div>

      {error && <div className="error" style={{ marginBottom: 10 }}>{error}</div>}

      {!status?.mock && !status?.account_configured && (
        <div className="card" style={{ marginBottom: 12 }}>
          <b>Set up the Find My workflow</b>
          <p className="muted" style={{ fontSize: 12.5, margin: "6px 0 0" }}>
            Install the <b>Anisette Server</b> from Smart Home &amp; Apps, flash <span className="mono">FindMyFlipper</span> keys
            onto your Flipper (Momentum broadcasts them automatically), then add the beacon's private key here. Full steps in
            docs/TRACKER.md.
          </p>
        </div>
      )}

      <div className="grid" style={{ gridTemplateColumns: "320px 1fr", alignItems: "start" }}>
        <div className="grid" style={{ gap: 10 }}>
          {beacons.length === 0 && <div className="empty card">No beacons yet.</div>}
          {beacons.map((b) => (
            <div
              key={b.id}
              className="card"
              style={{ cursor: "pointer", borderColor: selected === b.id ? "var(--accent)" : undefined }}
              onClick={() => setSelected(b.id)}
            >
              <div className="row spread">
                <b>🐬 {b.name}</b>
                <button className="ghost" style={{ padding: "2px 8px" }} onClick={(e) => { e.stopPropagation(); remove(b.id, b.name); }}>✕</button>
              </div>
              <div className="muted" style={{ fontSize: 12, marginTop: 6 }}>
                {b.latest ? `📍 ${b.latest.lat.toFixed(5)}, ${b.latest.lon.toFixed(5)} · ±${b.latest.accuracy}m` : "no location yet"}
              </div>
              <div className="row spread" style={{ marginTop: 8 }}>
                <span className="muted" style={{ fontSize: 11.5 }}>
                  {b.report_count} reports · {b.latest ? ago(b.latest.ts) : "—"}
                </span>
                <button onClick={(e) => { e.stopPropagation(); fetchNow(b.id); }}>Fetch now</button>
              </div>
            </div>
          ))}
        </div>

        {selected != null && (
          <BeaconMap
            beaconId={selected}
            version={beacons.find((b) => b.id === selected)?.report_count ?? 0}
          />
        )}
      </div>

      {adding && <AddBeacon onClose={() => setAdding(false)} onAdded={load} />}
    </div>
  );
}

function BeaconMap({ beaconId, version }: { beaconId: number; version: number }) {
  const [data, setData] = useState<{ name: string; distance_m: number; locations: any[] } | null>(null);
  const [hover, setHover] = useState<number | null>(null);

  useEffect(() => {
    apiGet(`/api/tracker/findmy/beacons/${beaconId}/history?limit=500`).then(setData).catch(() => setData(null));
  }, [beaconId, version]);

  if (!data) return <div className="card"><div className="empty">Loading…</div></div>;
  const locs = data.locations;
  if (locs.length === 0)
    return (
      <div className="card">
        <div className="empty">No location reports yet. Click "Fetch now" — Apple's first report can take up to ~30 min.</div>
      </div>
    );

  const lats = locs.map((l) => l.lat);
  const lons = locs.map((l) => l.lon);
  const minLat = Math.min(...lats), maxLat = Math.max(...lats);
  const minLon = Math.min(...lons), maxLon = Math.max(...lons);
  const pad = 0.0004;
  const W = 560, H = 360;
  const x = (lon: number) => ((lon - (minLon - pad)) / ((maxLon + pad) - (minLon - pad) || 1)) * W;
  const y = (lat: number) => H - ((lat - (minLat - pad)) / ((maxLat + pad) - (minLat - pad) || 1)) * H;
  const path = locs.map((l, i) => `${i === 0 ? "M" : "L"}${x(l.lon).toFixed(1)},${y(l.lat).toFixed(1)}`).join(" ");
  const latest = locs[locs.length - 1];

  return (
    <div className="card">
      <div className="row spread" style={{ marginBottom: 8 }}>
        <b>{data.name} — track</b>
        <span className="muted" style={{ fontSize: 12.5 }}>
          {locs.length} points · {(data.distance_m / 1000).toFixed(2)} km travelled
        </span>
      </div>
      <div style={{ background: "var(--page)", border: "1px solid var(--grid)", borderRadius: 8, overflow: "hidden" }}>
        <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", display: "block" }} onMouseLeave={() => setHover(null)}>
          <path d={path} fill="none" stroke="var(--series-1)" strokeWidth={2} strokeLinejoin="round" vectorEffect="non-scaling-stroke" opacity={0.8} />
          {locs.map((l, i) => (
            <circle
              key={i}
              cx={x(l.lon)}
              cy={y(l.lat)}
              r={i === locs.length - 1 ? 6 : 3}
              fill={i === locs.length - 1 ? "var(--good)" : "var(--series-1)"}
              stroke="var(--surface)"
              strokeWidth={1}
              onMouseEnter={() => setHover(i)}
            />
          ))}
        </svg>
      </div>
      <div className="row spread" style={{ marginTop: 8 }}>
        <span className="muted" style={{ fontSize: 12 }}>
          {hover != null
            ? `${new Date(locs[hover].ts).toLocaleString()} · ±${locs[hover].accuracy}m`
            : `Latest: ${new Date(latest.ts).toLocaleString()}`}
        </span>
        <a className="btn" href={`https://www.openstreetmap.org/?mlat=${latest.lat}&mlon=${latest.lon}#map=17/${latest.lat}/${latest.lon}`} target="_blank" rel="noreferrer">
          Open latest in map ↗
        </a>
      </div>
    </div>
  );
}

/* ---------------- dialogs ---------------- */

function AddDevice({ onClose, onAdded }: { onClose: () => void; onAdded: () => void }) {
  const [form, setForm] = useState({ name: "Flipper Zero", mac: "", kind: "flipper", notify_arrive: false, notify_leave: true });
  const [nearby, setNearby] = useState<any[]>([]);
  const [scanning, setScanning] = useState(false);
  const [error, setError] = useState("");

  async function generateMac() {
    try {
      const d = await apiGet("/api/tracker/generate-mac");
      setForm((f) => ({ ...f, mac: d.mac }));
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function scan() {
    setScanning(true);
    try {
      const d = await apiGet("/api/tracker/scan");
      setNearby(d.devices);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setScanning(false);
    }
  }

  useEffect(() => {
    scan();
  }, []);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await apiPost("/api/tracker/devices", form);
      onAdded();
      onClose();
    } catch (err: any) {
      setError(err.message);
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <form className="card modal" style={{ width: "min(560px, 94vw)" }} onClick={(e) => e.stopPropagation()} onSubmit={save}>
        <h3>Track a device</h3>
        <label className="field">
          Name
          <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
        </label>
        <label className="field">
          MAC address
          <div className="row" style={{ gap: 6 }}>
            <input className="mono" style={{ flex: 1 }} placeholder="aa:bb:cc:dd:ee:ff" value={form.mac} onChange={(e) => setForm({ ...form, mac: e.target.value })} />
            <button type="button" onClick={generateMac}>Generate</button>
          </div>
        </label>
        <label className="field">
          Type
          <select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
            <option value="flipper">Flipper Zero</option>
            <option value="phone">Phone</option>
            <option value="tag">Tag / beacon</option>
            <option value="generic">Other</option>
          </select>
        </label>
        <div className="field">
          <div className="row spread">
            <span>Nearby Bluetooth devices</span>
            <button type="button" className="ghost" onClick={scan} disabled={scanning}>{scanning ? "Scanning…" : "Rescan"}</button>
          </div>
          <div style={{ maxHeight: 160, overflow: "auto", border: "1px solid var(--grid)", borderRadius: 8 }}>
            {nearby.length === 0 && <div className="empty" style={{ padding: 14 }}>No devices in range.</div>}
            {nearby.map((n) => (
              <div key={n.mac} className="nav-item" style={{ borderRadius: 0, justifyContent: "space-between" }} onClick={() => setForm({ ...form, mac: n.mac, name: n.name !== "(unknown)" ? n.name : form.name })}>
                <span><span className="mono" style={{ fontSize: 11.5 }}>{n.mac}</span> <span className="muted">{n.name}</span></span>
                <span className="muted" style={{ fontSize: 11.5 }}>{n.tracked ? "tracked" : `${n.rssi} dBm`}</span>
              </div>
            ))}
          </div>
        </div>
        {error && <div className="error">{error}</div>}
        <div className="row" style={{ justifyContent: "flex-end" }}>
          <button type="button" className="ghost" onClick={onClose}>Cancel</button>
          <button className="primary" disabled={!form.name || !form.mac}>Track</button>
        </div>
      </form>
    </div>
  );
}

function AddBeacon({ onClose, onAdded }: { onClose: () => void; onAdded: () => void }) {
  const [name, setName] = useState("Flipper Zero");
  const [key, setKey] = useState("");
  const [error, setError] = useState("");

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await apiPost("/api/tracker/findmy/beacons", { name, private_key: key.trim() });
      onAdded();
      onClose();
    } catch (err: any) {
      setError(err.message);
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <form className="card modal" style={{ width: "min(560px, 94vw)" }} onClick={(e) => e.stopPropagation()} onSubmit={save}>
        <h3>Add a Find My beacon</h3>
        <p className="muted" style={{ fontSize: 12.5, marginTop: 0 }}>
          Paste the beacon's <b>private key</b> (base64) from FindMyFlipper's key export. Momentum broadcasts it automatically.
        </p>
        <label className="field">
          Name
          <input value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="field">
          Private key (base64)
          <textarea className="mono" rows={3} placeholder="e.g. Xr7f…=" value={key} onChange={(e) => setKey(e.target.value)} />
        </label>
        {error && <div className="error">{error}</div>}
        <div className="row" style={{ justifyContent: "flex-end" }}>
          <button type="button" className="ghost" onClick={onClose}>Cancel</button>
          <button className="primary" disabled={!name || key.trim().length < 8}>Add beacon</button>
        </div>
      </form>
    </div>
  );
}
