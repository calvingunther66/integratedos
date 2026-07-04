import { useCallback, useEffect, useState } from "react";
import { apiDelete, apiGet, apiPatch, apiPost } from "../api";

interface Rule {
  id: number;
  name: string;
  enabled: boolean;
  trigger_type: string;
  trigger: any;
  action_type: string;
  action: any;
  last_fired: string | null;
  fire_count: number;
  hook_path?: string;
}

interface Meta {
  trigger_types: string[];
  action_types: string[];
  metrics: Record<string, string>;
  ops: string[];
  service_actions: string[];
  services: string[];
  tasks: { id: number; name: string }[];
}

const blank = {
  name: "",
  enabled: true,
  trigger_type: "metric",
  trigger: { metric: "disk", op: ">", threshold: 90, cron: "0 3 * * *" } as any,
  action_type: "notify",
  action: { message: "", task_id: 0, unit: "", action: "restart", url: "" } as any,
};

function triggerText(r: Rule, meta: Meta | null): string {
  if (r.trigger_type === "metric") return `when ${meta?.metrics[r.trigger.metric] ?? r.trigger.metric} ${r.trigger.op} ${r.trigger.threshold}`;
  if (r.trigger_type === "schedule") return `on schedule ${r.trigger.cron}`;
  return "on inbound webhook";
}
function actionText(r: Rule): string {
  if (r.action_type === "notify") return `notify: "${r.action.message}"`;
  if (r.action_type === "run_task") return `run task #${r.action.task_id}`;
  if (r.action_type === "service") return `${r.action.action} ${r.action.unit}`;
  return "run a data backup";
}

