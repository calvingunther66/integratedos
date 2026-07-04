import { useEffect, useRef, useState } from "react";
import { wsUrl } from "../api";

interface Props {
  /** Base path for the module's job WS, e.g. "/api/update/jobs" */
  jobsBase: string;
  jobId: string | null;
  onDone?: (status: string) => void;
  height?: number;
}

/** Streams a job's live output; replays history on connect. */
export default function JobConsole({ jobsBase, jobId, onDone, height = 260 }: Props) {
  const [lines, setLines] = useState<string[]>([]);
  const [status, setStatus] = useState<string>("running");
  const preRef = useRef<HTMLPreElement>(null);

  useEffect(() => {
    if (!jobId) return;
    setLines([]);
    setStatus("running");
    const ws = new WebSocket(wsUrl(`${jobsBase}/${jobId}/ws`));
    ws.onmessage = (e) => {
      const msg = JSON.parse(e.data);
      if (msg.type === "line") {
        setLines((prev) => [...prev, msg.data]);
      } else if (msg.type === "end") {
        setStatus(msg.status);
        onDone?.(msg.status);
      }
    };
    return () => ws.close();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId, jobsBase]);

  useEffect(() => {
    preRef.current?.scrollTo({ top: preRef.current.scrollHeight });
  }, [lines]);

  if (!jobId) return null;

  return (
    <div>
      <div className="row" style={{ gap: 8, marginBottom: 6 }}>
        <span className="badge">
          <span className={`s-dot ${status === "running" ? "s-warning" : status === "success" ? "s-good" : "s-critical"}`} />
          {status}
        </span>
      </div>
      <pre className="output" ref={preRef} style={{ maxHeight: height, minHeight: 120 }}>
        {lines.join("\n") || "…"}
      </pre>
    </div>
  );
}
