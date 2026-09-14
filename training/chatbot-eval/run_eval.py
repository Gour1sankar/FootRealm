"""Offline evaluation — CLAUDE.md §7 "Offline evaluation": scores retrieval
hit-rate (expected source text appears in the top-k after re-ranking) and
answer quality (keyword overlap between the generated answer and each
case's expected keywords) against a small golden set. Run via
`docker compose run --rm chatbot-eval` (Compose `profiles: ["tools"]`),
manually/periodically — never part of a live request, never a gate that
blocks anything.

Runs inside the chatbot-service image, so `app.*` imports resolve via
PYTHONPATH=/app exactly as they do for the service itself. Uses the same
LLM_PROVIDER as the live service (mock by default, so this runs with zero
API cost unless ANTHROPIC_API_KEY/LLM_PROVIDER=anthropic is set).
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from app.db import async_session
from app.prompts import SYSTEM_PROMPT
from app.providers import embedding_provider, llm_provider
from app.reranker import rerank
from app.retrieval import retrieve_candidates

GOLDEN_SET_PATH = Path("/app/eval/golden_set.jsonl")


async def _evaluate_one(session, case: dict) -> dict:
    question = case["question"]
    expected_keywords = [kw.lower() for kw in case.get("expected_keywords", [])]
    expected_source_contains = case.get("expected_source_contains", "").lower()

    [embedding] = await embedding_provider.embed([question])
    candidates = await retrieve_candidates(session, embedding)
    top_chunks = await rerank(question, candidates)
    context_texts = [chunk.content for chunk in top_chunks]

    combined_context = " ".join(context_texts).lower()
    retrieval_hit = expected_source_contains in combined_context if expected_source_contains else True

    user_prompt = "<context>\n" + "\n\n".join(context_texts) + f"\n</context>\n\nQuestion: {question}"
    answer = await llm_provider.generate(SYSTEM_PROMPT, user_prompt)

    answer_lower = answer.lower()
    keyword_hits = sum(1 for kw in expected_keywords if kw in answer_lower)
    answer_quality = keyword_hits / len(expected_keywords) if expected_keywords else 1.0

    return {
        "question": question,
        "retrieval_hit": retrieval_hit,
        "answer_quality": answer_quality,
        "answer": answer,
    }


async def main() -> None:
    cases = [json.loads(line) for line in GOLDEN_SET_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not cases:
        print(f"No golden-set cases found at {GOLDEN_SET_PATH}")
        return

    results = []
    async with async_session() as session:
        for case in cases:
            results.append(await _evaluate_one(session, case))

    hit_rate = sum(r["retrieval_hit"] for r in results) / len(results)
    avg_quality = sum(r["answer_quality"] for r in results) / len(results)

    print(f"Evaluated {len(results)} golden-set case(s)")
    print(f"Retrieval hit-rate: {hit_rate:.1%}")
    print(f"Answer quality (keyword overlap): {avg_quality:.1%}")
    for r in results:
        marker = "OK" if r["retrieval_hit"] else "MISS"
        print(f"  [{marker}] quality={r['answer_quality']:.0%}  {r['question']}")


if __name__ == "__main__":
    asyncio.run(main())
