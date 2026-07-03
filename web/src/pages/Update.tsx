import { useCallback, useEffect, useState } from "react";
import { apiGet, apiPost } from "../api";
import JobConsole from "../components/JobConsole";

export default function Update() {
  const [info, setInfo] = useState<any>(null);
  const [error, setError] = useState("");
  const [checking, setChecking] = useState(false);
  const [jobId, setJobId] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setInfo(await apiGet("/api/update/status"));
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function check() {
    setChecking(true);
    setError("");
    try {
      const data = await apiPost("/api/update/check");
      setInfo((prev: any) => ({ ...prev, git: data.git }));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setChecking(false);
    }
  }

  async function runUpdate() {
    setError("");
    try {
      const data = await apiPost("/api/update/run");
      setJobId(data.job_id);
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function restart() {
    setError("");
    try {
      const data = await apiPost("/api/update/restart");
      setJobId(data.job_id);
    } catch (e: any) {
      setError(e.message);
    }
  }

  const git = info?.git ?? {};
  const behind = git.behind ?? 0;

  return (
    <div>
      <h1 className="page-title">System Update</h1>
      <p className="page-sub">Pull the latest IntegratedOS, rebuild, and restart — live.</p>

      {error && <div className="error" style={{ marginBottom: 10 }}>{error}</div>}

      <div className="card" style={{ marginBottom: 14 }}>
        <div className="row spread" style={{ flexWrap: "wrap", gap: 14 }}>
          <div>
            <div className="label" style={{ color: "var(--muted)", fontSize: 12, textTransform: "uppercase", letterSpacing: "0.06em" }}>
              Installed version
            </div>
            <div style={{ fontSize: 22, fontWeight: 700 }}>v{info?.version ?? "…"}</div>
            {git.is_repo && (
              <div className="muted mono" style={{ fontSize: 12.5, marginTop: 4 }}>
                {git.branch} @ {git.sha} — {git.subject}
              </div>
            )}
          </div>
          <div className="row">
            <button onClick={check} disabled={checking}>
              {checking ? "Checking…" : "Check for updates"}
            </button>
            <button className="primary" onClick={runUpdate} disabled={!git.is_repo}>
              Update now
            </button>
            <button onClick={restart}>Restart service</button>
          </div>
        </div>

        {git.is_repo && (
          <div style={{ marginTop: 12 }}>
            {behind > 0 ? (
              <span className="badge">
                <span className="s-dot s-warning" />
                {behind} update{behind === 1 ? "" : "s"} available
              </span>
            ) : (
              <span className="badge">
                <span className="s-dot s-good" />
                up to date
              </span>
            )}
            {git.dirty && (
              <span className="badge" style={{ marginLeft: 8 }}>
                <span className="s-dot s-warning" />
                local changes present
              </span>
            )}
          </div>
        )}
      </div>

      {jobId && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Live output</h3>
          <JobConsole jobsBase="/api/update/jobs" jobId={jobId} height={360} onDone={() => load()} />
          <p className="muted" style={{ fontSize: 12.5 }}>
            The service restarts at the end of an update — the page may briefly disconnect, then reconnect.
          </p>
        </div>
      )}
    </div>
  );
}
