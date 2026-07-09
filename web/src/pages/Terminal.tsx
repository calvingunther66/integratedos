import { useEffect, useRef, useState } from "react";
import { Terminal } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import { wsUrl } from "../api";

export default function TerminalPage() {
  const containerRef = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState<"connecting" | "open" | "closed">("connecting");
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const term = new Terminal({
      fontFamily: '"IBM Plex Mono", ui-monospace, "SF Mono", Menlo, Consolas, monospace',
      fontSize: 12.5,
      cursorBlink: true,
      theme: {
        background: "#1d1813",
        foreground: "#e9e2d2",
        cursor: "#c15f3c",
        selectionBackground: "rgba(193,95,60,0.30)",
      },
    });
    const fit = new FitAddon();
    term.loadAddon(fit);
    term.open(el);
    fit.fit();

    const ws = new WebSocket(wsUrl("/api/terminal/ws"));
    setStatus("connecting");

    ws.onopen = () => {
      setStatus("open");
      ws.send(JSON.stringify({ type: "resize", cols: term.cols, rows: term.rows }));
      term.focus();
    };
    ws.onmessage = (e) => term.write(e.data as string);
    ws.onclose = () => {
      setStatus("closed");
      term.write("\r\n\x1b[90m[session ended — press Reconnect]\x1b[0m\r\n");
    };

    const dataSub = term.onData((data) => {
      if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "input", data }));
    });
    const resizeSub = term.onResize(({ cols, rows }) => {
      if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "resize", cols, rows }));
    });

    const observer = new ResizeObserver(() => fit.fit());
    observer.observe(el);

    return () => {
      observer.disconnect();
      dataSub.dispose();
      resizeSub.dispose();
      ws.close();
      term.dispose();
    };
  }, [nonce]);

  return (
    <div>
      <div className="row spread" style={{ marginBottom: 12 }}>
        <div>
          <h1 className="page-title">Terminal</h1>
          <p className="page-sub" style={{ marginBottom: 0 }}>
            Live shell on the device. Sessions are audit-logged.
          </p>
        </div>
        <div className="row">
          <span className="badge">
            <span className={`s-dot ${status === "open" ? "s-good" : status === "connecting" ? "s-warning" : "s-critical"}`} />
            {status}
          </span>
          {status === "closed" && (
            <button className="primary" onClick={() => setNonce((n) => n + 1)}>
              Reconnect
            </button>
          )}
        </div>
      </div>
      <div className="term-wrap" ref={containerRef} />
    </div>
  );
}
