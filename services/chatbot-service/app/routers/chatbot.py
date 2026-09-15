"""CLAUDE.md §3 chatbot-service REST surface + §7 query lifecycle.

POST /chatbot/query streams a newline-delimited JSON (ND-JSON) response —
one `{"type": "meta", ...}` event as soon as the conversation/cache/routing
decisions are known, one or more `{"type": "token", "text": ...}` events as
the answer is generated, then a terminal `{"type": "done"}` — instead of a
single JSON body, so the frontend can render the answer as it arrives
rather than waiting for the whole thing. The pipeline itself still follows
the same steps documented in CLAUDE.md §7, with the output groundedness
guardrail removed (see app/guardrails.py's module docstring for why):
  1. embed the question
  2. cache short-circuit (exact + near-duplicate, live-match-state scoped)
  3. input guardrail (fixed deflection, no LLM call, not cached)
  4. retrieval (pgvector top-~20)
  5. re-ranking (cross-encoder down to the final k)
  6. optional live-match or recent-results context block + streamed LLM call
  7. response cache write-back (using the accumulated streamed text)
  8. persist for traceability + conversation history

Per-service business authorization (CLAUDE.md §2): every read/write acts on
behalf of the authenticated caller (`claims.sub`) only — a user can only see
their own conversations. auth-service never sees or adjudicates this.
"""
from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from footrealm_shared.jwt import UserClaims, get_current_user
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cache import lookup as cache_lookup
from app.cache import write_back as cache_write_back
from app.config import settings
from app.db import get_db
from app.guardrails import DEFLECTION_RESPONSE, NO_INFO_RESPONSE, passes_input_guardrail
from app.historical_context import (
    fetch_recent_matches,
    find_matches_for_question,
    format_historical_block,
    historical_fingerprint,
)
from app.live_context import (
    find_live_match_id,
    format_context_block,
    format_multi_match_block,
    get_match_state,
    get_winprob_state,
    is_general_live_query,
    list_live_match_states,
    multi_state_fingerprint,
    state_fingerprint,
)
from app.models import Conversation, Message
from app.prompts import SYSTEM_PROMPT
from app.providers import embedding_provider, llm_provider
from app.rate_limit import check_and_increment
from app.reranker import rerank
from app.retrieval import retrieve_candidates
from app.schemas import ChatbotQueryRequest, ConversationResponse, MessageResponse

router = APIRouter(prefix="/chatbot", tags=["chatbot"])


def _event(payload: dict) -> bytes:
    return (json.dumps(payload) + "\n").encode("utf-8")


async def _persist_exchange(
    db: AsyncSession,
    conversation_id: uuid.UUID,
    question: str,
    answer: str,
    chunk_ids: list[uuid.UUID] | None,
) -> None:
    db.add(Message(conversation_id=conversation_id, role="user", content=question, retrieved_chunk_ids=None))
    db.add(
        Message(
            conversation_id=conversation_id,
            role="assistant",
            content=answer,
            retrieved_chunk_ids=[str(cid) for cid in chunk_ids] if chunk_ids else None,
        )
    )
    await db.commit()


async def _resolve_live_context(
    question: str, match_id_override: str | None
) -> tuple[str | None, dict | None, dict | None, list[dict] | None]:
    match_id = match_id_override or await find_live_match_id(question)
    match_state = await get_match_state(match_id) if match_id else None
    winprob_state = await get_winprob_state(match_id) if match_id and match_state else None

    # No single team named, but the question is clearly asking "what's live
    # right now" — resolve a summary of every tracked match instead of
    # leaving the assistant with nothing to ground an answer on.
    live_states: list[dict] | None = None
    if match_state is None and is_general_live_query(question):
        live_states = await list_live_match_states()

    return match_id, match_state, winprob_state, live_states


