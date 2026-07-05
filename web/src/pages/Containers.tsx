import { useCallback, useEffect, useState } from "react";
import { apiDelete, apiGet, apiPost } from "../api";
import { useAuth } from "../auth";
import { hasPerm } from "../types";
import JobConsole from "../components/JobConsole";

interface Container { id: string; name: string; image: string; state: string; status: string; ports: string; }
interface Image { id: string; repository: string; tag: string; size: string; }

export default function Containers() {
  const { user } = useAuth();
  const canManage = hasPerm(user, "containers.manage");
  const [tab, setTab] = useState<"containers" | "images">("containers");
  const [containers, setContainers] = useState<Container[]>([]);
  const [images, setImages] = useState<Image[]>([]);
  const [docker, setDocker] = useState<{ docker_available: boolean; mock: boolean } | null>(null);
  const [error, setError] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);
  const [logs, setLogs] = useState<{ name: string; text: string } | null>(null);
  const [pull, setPull] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [cs, im, st] = await Promise.all([apiGet("/api/containers"), apiGet("/api/containers/images"), apiGet("/api/containers/status")]);
      setContainers(cs.containers);
      setImages(im.images);
      setDocker(st);
    } catch (e: any) { setError(e.message); }
  }, []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    const t = setInterval(() => apiGet("/api/containers").then((d) => setContainers(d.containers)).catch(() => {}), 10000);
    return () => clearInterval(t);
  }, []);

  async function run(fn: () => Promise<any>) {
    setError("");
    try { const d = await fn(); if (d?.job_id) setJobId(d.job_id); await load(); }
    catch (e: any) { setError(e.message); }
  }
  async function showLogs(c: Container) {
    try { const d = await apiGet(`/api/containers/${c.id}/logs`); setLogs({ name: c.name, text: d.logs }); }
    catch (e: any) { setError(e.message); }
  }
  async function doPull() {
    if (!pull?.trim()) return;
    await run(() => apiPost("/api/containers/pull", { image: pull.trim() }));
    setPull(null);
  }

  const running = (s: string) => s === "running";

  return (
    <div>
      <div className="row spread" style={{ marginBottom: 6, flexWrap: "wrap", gap: 8 }}>
        <div>
          <h1 className="page-title">Containers</h1>
          <p className="page-sub" style={{ marginBottom: 0 }}>
            Every Docker container and image on the Pi — start, stop, remove, view logs, and pull images.
          </p>
        </div>
        <div className="row" style={{ gap: 8 }}>
          {docker && <span className="badge"><span className={`s-dot ${docker.docker_available ? "s-good" : "s-critical"}`} />{docker.mock ? "Docker (mock)" : docker.docker_available ? "Docker ready" : "Docker not installed"}</span>}
          {canManage && <button className="primary" onClick={() => setPull("")}>Pull image</button>}
        </div>
      </div>

      {error && <div className="error" style={{ marginBottom: 10 }}>{error}</div>}

      <div className="tabs">
        <button className={tab === "containers" ? "active" : ""} onClick={() => setTab("containers")}>Containers ({containers.length})</button>
        <button className={tab === "images" ? "active" : ""} onClick={() => setTab("images")}>Images ({images.length})</button>
      </div>

      {tab === "containers" && (
        <div className="card" style={{ padding: 0, overflowX: "auto" }}>
          <table>
            <thead><tr><th>Name</th><th>Image</th><th>State</th><th>Status</th><th>Ports</th><th></th></tr></thead>
            <tbody>
              {containers.map((c) => (
                <tr key={c.id}>
                  <td><b>{c.name}</b><div className="mono" style={{ fontSize: 11, color: "var(--muted)" }}>{c.id}</div></td>
                  <td className="mono" style={{ fontSize: 12 }}>{c.image}</td>
                  <td><span className="badge"><span className={`s-dot ${running(c.state) ? "s-good" : "s-muted"}`} />{c.state}</span></td>
                  <td style={{ fontSize: 12 }}>{c.status}</td>
                  <td className="mono" style={{ fontSize: 11 }}>{c.ports || "—"}</td>
                  <td className="num">
                    <div className="row" style={{ gap: 5, justifyContent: "flex-end", flexWrap: "nowrap" }}>
                      <button className="ghost" onClick={() => showLogs(c)}>Logs</button>
                      {canManage && (running(c.state) ? (
                        <button onClick={() => run(() => apiPost(`/api/containers/${c.id}/action`, { action: "stop" }))}>Stop</button>
                      ) : (
                        <button className="primary" onClick={() => run(() => apiPost(`/api/containers/${c.id}/action`, { action: "start" }))}>Start</button>
                      ))}
                      {canManage && <button onClick={() => run(() => apiPost(`/api/containers/${c.id}/action`, { action: "restart" }))}>Restart</button>}
                      {canManage && <button className="ghost" onClick={() => { if (confirm(`Remove container ${c.name}?`)) run(() => apiPost(`/api/containers/${c.id}/action`, { action: "remove" })); }}>Remove</button>}
                    </div>
                  </td>
                </tr>
              ))}
              {containers.length === 0 && <tr><td colSpan={6} className="empty">No containers.</td></tr>}
            </tbody>
          </table>
        </div>
      )}

      {tab === "images" && (
        <div className="card" style={{ padding: 0, overflowX: "auto" }}>
          <table>
            <thead><tr><th>Repository</th><th>Tag</th><th>ID</th><th className="num">Size</th><th></th></tr></thead>
            <tbody>
              {images.map((i) => (
                <tr key={i.id}>
                  <td><b>{i.repository}</b></td>
                  <td className="mono" style={{ fontSize: 12 }}>{i.tag}</td>
                  <td className="mono" style={{ fontSize: 11, color: "var(--muted)" }}>{i.id}</td>
                  <td className="num">{i.size}</td>
                  <td className="num">{canManage && <button className="ghost" onClick={() => { if (confirm(`Remove image ${i.repository}:${i.tag}?`)) run(() => apiDelete(`/api/containers/images/${i.id}`)); }}>Remove</button>}</td>
                </tr>
              ))}
              {images.length === 0 && <tr><td colSpan={5} className="empty">No images.</td></tr>}
            </tbody>
          </table>
        </div>
      )}

      {jobId && (
        <div className="card" style={{ marginTop: 14 }}>
          <h3 style={{ marginTop: 0 }}>Job output</h3>
          <JobConsole jobsBase="/api/containers/jobs" jobId={jobId} onDone={() => load()} />
        </div>
      )}

      {pull !== null && (
        <div className="modal-backdrop" onClick={() => setPull(null)}>
          <div className="card modal" onClick={(e) => e.stopPropagation()}>
            <div className="row spread"><h3 style={{ marginTop: 0 }}>Pull an image</h3><button className="ghost" onClick={() => setPull(null)}>Close</button></div>
            <label className="field"><span>Image reference</span><input className="mono" value={pull} onChange={(e) => setPull(e.target.value)} placeholder="nginx:latest" /></label>
            <div className="row" style={{ justifyContent: "flex-end" }}><button className="primary" disabled={!pull.trim()} onClick={doPull}>Pull</button></div>
          </div>
        </div>
      )}

      {logs && (
        <div className="modal-backdrop" onClick={() => setLogs(null)}>
          <div className="card modal" style={{ width: "min(860px, 94vw)" }} onClick={(e) => e.stopPropagation()}>
            <div className="row spread"><h3 className="mono">{logs.name} logs</h3><button className="ghost" onClick={() => setLogs(null)}>Close</button></div>
            <pre className="output" style={{ maxHeight: "60vh" }}>{logs.text || "(no output)"}</pre>
          </div>
        </div>
      )}
    </div>
  );
}
