import { useEffect, useRef, useState } from "react";
import { apiGet, wsUrl } from "../api";
import Sparkline from "../components/Sparkline";
import { fmtBytes, fmtUptime, type Stats } from "../types";

const HISTORY = 60; // ~2 minutes at 2s ticks

interface Proc {
  pid: number;
  name: string;
  user: string;
  cpu_percent: number;
  memory_percent: number;
}

function push(arr: number[], v: number): number[] {
  const next = [...arr, v];
  return next.length > HISTORY ? next.slice(next.length - HISTORY) : next;
}

export default function Dashboard() {
  const [stats, setStats] = useState<Stats | null>(null);
  const [info, setInfo] = useState<any>(null);
  const [procs, setProcs] = useState<Proc[]>([]);
  const [cpuHist, setCpuHist] = useState<number[]>([]);
  const [rxHist, setRxHist] = useState<number[]>([]);
  const [txHist, setTxHist] = useState<number[]>([]);
  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    apiGet("/api/dashboard/info").then(setInfo).catch(() => {});
    const loadProcs = () => apiGet("/api/dashboard/processes").then((d) => setProcs(d.processes)).catch(() => {});
    loadProcs();
    const t = setInterval(loadProcs, 10000);

    let closed = false;
    function connect() {
      const ws = new WebSocket(wsUrl("/api/dashboard/ws"));
      wsRef.current = ws;
      ws.onmessage = (e) => {
        const s: Stats = JSON.parse(e.data);
        setStats(s);
        setCpuHist((h) => push(h, s.cpu_percent));
        setRxHist((h) => push(h, s.net.rx_rate));
        setTxHist((h) => push(h, s.net.tx_rate));
      };
      ws.onclose = () => {
        if (!closed) setTimeout(connect, 3000);
      };
    }
    connect();
    return () => {
      closed = true;
      clearInterval(t);
      wsRef.current?.close();
    };
  }, []);

  const tempClass =
    stats?.temperature_c == null ? "s-muted" : stats.temperature_c > 80 ? "s-critical" : stats.temperature_c > 70 ? "s-warning" : "s-good";

  return (
    <div>
      <h1 className="page-title">Dashboard</h1>
      <p className="page-sub">
        {info ? `${info.hostname} · ${info.platform}` : "…"}
        {info && !info.is_raspberry_pi && " · (not a Pi — mock hardware)"}
      </p>

      <div className="grid tiles" style={{ marginBottom: 14 }}>
        <div className="card tile">
          <div className="label">CPU</div>
          <div className="value">{stats ? `${stats.cpu_percent.toFixed(0)}%` : "–"}</div>
          <div className="sub">
            {stats?.cpu_freq_mhz ? `${(stats.cpu_freq_mhz / 1000).toFixed(2)} GHz · ` : ""}
            load {stats ? stats.load_avg.map((l) => l.toFixed(2)).join(" ") : "–"}
          </div>
          <div className="meter">
            <div style={{ width: `${stats?.cpu_percent ?? 0}%` }} />
          </div>
        </div>

        <div className="card tile">
          <div className="label">Memory</div>
          <div className="value">{stats ? `${stats.memory.percent.toFixed(0)}%` : "–"}</div>
          <div className="sub">
            {stats ? `${fmtBytes(stats.memory.used)} / ${fmtBytes(stats.memory.total)}` : "–"}
          </div>
          <div className="meter">
            <div style={{ width: `${stats?.memory.percent ?? 0}%` }} />
          </div>
        </div>

        <div className="card tile">
          <div className="label">Disk /</div>
          <div className="value">{stats ? `${stats.disk.percent.toFixed(0)}%` : "–"}</div>
          <div className="sub">
            {stats ? `${fmtBytes(stats.disk.used)} / ${fmtBytes(stats.disk.total)}` : "–"}
          </div>
          <div className="meter">
            <div style={{ width: `${stats?.disk.percent ?? 0}%` }} />
          </div>
        </div>

        <div className="card tile">
          <div className="label">Temperature</div>
          <div className="value">
            {stats?.temperature_c != null ? `${stats.temperature_c.toFixed(1)}°C` : "n/a"}
          </div>
          <div className="sub">
            <span className="badge">
              <span className={`s-dot ${tempClass}`} />
              {stats?.temperature_c == null
                ? "no sensor"
                : stats.temperature_c > 80
                  ? "critical"
                  : stats.temperature_c > 70
                    ? "warm"
                    : "nominal"}
            </span>
          </div>
        </div>

        <div className="card tile">
          <div className="label">Uptime</div>
          <div className="value">{stats ? fmtUptime(stats.uptime_seconds) : "–"}</div>
          <div className="sub">{info ? `${info.cpu_count} cores · ${info.machine}` : "–"}</div>
        </div>
      </div>

      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))", marginBottom: 14 }}>
        <div className="card">
          <div className="row spread" style={{ marginBottom: 8 }}>
            <div className="label" style={{ color: "var(--muted)", fontSize: 12, textTransform: "uppercase", letterSpacing: "0.06em" }}>
              CPU usage — last {HISTORY * 2}s
            </div>
          </div>
          <Sparkline series={[{ name: "CPU", color: "var(--series-1)", values: cpuHist }]} format={(v) => `${v.toFixed(0)}%`} yMax={100} />
        </div>
        <div className="card">
          <div className="row spread" style={{ marginBottom: 8 }}>
            <div className="label" style={{ color: "var(--muted)", fontSize: 12, textTransform: "uppercase", letterSpacing: "0.06em" }}>
              Network — last {HISTORY * 2}s
            </div>
            <div className="row" style={{ gap: 12, fontSize: 12 }}>
              <span className="row" style={{ gap: 5 }}>
                <span style={{ width: 8, height: 8, borderRadius: "50%", background: "var(--series-1)" }} />
                <span className="muted">down</span>
              </span>
              <span className="row" style={{ gap: 5 }}>
                <span style={{ width: 8, height: 8, borderRadius: "50%", background: "var(--series-2)" }} />
                <span className="muted">up</span>
              </span>
            </div>
          </div>
          <Sparkline
            series={[
              { name: "down", color: "var(--series-1)", values: rxHist },
              { name: "up", color: "var(--series-2)", values: txHist },
            ]}
            format={(v) => `${fmtBytes(v)}/s`}
          />
        </div>
      </div>

      <div className="card">
        <div className="label" style={{ color: "var(--muted)", fontSize: 12, textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 8 }}>
          Top processes
        </div>
        <table>
          <thead>
            <tr>
              <th className="num">PID</th>
              <th>Name</th>
              <th>User</th>
              <th className="num">CPU %</th>
              <th className="num">Mem %</th>
            </tr>
          </thead>
          <tbody>
            {procs.map((p) => (
              <tr key={p.pid}>
                <td className="num mono">{p.pid}</td>
                <td>{p.name}</td>
                <td className="muted">{p.user}</td>
                <td className="num">{p.cpu_percent.toFixed(1)}</td>
                <td className="num">{p.memory_percent.toFixed(1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
