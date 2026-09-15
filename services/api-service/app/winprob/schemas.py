from datetime import datetime

from pydantic import BaseModel


class WinProbResponse(BaseModel):
    match_id: str
    minute: int
    home_prob: float
    draw_prob: float
    away_prob: float
    model_version: str
    created_at: datetime
