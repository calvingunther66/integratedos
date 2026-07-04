import { useEffect, useRef, useState } from "react";
import { apiGet, apiPost, apiStream } from "../api";
import { useAuth } from "../auth";
import { hasPerm } from "../types";

interface Msg {
  role: "user" | "assistant";
  content: string;
}

interface ModelInfo {
  name: string;
  size: number;
  parameter_size: string;
}

export default function AiChat() {
  const { user } = useAuth();
  const canManage = hasPerm(user, "ai.manage");
  const [status, setStatus] = useState<{ online: boolean; default_model: string } | null>(null);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [model, setModel] = useState("");
  const [messages, setMessages] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState("");
  const [pullName, setPullName] = useState("");
  const [pullProgress, setPullProgress] = useState("");
  const abortRef = useRef<AbortController | null>(null);
  const logRef = useRef<HTMLDivElement>(null);

  async function loadModels() {
    try {
      const st = await apiGet("/api/ai/status");
      setStatus(st);
      if (st.online) {
        const data = await apiGet("/api/ai/models");
        setModels(data.models);
        if (data.models.length && !model) {
          const preferred = data.models.find((m: ModelInfo) => m.name.startsWith(st.default_model));
          setModel(preferred?.name ?? data.models[0].name);
        }
      }
    } catch {
      setStatus({ online: false, default_model: "" });
    }
  }

  useEffect(() => {
    loadModels();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight });
  }, [messages]);

  async function send() {
    const text = input.trim();
    if (!text || streaming) return;
    setError("");
    setInput("");
    const history: Msg[] = [...messages, { role: "user", content: text }];
    setMessages([...history, { role: "assistant", content: "" }]);
    setStreaming(true);
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    try {
      await apiStream(
        "/api/ai/chat",
        { model, messages: history },
        (obj) => {
          if (obj.error) {
            setError(obj.error);
            return;
          }
          const delta = obj.message?.content ?? "";
          if (delta) {
            setMessages((prev) => {
              const next = [...prev];
              next[next.length - 1] = {
                role: "assistant",
                content: next[next.length - 1].content + delta,
              };
              return next;
            });
          }
        },
        ctrl.signal
      );
    } catch (e: any) {
      if (e.name !== "AbortError") setError(e.message);
    } finally {
      setStreaming(false);
      abortRef.current = null;
    }
  }

  async function pull() {
    if (!pullName.trim()) return;
    setPullProgress("starting…");
    try {
      await apiStream("/api/ai/models/pull", { model: pullName.trim() }, (obj) => {
        if (obj.error) {
          setPullProgress(obj.error);
          return;
        }
        if (obj.total && obj.completed) {
          setPullProgress(`${obj.status} ${((obj.completed / obj.total) * 100).toFixed(0)}%`);
        } else if (obj.status) {
          setPullProgress(obj.status);
        }
      });
      setPullProgress("done");
      setPullName("");
      await loadModels();
    } catch (e: any) {
      setPullProgress(e.message);
    }
  }

  async function deleteModel(name: string) {
    if (!confirm(`Delete model ${name}?`)) return;
    try {
      await apiPost("/api/ai/models/delete", { model: name });
      await loadModels();
    } catch (e: any) {
      setError(e.message);
    }
  }

  if (status && !status.online) {
    return (
      <div>
        <h1 className="page-title">AI Chat</h1>
        <div className="card" style={{ maxWidth: 560 }}>
          <div className="row" style={{ gap: 8, marginBottom: 8 }}>
            <span className="badge">
              <span className="s-dot s-critical" />
              Ollama offline
            </span>
          </div>
          <p className="muted" style={{ margin: 0 }}>
            The Ollama service isn't reachable. On the Pi, run{" "}
            <span className="mono">sudo systemctl start ollama</span> or check the Power &
            Services page.
          </p>
          <div style={{ marginTop: 12 }}>
            <button onClick={loadModels}>Retry</button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "calc(100vh - 44px)" }}>
      <div className="row spread" style={{ marginBottom: 10 }}>
        <div>
          <h1 className="page-title">AI Chat</h1>
          <p className="page-sub" style={{ marginBottom: 0 }}>
            Runs entirely on this device via Ollama.
          </p>
        </div>
        <div className="row">
          <select value={model} onChange={(e) => setModel(e.target.value)}>
            {models.map((m) => (
              <option key={m.name} value={m.name}>
                {m.name} {m.parameter_size && `(${m.parameter_size})`}
              </option>
            ))}
            {models.length === 0 && <option value="">no models installed</option>}
          </select>
          {messages.length > 0 && (
            <button className="ghost" onClick={() => setMessages([])}>
              Clear
            </button>
          )}
        </div>
      </div>

      {canManage && (
        <div className="row" style={{ marginBottom: 10 }}>
          <input
            placeholder="Pull model, e.g. llama3.1:8b"
            value={pullName}
            onChange={(e) => setPullName(e.target.value)}
            style={{ width: 220 }}
          />
          <button onClick={pull}>Pull</button>
          {pullProgress && <span className="muted">{pullProgress}</span>}
          {model && (
            <button className="danger" onClick={() => deleteModel(model)}>
              Delete selected model
            </button>
          )}
        </div>
      )}

      <div className="chat-log" ref={logRef}>
        {messages.length === 0 && (
          <div className="empty">Ask anything — inference happens locally on the Pi.</div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`msg ${m.role}`}>
            {m.content || (streaming && i === messages.length - 1 ? "…" : "")}
          </div>
        ))}
      </div>

      {error && <div className="error" style={{ marginBottom: 6 }}>{error}</div>}

      <div className="row" style={{ paddingTop: 8 }}>
        <textarea
          style={{ flex: 1, resize: "none", height: 60 }}
          placeholder={models.length ? "Message… (Enter to send, Shift+Enter for newline)" : "Install a model first"}
          value={input}
          disabled={models.length === 0}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              send();
            }
          }}
        />
        {streaming ? (
          <button className="danger" onClick={() => abortRef.current?.abort()}>
            Stop
          </button>
        ) : (
          <button className="primary" onClick={send} disabled={!input.trim() || models.length === 0}>
            Send
          </button>
        )}
      </div>
    </div>
  );
}
