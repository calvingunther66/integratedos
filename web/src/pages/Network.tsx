import { useCallback, useEffect, useState } from "react";
import { apiDelete, apiGet, apiPost } from "../api";
import JobConsole from "../components/JobConsole";

export default function Network() {
  return (
    <div>
      <h1 className="page-title">Network</h1>
      <p className="page-sub">Public hostnames, private VPN access, and Wake-on-LAN.</p>
      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(360px, 1fr))", alignItems: "start" }}>
        <TunnelCard />
        <TailscaleCard />
        <WolCard />
      </div>
    </div>
  );
}

function TunnelCard() {
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const [output, setOutput] = useState("");
  const [form, setForm] = useState({ hostname: "", port: 8123 });
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setData(await apiGet("/api/network/tunnel"));
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const res = await apiPost("/api/network/tunnel/hostnames", form);
      setOutput(res.output ?? "");
      setForm({ hostname: "", port: 8123 });
      await load();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function remove(hostname: string) {
    if (!confirm(`Remove public hostname ${hostname}?`)) return;
    setError("");
    try {
      await apiDelete(`/api/network/tunnel/hostnames/${encodeURIComponent(hostname)}`);
      await load();
    } catch (err: any) {
      setError(err.message);
    }
  }

  return (
    <div className="card">
      <h3 style={{ marginTop: 0 }}>Cloudflare Tunnel hostnames</h3>
      <p className="muted" style={{ fontSize: 12.5, marginTop: 0 }}>
        Publish a local service (like Home Assistant on :8123) at a public HTTPS hostname on your
        domain — no open ports. DNS is created automatically.
      </p>
      {error && <div className="error" style={{ marginBottom: 8 }}>{error}</div>}
      {data && !data.available && (
        <span className="badge">
          <span className="s-dot s-critical" />
          cloudflared not installed
        </span>
      )}
      {data?.error && <div className="muted" style={{ fontSize: 12.5 }}>{data.error}</div>}
      <table>
        <tbody>
          {(data?.rules ?? []).map((r: any) => (
            <tr key={r.hostname}>
              <td className="mono">{r.hostname}</td>
              <td className="num mono">:{r.port}</td>
              <td style={{ textAlign: "right" }}>
                {r.port !== 8420 && (
                  <button className="ghost" onClick={() => remove(r.hostname)}>
                    ✕
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <form className="row" style={{ marginTop: 10 }} onSubmit={add}>
        <input
          style={{ flex: 1, minWidth: 160 }}
          placeholder="home.calvingunther.com"
          value={form.hostname}
          onChange={(e) => setForm({ ...form, hostname: e.target.value })}
        />
        <input
          type="number"
          style={{ width: 90 }}
          min={1}
          max={65535}
          value={form.port}
          onChange={(e) => setForm({ ...form, port: Number(e.target.value) })}
        />
        <button className="primary" disabled={busy || !form.hostname}>
          Add
        </button>
      </form>
      {output && <pre className="output" style={{ marginTop: 10, maxHeight: 140 }}>{output}</pre>}
    </div>
  );
}

function TailscaleCard() {
  const [st, setSt] = useState<any>(null);
  const [error, setError] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setSt(await apiGet("/api/network/tailscale"));
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function act(action: "up" | "down") {
    setError("");
    try {
      const res = await apiPost(`/api/network/tailscale/${action}`);
      setJobId(res.job_id);
    } catch (e: any) {
      setError(e.message);
    }
  }

  return (
    <div className="card">
      <h3 style={{ marginTop: 0 }}>Tailscale VPN</h3>
      <p className="muted" style={{ fontSize: 12.5, marginTop: 0 }}>
        Private, encrypted access to the Pi (SSH, staging servers, anything) from your own devices —
        without exposing more public hostnames.
      </p>
      {error && <div className="error" style={{ marginBottom: 8 }}>{error}</div>}
      {st && !st.installed && (
        <span className="badge">
          <span className="s-dot s-critical" />
          not installed — re-run deploy/install.sh
        </span>
      )}
      {st?.installed && (
        <>
          <div className="row" style={{ gap: 8, marginBottom: 10 }}>
            <span className="badge">
              <span className={`s-dot ${st.running ? "s-good" : "s-muted"}`} />
              {st.running ? `connected · ${st.ip}` : "disconnected"}
            </span>
            {st.running ? (
              <button onClick={() => act("down")}>Disconnect</button>
            ) : (
              <button className="primary" onClick={() => act("up")}>
                Connect
              </button>
            )}
            <button className="ghost" onClick={load}>
              Refresh
            </button>
          </div>
          {st.running && st.peers?.length > 0 && (
            <table>
              <thead>
                <tr>
                  <th>Device</th>
                  <th>Tailscale IP</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {st.peers.map((p: any) => (
                  <tr key={p.ip}>
                    <td>{p.hostname} <span className="muted">({p.os})</span></td>
                    <td className="mono">{p.ip}</td>
                    <td>
                      <span className="badge">
                        <span className={`s-dot ${p.online ? "s-good" : "s-muted"}`} />
                        {p.online ? "online" : "offline"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
      {jobId && (
        <div style={{ marginTop: 10 }}>
          <JobConsole jobsBase="/api/network/jobs" jobId={jobId} height={160} onDone={() => load()} />
          <p className="muted" style={{ fontSize: 12 }}>
            First connection prints a login URL above — open it to authorize this device.
          </p>
        </div>
      )}
    </div>
  );
}

function WolCard() {
  const [hosts, setHosts] = useState<any[]>([]);
  const [error, setError] = useState("");
  const [woken, setWoken] = useState<number | null>(null);
  const [form, setForm] = useState({ name: "", mac: "", broadcast: "255.255.255.255" });

  const load = useCallback(async () => {
    try {
      const data = await apiGet("/api/network/wol");
      setHosts(data.hosts);
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await apiPost("/api/network/wol", form);
      setForm({ name: "", mac: "", broadcast: "255.255.255.255" });
      await load();
    } catch (err: any) {
      setError(err.message);
    }
  }

  async function wake(id: number) {
    setError("");
    try {
      await apiPost(`/api/network/wol/${id}/wake`);
      setWoken(id);
      setTimeout(() => setWoken(null), 2500);
    } catch (err: any) {
      setError(err.message);
    }
  }

  async function remove(id: number) {
    try {
      await apiDelete(`/api/network/wol/${id}`);
      await load();
    } catch (err: any) {
      setError(err.message);
    }
  }

  return (
    <div className="card">
      <h3 style={{ marginTop: 0 }}>Wake-on-LAN</h3>
      <p className="muted" style={{ fontSize: 12.5, marginTop: 0 }}>
        Wake up your PC or server from anywhere — the Pi sends the magic packet on your LAN.
      </p>
      {error && <div className="error" style={{ marginBottom: 8 }}>{error}</div>}
      <table>
        <tbody>
          {hosts.map((h) => (
            <tr key={h.id}>
              <td>
                <b style={{ color: "var(--ink)" }}>{h.name}</b>
                <div className="mono muted" style={{ fontSize: 11 }}>
                  {h.mac}
                </div>
              </td>
              <td style={{ textAlign: "right" }}>
                <div className="row" style={{ justifyContent: "flex-end", gap: 6 }}>
                  <button className="primary" onClick={() => wake(h.id)}>
                    {woken === h.id ? "Packet sent ✓" : "Wake"}
                  </button>
                  <button className="ghost" onClick={() => remove(h.id)}>
                    ✕
                  </button>
                </div>
              </td>
            </tr>
          ))}
          {hosts.length === 0 && (
            <tr>
              <td className="empty">No machines yet.</td>
            </tr>
          )}
        </tbody>
      </table>
      <form style={{ marginTop: 10, display: "flex", flexDirection: "column", gap: 8 }} onSubmit={add}>
        <div className="row">
          <input
            style={{ flex: 1 }}
            placeholder="Name (e.g. Desktop PC)"
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
          />
          <input
            className="mono"
            style={{ width: 170 }}
            placeholder="aa:bb:cc:dd:ee:ff"
            value={form.mac}
            onChange={(e) => setForm({ ...form, mac: e.target.value })}
          />
          <button className="primary" disabled={!form.name || !form.mac}>
            Add
          </button>
        </div>
      </form>
    </div>
  );
}