export default function Automations() {
  const [rules, setRules] = useState<Rule[]>([]);
  const [meta, setMeta] = useState<Meta | null>(null);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [form, setForm] = useState<typeof blank | null>(null);

  const load = useCallback(async () => {
    try {
      const [rs, m] = await Promise.all([apiGet("/api/automations"), apiGet("/api/automations/meta")]);
      setRules(rs.rules);
      setMeta(m);
    } catch (e: any) {
      setError(e.message);
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  function buildPayload(f: typeof blank) {
    const trigger: any = {};
    if (f.trigger_type === "metric") { trigger.metric = f.trigger.metric; trigger.op = f.trigger.op; trigger.threshold = Number(f.trigger.threshold); }
    else if (f.trigger_type === "schedule") trigger.cron = f.trigger.cron;
    const action: any = {};
    if (f.action_type === "notify") action.message = f.action.message;
    else if (f.action_type === "run_task") action.task_id = Number(f.action.task_id);
    else if (f.action_type === "service") { action.unit = f.action.unit; action.action = f.action.action; }
    return { name: f.name, enabled: f.enabled, trigger_type: f.trigger_type, trigger, action_type: f.action_type, action };
  }

  async function save() {
    if (!form) return;
    setError("");
    try {
      await apiPost("/api/automations", buildPayload(form));
      setForm(null);
      await load();
    } catch (e: any) { setError(e.message); }
  }

  async function toggle(r: Rule) {
    await apiPatch(`/api/automations/${r.id}`, { enabled: !r.enabled });
    await load();
  }
  async function test(r: Rule) {
    setNote("");
    try {
      const d = await apiPost(`/api/automations/${r.id}/test`);
      setNote(`"${r.name}" → ${d.result}`);
    } catch (e: any) { setError(e.message); }
  }
  async function remove(r: Rule) {
    if (!confirm(`Delete rule "${r.name}"?`)) return;
    await apiDelete(`/api/automations/${r.id}`);
    await load();
  }

  return (
    <div>
      <div className="row spread" style={{ marginBottom: 6, flexWrap: "wrap", gap: 8 }}>
        <div>
          <h1 className="page-title">Automations</h1>
          <p className="page-sub" style={{ marginBottom: 0 }}>
            Wire triggers to actions — e.g. <b>if disk &gt; 90% then notify</b>, run a task on a schedule, or fire from an inbound webhook.
          </p>
        </div>
        <button className="primary" onClick={() => setForm({ ...blank, trigger: { ...blank.trigger }, action: { ...blank.action } })}>New rule</button>
      </div>

      {error && <div className="error" style={{ marginBottom: 10 }}>{error}</div>}
      {note && <div className="success" style={{ marginBottom: 10 }}>{note}</div>}

      {rules.length === 0 && <div className="card muted">No automation rules yet.</div>}

      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(360px, 1fr))" }}>
        {rules.map((r) => (
          <div key={r.id} className="card">
            <div className="row spread">
              <b style={{ fontSize: 15 }}>{r.name}</b>
              <button className={`switch ${r.enabled ? "on" : ""}`} onClick={() => toggle(r)} aria-label="toggle" />
            </div>
            <div className="row" style={{ gap: 6, margin: "10px 0", flexWrap: "wrap" }}>
              <span className="chip">{triggerText(r, meta)}</span>
              <span className="chip" style={{ borderColor: "var(--accent)" }}>→ {actionText(r)}</span>
            </div>
            {r.hook_path && (
              <div className="mono" style={{ fontSize: 11.5, color: "var(--muted)", marginBottom: 8, wordBreak: "break-all" }}>
                POST {r.hook_path}
                <button className="ghost" style={{ padding: "1px 7px", marginLeft: 6 }} onClick={() => navigator.clipboard?.writeText(location.origin + r.hook_path)}>copy</button>
              </div>
            )}
            <div className="row spread" style={{ fontSize: 12, color: "var(--muted)" }}>
              <span>fired {r.fire_count}× {r.last_fired ? `· last ${new Date(r.last_fired).toLocaleString()}` : ""}</span>
            </div>
            <div className="row" style={{ gap: 6, marginTop: 10 }}>
              <button onClick={() => test(r)}>Test</button>
              <button className="ghost" onClick={() => remove(r)}>Delete</button>
            </div>
          </div>
        ))}
      </div>

      {form && meta && (
        <div className="modal-backdrop" onClick={() => setForm(null)}>
          <div className="card modal" style={{ width: "min(540px, 94vw)" }} onClick={(e) => e.stopPropagation()}>
            <div className="row spread"><h3 style={{ marginTop: 0 }}>New automation</h3><button className="ghost" onClick={() => setForm(null)}>Close</button></div>

            <label className="field"><span>Name</span><input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Disk full alert" /></label>

            <div className="ds-fieldset">
              <div className="label" style={{ fontSize: 11, textTransform: "uppercase", letterSpacing: "0.08em", color: "var(--muted)", marginBottom: 6 }}>When (trigger)</div>
              <label className="field"><span>Trigger type</span>
                <select value={form.trigger_type} onChange={(e) => setForm({ ...form, trigger_type: e.target.value })}>
                  {meta.trigger_types.map((t) => <option key={t} value={t}>{t}</option>)}
                </select>
              </label>
              {form.trigger_type === "metric" && (
                <div className="row" style={{ gap: 8 }}>
                  <label className="field" style={{ flex: 2 }}><span>Metric</span>
                    <select value={form.trigger.metric} onChange={(e) => setForm({ ...form, trigger: { ...form.trigger, metric: e.target.value } })}>
                      {Object.entries(meta.metrics).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                    </select>
                  </label>
                  <label className="field" style={{ flex: 1 }}><span>Op</span>
                    <select value={form.trigger.op} onChange={(e) => setForm({ ...form, trigger: { ...form.trigger, op: e.target.value } })}>
                      {meta.ops.map((o) => <option key={o}>{o}</option>)}
                    </select>
                  </label>
                  <label className="field" style={{ flex: 1 }}><span>Value</span>
                    <input type="number" value={form.trigger.threshold} onChange={(e) => setForm({ ...form, trigger: { ...form.trigger, threshold: e.target.value } })} />
                  </label>
                </div>
              )}
              {form.trigger_type === "schedule" && (
                <label className="field"><span>Cron</span><input className="mono" value={form.trigger.cron} onChange={(e) => setForm({ ...form, trigger: { ...form.trigger, cron: e.target.value } })} placeholder="0 3 * * *" /></label>
              )}
              {form.trigger_type === "webhook" && (
                <p className="muted" style={{ fontSize: 12.5 }}>A secret URL is generated on save; POST to it to fire the action.</p>
              )}
            </div>

            <div className="ds-fieldset">
              <div className="label" style={{ fontSize: 11, textTransform: "uppercase", letterSpacing: "0.08em", color: "var(--muted)", marginBottom: 6 }}>Then (action)</div>
              <label className="field"><span>Action type</span>
                <select value={form.action_type} onChange={(e) => setForm({ ...form, action_type: e.target.value })}>
                  {meta.action_types.map((t) => <option key={t} value={t}>{t}</option>)}
                </select>
              </label>
              {form.action_type === "notify" && (
                <label className="field"><span>Message</span><input value={form.action.message} onChange={(e) => setForm({ ...form, action: { ...form.action, message: e.target.value } })} placeholder="Disk is nearly full" /></label>
              )}
              {form.action_type === "run_task" && (
                <label className="field"><span>Scheduled task</span>
                  <select value={form.action.task_id} onChange={(e) => setForm({ ...form, action: { ...form.action, task_id: e.target.value } })}>
                    <option value={0}>— pick a task —</option>
                    {meta.tasks.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                  </select>
                </label>
              )}
              {form.action_type === "service" && (
                <div className="row" style={{ gap: 8 }}>
                  <label className="field" style={{ flex: 2 }}><span>Service</span>
                    <select value={form.action.unit} onChange={(e) => setForm({ ...form, action: { ...form.action, unit: e.target.value } })}>
                      <option value="">— pick —</option>
                      {meta.services.map((s) => <option key={s}>{s}</option>)}
                    </select>
                  </label>
                  <label className="field" style={{ flex: 1 }}><span>Do</span>
                    <select value={form.action.action} onChange={(e) => setForm({ ...form, action: { ...form.action, action: e.target.value } })}>
                      {meta.service_actions.map((a) => <option key={a}>{a}</option>)}
                    </select>
                  </label>
                </div>
              )}
              {form.action_type === "data_backup" && <p className="muted" style={{ fontSize: 12.5 }}>Runs a restic data backup (configure it under Data Backups).</p>}
            </div>

            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button className="primary" disabled={!form.name.trim()} onClick={save}>Create rule</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
