import { useCallback, useEffect, useState } from "react";
import { apiGet, apiPost, apiSend } from "../api";
import JobConsole from "../components/JobConsole";

export default function OpenClaw() {
  const [st, setSt] = useState<any>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setSt(await apiGet("/api/openclaw/status"));
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div>
      <h1 className="page-title">OpenClaw</h1>
      <p className="page-sub">
        Self-hosted personal AI assistant (WhatsApp, Telegram, Discord, …) running entirely on this
        device with Ollama — no cloud API key. Nothing runs until you install and start it.
      </p>
      {error && <div className="error" style={{ marginBottom: 8 }}>{error}</div>}
      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(380px, 1fr))", alignItems: "start" }}>
        <SetupCard st={st} onChange={load} />
        <ConfigCard st={st} onChange={load} />
        {st?.installed && <ServiceCard st={st} onChange={load} />}
      </div>
    </div>
  );
}

function SetupCard({ st, onChange }: { st: any; onChange: () => void }) {
  const [error, setError] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);

  async function run(action: "install" | "update" | "uninstall") {
    if (action === "uninstall" && !confirm("Uninstall OpenClaw? Its config in ~/.openclaw is kept.")) return;
    setError("");
    try {
      const res = await apiPost(`/api/openclaw/${action}`);
      setJobId(res.job_id);
    } catch (e: any) {
      setError(e.message);
    }
  }

  return (
    <div className="card">
      <h3 style={{ marginTop: 0 }}>Setup</h3>
      <p className="muted" style={{ fontSize: 12.5, marginTop: 0 }}>
        Install downloads OpenClaw (Node 22+ via npm) and creates the <span className="mono">openclaw</span>{" "}
        systemd service — left stopped and disabled, so it stays dormant until you're ready
        (e.g. once faster AI hardware is fitted).
      </p>
      {error && <div className="error" style={{ marginBottom: 8 }}>{error}</div>}
      {st && (
        <div className="row" style={{ gap: 8, marginBottom: 10, flexWrap: "wrap" }}>
          <span className="badge">
            <span className={`s-dot ${st.installed ? "s-good" : "s-muted"}`} />
            {st.installed ? `installed · ${st.version ?? "?"}` : "not installed"}
          </span>
          <span className="badge">
            <span className={`s-dot ${st.node?.supported ? "s-good" : "s-warning"}`} />
            node {st.node?.version}
            {!st.node?.supported && " (installer will upgrade to Node 22)"}
          </span>
          <span className="badge">
            <span className={`s-dot ${st.ollama?.online ? "s-good" : "s-critical"}`} />
            {st.ollama?.online ? "Ollama online" : "Ollama offline"}
          </span>
        </div>
      )}
      <div className="row" style={{ gap: 8 }}>
        {st && !st.installed && (
          <button className="primary" onClick={() => run("install")}>
            Install OpenClaw
          </button>
        )}
        {st?.installed && (
          <>
            <button onClick={() => run("update")}>Update</button>
            <button className="ghost" onClick={() => run("uninstall")}>
              Uninstall
            </button>
          </>
        )}
        <button className="ghost" onClick={onChange}>
          Refresh
        </button>
      </div>
      {jobId && (
        <div style={{ marginTop: 10 }}>
          <JobConsole jobsBase="/api/openclaw/jobs" jobId={jobId} onDone={onChange} />
        </div>
      )}
    </div>
  );
}

