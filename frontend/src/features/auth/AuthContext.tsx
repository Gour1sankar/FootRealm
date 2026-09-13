// CLAUDE.md §10: access token held in memory (via api/client.ts), refresh
// token in localStorage, silently refreshed on load via /api/auth/refresh.
import { createContext, ReactNode, useContext, useEffect, useState } from "react";
import { api, setAccessToken } from "../../api/client";
import type { User } from "../../types/api";

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  login: (username: string, password: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

const REFRESH_TOKEN_STORAGE_KEY = "footrealm_refresh_token";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const storedRefreshToken = localStorage.getItem(REFRESH_TOKEN_STORAGE_KEY);
    if (!storedRefreshToken) {
      setLoading(false);
      return;
    }

    api
      .refresh(storedRefreshToken)
      .then(async (tokens) => {
        setAccessToken(tokens.access_token);
        localStorage.setItem(REFRESH_TOKEN_STORAGE_KEY, tokens.refresh_token);
        setUser(await api.me());
      })
      .catch(() => {
        localStorage.removeItem(REFRESH_TOKEN_STORAGE_KEY);
      })
      .finally(() => setLoading(false));
  }, []);

  async function login(username: string, password: string) {
    const tokens = await api.login({ username, password });
    setAccessToken(tokens.access_token);
    localStorage.setItem(REFRESH_TOKEN_STORAGE_KEY, tokens.refresh_token);
    setUser(await api.me());
  }

  function logout() {
    setAccessToken(null);
    localStorage.removeItem(REFRESH_TOKEN_STORAGE_KEY);
    setUser(null);
  }

  return <AuthContext.Provider value={{ user, loading, login, logout }}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
