// CLAUDE.md §10: live updates are WebSocket, never polling. Connects
// straight through the gateway (CLAUDE.md §5).
import type { ChatMessage, MatchSocketMessage, Notification } from "../types/api";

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

export interface ChatSocketHandle {
  send: (content: string) => void;
  close: () => void;
}

// CLAUDE.md §3: JWT via `?token=` — browsers can't set custom headers on a
// WebSocket handshake, so the access token travels in the query string
// instead of an Authorization header here specifically.
export function connectChatSocket(
  roomId: string,
  token: string,
  onMessage: (msg: ChatMessage) => void
): ChatSocketHandle {
  const socket = new WebSocket(`${WS_BASE_URL}/ws/chat/${roomId}?token=${encodeURIComponent(token)}`);

  socket.onmessage = (event) => {
    try {
      onMessage(JSON.parse(event.data as string) as ChatMessage);
    } catch {
      // Ignore malformed frames.
    }
  };

  return {
    send: (content: string) => {
      if (socket.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ content }));
      }
    },
    close: () => socket.close(),
  };
}

export function connectNotificationSocket(token: string, onMessage: (n: Notification) => void): () => void {
  const socket = new WebSocket(`${WS_BASE_URL}/ws/notifications?token=${encodeURIComponent(token)}`);

  socket.onmessage = (event) => {
    try {
      onMessage(JSON.parse(event.data as string) as Notification);
    } catch {
      // Ignore malformed frames.
    }
  };

  return () => socket.close();
}
