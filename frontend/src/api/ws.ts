// CLAUDE.md §10: live updates are WebSocket, never polling. Connects
// straight to `/ws/matches/{id}` through the gateway (CLAUDE.md §5).
import type { MatchSocketMessage } from "../types/api";

const WS_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8080").replace(
  /^http/,
  "ws"
);

export function connectMatchSocket(matchId: string, onMessage: (msg: MatchSocketMessage) => void): () => void {
  const socket = new WebSocket(`${WS_BASE_URL}/ws/matches/${matchId}`);

  socket.onmessage = (event) => {
    try {
      const parsed = JSON.parse(event.data as string) as MatchSocketMessage;
      onMessage(parsed);
    } catch {
      // Ignore malformed frames rather than crash the socket handler.
    }
  };

  return () => socket.close();
}
