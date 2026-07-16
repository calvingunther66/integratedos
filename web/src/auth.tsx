import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { apiGet, apiPost } from "./api";
import { clearApiCache } from "./useCachedGet";
import type { UserInfo } from "./types";

interface AuthState {
  user: UserInfo | null;
  modules: Record<string, boolean>;
  loading: boolean;
  login: (username: string, password: string, totp?: string) => Promise<"ok" | "totp">;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
}

const AuthContext = createContext<AuthState>(null!);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserInfo | null>(null);
  const [modules, setModules] = useState<Record<string, boolean>>({});
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const data = await apiGet("/api/auth/me");
      setUser(data.user);
      setModules(data.modules ?? {});
    } catch {
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
    const onUnauthorized = () => {
      clearApiCache();
      setUser(null);
    };
    window.addEventListener("integratedos:unauthorized", onUnauthorized);
    return () => window.removeEventListener("integratedos:unauthorized", onUnauthorized);
  }, [refresh]);

  const login = useCallback(async (username: string, password: string, totp?: string) => {
    const data = await apiPost("/api/auth/login", {
      username,
      password,
      totp_code: totp ?? "",
    });
    if (data.totp_required) return "totp" as const;
    setUser(data.user);
    // Fetch module-enabled state (not included in the login payload).
    try {
      const me = await apiGet("/api/auth/me");
      setModules(me.modules ?? {});
    } catch {
      /* non-fatal */
    }
    return "ok" as const;
  }, []);

  const logout = useCallback(async () => {
    try {
      await apiPost("/api/auth/logout");
    } finally {
      clearApiCache();
      setUser(null);
    }
  }, []);

  return (
    <AuthContext.Provider value={{ user, modules, loading, login, logout, refresh }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);
