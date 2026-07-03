export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function handle(res: Response): Promise<any> {
  if (res.status === 401) {
    window.dispatchEvent(new Event("integratedos:unauthorized"));
    throw new ApiError(401, "Not authenticated");
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      if (body.detail) detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* not json */
    }
    throw new ApiError(res.status, detail);
  }
  const ct = res.headers.get("content-type") ?? "";
  return ct.includes("application/json") ? res.json() : res;
}

export async function apiGet(path: string): Promise<any> {
  return handle(await fetch(path, { credentials: "same-origin" }));
}

export async function apiSend(method: string, path: string, body?: unknown): Promise<any> {
  return handle(
    await fetch(path, {
      method,
      credentials: "same-origin",
      headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    })
  );
}

export const apiPost = (path: string, body?: unknown) => apiSend("POST", path, body);
export const apiPatch = (path: string, body?: unknown) => apiSend("PATCH", path, body);
export const apiDelete = (path: string) => apiSend("DELETE", path);

export async function apiUpload(path: string, file: File, destDir: string): Promise<any> {
  const form = new FormData();
  form.append("file", file);
  form.append("path", destDir);
  return handle(await fetch(path, { method: "POST", credentials: "same-origin", body: form }));
}

/** Stream an NDJSON POST response, invoking onLine for each parsed line. */
export async function apiStream(
  path: string,
  body: unknown,
  onLine: (obj: any) => void,
  signal?: AbortSignal
): Promise<void> {
  const res = await fetch(path, {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (res.status === 401) {
    window.dispatchEvent(new Event("integratedos:unauthorized"));
    throw new ApiError(401, "Not authenticated");
  }
  if (!res.ok || !res.body) throw new ApiError(res.status, res.statusText);
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    const lines = buf.split("\n");
    buf = lines.pop() ?? "";
    for (const line of lines) {
      if (!line.trim()) continue;
      try {
        onLine(JSON.parse(line));
      } catch {
        /* skip malformed line */
      }
    }
  }
  if (buf.trim()) {
    try {
      onLine(JSON.parse(buf));
    } catch {
      /* ignore */
    }
  }
}

export function wsUrl(path: string): string {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${location.host}${path}`;
}
