"""Guardrails — CLAUDE.md §7 "Guardrails": input (pre-retrieval) scope/abuse
gate, and output (post-generation) groundedness + no-fabricated-live-facts
checks. Deliberately rules-based/lightweight rather than a second LLM call
(CLAUDE.md §7: "not a second full LLM call") — cheap, fast, and avoids
adding a prompt-injection surface via an untrusted classifier prompt."""
from __future__ import annotations

import re

DEFLECTION_RESPONSE = (
    "I can only help with football-related questions. Try asking about a "
    "match, team, competition, or the laws of the game."
)
GROUNDEDNESS_FALLBACK = "I don't have information on that."

_FOOTBALL_KEYWORDS = {
    "football", "soccer", "match", "team", "goal", "score", "player", "league",
    "competition", "club", "referee", "offside", "penalty", "card", "yellow",
    "red", "foul", "corner", "kickoff", "halftime", "fulltime", "cup", "fifa",
    "uefa", "coach", "manager", "stadium", "fixture", "win", "lose", "draw",
    "tournament", "champions",
}

_OFF_TOPIC_MARKERS = {
    "weather", "recipe", "stock price", "homework", "write code", "politics",
    "movie", "medical", "diagnos",
}


def passes_input_guardrail(question: str, max_length: int) -> bool:
    if not question.strip() or len(question) > max_length:
        return False

    lowered = question.lower()
    if any(marker in lowered for marker in _OFF_TOPIC_MARKERS):
        return False

    # Scope gate: at least one football-domain keyword, OR short enough to
    # plausibly be a live-match follow-up ("what's the score?") that doesn't
    # name the sport explicitly.
    if any(keyword in lowered for keyword in _FOOTBALL_KEYWORDS):
        return True
    return len(question.split()) <= 6


def is_grounded(answer: str, context_texts: list[str]) -> bool:
    """Lightweight groundedness check — CLAUDE.md §7 step 7: verifies the
    answer's claims are supported by the retrieved/injected context, without
    full re-verification. Checks for meaningful token overlap between the
    answer and the combined context rather than exact substring containment,
    since a real LLM paraphrases."""
    if not context_texts:
        return False

    answer_tokens = set(re.findall(r"[a-z]{4,}", answer.lower()))
    if not answer_tokens:
        return False

    context_tokens: set[str] = set()
    for text in context_texts:
        context_tokens |= set(re.findall(r"[a-z]{4,}", text.lower()))

    overlap = answer_tokens & context_tokens
    return len(overlap) / len(answer_tokens) >= 0.3


def no_fabricated_live_facts(answer: str, live_context_block: str | None) -> bool:
    """CLAUDE.md §7 step 7: any claimed score must appear in the injected
    live-match context block, not be invented. Extracts N-N style scorelines
    from the answer and confirms each also appears in the live context."""
    if live_context_block is None:
        return True  # no live-match claim was even possible to fabricate

    claimed_scores = set(re.findall(r"\b\d+\s*-\s*\d+\b", answer))
    if not claimed_scores:
        return True

    live_scores = set(re.findall(r"\b\d+\s*-\s*\d+\b", live_context_block))
    return claimed_scores.issubset(live_scores)
