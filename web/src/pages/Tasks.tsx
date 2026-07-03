import { useCallback, useEffect, useState } from "react";
import { apiDelete, apiGet, apiPatch, apiPost } from "../api";

interface Task {
  id: number;
  name: string;
  cron: string;
  command: string;
  enabled: boolean;
  timeout_seconds: number;
  created_by: string;
}

interface Run {
  id: number;
  started_at: string | null;
  finished_at: string | null;
  exit_code: number | null;
  output: string;
}

const EMPTY = { name: "", cron: "0 3 * * *", command: "", timeout_seconds: 300 };

export default function Tasks() {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<Partial<Task> | null>(null);
  const [runsFor, setRunsFor] = useState<Task | null>(null);
  const [runs, setRuns] = useState<Run[]>([]);

  const load = useCallback(async () => {
    try {
      const data = await apiGet("/api/tasks");
      setTasks(data.tasks);
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!editing) return;
    setError("");
    try {
      if (editing.id) {
        await apiPatch(`/api/tasks/${editing.id}`, {
          name: editing.name,
          cron: editing.cron,
          command: editing.command,
          timeout_seconds: editing.timeout_seconds,
        });
      } else {
        await apiPost("/api/tasks", { ...EMPTY, ...editing });
      }
      setEditing(null);
      await load();
    } catch (err: any) {
      setError(err.message);
    }
  }

  async function toggle(task: Task) {
    try {
      await apiPatch(`/api/tasks/${task.id}`, { enabled: !task.enabled });
      await load();
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function remove(task: Task) {
    if (!confirm(`Delete task "${task.name}" and its run history?`)) return;
    try {
      await apiDelete(`/api/tasks/${task.id}`);
      await load();
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function runNow(task: Task) {
    setError("");
    try {
      await apiPost(`/api/tasks/${task.id}/run`);
      await showRuns(task);
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function showRuns(task: Task) {
    try {
      const data = await apiGet(`/api/tasks/${task.id}/runs`);
      setRuns(data.runs);
      setRunsFor(task);
    } catch (e: any) {
      setError(e.message);
    }
  }

  return (
    <div>
      <div className="row spread" style={{ marginBottom: 12 }}>
        <div>
          <h1 className="page-title">Scheduled Tasks</h1>
          <p className="page-sub" style={{ marginBottom: 0 }}>
            Cron-scheduled commands with captured output.
          </p>
        </div>
        <button className="primary" onClick={() => setEditing({ ...EMPTY })}>
          New task
        </button>
      </div>

      {error && <div className="error" style={{ marginBottom: 10 }}>{error}</div>}

      <div className="card" style={{ padding: 0 }}>
        <table>
          <thead>
            <tr>
              <th>Task</th>
              <th>Schedule</th>
              <th>Command</th>
              <th>Enabled</th>
              <th style={{ width: 240 }} />
            </tr>
          </thead>
          <tbody>
            {tasks.length === 0 && (
              <tr>
                <td colSpan={5} className="empty">
                  No scheduled tasks yet.
                </td>
              </tr>
            )}
            {tasks.map((t) => (
              <tr key={t.id}>
                <td>
                  <b style={{ color: "var(--ink)" }}>{t.name}</b>
                  <div className="muted" style={{ fontSize: 11.5 }}>
                    by {t.created_by}
                  </div>
                </td>
                <td className="mono">{t.cron}</td>
                <td className="mono" style={{ maxWidth: 300, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {t.command}
                </td>
                <td>
                  <button className={`switch ${t.enabled ? "on" : ""}`} onClick={() => toggle(t)} aria-label="Toggle enabled" />
                </td>
                <td>
                  <div className="row" style={{ justifyContent: "flex-end", gap: 6 }}>
                    <button onClick={() => runNow(t)}>Run now</button>
                    <button className="ghost" onClick={() => showRuns(t)}>
                      History
                    </button>
                    <button className="ghost" onClick={() => setEditing(t)}>
                      Edit
                    </button>
                    <button className="ghost" onClick={() => remove(t)}>
                      ✕
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {editing && (
        <div className="modal-backdrop" onClick={() => setEditing(null)}>
          <form className="card modal" onClick={(e) => e.stopPropagation()} onSubmit={save}>
            <h3>{editing.id ? "Edit task" : "New task"}</h3>
            <label className="field">
              Name
              <input
                value={editing.name ?? ""}
                onChange={(e) => setEditing({ ...editing, name: e.target.value })}
                autoFocus
              />
            </label>
            <label className="field">
              Cron schedule (min hour day month weekday)
              <input
                className="mono"
                value={editing.cron ?? ""}
                onChange={(e) => setEditing({ ...editing, cron: e.target.value })}
                placeholder="0 3 * * *"
              />
            </label>
            <label className="field">
              Command
              <textarea
                className="mono"
                rows={3}
                value={editing.command ?? ""}
                onChange={(e) => setEditing({ ...editing, command: e.target.value })}
                placeholder="/usr/bin/backup.sh"
              />
            </label>
            <label className="field">
              Timeout (seconds)
              <input
                type="number"
                min={1}
                max={86400}
                value={editing.timeout_seconds ?? 300}
                onChange={(e) => setEditing({ ...editing, timeout_seconds: Number(e.target.value) })}
              />
            </label>
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button type="button" className="ghost" onClick={() => setEditing(null)}>
                Cancel
              </button>
              <button className="primary" disabled={!editing.name || !editing.cron || !editing.command}>
                Save
              </button>
            </div>
          </form>
        </div>
      )}

      {runsFor && (
        <div className="modal-backdrop" onClick={() => setRunsFor(null)}>
          <div className="card modal" style={{ width: "min(760px, 94vw)" }} onClick={(e) => e.stopPropagation()}>
            <div className="row spread">
              <h3>Run history — {runsFor.name}</h3>
              <button className="ghost" onClick={() => setRunsFor(null)}>
                Close
              </button>
            </div>
            {runs.length === 0 && <div className="empty">No runs yet.</div>}
            {runs.map((r) => (
              <div key={r.id}>
                <div className="row" style={{ gap: 10, fontSize: 12.5 }}>
                  <span className="badge">
                    <span className={`s-dot ${r.exit_code === 0 ? "s-good" : r.exit_code === null ? "s-warning" : "s-critical"}`} />
                    {r.exit_code === null ? "running" : `exit ${r.exit_code}`}
                  </span>
                  <span className="muted">{r.started_at ? new Date(r.started_at).toLocaleString() : ""}</span>
                </div>
                <pre className="output" style={{ maxHeight: 160, marginTop: 6 }}>
                  {r.output || "(no output)"}
                </pre>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