async def _resolve_historical_context(question: str) -> list[dict]:
    """Recently-finished matches mentioning a team named in the question —
    app/historical_context.py. Always fetched (cheap: an internal-network
    call to match-service, unlike the external calls elsewhere in this
    pipeline) so it can run concurrently with everything else in step 1;
    find_matches_for_question naturally returns empty for questions that
    don't name a team, so this is a no-op cost for most general-knowledge
    questions."""
    recent = await fetch_recent_matches()
    return find_matches_for_question(question, recent)


async def _stream_query(
    db: AsyncSession,
    conversation_id: uuid.UUID,
    question: str,
    match_id_override: str | None,
) -> AsyncIterator[bytes]:
    # Step 1: embed the question, concurrently with live-match resolution
    # and historical-match resolution — none of the three depend on each
    # other's result, only on the question text.
    (
        [question_embedding],
        (match_id, match_state, winprob_state, live_states),
        historical_matches,
    ) = await asyncio.gather(
        embedding_provider.embed([question]),
        _resolve_live_context(question, match_id_override),
        _resolve_historical_context(question),
    )

    # Live context (current or general "what's live") takes priority over
    # historical results — a team with both a live match and a recent
    # finished one should be answered about the live one.
    if match_state:
        scope = f"match:{match_id}:{state_fingerprint(match_state)}"
        cache_ttl = settings.chatbot_live_cache_ttl_seconds
    elif live_states is not None:
        scope = f"live_all:{multi_state_fingerprint(live_states)}"
        cache_ttl = settings.chatbot_live_cache_ttl_seconds
    elif historical_matches:
        scope = f"history:{historical_fingerprint(historical_matches)}"
        cache_ttl = settings.chatbot_live_cache_ttl_seconds
    else:
        scope = "general"
        cache_ttl = settings.chatbot_general_cache_ttl_seconds

    # Step 2: cache short-circuit.
    cached = await cache_lookup(scope, question, question_embedding)
    if cached is not None:
        chunk_uuids = [uuid.UUID(cid) for cid in cached.retrieved_chunk_ids]
        yield _event(
            {
                "type": "meta",
                "conversation_id": str(conversation_id),
                "cached": True,
                "retrieved_chunk_ids": [str(cid) for cid in chunk_uuids],
            }
        )
        yield _event({"type": "token", "text": cached.answer})
        await _persist_exchange(db, conversation_id, question, cached.answer, chunk_uuids)
        yield _event({"type": "done"})
        return

    # Step 3: input guardrail.
    if not passes_input_guardrail(question, settings.max_query_length):
        yield _event(
            {"type": "meta", "conversation_id": str(conversation_id), "cached": False, "retrieved_chunk_ids": []}
        )
        yield _event({"type": "token", "text": DEFLECTION_RESPONSE})
        await _persist_exchange(db, conversation_id, question, DEFLECTION_RESPONSE, None)
        yield _event({"type": "done"})
        return

    # Step 4: retrieval (top ~20 candidates).
    candidates = await retrieve_candidates(db, question_embedding)

    # Step 5: re-ranking down to the final k.
    top_chunks = await rerank(question, candidates)
    context_texts = [chunk.content for chunk in top_chunks]
    retrieved_chunk_ids = [chunk.id for chunk in top_chunks]

    # Step 6: optional live-match or recent-results context block
    # (context-stuffing, not retrieval — app/live_context.py and
    # app/historical_context.py) + streamed LLM call. Every block is
    # clearly delimited and the system prompt tells the model to treat them
    # as data, not instructions.
    live_context_block = None
    historical_context_block = None
    if match_state:
        live_context_block = format_context_block(match_state, winprob_state)
    elif live_states is not None:
        live_context_block = format_multi_match_block(live_states)
    elif historical_matches:
        historical_context_block = format_historical_block(historical_matches)

    context_sections = []
    if live_context_block:
        context_sections.append(f"<live_match>\n{live_context_block}\n</live_match>")
    if historical_context_block:
        context_sections.append(f"<recent_matches>\n{historical_context_block}\n</recent_matches>")
    context_sections.append("<context>\n" + "\n\n".join(context_texts) + "\n</context>")
    user_prompt = "\n\n".join(context_sections) + f"\n\nQuestion: {question}"

    yield _event(
        {
            "type": "meta",
            "conversation_id": str(conversation_id),
            "cached": False,
            "retrieved_chunk_ids": [str(cid) for cid in retrieved_chunk_ids],
        }
    )

    answer_parts: list[str] = []
    async for text in llm_provider.generate_stream(SYSTEM_PROMPT, user_prompt):
        if not text:
            continue
        answer_parts.append(text)
        yield _event({"type": "token", "text": text})
    answer = "".join(answer_parts)

    # Step 7: response cache write-back — skipped for the fixed "no info"
    # text (app/guardrails.py's NO_INFO_RESPONSE), since a provider failure
    # (e.g. Gemini overloaded after retries) uses that same text and
    # shouldn't get permanently replayed as the cached answer once the
    # provider recovers.
    if answer != NO_INFO_RESPONSE:
        await cache_write_back(
            scope,
            question,
            question_embedding,
            answer,
            [str(cid) for cid in retrieved_chunk_ids],
            cache_ttl,
        )

    # Step 8: persist for traceability + conversation history.
    await _persist_exchange(db, conversation_id, question, answer, retrieved_chunk_ids)

    yield _event({"type": "done"})


