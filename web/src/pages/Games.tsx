import { useCallback, useEffect, useState } from "react";
import { apiDelete, apiGet, apiPost } from "../api";
import { useAuth } from "../auth";
import { hasPerm } from "../types";
import JobConsole from "../components/JobConsole";

interface Server {
  id: number;
  name: string;
  edition: "java" | "bedrock";
  server_type: string;
  version: string;
  port: number;
  internal_port: number;
  protocol: "tcp" | "udp";
  memory_mb: number;
  motd: string;
  difficulty: string;
  gamemode: string;
  max_players: number;
  autostart: boolean;
  running: boolean;
  status: string;
}

const DIFFICULTIES = ["peaceful", "easy", "normal", "hard"];
const GAMEMODES = ["survival", "creative", "adventure", "spectator"];
const JAVA_TYPES = ["VANILLA", "PAPER", "FABRIC", "FORGE", "SPIGOT", "PURPUR"];

const blankForm = {
  name: "",
  edition: "java" as "java" | "bedrock",
  server_type: "VANILLA",
  version: "LATEST",
  port: "" as string,
  memory_mb: 2048,
  motd: "An IntegratedOS Minecraft server",
  difficulty: "normal",
  gamemode: "survival",
  max_players: 10,
  autostart: true,
};

export default function Games() {
  const { user } = useAuth();
  const canManage = hasPerm(user, "games.manage");
  const [servers, setServers] = useState<Server[]>([]);
  const [status, setStatus] = useState<{ docker_available: boolean; mock: boolean } | null>(null);
  const [error, setError] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);
  const [form, setForm] = useState<typeof blankForm | null>(null);
  const [console_, setConsole] = useState<{ server: Server; lines: string[]; cmd: string } | null>(null);

  const load = useCallback(async () => {
    try {
      const [list, st] = await Promise.all([apiGet("/api/games"), apiGet("/api/games/status")]);
      setServers(list.servers);
      setStatus(st);
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function run(fn: () => Promise<any>) {
    setError("");
    try {
      const data = await fn();
      if (data?.job_id) setJobId(data.job_id);
      await load();
      return data;
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function createServer() {
    if (!form) return;
    setError("");
    try {
      await apiPost("/api/games", {
        ...form,
        port: form.port ? Number(form.port) : undefined,
      });
      setForm(null);
      await load();
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function sendConsole() {
    if (!console_ || !console_.cmd.trim()) return;
    const cmd = console_.cmd.trim();
    try {
      const data = await apiPost(`/api/games/${console_.server.id}/console`, { command: cmd });
      setConsole((c) =>
        c ? { ...c, cmd: "", lines: [...c.lines, `> ${cmd}`, data.output || "(no output)"] } : c
      );
    } catch (e: any) {
      setConsole((c) => (c ? { ...c, lines: [...c.lines, `> ${cmd}`, `error: ${e.message}`] } : c));
    }
  }

  async function openConsole(server: Server) {
    let lines: string[] = [];
    try {
      const data = await apiGet(`/api/games/${server.id}/logs?tail=80`);
      lines = (data.logs || "").split("\n").filter(Boolean);
    } catch {
      /* ignore */
    }
    setConsole({ server, lines, cmd: "" });
  }

  return (
    <div>
      <div className="row spread" style={{ marginBottom: 6, flexWrap: "wrap", gap: 8 }}>
        <div>
          <h1 className="page-title">Game Servers</h1>
          <p className="page-sub" style={{ marginBottom: 0 }}>
            Host Minecraft <b>Java</b> and <b>Bedrock</b> servers — run several at once on different ports.
          </p>
        </div>
        <div className="row" style={{ gap: 8 }}>
          {status && (
            <span className="badge">
              <span className={`s-dot ${status.docker_available ? "s-good" : "s-critical"}`} />
              {status.mock ? "Docker (mock — not on device)" : status.docker_available ? "Docker ready" : "Docker not installed"}
            </span>
          )}
          {canManage && (
            <button className="primary" onClick={() => setForm({ ...blankForm })}>
              New server
            </button>
          )}
        </div>
      </div>

      {error && <div className="error" style={{ marginBottom: 10 }}>{error}</div>}

      {servers.length === 0 && (
        <div className="card muted">No game servers yet. {canManage ? 'Click "New server" to create one.' : ""}</div>
      )}

      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(340px, 1fr))" }}>
        {servers.map((s) => (
          <div key={s.id} className="card">
            <div className="row spread">
              <b style={{ fontSize: 15 }}>{s.name}</b>
              <span className="badge">
                <span className={`s-dot ${s.running ? "s-good" : "s-muted"}`} />
                {s.running ? "running" : "stopped"}
              </span>
            </div>
            <div className="row" style={{ gap: 6, margin: "8px 0", flexWrap: "wrap" }}>
              <span className="chip">{s.edition === "bedrock" ? "Bedrock" : `Java · ${s.server_type}`}</span>
              <span className="chip">{s.version}</span>
              <span className="chip">{s.gamemode}</span>
              <span className="chip">{s.difficulty}</span>
              {s.edition === "java" && <span className="chip">{s.memory_mb} MB</span>}
            </div>
            <div className="mono" style={{ fontSize: 12 }}>
              Connect: <b>{location.hostname}:{s.port}</b> <span className="muted">({s.protocol})</span>
            </div>
            {canManage && (
              <div className="row" style={{ gap: 6, marginTop: 10, flexWrap: "wrap" }}>
                {s.running ? (
                  <button onClick={() => run(() => apiPost(`/api/games/${s.id}/action`, { action: "down" }))}>Stop</button>
                ) : (
                  <button className="primary" onClick={() => run(() => apiPost(`/api/games/${s.id}/action`, { action: "up" }))}>
                    Start
                  </button>
                )}
                <button onClick={() => run(() => apiPost(`/api/games/${s.id}/action`, { action: "restart" }))}>Restart</button>
                <button className="ghost" onClick={() => openConsole(s)}>Console</button>
                <button
                  className="ghost"
                  onClick={() => {
                    if (confirm(`Delete "${s.name}"? This removes the world data.`)) run(() => apiDelete(`/api/games/${s.id}`));
                  }}
                >
                  Delete
                </button>
              </div>
            )}
            {!canManage && (
              <div className="row" style={{ gap: 6, marginTop: 10 }}>
                <button className="ghost" onClick={() => openConsole(s)}>Console</button>
              </div>
            )}
          </div>
        ))}
      </div>

      {jobId && (
        <div className="card" style={{ marginTop: 14 }}>
          <h3 style={{ marginTop: 0 }}>Job output</h3>
          <JobConsole jobsBase="/api/games/jobs" jobId={jobId} onDone={() => load()} />
        </div>
      )}

      {form && (
        <div className="modal-backdrop" onClick={() => setForm(null)}>
          <div className="card modal" style={{ width: "min(560px, 94vw)" }} onClick={(e) => e.stopPropagation()}>
            <div className="row spread">
              <h3 style={{ marginTop: 0 }}>New game server</h3>
              <button className="ghost" onClick={() => setForm(null)}>Close</button>
            </div>

            <label className="field">
              <span>Name</span>
              <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="My Server" />
            </label>

            <label className="field">
              <span>Edition</span>
              <div className="row" style={{ gap: 8 }}>
                {(["java", "bedrock"] as const).map((ed) => (
                  <button
                    key={ed}
                    className={form.edition === ed ? "primary" : "ghost"}
                    onClick={() => setForm({ ...form, edition: ed, port: "" })}
                  >
                    {ed === "java" ? "Java" : "Bedrock"}
                  </button>
                ))}
              </div>
            </label>

            {form.edition === "java" && (
              <label className="field">
                <span>Server type</span>
                <select value={form.server_type} onChange={(e) => setForm({ ...form, server_type: e.target.value })}>
                  {JAVA_TYPES.map((t) => (
                    <option key={t} value={t}>{t}</option>
                  ))}
                </select>
              </label>
            )}

            <div className="row" style={{ gap: 10 }}>
              <label className="field" style={{ flex: 1 }}>
                <span>Version</span>
                <input value={form.version} onChange={(e) => setForm({ ...form, version: e.target.value })} placeholder="LATEST" />
              </label>
              <label className="field" style={{ flex: 1 }}>
                <span>Port <span className="muted">(blank = default {form.edition === "bedrock" ? 19132 : 25565})</span></span>
                <input value={form.port} onChange={(e) => setForm({ ...form, port: e.target.value })} placeholder={form.edition === "bedrock" ? "19132" : "25565"} />
              </label>
            </div>

            <div className="row" style={{ gap: 10 }}>
              <label className="field" style={{ flex: 1 }}>
                <span>Gamemode</span>
                <select value={form.gamemode} onChange={(e) => setForm({ ...form, gamemode: e.target.value })}>
                  {GAMEMODES.map((g) => <option key={g}>{g}</option>)}
                </select>
              </label>
              <label className="field" style={{ flex: 1 }}>
                <span>Difficulty</span>
                <select value={form.difficulty} onChange={(e) => setForm({ ...form, difficulty: e.target.value })}>
                  {DIFFICULTIES.map((d) => <option key={d}>{d}</option>)}
                </select>
              </label>
            </div>

            <div className="row" style={{ gap: 10 }}>
              <label className="field" style={{ flex: 1 }}>
                <span>Max players</span>
                <input
                  type="number"
                  value={form.max_players}
                  onChange={(e) => setForm({ ...form, max_players: Number(e.target.value) })}
                />
              </label>
              {form.edition === "java" && (
                <label className="field" style={{ flex: 1 }}>
                  <span>Memory (MB)</span>
                  <input
                    type="number"
                    value={form.memory_mb}
                    onChange={(e) => setForm({ ...form, memory_mb: Number(e.target.value) })}
                  />
                </label>
              )}
            </div>

            {form.edition === "java" && (
              <label className="field">
                <span>MOTD</span>
                <input value={form.motd} onChange={(e) => setForm({ ...form, motd: e.target.value })} />
              </label>
            )}

            <label className="row" style={{ gap: 8, marginTop: 4 }}>
              <input type="checkbox" checked={form.autostart} onChange={(e) => setForm({ ...form, autostart: e.target.checked })} />
              <span>Auto-start on boot (docker restart policy)</span>
            </label>

            <div className="row" style={{ justifyContent: "flex-end", marginTop: 12 }}>
              <button className="primary" disabled={!form.name.trim()} onClick={createServer}>
                Create
              </button>
            </div>
          </div>
        </div>
      )}

      {console_ && (
        <div className="modal-backdrop" onClick={() => setConsole(null)}>
          <div className="card modal" style={{ width: "min(860px, 94vw)" }} onClick={(e) => e.stopPropagation()}>
            <div className="row spread">
              <h3 className="mono" style={{ marginTop: 0 }}>{console_.server.name} · console</h3>
              <button className="ghost" onClick={() => setConsole(null)}>Close</button>
            </div>
            <pre className="output" style={{ maxHeight: "50vh" }}>
              {console_.lines.join("\n") || "(no output yet)"}
            </pre>
            <div className="row" style={{ gap: 6, marginTop: 8 }}>
              <input
                className="mono"
                style={{ flex: 1 }}
                placeholder="say hello   ·   op <player>   ·   list"
                value={console_.cmd}
                onChange={(e) => setConsole({ ...console_, cmd: e.target.value })}
                onKeyDown={(e) => e.key === "Enter" && sendConsole()}
              />
              <button className="primary" onClick={sendConsole}>Send</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
