import { useCallback, useEffect, useState } from "react";
import { apiDelete, apiGet, apiPost } from "../api";

interface Pin {
  id: number;
  name: string;
  line: number;
  direction: "in" | "out";
  state: boolean | null;
}

export default function Gpio() {
  const [pins, setPins] = useState<Pin[]>([]);
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState({ name: "", line: 17, direction: "out" as "in" | "out" });

  const load = useCallback(async () => {
    try {
      const data = await apiGet("/api/gpio/pins");
      setPins(data.pins);
      setError("");
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, [load]);

  async function addPin(e: React.FormEvent) {
    e.preventDefault();
    try {
      await apiPost("/api/gpio/pins", form);
      setAdding(false);
      setForm({ name: "", line: 17, direction: "out" });
      await load();
    } catch (err: any) {
      setError(err.message);
    }
  }

  async function toggle(pin: Pin) {
    try {
      await apiPost(`/api/gpio/pins/${pin.id}/set`, { state: !pin.state });
      await load();
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function remove(pin: Pin) {
    if (!confirm(`Remove pin "${pin.name}" (GPIO ${pin.line})?`)) return;
    try {
      await apiDelete(`/api/gpio/pins/${pin.id}`);
      await load();
    } catch (e: any) {
      setError(e.message);
    }
  }

  return (
    <div>
      <div className="row spread" style={{ marginBottom: 12 }}>
        <div>
          <h1 className="page-title">GPIO</h1>
          <p className="page-sub" style={{ marginBottom: 0 }}>
            Named pins on the 40-pin header (BCM numbering).
          </p>
        </div>
        <button className="primary" onClick={() => setAdding(true)}>
          Add pin
        </button>
      </div>

      {error && <div className="error" style={{ marginBottom: 10 }}>{error}</div>}

      <div className="grid tiles">
        {pins.length === 0 && <div className="empty card">No pins configured yet.</div>}
        {pins.map((pin) => (
          <div key={pin.id} className="card tile">
            <div className="row spread">
              <div className="label">GPIO {pin.line} · {pin.direction === "out" ? "output" : "input"}</div>
              <button className="ghost" style={{ padding: "2px 8px" }} onClick={() => remove(pin)}>
                ✕
              </button>
            </div>
            <div className="value" style={{ fontSize: 18 }}>
              {pin.name}
            </div>
            <div className="row spread" style={{ marginTop: 8 }}>
              <span className="badge">
                <span className={`s-dot ${pin.state ? "s-good" : "s-muted"}`} />
                {pin.state === null ? "unknown" : pin.state ? "HIGH" : "LOW"}
              </span>
              {pin.direction === "out" && (
                <button
                  className={`switch ${pin.state ? "on" : ""}`}
                  aria-label={`Toggle ${pin.name}`}
                  onClick={() => toggle(pin)}
                />
              )}
            </div>
          </div>
        ))}
      </div>

      {adding && (
        <div className="modal-backdrop" onClick={() => setAdding(false)}>
          <form className="card modal" onClick={(e) => e.stopPropagation()} onSubmit={addPin}>
            <h3>Add GPIO pin</h3>
            <label className="field">
              Name
              <input
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                placeholder="e.g. Desk lamp relay"
                autoFocus
              />
            </label>
            <label className="field">
              BCM line (0–27)
              <input
                type="number"
                min={0}
                max={27}
                value={form.line}
                onChange={(e) => setForm({ ...form, line: Number(e.target.value) })}
              />
            </label>
            <label className="field">
              Direction
              <select
                value={form.direction}
                onChange={(e) => setForm({ ...form, direction: e.target.value as "in" | "out" })}
              >
                <option value="out">Output (control something)</option>
                <option value="in">Input (read a sensor/switch)</option>
              </select>
            </label>
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button type="button" className="ghost" onClick={() => setAdding(false)}>
                Cancel
              </button>
              <button className="primary" disabled={!form.name.trim()}>
                Add
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
