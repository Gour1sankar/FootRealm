import uuid
from datetime import datetime

from pydantic import BaseModel


class ChatbotQueryRequest(BaseModel):
    conversation_id: uuid.UUID | None = None
    question: str
    # Explicit override for CLAUDE.md §7's live-match resolution — if
    # omitted, app/live_context.py falls back to keyword/team-name matching.
    match_id: str | None = None


class ChatbotQueryResponse(BaseModel):
    conversation_id: uuid.UUID
    answer: str
    retrieved_chunk_ids: list[uuid.UUID]
    cached: bool


class ConversationResponse(BaseModel):
    id: uuid.UUID
    created_at: datetime


class MessageResponse(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    retrieved_chunk_ids: list[uuid.UUID] | None
    created_at: datetime
