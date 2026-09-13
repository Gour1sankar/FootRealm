// CLAUDE.md §10: wraps REST calls with the JWT attached. The access token
// lives only in memory here — never in localStorage — per the frontend
// secrets policy in CLAUDE.md §2.
import type {
  LoginRequest,
  Match,
  RegisterRequest,
  TokenResponse,
  User,
  WinProb,
} from "../types/api";

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8080";

let accessToken: string | null = null;

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  headers.set("Content-Type", "application/json");
  if (accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }

  const response = await fetch(`${BASE_URL}${path}`, { ...options, headers });
  if (!response.ok) {
    const body = await response.text();
    throw new Error(`${response.status} ${response.statusText}: ${body}`);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export const api = {
  register: (data: RegisterRequest) =>
    request<User>("/api/auth/register", { method: "POST", body: JSON.stringify(data) }),
  login: (data: LoginRequest) =>
    request<TokenResponse>("/api/auth/login", { method: "POST", body: JSON.stringify(data) }),
  refresh: (refreshToken: string) =>
    request<TokenResponse>("/api/auth/refresh", {
      method: "POST",
      body: JSON.stringify({ refresh_token: refreshToken }),
    }),
  me: () => request<User>("/api/auth/me"),
  liveMatches: () => request<Match[]>("/api/matches/live"),
  matchHistory: (days = 7) => request<Match[]>(`/api/matches/history?days=${days}`),
  winProbCurrent: (matchId: string) => request<WinProb>(`/api/winprob/${matchId}/current`),
};
