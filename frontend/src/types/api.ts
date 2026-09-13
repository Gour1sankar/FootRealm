export interface User {
  id: string;
  email: string;
  username: string;
  display_name: string;
  avatar_url: string | null;
  created_at: string;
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
