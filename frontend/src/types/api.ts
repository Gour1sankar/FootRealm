export interface User {
  id: string;
  email: string;
  username: string;
  display_name: string;
  avatar_url: string | null;
  created_at: string;
}

export interface UserSearchResult {
  id: string;
  username: string;
  display_name: string;
  avatar_url: string | null;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
}

export interface RegisterRequest {
  email: string;
  username: string;
  password: string;
  display_name: string;
}

export interface LoginRequest {
  username: string;
  password: string;
}

export interface Match {
  id: string;
  home_team: string;
  away_team: string;
  competition: string;
  kickoff_time: string;
  status: string;
  home_score: number;
  away_score: number;
  current_minute: number;
}

export interface MatchEvent {
  id: string;
  match_id: string;
  event_type: string;
  minute: number;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface WinProb {
  match_id: string;
  minute: number;
  home_prob: number;
  draw_prob: number;
  away_prob: number;
  model_version: string;
  created_at: string;
}

export interface MatchStateMessage {
  type: "match_state";
  data: Match;
}

export interface WinProbMessage {
  type: "winprob";
  data: WinProb;
}

export type MatchSocketMessage = MatchStateMessage | WinProbMessage;

// ---- social-service (CLAUDE.md §3) ----

export interface FollowEntry {
  user_id: string;
  created_at: string;
}

export interface FriendRequest {
  id: string;
  requester_id: string;
  addressee_id: string;
  status: string;
  created_at: string;
  responded_at: string | null;
}

export interface Friendship {
  id: string;
  friend_id: string;
  created_at: string;
}

export interface BlockEntry {
  user_id: string;
  created_at: string;
}

// ---- club-service (CLAUDE.md §3) ----

export interface Club {
  id: string;
  name: string;
  description: string | null;
  team_affiliation: string | null;
  owner_id: string;
  member_count: number;
  created_at: string;
}

export interface ClubPost {
  id: string;
  club_id: string;
  user_id: string;
  content: string;
  created_at: string;
}

// ---- chat-service (CLAUDE.md §3) ----

export type RoomType = "dm" | "club" | "match";

export interface Room {
  id: string;
  type: RoomType;
  ref_id: string | null;
  name: string | null;
  created_at: string;
  last_message_preview: string | null;
  last_message_at: string | null;
  unread_count: number;
}

export interface PresenceEntry {
  online: boolean;
  last_seen: string | null;
}

export interface ChatMessage {
  id: string;
  room_id: string;
  user_id: string | null;
  content: string;
  is_system: boolean;
  created_at: string;
}

// ---- notification-service (CLAUDE.md §3) ----

export interface Notification {
  id: string;
  user_id: string | null;
  type: string;
  payload: Record<string, unknown>;
  read_at: string | null;
  created_at: string;
}

export interface UnreadCount {
  unread_count: number;
}

export interface NotificationPreferences {
  kickoff_alerts: boolean;
  goal_alerts: boolean;
  social_alerts: boolean;
}

// ---- chatbot-service (CLAUDE.md §3/§7) ----

export interface ChatbotQueryRequest {
  conversation_id?: string | null;
  question: string;
  match_id?: string | null;
}

// POST /chatbot/query streams these as newline-delimited JSON instead of a
// single response body — see chatbot-service/app/routers/chatbot.py.
export interface ChatbotStreamMeta {
  type: "meta";
  conversation_id: string;
  cached: boolean;
  retrieved_chunk_ids: string[];
}

export interface ChatbotStreamToken {
  type: "token";
  text: string;
}

export interface ChatbotStreamDone {
  type: "done";
}

export type ChatbotStreamEvent = ChatbotStreamMeta | ChatbotStreamToken | ChatbotStreamDone;

export interface ChatbotConversation {
  id: string;
  created_at: string;
}

export interface ChatbotMessage {
  id: string;
  role: string;
  content: string;
  retrieved_chunk_ids: string[] | null;
  created_at: string;
}
