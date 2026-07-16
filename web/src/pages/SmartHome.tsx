import { useCallback, useState } from "react";
import { apiDelete, apiGet, apiPost } from "../api";
import { useAuth } from "../auth";
import { hasPerm } from "../types";
import { useCachedGet } from "../useCachedGet";
import { SkeletonCards } from "../components/Skeleton";
import JobConsole from "../components/JobConsole";

interface App {
  key: string;
  name: string;
  category: string;
  description: string;
  default_port: number | null;
  installed: boolean;
  running: boolean;
  status: string;
  has_config: boolean;
  docs: string;
}

export default function SmartHome() {
  const { user } = useAuth();
  const canManage = hasPerm(user, "apps.manage");
  const catalog = useCachedGet<{ apps: App[] }>("/api/apps/catalog");
  const status = useCachedGet<{ docker_available: boolean; mock: boolean }>("/api/apps/status");
  const apps = catalog.data?.apps ?? [];
  const docker = status.data ?? null;
  const [error, setError] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);
  const [logs, setLogs] = useState<{ key: string; text: string } | null>(null);
  const [config, setConfig] = useState<{ key: string; path: string; content: string } | null>(null);

  const load = useCallback(
    () => Promise.all([catalog.reload(), status.reload()]),
    [catalog.reload, status.reload]
  );

  async function run(fn: () => Promise<any>) {
    setError("");
    try {
      const data = await fn();
      if (data?.job_id) setJobId(data.job_id);
      return data;
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function showLogs(key: string) {
    try {
      const data = await apiGet(`/api/apps/${key}/logs`);
      setLogs({ key, text: data.logs });
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function showConfig(key: string) {
    try {
      const data = await apiGet(`/api/apps/${key}/config`);
      setConfig({ key, path: data.path, content: data.content });
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function saveConfig() {
    if (!config) return;
    try {
      await apiPost(`/api/apps/${config.key}/config`, { content: config.content });
      setConfig(null);
    } catch (e: any) {
      setError(e.message);
    }
  }

  const categories = Array.from(new Set(apps.map((a) => a.category)));

  return (
    <div>
      <div className="row spread" style={{ marginBottom: 6, flexWrap: "wrap", gap: 8 }}>
        <div>
          <h1 className="page-title">Smart Home &amp; Apps</h1>
          <p className="page-sub" style={{ marginBottom: 0 }}>
            One-click self-hosted apps in Docker. Home Assistant bridges Google Nest to Apple HomeKit.
          </p>
        </div>
        {docker && (
          <span className="badge">
            <span className={`s-dot ${docker.docker_available ? "s-good" : "s-critical"}`} />
            {docker.mock ? "Docker (mock — not on device)" : docker.docker_available ? "Docker ready" : "Docker not installed"}
          </span>
        )}
      </div>

      {(error || catalog.error) && <div className="error" style={{ marginBottom: 10 }}>{error || catalog.error}</div>}

      {catalog.loading && <SkeletonCards count={6} h={150} />}

      {categories.map((cat) => (
        <div key={cat} style={{ marginBottom: 18 }}>
          <div className="label" style={{ color: "var(--muted)", fontSize: 12, textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 8 }}>
            {cat}
          </div>
          <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(320px, 1fr))" }}>
            {apps
              .filter((a) => a.category === cat)
              .map((app) => (
                <div key={app.key} className="card">
                  <div className="row spread">
                    <b style={{ fontSize: 15 }}>{app.name}</b>
                    {app.installed ? (
                      <span className="badge">
                        <span className={`s-dot ${app.running ? "s-good" : "s-muted"}`} />
                        {app.running ? "running" : "stopped"}
                      </span>
                    ) : (
                      <span className="badge">
                        <span className="s-dot s-muted" />
                        not installed
                      </span>
                    )}
                  </div>
                  <p className="muted" style={{ fontSize: 12.5, margin: "8px 0" }}>
                    {app.description}
                  </p>
                  {app.installed && app.running && app.default_port && !docker?.mock && (
                    <a
                      className="mono"
                      style={{ fontSize: 12 }}
                      href={`http://${location.hostname}:${app.default_port}`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      open :{app.default_port} ↗
                    </a>
                  )}
                  {canManage && (
                    <div className="row" style={{ gap: 6, marginTop: 10, flexWrap: "wrap" }}>
                      {!app.installed ? (
                        <button className="primary" onClick={() => run(() => apiPost(`/api/apps/${app.key}/install`))}>
                          Install
                        </button>
                      ) : (
                        <>
                          {app.running ? (
                            <button onClick={() => run(() => apiPost(`/api/apps/${app.key}/action`, { action: "down" }))}>
                              Stop
                            </button>
                          ) : (
                            <button className="primary" onClick={() => run(() => apiPost(`/api/apps/${app.key}/action`, { action: "up" }))}>
                              Start
                            </button>
                          )}
                          <button onClick={() => run(() => apiPost(`/api/apps/${app.key}/action`, { action: "restart" }))}>
                            Restart
                          </button>
                          <button className="ghost" onClick={() => showLogs(app.key)}>
                            Logs
                          </button>
                          {app.has_config && (
                            <button className="ghost" onClick={() => showConfig(app.key)}>
                              Config
                            </button>
                          )}
                          <button className="ghost" onClick={() => run(() => apiDelete(`/api/apps/${app.key}`))}>
                            Remove
                          </button>
                        </>
                      )}
                    </div>
                  )}
                </div>
              ))}
          </div>
        </div>
      ))}

      {jobId && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Job output</h3>
          <JobConsole jobsBase="/api/apps/jobs" jobId={jobId} onDone={() => load()} />
        </div>
      )}

      {logs && (
        <div className="modal-backdrop" onClick={() => setLogs(null)}>
          <div className="card modal" style={{ width: "min(860px, 94vw)" }} onClick={(e) => e.stopPropagation()}>
            <div className="row spread">
              <h3 className="mono">{logs.key} logs</h3>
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

      {config && (
        <div className="modal-backdrop" onClick={() => setConfig(null)}>
          <div className="card modal" style={{ width: "min(860px, 94vw)" }} onClick={(e) => e.stopPropagation()}>
            <div className="row spread">
              <h3 className="mono">{config.key} · {config.path}</h3>
              <button className="ghost" onClick={() => setConfig(null)}>
                Close
              </button>
            </div>
            <textarea
              className="mono"
              style={{ width: "100%", height: 400 }}
              value={config.content}
              onChange={(e) => setConfig({ ...config, content: e.target.value })}
            />
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button className="primary" onClick={saveConfig}>
                Save (restart the app to apply)
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
