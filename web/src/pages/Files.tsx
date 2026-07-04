import { useCallback, useEffect, useRef, useState } from "react";
import { apiGet, apiPost, apiUpload } from "../api";
import { useAuth } from "../auth";
import { fmtBytes, hasPerm, type FileEntry } from "../types";

export default function Files() {
  const { user } = useAuth();
  const canWrite = hasPerm(user, "files.write");
  const [path, setPath] = useState("home");
  const [entries, setEntries] = useState<FileEntry[]>([]);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [dragOver, setDragOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  const load = useCallback(async (p: string) => {
    setError("");
    try {
      const data = await apiGet(`/api/files/list?path=${encodeURIComponent(p)}`);
      setEntries(data.entries);
      setPath(data.path);
      setSelected(new Set());
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    load("home");
  }, [load]);

  const parts = path.split("/");
  const goto = (idx: number) => load(parts.slice(0, idx + 1).join("/"));

  async function uploadFiles(files: FileList | File[]) {
    setBusy(true);
    setError("");
    try {
      for (const f of Array.from(files)) {
        await apiUpload("/api/files/upload", f, path);
      }
      await load(path);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function mkdir() {
    const name = prompt("New folder name:");
    if (!name) return;
    try {
      await apiPost("/api/files/mkdir", { path: `${path}/${name}` });
      await load(path);
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function rename(entry: FileEntry) {
    const name = prompt("Rename to:", entry.name);
    if (!name || name === entry.name) return;
    try {
      await apiPost("/api/files/rename", { path: `${path}/${entry.name}`, new_name: name });
      await load(path);
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function removeSelected() {
    if (selected.size === 0) return;
    if (!confirm(`Delete ${selected.size} item(s)? This cannot be undone.`)) return;
    try {
      await apiPost("/api/files/delete", { paths: Array.from(selected).map((n) => `${path}/${n}`) });
      await load(path);
    } catch (e: any) {
      setError(e.message);
    }
  }

  function toggle(name: string) {
    setSelected((prev) => {
      const next = new Set(prev);
      next.has(name) ? next.delete(name) : next.add(name);
      return next;
    });
  }

  return (
    <div>
      <h1 className="page-title">Files</h1>
      <p className="page-sub">Your private space plus a shared area for all users.</p>

      <div className="row" style={{ marginBottom: 12 }}>
        <button className={path.startsWith("home") ? "primary" : ""} onClick={() => load("home")}>
          My files
        </button>
        <button className={path.startsWith("shared") ? "primary" : ""} onClick={() => load("shared")}>
          Shared
        </button>
        <div style={{ flex: 1 }} />
        {canWrite && (
          <>
            <button onClick={mkdir}>New folder</button>
            <button onClick={() => fileInput.current?.click()} disabled={busy}>
              {busy ? "Uploading…" : "Upload"}
            </button>
            <input
              ref={fileInput}
              type="file"
              multiple
              hidden
              onChange={(e) => e.target.files && uploadFiles(e.target.files)}
            />
            {selected.size > 0 && (
              <button className="danger" onClick={removeSelected}>
                Delete ({selected.size})
              </button>
            )}
          </>
        )}
      </div>

      <div className="crumbs" style={{ marginBottom: 10 }}>
        {parts.map((p, i) => (
          <span key={i} className="row" style={{ gap: 4 }}>
            {i > 0 && <span className="sep">/</span>}
            <button onClick={() => goto(i)}>{i === 0 ? (p === "home" ? "My files" : "Shared") : p}</button>
          </span>
        ))}
      </div>

      {error && <div className="error" style={{ marginBottom: 10 }}>{error}</div>}

      <div
        className="card"
        style={{ padding: 0, borderColor: dragOver ? "var(--accent)" : undefined }}
        onDragOver={(e) => {
          if (!canWrite) return;
          e.preventDefault();
          setDragOver(true);
        }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(e) => {
          if (!canWrite) return;
          e.preventDefault();
          setDragOver(false);
          if (e.dataTransfer.files.length) uploadFiles(e.dataTransfer.files);
        }}
      >
        <table>
          <thead>
            <tr>
              {canWrite && <th style={{ width: 32 }} />}
              <th>Name</th>
              <th className="num">Size</th>
              <th className="num">Modified</th>
              <th style={{ width: 190 }} />
            </tr>
          </thead>
          <tbody>
            {entries.length === 0 && (
              <tr>
                <td colSpan={5} className="empty">
                  Empty folder{canWrite ? " — drop files here to upload" : ""}
                </td>
              </tr>
            )}
            {entries.map((e) => (
              <tr key={e.name}>
                {canWrite && (
                  <td>
                    <input type="checkbox" checked={selected.has(e.name)} onChange={() => toggle(e.name)} />
                  </td>
                )}
                <td>
                  {e.is_dir ? (
                    <a
                      href="#"
                      onClick={(ev) => {
                        ev.preventDefault();
                        load(`${path}/${e.name}`);
                      }}
                    >
                      🗀 {e.name}
                    </a>
                  ) : (
                    <span>{e.name}</span>
                  )}
                </td>
                <td className="num">{e.is_dir ? "—" : fmtBytes(e.size)}</td>
                <td className="num muted">{new Date(e.mtime * 1000).toLocaleString()}</td>
                <td style={{ textAlign: "right" }}>
                  <div className="row" style={{ justifyContent: "flex-end", gap: 6 }}>
                    <a
                      className="btn"
                      href={
                        e.is_dir
                          ? `/api/files/download-zip?path=${encodeURIComponent(`${path}/${e.name}`)}`
                          : `/api/files/download?path=${encodeURIComponent(`${path}/${e.name}`)}`
                      }
                    >
                      {e.is_dir ? "Zip" : "Download"}
                    </a>
                    {canWrite && (
                      <button className="ghost" onClick={() => rename(e)}>
                        Rename
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
