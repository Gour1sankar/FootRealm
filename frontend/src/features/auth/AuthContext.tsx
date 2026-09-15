// CLAUDE.md §10: access token held in memory (via api/client.ts), refresh
// token in localStorage, silently refreshed on load via /api/auth/refresh.
import { createContext, ReactNode, useContext, useEffect, useRef, useState } from "react";
import { api, setAccessToken } from "../../api/client";
import type { User } from "../../types/api";

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  login: (username: string, password: string) => Promise<void>;
  logout: () => void;
  updateUser: (patch: Partial<User>) => void;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

const REFRESH_TOKEN_STORAGE_KEY = "footrealm_refresh_token";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const hasAttemptedRefresh = useRef(false);

  useEffect(() => {
    // React 18 StrictMode double-invokes mount effects in dev. Refresh
    // tokens are single-use (rotate-on-use — auth-service revokes the old
    // one the instant it's redeemed), so a second concurrent call with the
    // same stored token would fail and its `.catch` would wipe out the
    // *first* call's newly-rotated token from localStorage, logging the
    // user out on what should be a no-op remount. Guard so only the first
    // invocation actually runs.
    if (hasAttemptedRefresh.current) return;
    hasAttemptedRefresh.current = true;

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
      .catch((err) => {
        // Only a genuine 401 (token actually invalid/expired/revoked)
        // means the stored token is unusable — clear it so we don't keep
        // retrying a dead token. Any other failure (rate-limited, a
        // transient network blip, the gateway briefly unavailable) is not
        // proof the token is bad, so leave it in place for the next
        // mount/reload to retry rather than forcing a silent logout.
        const status = err instanceof Error ? parseInt(err.message.slice(0, 3), 10) : 0;
        if (status === 401) {
          localStorage.removeItem(REFRESH_TOKEN_STORAGE_KEY);
        }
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

  function updateUser(patch: Partial<User>) {
    setUser((prev) => (prev ? { ...prev, ...patch } : prev));
  }

  return (
    <AuthContext.Provider value={{ user, loading, login, logout, updateUser }}>{children}</AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
