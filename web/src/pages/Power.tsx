import { useState } from "react";
import { apiGet, apiPost } from "../api";
import { useAuth } from "../auth";
import { hasPerm } from "../types";
import { SkeletonRows } from "../components/Skeleton";
import { useCachedGet } from "../useCachedGet";

interface Service {
  name: string;
  active: string;
  sub: string;
  description: string;
}

export default function Power() {
  const { user } = useAuth();
  const canPower = hasPerm(user, "power.use");
  const canServices = hasPerm(user, "services.manage");
  const {
    data,
    error: loadError,
    loading,
    reload: load,
  } = useCachedGet<{ services: Service[] }>("/api/power/services", { enabled: canServices });
  const services = data?.services ?? [];
  const [logs, setLogs] = useState<{ unit: string; text: string } | null>(null);
  const [error, setError] = useState("");
  const [busyUnit, setBusyUnit] = useState("");

  async function action(unit: string, act: "start" | "stop" | "restart") {
    setBusyUnit(unit);
    setError("");
    try {
      await apiPost("/api/power/services/action", { unit, action: act });
      await load();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusyUnit("");
    }
  }

  async function showLogs(unit: string) {
    try {
      const data = await apiGet(`/api/power/services/logs?unit=${encodeURIComponent(unit)}`);
      setLogs({ unit, text: data.logs });
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function powerAction(kind: "reboot" | "shutdown") {
    const verb = kind === "reboot" ? "Reboot" : "Shut down";
    if (!confirm(`${verb} the device now? Active sessions will drop.`)) return;
    try {
      await apiPost(`/api/power/${kind}`);
      alert(`${verb} command sent.`);
    } catch (e: any) {
      setError(e.message);
    }
  }

  return (
    <div>
      <h1 className="page-title">Power & Services</h1>
      <p className="page-sub">Control the device and its system services.</p>

      {canPower && (
        <div className="card" style={{ marginBottom: 14 }}>
          <div className="row spread">
            <div>
              <b>Device power</b>
              <div className="muted" style={{ fontSize: 12.5 }}>
                The web UI will be unreachable until the device is back.
              </div>
            </div>
            <div className="row">
              <button onClick={() => powerAction("reboot")}>Reboot</button>
              <button className="danger" onClick={() => powerAction("shutdown")}>
                Shut down
              </button>
            </div>
          </div>
        </div>
      )}

      {(error || loadError) && <div className="error" style={{ marginBottom: 10 }}>{error || loadError}</div>}

      {canServices && loading && (
        <div className="card" style={{ padding: 0 }}>
          <SkeletonRows count={7} />
        </div>
      )}

      {canServices && !loading && (
        <div className="card" style={{ padding: 0 }}>
          <table>
            <thead>
              <tr>
                <th>Service</th>
                <th>Status</th>
                <th>Description</th>
                <th style={{ width: 260 }} />
              </tr>
            </thead>
            <tbody>
              {services.map((s) => (
                <tr key={s.name}>
                  <td className="mono">{s.name}</td>
                  <td>
                    <span className="badge">
                      <span
                        className={`s-dot ${s.active === "active" ? "s-good" : s.active === "failed" ? "s-critical" : "s-muted"}`}
                      />
                      {s.active}/{s.sub}
                    </span>
                  </td>
                  <td className="muted">{s.description}</td>
                  <td>
                    <div className="row" style={{ justifyContent: "flex-end", gap: 6 }}>
                      <button disabled={busyUnit === s.name} onClick={() => action(s.name, "restart")}>
                        Restart
                      </button>
                      {s.active === "active" ? (
                        <button disabled={busyUnit === s.name} onClick={() => action(s.name, "stop")}>
                          Stop
                        </button>
                      ) : (
                        <button disabled={busyUnit === s.name} onClick={() => action(s.name, "start")}>
                          Start
                        </button>
                      )}
                      <button className="ghost" onClick={() => showLogs(s.name)}>
                        Logs
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {logs && (
        <div className="modal-backdrop" onClick={() => setLogs(null)}>
          <div className="card modal" style={{ width: "min(860px, 94vw)" }} onClick={(e) => e.stopPropagation()}>
            <div className="row spread">
              <h3 className="mono">{logs.unit}.service</h3>
              <button className="ghost" onClick={() => setLogs(null)}>
                Close
              </button>
            </div>
            <pre className="output" style={{ maxHeight: "60vh" }}>
              {logs.text || "(no output)"}
            </pre>
          </div>
        </div>
      )}
    </div>
  );
}