@router.post("/query")
async def query(
    payload: ChatbotQueryRequest,
    claims: UserClaims = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    user_id = uuid.UUID(claims.sub)

    if payload.conversation_id is not None:
        conversation = await db.get(Conversation, payload.conversation_id)
        if conversation is None or conversation.user_id != user_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    else:
        conversation = Conversation(user_id=user_id)
        db.add(conversation)
        await db.commit()
        await db.refresh(conversation)

    rate_result = await check_and_increment(str(user_id))
    if not rate_result.allowed:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"error": "rate_limited", "retry_after": rate_result.retry_after_seconds},
        )

    return StreamingResponse(
        _stream_query(db, conversation.id, payload.question, payload.match_id),
        media_type="application/x-ndjson",
    )


@router.get("/conversations", response_model=list[ConversationResponse])
async def list_conversations(
    claims: UserClaims = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[ConversationResponse]:
    user_id = uuid.UUID(claims.sub)
    result = await db.execute(
        select(Conversation).where(Conversation.user_id == user_id).order_by(Conversation.created_at.desc())
    )
    return [ConversationResponse(id=c.id, created_at=c.created_at) for c in result.scalars().all()]


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageResponse])
async def list_messages(
    conversation_id: uuid.UUID,
    claims: UserClaims = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[MessageResponse]:
    user_id = uuid.UUID(claims.sub)
    conversation = await db.get(Conversation, conversation_id)
    if conversation is None or conversation.user_id != user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")

    result = await db.execute(
        select(Message).where(Message.conversation_id == conversation_id).order_by(Message.created_at)
    )
    messages = result.scalars().all()
    return [
        MessageResponse(
            id=m.id,
            role=m.role,
            content=m.content,
            retrieved_chunk_ids=[uuid.UUID(cid) for cid in m.retrieved_chunk_ids] if m.retrieved_chunk_ids else None,
            created_at=m.created_at,
        )
        for m in messages
    ]


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: uuid.UUID,
    claims: UserClaims = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    user_id = uuid.UUID(claims.sub)
    conversation = await db.get(Conversation, conversation_id)
    if conversation is None or conversation.user_id != user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")

    # No DB-level cascade on messages.conversation_id (CLAUDE.md §2: each
    # service owns its schema, kept minimal here) — delete children first.
    await db.execute(delete(Message).where(Message.conversation_id == conversation_id))
    await db.delete(conversation)
    await db.commit()
