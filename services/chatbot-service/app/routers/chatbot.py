"""CLAUDE.md §3 chatbot-service REST surface + §7 query lifecycle.

POST /chatbot/query implements the full 9-step pipeline in order, each
step's documented short-circuit returning early exactly as specified:
  1. embed the question
  2. cache short-circuit (exact + near-duplicate, live-match-state scoped)
  3. input guardrail (fixed deflection, no LLM call, not cached)
  4. retrieval (pgvector top-~20)
  5. re-ranking (cross-encoder down to the final k)
  6. optional live-match context block + LLM call
  7. output guardrails (groundedness, no-fabricated-live-facts)
  8. response cache write-back
  9. persist for traceability + conversation history

Per-service business authorization (CLAUDE.md §2): every read/write acts on
behalf of the authenticated caller (`claims.sub`) only — a user can only see
their own conversations. auth-service never sees or adjudicates this.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from footrealm_shared.jwt import UserClaims, get_current_user
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cache import lookup as cache_lookup
from app.cache import write_back as cache_write_back
from app.config import settings
from app.db import get_db
from app.guardrails import (
    DEFLECTION_RESPONSE,
    GROUNDEDNESS_FALLBACK,
    is_grounded,
    no_fabricated_live_facts,
    passes_input_guardrail,
)
from app.live_context import (
    find_live_match_id,
    format_context_block,
    get_match_state,
    get_winprob_state,
    state_fingerprint,
)
from app.models import Conversation, Message
from app.prompts import SYSTEM_PROMPT
from app.providers import embedding_provider, llm_provider
from app.rate_limit import check_and_increment
from app.reranker import rerank
from app.retrieval import retrieve_candidates
from app.schemas import ChatbotQueryRequest, ChatbotQueryResponse, ConversationResponse, MessageResponse

router = APIRouter(prefix="/chatbot", tags=["chatbot"])


async def _persist_message(
    db: AsyncSession,
    conversation_id: uuid.UUID,
    role: str,
    content: str,
    chunk_ids: list[uuid.UUID] | None,
) -> None:
    db.add(
        Message(
            conversation_id=conversation_id,
            role=role,
            content=content,
            retrieved_chunk_ids=[str(cid) for cid in chunk_ids] if chunk_ids else None,
        )
    )
    await db.commit()


@router.post("/query", response_model=ChatbotQueryResponse)
async def query(
    payload: ChatbotQueryRequest,
    claims: UserClaims = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChatbotQueryResponse:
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

    question = payload.question

    # Step 1: embed the question (needed regardless of cache outcome).
    [question_embedding] = await embedding_provider.embed([question])

    # Live-match resolution — used for both cache scoping (step 2) and
    # context-stuffing (step 6).
    match_id = payload.match_id or await find_live_match_id(question)
    match_state = await get_match_state(match_id) if match_id else None
    winprob_state = await get_winprob_state(match_id) if match_id and match_state else None

    if match_state:
        scope = f"match:{match_id}:{state_fingerprint(match_state)}"
        cache_ttl = settings.chatbot_live_cache_ttl_seconds
    else:
        scope = "general"
        cache_ttl = settings.chatbot_general_cache_ttl_seconds

    # Step 2: cache short-circuit.
    cached = await cache_lookup(scope, question, question_embedding)
    if cached is not None:
        chunk_uuids = [uuid.UUID(cid) for cid in cached.retrieved_chunk_ids]
        await _persist_message(db, conversation.id, "user", question, None)
        await _persist_message(db, conversation.id, "assistant", cached.answer, chunk_uuids)
        return ChatbotQueryResponse(
            conversation_id=conversation.id,
            answer=cached.answer,
            retrieved_chunk_ids=chunk_uuids,
            cached=True,
        )

    # Step 3: input guardrail.
    if not passes_input_guardrail(question, settings.max_query_length):
        await _persist_message(db, conversation.id, "user", question, None)
        await _persist_message(db, conversation.id, "assistant", DEFLECTION_RESPONSE, None)
        return ChatbotQueryResponse(
            conversation_id=conversation.id,
            answer=DEFLECTION_RESPONSE,
            retrieved_chunk_ids=[],
            cached=False,
        )

    # Step 4: retrieval (top ~20 candidates).
    candidates = await retrieve_candidates(db, question_embedding)

    # Step 5: re-ranking down to the final k.
    top_chunks = await rerank(question, candidates)
    context_texts = [chunk.content for chunk in top_chunks]

    # Step 6: optional live-match context block (context-stuffing, not
    # retrieval) + LLM call. Both blocks are clearly delimited and the
    # system prompt tells the model to treat them as data, not instructions.
    live_context_block = format_context_block(match_state, winprob_state) if match_state else None

    context_sections = []
    if live_context_block:
        context_sections.append(f"<live_match>\n{live_context_block}\n</live_match>")
    context_sections.append("<context>\n" + "\n\n".join(context_texts) + "\n</context>")
    user_prompt = "\n\n".join(context_sections) + f"\n\nQuestion: {question}"

    answer = await llm_provider.generate(SYSTEM_PROMPT, user_prompt)

    # Step 7: output guardrails. Groundedness is checked against both the
    # retrieved KB chunks and the injected live-match block — a live-match
    # answer's claims legitimately come from the latter, not the KB.
    groundedness_texts = context_texts + ([live_context_block] if live_context_block else [])
    if not is_grounded(answer, groundedness_texts) or not no_fabricated_live_facts(answer, live_context_block):
        answer = GROUNDEDNESS_FALLBACK
        top_chunks = []

    retrieved_chunk_ids = [chunk.id for chunk in top_chunks]

    # Step 8: response cache write-back — only for answers that passed the
    # output guardrail; a fallback response is not memoized as a real one.
    if answer != GROUNDEDNESS_FALLBACK:
        await cache_write_back(
            scope,
            question,
            question_embedding,
            answer,
            [str(cid) for cid in retrieved_chunk_ids],
            cache_ttl,
        )

    # Step 9: persist for traceability + conversation history.
    await _persist_message(db, conversation.id, "user", question, None)
    await _persist_message(db, conversation.id, "assistant", answer, retrieved_chunk_ids)

    return ChatbotQueryResponse(
        conversation_id=conversation.id,
        answer=answer,
        retrieved_chunk_ids=retrieved_chunk_ids,
        cached=False,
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
