import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { apiGet, apiPost } from "./api";
import type { UserInfo } from "./types";

interface AuthState {
  user: UserInfo | null;
  loading: boolean;
  login: (username: string, password: string, totp?: string) => Promise<"ok" | "totp">;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
}

const AuthContext = createContext<AuthState>(null!);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserInfo | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const data = await apiGet("/api/auth/me");
      setUser(data.user);
    } catch {
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
    const onUnauthorized = () => setUser(null);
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
    return "ok" as const;
  }, []);

  const logout = useCallback(async () => {
    try {
      await apiPost("/api/auth/logout");
    } finally {
      setUser(null);
    }
  }, []);

  return (
    <AuthContext.Provider value={{ user, loading, login, logout, refresh }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);