function ConfigCard({ st, onChange }: { st: any; onChange: () => void }) {
  const [models, setModels] = useState<any[]>([]);
  const [model, setModel] = useState("");
  const [content, setContent] = useState("");
  const [exists, setExists] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [m, c] = await Promise.all([apiGet("/api/openclaw/models"), apiGet("/api/openclaw/config")]);
      setModels(m.models);
      if (m.models.length > 0 && !model) setModel(m.models[0].name);
      setContent(c.content);
      setExists(c.exists);
    } catch (e: any) {
      setError(e.message);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function generate() {
    if (exists && !confirm("Overwrite the existing config? The old one is kept as openclaw.json.bak.")) return;
    setError("");
    setBusy(true);
    try {
      const res = await apiPost("/api/openclaw/config/generate", { model });
      setNotice(`Config written — default model ${res.default_model}`);
      await load();
      onChange();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function save() {
    setError("");
    setBusy(true);
    try {
      await apiSend("PUT", "/api/openclaw/config", { content });
      setNotice("Config saved — restart the service to apply.");
      onChange();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card">
      <h3 style={{ marginTop: 0 }}>Model & config</h3>
      <p className="muted" style={{ fontSize: 12.5, marginTop: 0 }}>
        Generate <span className="mono">openclaw.json</span> pre-wired to the on-device Ollama
        (native API — the <span className="mono">/v1</span> endpoint breaks tool calling). Pull
        models from AI Chat first; pick a small one until faster hardware is in.
      </p>
      {error && <div className="error" style={{ marginBottom: 8 }}>{error}</div>}
      {notice && <div className="muted" style={{ fontSize: 12.5, marginBottom: 8 }}>{notice}</div>}
      <div className="row" style={{ gap: 8, marginBottom: 10 }}>
        {models.length > 0 ? (
          <select style={{ flex: 1, minWidth: 160 }} value={model} onChange={(e) => setModel(e.target.value)}>
            {models.map((m) => (
              <option key={m.name} value={m.name}>
                {m.name} {m.parameter_size ? `(${m.parameter_size})` : ""}
              </option>
            ))}
          </select>
        ) : (
          <input
            className="mono"
            style={{ flex: 1, minWidth: 160 }}
            placeholder="model name, e.g. llama3.1:8b (Ollama offline — type one)"
            value={model}
            onChange={(e) => setModel(e.target.value)}
          />
        )}
        <button className="primary" disabled={busy || !model} onClick={generate}>
          {exists ? "Regenerate config" : "Generate config"}
        </button>
      </div>
      {st?.default_model && (
        <div className="muted" style={{ fontSize: 12.5, marginBottom: 8 }}>
          Current default model: <span className="mono">{st.default_model}</span>
        </div>
      )}
      <textarea
        className="mono"
        style={{ width: "100%", minHeight: 220, resize: "vertical", fontSize: 12 }}
        spellCheck={false}
        placeholder="No config yet — generate one above."
        value={content}
        onChange={(e) => setContent(e.target.value)}
      />
      <div className="row" style={{ gap: 8, marginTop: 8 }}>
        <button disabled={busy || !content.trim()} onClick={save}>
          Save config
        </button>
        <button className="ghost" onClick={load}>
          Reload
        </button>
      </div>
    </div>
  );
}

function ServiceCard({ st, onChange }: { st: any; onChange: () => void }) {
  const [error, setError] = useState("");
  const [logs, setLogs] = useState("");
  const [busy, setBusy] = useState(false);

  async function act(action: string) {
    setError("");
    setBusy(true);
    try {
      await apiPost(`/api/openclaw/service/${action}`);
      onChange();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function showLogs() {
    setError("");
    try {
      setLogs((await apiGet("/api/openclaw/logs")).logs);
    } catch (e: any) {
      setError(e.message);
    }
  }

  const active = st.service?.active === "active";
  return (
    <div className="card">
      <h3 style={{ marginTop: 0 }}>Gateway service</h3>
      <p className="muted" style={{ fontSize: 12.5, marginTop: 0 }}>
        The gateway listens on <span className="mono">127.0.0.1:{st.gateway_port}</span> — reach its
        Control UI privately via Tailscale, or publish it on a Cloudflare hostname from the Network
        page. Connect chat channels with <span className="mono">openclaw channels</span> in the Terminal.
      </p>
      {error && <div className="error" style={{ marginBottom: 8 }}>{error}</div>}
      <div className="row" style={{ gap: 8, marginBottom: 10, flexWrap: "wrap" }}>
        <span className="badge">
          <span className={`s-dot ${active ? "s-good" : "s-muted"}`} />
          {st.service ? `${st.service.active} (${st.service.sub})` : "unknown"}
        </span>
        <span className="badge">
          <span className={`s-dot ${st.gateway_online ? "s-good" : "s-muted"}`} />
          {st.gateway_online ? "gateway responding" : "gateway not responding"}
        </span>
        <span className="badge">
          <span className={`s-dot ${st.service?.enabled ? "s-good" : "s-muted"}`} />
          {st.service?.enabled ? "starts on boot" : "manual start only"}
        </span>
      </div>
      {!st.config_exists && (
        <div className="muted" style={{ fontSize: 12.5, marginBottom: 8 }}>
          Generate a config before starting the service.
        </div>
      )}
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        {active ? (
          <>
            <button disabled={busy} onClick={() => act("restart")}>
              Restart
            </button>
            <button disabled={busy} onClick={() => act("stop")}>
              Stop
            </button>
          </>
        ) : (
          <button className="primary" disabled={busy || !st.config_exists} onClick={() => act("start")}>
            Start
          </button>
        )}
        <button disabled={busy} onClick={() => act(st.service?.enabled ? "disable" : "enable")}>
          {st.service?.enabled ? "Don't start on boot" : "Start on boot"}
        </button>
        <button className="ghost" onClick={showLogs}>
          View logs
        </button>
      </div>
      {logs && <pre className="output" style={{ marginTop: 10, maxHeight: 280 }}>{logs}</pre>}
    </div>
  );
}
