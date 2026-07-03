import { useCallback, useEffect, useRef, useState } from "react";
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

interface Nearby {
  mac: string;
  name: string;
  rssi: number;
  distance_m: number;
  proximity: string;
  tracked: boolean;
}

const KIND_ICON: Record<string, string> = {
  flipper: "🐬",
  phone: "📱",
  tag: "🏷️",
  generic: "📡",
};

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
  const [status, setStatus] = useState<any>(null);
  const [devices, setDevices] = useState<Device[]>([]);
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);

  const loadStatus = useCallback(async () => {
    try {
      setStatus(await apiGet("/api/tracker/status"));
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    loadStatus();
    apiGet("/api/tracker/devices").then((d) => setDevices(d.devices)).catch(() => {});

    let closed = false;
    function connect() {
      const ws = new WebSocket(wsUrl("/api/tracker/ws"));
      wsRef.current = ws;
      ws.onmessage = (e) => setDevices(JSON.parse(e.data).devices);
      ws.onclose = () => {
        if (!closed) setTimeout(connect, 3000);
      };
    }
    connect();
    return () => {
      closed = true;
      wsRef.current?.close();
    };
  }, [loadStatus]);

  async function refresh() {
    apiGet("/api/tracker/devices").then((d) => setDevices(d.devices)).catch(() => {});
  }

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
      <div className="row spread" style={{ marginBottom: 10, flexWrap: "wrap", gap: 8 }}>
        <div>
          <h1 className="page-title">Device Tracker</h1>
          <p className="page-sub" style={{ marginBottom: 0 }}>
            Track a Flipper Zero or any Bluetooth device like an AirTag — presence, signal, and last seen.
          </p>
        </div>
        <div className="row">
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
      </div>

      {error && <div className="error" style={{ marginBottom: 10 }}>{error}</div>}

      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(300px, 1fr))" }}>
        {devices.length === 0 && <div className="empty card">No devices tracked yet. Click "Track a device".</div>}
        {devices.map((dev) => {
          const bars = signalBars(dev.rssi);
          return (
            <div key={dev.id} className="card" style={{ borderColor: dev.present ? "color-mix(in srgb, var(--good) 45%, transparent)" : undefined }}>
              <div className="row spread">
                <div className="row" style={{ gap: 10 }}>
                  <span style={{ fontSize: 26 }}>{KIND_ICON[dev.kind] ?? "📡"}</span>
                  <div>
                    <b style={{ fontSize: 15 }}>{dev.name}</b>
                    <div className="mono muted" style={{ fontSize: 11 }}>{dev.mac}</div>
                  </div>
                </div>
                <button className="ghost" style={{ padding: "2px 8px" }} onClick={() => remove(dev.id, dev.name)}>
                  ✕
                </button>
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
                <div className="row" style={{ gap: 3, alignItems: "flex-end", height: 28 }} title={dev.rssi != null ? `${dev.rssi} dBm` : "no signal"}>
                  {[1, 2, 3, 4].map((n) => (
                    <span
                      key={n}
                      style={{
                        width: 6,
                        height: 6 + n * 5,
                        borderRadius: 2,
                        background: n <= bars ? "var(--good)" : "var(--grid)",
                      }}
                    />
                  ))}
                </div>
              </div>

              <div className="row" style={{ gap: 14, marginTop: 12, fontSize: 12.5 }}>
                <label className="row" style={{ gap: 6, cursor: "pointer" }}>
                  <button type="button" className={`switch ${dev.notify_arrive ? "on" : ""}`} onClick={() => toggle(dev, "notify_arrive")} aria-label="Notify on arrive" />
                  Notify arrive
                </label>
                <label className="row" style={{ gap: 6, cursor: "pointer" }}>
                  <button type="button" className={`switch ${dev.notify_leave ? "on" : ""}`} onClick={() => toggle(dev, "notify_leave")} aria-label="Notify on leave" />
                  Notify leave
                </label>
              </div>
            </div>
          );
        })}
      </div>

      {adding && <AddDevice onClose={() => setAdding(false)} onAdded={refresh} />}
    </div>
  );
}

function AddDevice({ onClose, onAdded }: { onClose: () => void; onAdded: () => void }) {
  const [form, setForm] = useState({ name: "Flipper Zero", mac: "", kind: "flipper", notify_arrive: false, notify_leave: true });
  const [nearby, setNearby] = useState<Nearby[]>([]);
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
    setError("");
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
        <p className="muted" style={{ fontSize: 12.5, marginTop: 0 }}>
          Generate a MAC for your Flipper Zero's BLE, or pick a nearby device below.
        </p>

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
            <button type="button" className="ghost" onClick={scan} disabled={scanning}>
              {scanning ? "Scanning…" : "Rescan"}
            </button>
          </div>
          <div style={{ maxHeight: 180, overflow: "auto", border: "1px solid var(--grid)", borderRadius: 8 }}>
            {nearby.length === 0 && <div className="empty" style={{ padding: 14 }}>No devices in range.</div>}
            {nearby.map((n) => (
              <div
                key={n.mac}
                className="nav-item"
                style={{ borderRadius: 0, justifyContent: "space-between" }}
                onClick={() => setForm({ ...form, mac: n.mac, name: n.name !== "(unknown)" ? n.name : form.name })}
              >
                <span>
                  <span className="mono" style={{ fontSize: 11.5 }}>{n.mac}</span>{" "}
                  <span className="muted">{n.name}</span>
                </span>
                <span className="muted" style={{ fontSize: 11.5 }}>
                  {n.tracked ? "tracked" : `${n.rssi} dBm`}
                </span>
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
