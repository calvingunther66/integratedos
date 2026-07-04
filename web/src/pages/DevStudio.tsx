import { useCallback, useEffect, useRef, useState } from "react";
import { Terminal } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import { apiGet, apiPost, wsUrl } from "../api";
import JobConsole from "../components/JobConsole";

interface Entry {
  name: string;
  is_dir: boolean;
  size: number;
}

export default function DevStudio() {
  const [status, setStatus] = useState<any>(null);
  const [error, setError] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);
  const [path, setPath] = useState("");
  const [entries, setEntries] = useState<Entry[]>([]);
  const [openFile, setOpenFile] = useState<{ path: string; content: string } | null>(null);
  const [dirty, setDirty] = useState(false);
  const [commitMsg, setCommitMsg] = useState("");
  const [tab, setTab] = useState<"editor" | "terminal">("editor");

  const loadStatus = useCallback(async () => {
    try {
      setStatus(await apiGet("/api/dev/status"));
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  const loadTree = useCallback(async (p: string) => {
    try {
      const data = await apiGet(`/api/dev/tree?path=${encodeURIComponent(p)}`);
      setEntries(data.entries);
      setPath(data.path);
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    loadStatus();
  }, [loadStatus]);

  useEffect(() => {
    if (status?.exists) loadTree("");
  }, [status?.exists, loadTree]);

  async function act(url: string, body?: unknown) {
    setError("");
    try {
      const data = await apiPost(url, body);
      if (data.job_id) setJobId(data.job_id);
      if (data.push_job_id) setJobId(data.push_job_id);
      return data;
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function open(entry: Entry) {
    const full = path ? `${path}/${entry.name}` : entry.name;
    if (entry.is_dir) return loadTree(full);
    try {
      const data = await apiGet(`/api/dev/file?path=${encodeURIComponent(full)}`);
      setOpenFile({ path: full, content: data.content });
      setDirty(false);
      setTab("editor");
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function saveFile() {
    if (!openFile) return;
    try {
      await apiPost("/api/dev/file", { path: openFile.path, content: openFile.content });
      setDirty(false);
      await loadStatus();
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function commit(push: boolean) {
    if (!commitMsg.trim()) return;
    const data = await act("/api/dev/commit", { message: commitMsg, push });
    if (data?.committed) {
      setCommitMsg("");
      await loadStatus();
    }
  }

  if (status && !status.exists) {
    return (
      <div>
        <h1 className="page-title">Dev Studio</h1>
        <div className="card" style={{ maxWidth: 640 }}>
          <p style={{ marginTop: 0 }}>
            The Dev Studio works in an editable clone of IntegratedOS, separate from the running
            deployment. Set it up to edit code on the device, run tests, and push to git.
          </p>
          {error && <div className="error" style={{ marginBottom: 10 }}>{error}</div>}
          <button className="primary" onClick={() => act("/api/dev/setup")}>
            Set up workspace
          </button>
          {jobId && <JobConsole jobsBase="/api/dev/jobs" jobId={jobId} onDone={() => loadStatus()} />}
        </div>
      </div>
    );
  }

  const git = status?.git ?? {};
  const parts = path ? path.split("/") : [];

  return (
    <div>
      <div className="row spread" style={{ marginBottom: 10, flexWrap: "wrap", gap: 10 }}>
        <div>
          <h1 className="page-title">Dev Studio</h1>
          <p className="page-sub" style={{ marginBottom: 0 }}>
            Edit on device, test, and push. Workspace: <span className="mono">{status?.workspace}</span>
          </p>
        </div>
        <div className="row">
          <span className="badge">
            <span className={`s-dot ${status?.claude_available ? "s-good" : "s-muted"}`} />
            Claude Code {status?.claude_available ? "ready" : "not installed"}
          </span>
          {git.is_repo && (
            <span className="badge">
              <span className={`s-dot ${git.dirty ? "s-warning" : "s-good"}`} />
              {git.branch} @ {git.sha}
              {git.dirty ? ` · ${git.changed_files?.length ?? 0} changed` : " · clean"}
            </span>
          )}
        </div>
      </div>

      {error && <div className="error" style={{ marginBottom: 10 }}>{error}</div>}

      <div className="row" style={{ marginBottom: 12, flexWrap: "wrap" }}>
        <button onClick={() => act("/api/dev/pull")}>Pull latest</button>
        <button onClick={() => act("/api/dev/install-deps")}>Install deps</button>
        <button onClick={() => act("/api/dev/test")}>Run tests</button>
        <button onClick={() => act("/api/dev/build")}>Build frontend</button>
        <button onClick={() => loadStatus()}>Refresh git</button>
      </div>

      <div className="tabs">
        <button className={tab === "editor" ? "active" : ""} onClick={() => setTab("editor")}>
          Editor
        </button>
        <button className={tab === "terminal" ? "active" : ""} onClick={() => setTab("terminal")}>
          Workspace Terminal
        </button>
      </div>

      {tab === "editor" && (
        <div className="grid" style={{ gridTemplateColumns: "260px 1fr", alignItems: "start" }}>
          <div className="card" style={{ padding: 0, maxHeight: 480, overflow: "auto" }}>
            <div className="crumbs" style={{ padding: "10px 12px", borderBottom: "1px solid var(--grid)" }}>
              <button onClick={() => loadTree("")}>root</button>
              {parts.map((p, i) => (
                <span key={i} className="row" style={{ gap: 4 }}>
                  <span className="sep">/</span>
                  <button onClick={() => loadTree(parts.slice(0, i + 1).join("/"))}>{p}</button>
                </span>
              ))}
            </div>
            {entries.map((e) => (
              <div
                key={e.name}
                className="nav-item"
                style={{ borderRadius: 0 }}
                onClick={() => open(e)}
              >
                <span className="icon">{e.is_dir ? "🗀" : "📄"}</span>
                <span className="label">{e.name}</span>
              </div>
            ))}
          </div>

          <div className="card">
            {openFile ? (
              <>
                <div className="row spread" style={{ marginBottom: 8 }}>
                  <span className="mono">{openFile.path}</span>
                  <button className="primary" disabled={!dirty} onClick={saveFile}>
                    {dirty ? "Save" : "Saved"}
                  </button>
                </div>
                <textarea
                  className="mono"
                  style={{ width: "100%", height: 380, resize: "vertical" }}
                  value={openFile.content}
                  onChange={(e) => {
                    setOpenFile({ ...openFile, content: e.target.value });
                    setDirty(true);
                  }}
                />
              </>
            ) : (
              <div className="empty">Select a file from the tree to edit.</div>
            )}
          </div>
        </div>
      )}

      {tab === "terminal" && <WorkspaceTerminal claudeAvailable={!!status?.claude_available} />}

      <div className="card" style={{ marginTop: 14 }}>
        <h3 style={{ marginTop: 0 }}>Commit &amp; push</h3>
        <div className="row" style={{ gap: 8 }}>
          <input
            style={{ flex: 1 }}
            placeholder="Commit message"
            value={commitMsg}
            onChange={(e) => setCommitMsg(e.target.value)}
          />
          <button onClick={() => commit(false)} disabled={!commitMsg.trim()}>
            Commit
          </button>
          <button className="primary" onClick={() => commit(true)} disabled={!commitMsg.trim()}>
            Commit &amp; push
          </button>
        </div>
        {git.changed_files?.length > 0 && (
          <div className="mono muted" style={{ fontSize: 12, marginTop: 10, maxHeight: 120, overflow: "auto" }}>
            {git.changed_files.map((f: string) => (
              <div key={f}>{f}</div>
            ))}
          </div>
        )}
      </div>

      {jobId && (
        <div className="card" style={{ marginTop: 14 }}>
          <h3 style={{ marginTop: 0 }}>Job output</h3>
          <JobConsole jobsBase="/api/dev/jobs" jobId={jobId} onDone={() => loadStatus()} />
        </div>
      )}
    </div>
  );
}

function WorkspaceTerminal({ claudeAvailable }: { claudeAvailable: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  const [mode, setMode] = useState<"shell" | "claude">("shell");
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const term = new Terminal({
      fontFamily: 'ui-monospace, Menlo, Consolas, monospace',
      fontSize: 13,
      cursorBlink: true,
      theme: { background: "#101010", foreground: "#e8e6df", cursor: "#3987e5" },
    });
    const fit = new FitAddon();
    term.loadAddon(fit);
    term.open(el);
    fit.fit();

    const ws = new WebSocket(wsUrl(`/api/dev/terminal/ws?mode=${mode}`));
    ws.onopen = () => {
      ws.send(JSON.stringify({ type: "resize", cols: term.cols, rows: term.rows }));
      term.focus();
    };
    ws.onmessage = (e) => term.write(e.data as string);
    ws.onclose = () => term.write("\r\n\x1b[90m[session ended]\x1b[0m\r\n");
    const dataSub = term.onData((d) => ws.readyState === WebSocket.OPEN && ws.send(JSON.stringify({ type: "input", data: d })));
    const resizeSub = term.onResize(({ cols, rows }) => ws.readyState === WebSocket.OPEN && ws.send(JSON.stringify({ type: "resize", cols, rows })));
    const obs = new ResizeObserver(() => fit.fit());
    obs.observe(el);
    return () => {
      obs.disconnect();
      dataSub.dispose();
      resizeSub.dispose();
      ws.close();
      term.dispose();
    };
  }, [mode, nonce]);

  return (
    <div>
      <div className="row" style={{ marginBottom: 8 }}>
        <button className={mode === "shell" ? "primary" : ""} onClick={() => { setMode("shell"); setNonce((n) => n + 1); }}>
          Shell
        </button>
        <button
          className={mode === "claude" ? "primary" : ""}
          disabled={!claudeAvailable}
          title={claudeAvailable ? "" : "Claude Code CLI not installed on the device"}
          onClick={() => { setMode("claude"); setNonce((n) => n + 1); }}
        >
          Claude Code
        </button>
        <span className="muted" style={{ fontSize: 12.5 }}>
          Runs in the workspace clone — safe to experiment before pushing.
        </span>
      </div>
      <div className="term-wrap" style={{ height: "calc(100vh - 320px)" }} ref={ref} />
    </div>
  );
}
