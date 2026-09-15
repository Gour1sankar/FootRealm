from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    database_url: str
    redis_url: str
    frontend_origin: str = "http://localhost:5173"

    # CLAUDE.md §7 LLMProvider — swappable. "mock" (default) mirrors
    # ingestion-service's INGESTION_PROVIDER=mock philosophy (CLAUDE.md §9):
    # the full pipeline runs and is verifiable with zero API cost. Set to
    # "anthropic" + ANTHROPIC_API_KEY, or "gemini" + GEMINI_API_KEY
    # (Google's free-tier LLM API), for a real demo.
    llm_provider: str = "mock"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-5"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-flash-latest"

    embedding_model_name: str = "sentence-transformers/all-MiniLM-L6-v2"
    rerank_model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"

    # CLAUDE.md §7 step 4/5: widen the initial fetch, then re-rank down.
    retrieval_top_k_candidates: int = 20
    retrieval_final_k: int = 5

    # CLAUDE.md §7 "Rate limiting (chatbot-specific)".
    chatbot_rate_limit_per_minute: int = 5
    chatbot_rate_limit_per_day: int = 100

    # CLAUDE.md §7 step 2 cache short-circuit.
    chatbot_cache_sim_threshold: float = 0.95
    chatbot_general_cache_ttl_seconds: int = 10800
    chatbot_live_cache_ttl_seconds: int = 120

    max_query_length: int = 500


settings = Settings()
