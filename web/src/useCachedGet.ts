import { useCallback, useEffect, useRef, useState } from "react";
import { apiGet } from "./api";

/**
 * Module-level SWR-style cache keyed by URL. Pages render the last-known
 * response instantly on revisit and refresh in the background, so navigating
 * between pages never shows a blank frame after the first visit.
 */
const cache = new Map<string, unknown>();

/** Drop everything (e.g. on logout) so the next user doesn't see stale data. */
export function clearApiCache() {
  cache.clear();
}

interface Options {
  /** Re-fetch on this interval (ms) while the page is mounted. */
  refreshMs?: number;
  /** When false, the hook does nothing (e.g. permission-gated fetches). */
  enabled?: boolean;
}

export function useCachedGet<T = any>(url: string, opts: Options = {}) {
  const { refreshMs, enabled = true } = opts;
  const [data, setData] = useState<T | undefined>(() =>
    enabled ? (cache.get(url) as T | undefined) : undefined
  );
  const [error, setError] = useState("");
  // Guard against a slow response landing after the URL changed or unmount.
  const activeUrl = useRef(url);

  const reload = useCallback(async () => {
    if (!enabled) return;
    try {
      const d = await apiGet(url);
      cache.set(url, d);
      if (activeUrl.current === url) {
        setData(d);
        setError("");
      }
    } catch (e: any) {
      if (activeUrl.current === url) setError(e.message);
    }
  }, [url, enabled]);

  useEffect(() => {
    activeUrl.current = url;
    if (!enabled) return;
    setData(cache.get(url) as T | undefined);
    reload();
    if (refreshMs) {
      const t = setInterval(reload, refreshMs);
      return () => clearInterval(t);
    }
  }, [url, enabled, refreshMs, reload]);

  return { data, error, loading: data === undefined && !error, reload };
}
