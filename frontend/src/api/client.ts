// CLAUDE.md §10: wraps REST calls with the JWT attached. The access token
// lives only in memory here — never in localStorage — per the frontend
// secrets policy in CLAUDE.md §2.
import type {
  BlockEntry,
  ChatbotConversation,
  ChatbotMessage,
  ChatbotQueryRequest,
  ChatbotStreamEvent,
  ChatMessage,
  Club,
  ClubPost,
  FollowEntry,
  FriendRequest,
  Friendship,
  LoginRequest,
  Match,
  MatchEvent,
  Notification,
  NotificationPreferences,
  PresenceEntry,
  RegisterRequest,
  Room,
  TokenResponse,
  UnreadCount,
  User,
  UserSearchResult,
  WinProb,
} from "../types/api";

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8080";

let accessToken: string | null = null;

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

export function getAccessToken(): string | null {
  return accessToken;
}

// avatar_url comes back from the API as a path relative to the gateway
// (e.g. "/api/auth/avatars/{id}"), not an absolute URL — an <img src> of
// that raw path would resolve against the frontend's own dev-server origin
// (localhost:5173) instead of the gateway (localhost:8080), so every
// consumer needs to resolve it against BASE_URL first.
export function resolveAvatarUrl(url: string | null | undefined): string | null {
  if (!url) return null;
  if (/^https?:\/\//.test(url)) return url;
  return `${BASE_URL}${url}`;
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

// Multipart upload — deliberately omits Content-Type so the browser sets
// its own "multipart/form-data; boundary=..." header, which request()'s
// hardcoded "application/json" would otherwise stomp on.
async function requestMultipart<T>(path: string, formData: FormData): Promise<T> {
  const headers = new Headers();
  if (accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }
  const response = await fetch(`${BASE_URL}${path}`, { method: "POST", headers, body: formData });
  if (!response.ok) {
    const body = await response.text();
    throw new Error(`${response.status} ${response.statusText}: ${body}`);
  }
  return (await response.json()) as T;
}

// POST /chatbot/query streams newline-delimited JSON events instead of a
// single body (chatbot-service/app/routers/chatbot.py) so the answer can be
// rendered token-by-token as it's generated rather than all at once.
async function requestStream(
  path: string,
  options: RequestInit,
  onEvent: (event: ChatbotStreamEvent) => void,
): Promise<void> {
  const headers = new Headers(options.headers);
  headers.set("Content-Type", "application/json");
  if (accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }

  const response = await fetch(`${BASE_URL}${path}`, { ...options, headers });
  if (!response.ok || !response.body) {
    const body = await response.text();
    throw new Error(`${response.status} ${response.statusText}: ${body}`);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const line of lines) {
      if (!line.trim()) continue;
      onEvent(JSON.parse(line) as ChatbotStreamEvent);
    }
  }
  if (buffer.trim()) {
    onEvent(JSON.parse(buffer) as ChatbotStreamEvent);
  }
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
  searchUsers: (q: string) => request<UserSearchResult[]>(`/api/auth/users?q=${encodeURIComponent(q)}`),
  getUser: (userId: string) => request<UserSearchResult>(`/api/auth/users/${userId}`),
  uploadAvatar: (file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    return requestMultipart<User>("/api/auth/profile/avatar", formData);
  },

  liveMatches: () => request<Match[]>("/api/matches/live"),
  matchHistory: (days = 7) => request<Match[]>(`/api/matches/history?days=${days}`),
  getMatch: (matchId: string) => request<Match>(`/api/matches/${matchId}`),
  matchEvents: (matchId: string) => request<MatchEvent[]>(`/api/matches/${matchId}/events`),
  winProbCurrent: (matchId: string) => request<WinProb>(`/api/winprob/${matchId}/current`),

  // ---- social ----
  follow: (userId: string) => request<{ status: string }>(`/api/social/follow/${userId}`, { method: "POST" }),
  unfollow: (userId: string) => request<void>(`/api/social/follow/${userId}`, { method: "DELETE" }),
  followers: (userId: string) => request<FollowEntry[]>(`/api/social/followers/${userId}`),
  following: (userId: string) => request<FollowEntry[]>(`/api/social/following/${userId}`),
  friendRequests: (direction: "incoming" | "outgoing" = "incoming") =>
    request<FriendRequest[]>(`/api/social/friend-requests?direction=${direction}`),
  sendFriendRequest: (addresseeId: string) =>
    request<FriendRequest>("/api/social/friend-requests", {
      method: "POST",
      body: JSON.stringify({ addressee_id: addresseeId }),
    }),
  acceptFriendRequest: (requestId: string) =>
    request<Friendship>(`/api/social/friend-requests/${requestId}/accept`, { method: "POST" }),
  blockUser: (userId: string) => request<{ status: string }>(`/api/social/block/${userId}`, { method: "POST" }),
  unblockUser: (userId: string) => request<void>(`/api/social/block/${userId}`, { method: "DELETE" }),
  blockedUsers: () => request<BlockEntry[]>("/api/social/blocked"),

  // ---- clubs ----
  listClubs: () => request<Club[]>("/api/clubs"),
  createClub: (data: { name: string; description?: string; team_affiliation?: string }) =>
    request<Club>("/api/clubs", { method: "POST", body: JSON.stringify(data) }),
  getClub: (clubId: string) => request<Club>(`/api/clubs/${clubId}`),
  joinClub: (clubId: string) => request<{ status: string }>(`/api/clubs/${clubId}/join`, { method: "POST" }),
  clubPosts: (clubId: string) => request<ClubPost[]>(`/api/clubs/${clubId}/posts`),
  createClubPost: (clubId: string, content: string) =>
    request<ClubPost>(`/api/clubs/${clubId}/posts`, { method: "POST", body: JSON.stringify({ content }) }),

  // ---- chat ----
  listRooms: () => request<Room[]>("/api/chat/rooms"),
  createDmRoom: (otherUserId: string) =>
    request<Room>("/api/chat/rooms", { method: "POST", body: JSON.stringify({ type: "dm", other_user_id: otherUserId }) }),
  createClubRoom: (clubId: string, name?: string) =>
    request<Room>("/api/chat/rooms", { method: "POST", body: JSON.stringify({ type: "club", club_id: clubId, name }) }),
  roomMessages: (roomId: string) => request<ChatMessage[]>(`/api/chat/rooms/${roomId}/messages`),
  markRoomRead: (roomId: string) => request<void>(`/api/chat/rooms/${roomId}/read`, { method: "POST" }),

  // ---- notifications ----
  listNotifications: () => request<Notification[]>("/api/notifications"),
  markNotificationRead: (id: string) => request<Notification>(`/api/notifications/${id}/read`, { method: "POST" }),
  unreadCount: () => request<UnreadCount>("/api/notifications/unread-count"),
  updateNotificationPreferences: (prefs: Partial<NotificationPreferences>) =>
    request<NotificationPreferences>("/api/notifications/preferences", { method: "PATCH", body: JSON.stringify(prefs) }),
  presence: (userIds: string[]) =>
    userIds.length === 0
      ? Promise.resolve({} as Record<string, PresenceEntry>)
      : request<Record<string, PresenceEntry>>(`/api/notifications/presence?user_ids=${userIds.join(",")}`),

  // ---- chatbot ----
  chatbotQueryStream: (payload: ChatbotQueryRequest, onEvent: (event: ChatbotStreamEvent) => void) =>
    requestStream("/api/chatbot/query", { method: "POST", body: JSON.stringify(payload) }, onEvent),
  chatbotConversations: () => request<ChatbotConversation[]>("/api/chatbot/conversations"),
  chatbotConversationMessages: (conversationId: string) =>
    request<ChatbotMessage[]>(`/api/chatbot/conversations/${conversationId}/messages`),
  deleteChatbotConversation: (conversationId: string) =>
    request<void>(`/api/chatbot/conversations/${conversationId}`, { method: "DELETE" }),
};
