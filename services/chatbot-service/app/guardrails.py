"""Guardrails — CLAUDE.md §7 "Guardrails": input (pre-retrieval) scope/abuse
gate. Deliberately rules-based/lightweight rather than a second LLM call
(CLAUDE.md §7: "not a second full LLM call") — cheap, fast, and avoids
adding a prompt-injection surface via an untrusted classifier prompt.

The output (post-generation) groundedness + no-fabricated-live-facts checks
that used to live here were removed when /chatbot/query switched to
streaming the answer token-by-token: a check that validates the *complete*
answer can't un-show tokens the user already saw mid-stream. The remaining
safety net is this input guardrail plus the strict system prompt
(app/prompts.py)."""
from __future__ import annotations

DEFLECTION_RESPONSE = (
    "I can only help with football-related questions. Try asking about a "
    "match, team, competition, or the laws of the game."
)

# The fixed "no info" text used both when a provider has nothing relevant to
# say (empty KB context, Gemini safety-filtered/failed after retries — see
# app/providers/llm_gemini.py and llm_mock.py) and never cached: caching it
# would mean a transient provider failure gets replayed as the permanent
# answer to a question the KB may actually cover once the provider recovers.
NO_INFO_RESPONSE = "I don't have information on that."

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
