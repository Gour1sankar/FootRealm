from datetime import datetime

from pydantic import BaseModel


class MatchResponse(BaseModel):
    id: str
    home_team: str
    away_team: str
    competition: str
    kickoff_time: datetime
    status: str
    home_score: int
    away_score: int
    current_minute: int


class MatchEventResponse(BaseModel):
    id: str
    match_id: str
    event_type: str
    minute: int
    payload: dict
    created_at: datetime
