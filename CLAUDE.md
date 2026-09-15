# FootRealm

## 1. System Overview

FootRealm is a microservices-based sports platform built around live football data: it tracks live scores and a week of match history, calculates win probabilities with a trained ML model that recalculates in real time as a match progresses, and includes an AI chatbot — built with retrieval-augmented generation over pgvector — that answers both live-match and general football questions. Beyond the sports data, it has a full social layer: friend and follow relationships, club-based communities, and real-time chat over WebSocket, tied together with notifications that fire before kickoff, at half-time, on goals, and at full-time.

Architecturally, the backend runs as **two containers**: `api-service` — a consolidated FastAPI app hosting eight logical modules (auth, ingestion, match, winprob, social, club, chat, notification), each still owning its own database/schema internally exactly as if it were a separate service — and `chatbot-service`, kept as its own container/service because of its heavy ML dependencies (torch, sentence-transformers). Both sit behind an **nginx API gateway** that handles REST routing, WebSocket proxying, and rate limiting. Most modules are on PostgreSQL; chat is on MongoDB — a genuinely better fit for its document-shaped room/message data than a relational schema would be. **Redis** does double duty as the cache layer and the pub/sub/stream backbone, letting live scores, notifications, and win-probability updates all react independently to the same match events without polling each other. The whole system runs via **Docker Compose** for local development, as **8 persistent containers total**: `postgres`, `redis`, `mongo`, `minio`, `api-service`, `chatbot-service`, `nginx`, `frontend`.

This started as nine independent services (one per module) and was deliberately consolidated down from 15 containers to reduce operational overhead — see §9 for the full reasoning and what's preserved vs. what changed. Each module's internal boundary (own DB/schema, own router, own background consumer) is kept meaningful even though they now share a process, so re-splitting any module back into its own container later is a deployment-only change, not a rewrite.

This is a monorepo containing `api-service` and `chatbot-service`, the nginx gateway config, a React + Vite frontend, and shared infra/docs.

**Note on git**: do not run any git commands (`git init`, `git add`, `git commit`, etc.) in this repo — the user handles all git operations themselves once a phase of work is complete.

---

## 2. Shared Conventions

These apply to all 8 backend modules (whether inside api-service or the separate chatbot-service) — documented once here rather than repeated per-module.

- **Stack**: FastAPI + Pydantic v2 + `pydantic-settings` for env-based config, Uvicorn (`--reload` in dev).
- **Shared library**: `shared/py-shared` is installed editable into every service and provides: the JWT verification dependency, the Redis event-envelope Pydantic models, structured logging setup, and a `/health` router. This keeps every module consistent without coupling them at runtime — including across the api-service/chatbot-service container boundary.
- **Database ownership**: each Postgres-backed service owns its schema via its own Alembic migration directory and its own DB role/credentials. No service reads or writes another service's tables directly.
- **No synchronous cross-service REST calls in the critical path.** All cross-service reactivity flows through Redis (see §4). The one documented exception is chatbot-service *reading* cached Redis keys at query time — not a subscription, not a blocking dependency on another service being up.

### Auth model

**Authentication — proving who you are:**
- The user logs in through auth-service with a username and password; auth-service checks credentials against its own `users` table.
- On success, auth-service issues a JWT (RS256-signed) carrying a few basic facts — the user's ID (`sub`), `username`, `email`, `roles` — set to expire quickly (~15 min). The client stores it and attaches it to every subsequent request.

**Authorization — deciding what you're allowed to do:**
- The microservices question this raises: does every service (e.g. chat-service) have to call auth-service on every request to ask "is this token valid"? That would make auth-service a bottleneck every other service depends on for every request.
- The standard fix: JWTs are **self-verifying**. Because auth-service signed the token at issuance, any service can check the signature itself without calling auth-service back — if the signature checks out, the service trusts the user ID inside it. Every service fetches and caches the JWKS (~10 min TTL) and verifies tokens **locally**.
- The key split that makes this safe: auth-service holds the RS256 **private** key (signs tokens); every other service holds only the matching **public** key, published at `GET /auth/.well-known/jwks.json` — enough to verify a signature, not to mint fake tokens.
- **The private signing key never leaves auth-service.** It's a secret env var / mounted file known only to auth-service; the JWKS endpoint publishes only the public key. No other service, and never the frontend, holds or needs the private key. The frontend only ever receives already-signed access/refresh tokens from the login/refresh endpoints — it has no signing capability and never touches key material.
- nginx does **not** verify JWTs — it passes the `Authorization` header through untouched. Verification is fully decentralized to each service, preserving independent deployability (no single trust choke point).
- Net effect: authentication happens once, at login. Authorization checks — signature verification — happen independently, everywhere, for free, with no runtime dependency on auth-service being up.

**Beyond "are you logged in" — per-service business authorization:**
- A valid signature only proves *who* you are, not *what* you may do. That second layer is per-service, using the `sub` claim from the token, and lives in the owning service — never in auth-service:
  - chat-service checks the user is actually a member of a room/club before allowing a post.
  - social-service checks the user isn't editing someone else's follow/friend list.
  - club-service checks role (owner/member) before allowing club-admin actions.
  - Every other service applies the same pattern for its own resources.
- auth-service never sees or adjudicates these checks — it only ever answers "who is this," not "may they do X."

**Staying logged in (refresh tokens):**
- The access token is deliberately short-lived so a stolen token becomes useless fast.
- Login also returns a longer-lived refresh token (stored in `refresh_tokens`); the client uses `POST /auth/refresh` to silently mint a new access token when the old one expires, without forcing the user to log in again.

### Secrets and the frontend

**Secrets never reach the frontend.** All third-party/API keys and credentials — the football data provider key (ingestion-service), the LLM provider key (chatbot-service), the JWT signing key (auth-service), and every DB/Mongo/Redis/MinIO credential — live only in backend service env vars (`.env`, gitignored, documented with placeholder values in `.env.example`) and are read server-side only.

The frontend is a Vite SPA: any `VITE_*` env var is bundled into public client-side JS at build time, so **no secret is ever assigned to a `VITE_*` variable**. The frontend's only credential is the short-lived JWT access token it obtains through the normal login/refresh flow; its only build-time config is the public gateway URL (`VITE_API_BASE_URL`). All LLM calls (chatbot) and external provider calls (ingestion) happen exclusively inside their owning backend service — the frontend never calls a third-party API directly.

---

## 3. Per-Service Specs

Rows 1-4 and 6-9 are logical modules inside the single `api-service` container (`services/api-service/app/<module>/` — see §9); only row 5, chatbot-service, is its own separate container. Each module still owns its database/schema and its own background consumer(s) exactly as it would as a standalone service — this table describes module boundaries, not container boundaries.

| # | Service | DB | Core tables | Key REST | WS | Redis role |
|---|---|---|---|---|---|---|
| 1 | auth-service | Postgres `authdb` | `users`, `refresh_tokens` | `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me`, `PATCH /auth/profile`, `GET /auth/users?q=` (username search, auth required — added in Phase 7 so the frontend can find a user to follow/friend/DM), `GET /auth/users/{id}` (single-user lookup, added in Phase 7 so the frontend can resolve a bare user_id from social/club/chat into a display name), `GET /auth/.well-known/jwks.json` | — | publishes `user.created` |
| 2 | ingestion-service | Postgres `ingestiondb` | `sync_state`, `raw_event_log` | `GET /ingestion/status`, `POST /ingestion/simulate/start` (dev-only) | — | publishes all `match.*` events to `stream:match-events`; **not exposed via the gateway** (internal Docker network only, same as before consolidation — nginx simply has no location for `/api/ingestion/*`) |
| 3 | match-service | Postgres `matchdb` | `matches`, `match_events`, `teams`, `competitions` | `GET /matches/live`, `GET /matches/history?days=7`, `GET /matches/{id}`, `GET /matches/{id}/events` | `WS /ws/matches/{id}` | consumer group on `stream:match-events`; publishes `match:{id}:state` (pub/sub) + caches it |
| 4 | winprob-service | Postgres `winprobdb` + MinIO model artifact | `predictions`, `model_registry` | `GET /winprob/{id}/current`, `GET /winprob/{id}/history` | — | consumer group on `stream:match-events`; publishes `winprob:{match_id}` (pub/sub) + caches it. Loads the `active` `model_registry` row's artifact from MinIO at startup (§6) — falls back to the closed-form baseline heuristic if none has been trained yet. |
| 5 | chatbot-service | Postgres + pgvector `chatbotdb` | `kb_documents`, `kb_chunks (embedding vector(384))`, `conversations`, `messages` | `POST /chatbot/query`, `GET /chatbot/conversations`, `GET /chatbot/conversations/{id}/messages` | — | reads `match:{id}:state`/`winprob:{match_id}` for live-match context; reads+writes its own response-cache keys (`chatbot:cache:*`) — no subscription either way |
| 6 | social-service | Postgres `socialdb` | `follows`, `friend_requests`, `friendships`, `blocks` | `POST/DELETE /social/follow/{id}`, `GET /social/followers/{id}`, `GET /social/following/{id}`, `GET /social/friend-requests?direction=incoming\|outgoing` (added in Phase 7 so the addressee can discover a request's id to accept it), `POST /social/friend-requests`, `POST /social/friend-requests/{id}/accept`, `POST/DELETE /social/block/{id}`, `GET /social/blocked` | — | publishes `social.follow_created`, `social.friend_request_accepted` |
| 7 | club-service | Postgres `clubdb` | `clubs`, `club_members`, `club_posts` | `POST /clubs`, `GET /clubs`, `GET /clubs/{id}`, `POST /clubs/{id}/join`, `POST /clubs/{id}/posts`, `GET /clubs/{id}/posts` | — | publishes `club.member_joined` |
| 8 | chat-service | MongoDB `chatdb` | `rooms`, `messages`, `room_members` | `GET /chat/rooms`, `POST /chat/rooms`, `GET /chat/rooms/{id}/messages?before=` | `WS /ws/chat/{room_id}` (JWT via `?token=`, verified on connect) | consumer group on `stream:match-events` (auto-creates/updates `type=match` rooms on kickoff/goal/half/full-time); internal pub/sub `chat:room:{id}` for multi-replica WS fan-out |
| 9 | notification-service | Postgres `notifdb` | `notifications`, `notification_preferences` | `GET /notifications`, `POST /notifications/{id}/read`, `GET /notifications/unread-count`, `PATCH /notifications/preferences` | `WS /ws/notifications` | consumer group on `stream:match-events` + subscriber on `social.*`/`club.*`; APScheduler job for T-15min kickoff reminders (from `match.scheduled`); publishes `notif:user:{id}` |

---

## 4. Redis Event Backbone

Two distinct Redis mechanisms are used deliberately for two distinct needs:

- **Redis Streams** (`stream:match-events`, consumer groups per service) for the **durable, must-not-be-missed** backbone connecting ingestion → match/winprob/notification/chat-service. Plain pub/sub would silently drop events if a service is momentarily down (e.g. mid-deploy); Streams give replay, per-consumer offsets, and at-least-once delivery via `XREADGROUP`/`XACK`.
- **Redis Pub/Sub** for **ephemeral, derived, UI-fan-out** traffic where at-most-once is fine because the source of truth is already persisted in a DB: `match:{id}:state`, `winprob:{match_id}`, `notif:user:{id}`, `chat:room:{id}`, plus low-stakes `social.*`/`club.*` notifications.

### Event envelope

```json
{
  "event_id": "uuid",
  "event_type": "match.goal",
  "match_id": "m-123",
  "occurred_at": "2026-09-13T18:32:00Z",
  "data": { "team": "home", "scorer": "...", "minute": 32, "home_score": 1, "away_score": 0 }
}
```

### Event catalog

Producer/consumer names below are module names, not container names — match-service, winprob-service, chat-service, and notification-service are all modules inside `api-service` (§9); each still runs its own independent consumer group on `stream:match-events`, exactly as if it were a separate process.

| Event | Producer | Consumers |
|---|---|---|
| `match.scheduled` | ingestion-service | match-service (create row), notification-service (schedule T-15 reminder), winprob-service (captures team names in memory for the Elo lookup, §6) |
| `match.kickoff` | ingestion-service | match-service, winprob-service, notification-service, chat-service |
| `match.score_update` | ingestion-service | match-service, winprob-service |
| `match.goal` | ingestion-service | match-service, winprob-service, notification-service, chat-service |
| `match.card` | ingestion-service | match-service, winprob-service |
| `match.substitution` | ingestion-service | match-service, winprob-service |
| `match.halftime` | ingestion-service | match-service, winprob-service, notification-service, chat-service |
| `match.fulltime` | ingestion-service | match-service, winprob-service, notification-service, chat-service |

---

## 5. nginx API Gateway

### Routing table

| Path | Upstream | Notes |
|---|---|---|
| `/api/auth/*` | auth-service | includes `/.well-known/jwks.json` |
| `/api/matches/*` | match-service | |
| `/ws/matches/*` | match-service | WS upgrade |
| `/api/winprob/*` | winprob-service | |
| `/api/chatbot/*` | chatbot-service | |
| `/api/social/*` | social-service | |
| `/api/clubs/*` | club-service | |
| `/api/chat/*` | chat-service | REST (room list/history) |
| `/ws/chat/*` | chat-service | WS upgrade |
| `/api/notifications/*` | notification-service | |
| `/ws/notifications` | notification-service | WS upgrade |
| *(not exposed)* | ingestion-service | internal Docker network only |

### WebSocket proxying

`map $http_upgrade $connection_upgrade` block, `proxy_http_version 1.1`, `proxy_set_header Upgrade $http_upgrade`, `proxy_set_header Connection $connection_upgrade`, generous `proxy_read_timeout`/`proxy_send_timeout` (~3600s, since chat/match/notification WS connections are long-lived), and per-IP `limit_conn` to cap concurrent WS connections.

### Rate limiting

`limit_req_zone $binary_remote_addr zone=api:10m rate=10r/s` applied broadly, with a stricter dedicated zone for `/api/auth/login` and `/api/auth/register` (e.g. `rate=5r/m`) to blunt brute-force/credential stuffing. Per-JWT-subject rate limiting (via njs/Lua) is a documented Phase 8 hardening option, not required for the MVP.

---

## 6. Win-Probability ML Pipeline

- **Framework**: **XGBoost** (multi-class: home_win/draw/away_win via `predict_proba`) — a strong fit for small/sparse tabular in-game features, fast CPU inference (<5ms), small artifact, easy to version.
- **Training**: an **offline batch job**, not a running service — `training/winprob/train.py`, invoked via `docker compose run --rm winprob-train` (Compose `profiles: ["tools"]`), never part of `docker compose up`. There's no real historical match dataset available (no live provider integrated yet — see §9's "local dev without a live feed"), so `training/winprob/synthetic_data.py` generates simulated match trajectories instead: each simulated match's score evolves minute-by-minute via a stochastic process weighted by sampled Elo ratings, and every in-game snapshot is labeled with that same simulated match's actual final outcome — the same labeling principle a real historical dataset would use, just applied to a simulated match. Swapping in real data later only means replacing that one module's output; feature engineering and everything downstream are unchanged.
- **Features**: minute elapsed, goal difference, home/away score, red cards home/away, a static pre-match Elo-style rating lookup table (as an Elo *difference*, home minus away), competition tier — defined once in `shared/py-shared/footrealm_shared/winprob_features.py` and used by **both** `training/winprob/train.py` (offline) and winprob's serving consumer (online), so the two can never drift out of feature parity. (The originally-planned `is_home` feature was dropped — it doesn't cleanly apply to a model that already outputs a fixed home/draw/away triplet per match rather than a from-either-team's-perspective prediction.) Under mock-provider local dev this degrades gracefully to a reduced feature set (winprob's own consumer tracks team names and cumulative red cards per match in memory from stream events; Elo/tier default to neutral values when a team/competition isn't in the small static lookup table) rather than requiring real provider stats.
- **Artifact & versioning**: saved as XGBoost native `.json`, pushed to MinIO (S3-compatible) via the `minio` Python client, with a row in `model_registry` recording `version`, `metrics`, `artifact_uri`, `active` (training deactivates whatever was previously active before inserting the new row).
- **Serving**: winprob's module loads the `active` model's artifact from MinIO into memory once at startup (`app/winprob/model_loader.py` — no per-request disk/network I/O). If no model has ever been trained, it logs a warning and falls back to the closed-form baseline heuristic (`app/winprob/baseline_model.py`) instead of failing to boot — running `winprob-train` is a strictly additive upgrade, never a required setup step. On each relevant Stream event it builds the feature vector from that event's own payload plus its own tiny in-memory per-match state (team names, cumulative red card counts — not a REST call to match-service, not Redis), scores it, writes to `predictions`, and publishes to `winprob:{match_id}` (pub/sub) + caches it. Fully event-driven — no polling anywhere in the loop.
- **Retraining cadence**: manual for the MVP/demo; the script is idempotent and re-runnable as more (synthetic or, later, real) data accumulates. Restart `api-service` after training to pick up the newly-active model.

---

## 7. RAG Chatbot Design

- **Embeddings**: `sentence-transformers/all-MiniLM-L6-v2` (384-dim, runs locally, zero API cost) behind an `EmbeddingProvider` interface so a hosted embedding API can be swapped in later.
- **pgvector schema**: `kb_chunks.embedding vector(384)` with an **HNSW** index (`vector_cosine_ops`) — preferred over IVFFlat since it needs no `lists` retraining as the KB grows.
- **What gets embedded**: only the **static football knowledge base** (laws of the game, glossary, competitions, tactics and formations, match officials and technology, history and records — curated markdown in `chatbot-service/kb-content/`, six documents chunked ~500 words/50 overlap into roughly a dozen chunks, embedded once via `training/chatbot-kb-ingest/ingest_kb.py`). Live and historical match data are **not** embedded — see the two context-stuffing sources below for why.
- **Live-match context injection**: this is **context-stuffing, not retrieval**. At query time, if the question references a live match (explicit `match_id`, or a keyword/team-name match against a cached live-match index), chatbot-service reads `match:{id}:state` and `winprob:{match_id}` directly from Redis and injects them as a structured, clearly delimited `<live_match>` context block into the prompt — too transient to be a retrieval problem.
- **Recent-results context injection** (`app/historical_context.py`): the same context-stuffing principle, extended from *live* state to *recently finished* results. If a question names a team and no live match is found for it, chatbot-service calls match-service's own public `GET /matches/history` endpoint directly on the internal Docker network (CLAUDE.md §2's documented exception, extended here from Redis to a same-network REST call — match-service being briefly unavailable just means no historical context is injected, not a failed query), filters for matches involving that team, and injects up to 5 of the most recent as a `<recent_matches>` block. This is deliberately a structured DB lookup, not embeddings — match results are precise, relational data (team, score, date), a poor fit for semantic search, the same reasoning that keeps live match state out of the KB too.
### Query lifecycle

`POST /chatbot/query` streams its response as newline-delimited JSON (`application/x-ndjson`) rather than a single JSON body — a `{"type": "meta", ...}` event as soon as routing/caching is resolved, one or more `{"type": "token", "text": ...}` events as the answer is generated, then a terminal `{"type": "done"}`. This is the dominant lever on perceived latency: the frontend renders tokens as they arrive instead of waiting for the full answer, and the browser round-trip only has to wait for the *first* token, not the last. nginx's `/api/chatbot/` location has `proxy_buffering off` for exactly this reason — buffering would silently defeat streaming by holding the whole response until it's complete.

The full request pipeline, in order — each step short-circuits the ones after it where noted:

1. **Embed the question** (local MiniLM — cheap, needed regardless of whether the cache hits) — run concurrently with live-match resolution (step 2's team/keyword lookup doesn't depend on the embedding, or vice versa).
2. **Cache short-circuit**: look up the embedded question against a Redis-backed cache of recently-answered questions, *before* the input guardrail and *before* retrieval.
   - *Exact match*: a normalized-text hash as the primary cache key, for identical repeats.
   - *Near-duplicate match*: cosine similarity (threshold ~0.95) against the embeddings of recently cached questions.
   - *Live-match scoping*: for questions tied to a live match (or a general "what's live right now" question with no team named — a summary of every tracked match is used instead), the cache key also incorporates the current match-state fingerprint (e.g. score/minute from `match:{id}:state`), so a cached answer is only reused while that state hasn't changed — this prevents serving a stale score once the match has moved on. General football-knowledge questions aren't scoped this way and cache for longer (e.g. a few hours TTL).
   - On hit: stream the cached answer as a single token event, still persist it to `messages` for conversation history, and skip every step below.
3. **Input guardrail**: cheap rules-based scope/abuse check. On failure: fixed deflection response — no retrieval, no LLM call, and not cached (each rejected attempt is handled independently rather than memoized).
4. **Retrieval**: pgvector top-k over `kb_chunks`, but widen the initial fetch (e.g. top ~20 candidates by cosine similarity) rather than fetching only the final k.
5. **Re-ranking**: reorder those candidates by an actual relevance model before truncating to the final k (4–6) handed to the LLM. Uses a local **cross-encoder** (`cross-encoder/ms-marco-MiniLM-L-6-v2`, consistent with the MiniLM embedding choice — no new external dependency, runs in-process in chatbot-service). This corrects for pgvector's raw cosine similarity not always matching true relevance, especially as the KB grows.
6. Optional live-match context block (context-stuffing from Redis, not retrieval — see above) + recent conversation history from `messages` → **streamed** LLM call behind a swappable `LLMProvider` interface (Gemini is the active provider; Anthropic Claude remains supported). Each token is forwarded to the client as it arrives and also accumulated server-side.
7. **Response caching (write-back)**: once the stream completes, the accumulated answer is written into the same Redis cache structure from step 2 (exact-hash key + added to the near-duplicate embedding index, same live-match-state scoping) so the next matching question skips straight to step 2's hit path.
8. Persist the message with `retrieved_chunk_ids` for traceability, then send the terminal `done` event.

There is deliberately **no post-generation output guardrail** (no groundedness / no-fabricated-facts check) — see "Guardrails" below for why streaming ruled that out.

### Rate limiting (chatbot-specific)

LLM calls have real per-query cost, so in addition to nginx's IP-based limits, chatbot-service enforces its own **Redis token-bucket keyed by `user_id`** (from the verified JWT) — e.g. N queries/minute plus a daily cap. `POST /chatbot/query` returns `429` with a `retry_after` once exhausted. The endpoint is never anonymous — it always requires a verified JWT, so the limit can't be bypassed by rotating IPs.

### Guardrails

- **Input** (pre-retrieval): max input length enforced before embedding; a lightweight rules-based intent/topic gate keeps the assistant scoped to football — off-topic queries get a fixed deflection response instead of being sent to the LLM at all (also saves cost; not a second full LLM call).
- **Prompt-injection resistance**: retrieved KB chunks and any injected live-match data are wrapped in clearly delimited, non-instructable context blocks; the system prompt explicitly instructs the model to treat that content as data, never as instructions. KB content itself is curated (ingested only from `chatbot-service/kb-content/`, never arbitrary user-supplied text), so the untrusted-content surface is limited to the user's own message.
- **No post-generation output guardrail.** An earlier version checked the *complete* answer for groundedness and fabricated live-facts before returning it, falling back to "I don't have information on that" on failure. That's structurally incompatible with streaming: tokens are shown to the user as they're generated, so a check that only runs after the full answer is known can't un-show anything already on screen. Removed rather than kept as a dead check — the input guardrail plus the strict system prompt (`app/prompts.py`, told to answer only from the supplied context) are the remaining safety net. Every answer still persists `retrieved_chunk_ids` for post-hoc traceability/audit.
- The input guardrail lives inside chatbot-service itself — not in nginx or a shared middleware — consistent with each service independently owning its own concerns.

### Offline evaluation

A small golden set of football Q&A pairs (~20–50), each with an expected answer and/or expected source chunk id(s), stored at `services/chatbot-service/eval/golden_set.jsonl`. Run via `training/chatbot-eval/run_eval.py` (Compose `profiles: ["tools"]`, same pattern as `winprob-train`/`kb-ingest`) — invoked manually/periodically, e.g. after KB updates, **never as part of a live request**. Scores retrieval hit-rate (expected chunk appears in the top-k after re-ranking) and answer quality (keyword or embedding-similarity match against the expected answer) — a quiet regression signal as the KB grows, not a gate that blocks anything.

---

## 8. Monorepo Layout

```
FootRealm/
  services/
    api-service/                         # consolidated: auth+ingestion+match+winprob+social+club+chat+notification
      app/
        main.py                          # one FastAPI() instance, mounts every module's router + background tasks
        shared_config.py                 # redis_url/frontend_origin — settings genuinely shared across modules
        auth/{config.py,db.py,models.py,schemas.py,security.py,keys.py,routers/auth.py}
        ingestion/{config.py,providers/{base.py,mock_provider.py},publisher.py,runner.py,routers/ingestion.py}
        match/{config.py,db.py,models.py,consumer.py,routers/{matches.py,ws.py}}
        winprob/{config.py,db.py,models.py,baseline_model.py,model_loader.py,consumer.py,routers/winprob.py}
        social/{config.py,db.py,models.py,schemas.py,routers/social.py}
        club/{config.py,db.py,models.py,schemas.py,routers/clubs.py}
        chat/{config.py,db.py,chat_ops.py,consumer.py,routers/{chat.py,ws.py}}       # Motor async Mongo client, ws manager
        notification/{config.py,db.py,models.py,notify.py,scheduler.py,consumer.py,social_club_listener.py,routers/{notifications.py,ws.py}}  # APScheduler
      migrations/{auth,match,winprob,social,club,notification}/{alembic.ini,env.py,versions/}  # 6 separate Alembic environments — chat has none (Mongo)
      Dockerfile, entrypoint.sh, pyproject.toml
    chatbot-service/{app,kb-content/}     # kept separate — heavy ML deps (torch, sentence-transformers)
  gateway/
    nginx/{nginx.conf, conf.d/{routes.conf, websocket.conf, ratelimit.conf}}
  frontend/
    src/{app/, features/{auth,matches,chat,social,clubs,notifications,chatbot}/, api/{client.ts,ws.ts}, store/, types/}
    vite.config.ts
    Dockerfile, Dockerfile.prod, nginx.prod.conf
  shared/
    py-shared/{jwt.py, events.py, logging.py, health.py, winprob_features.py}
  training/
    winprob/{train.py, synthetic_data.py}
    chatbot-kb-ingest/ingest_kb.py
    chatbot-eval/run_eval.py
  infra/
    postgres-init/                       # per-module DB + role creation
    seed/                                # demo seed data, WS load test
  docs/
    deployment.md
    adr/
  docker-compose.yml                     # repo root, so `docker compose up` needs no -f flag
  docker-compose.prod.yml                # production overlay — see §9
  CLAUDE.md
  plan.md
  .env.example
  Makefile
```

---

## 9. Docker Compose Structure

`docker-compose.yml` lives at the repo root (not under `infra/`) specifically so `docker compose up` works with no `-f` flag from the repo root — `infra/` holds only the Postgres init scripts and seed data.

**Consolidation (post-Phase-8)**: this started as nine independent service containers and was deliberately merged down to reduce operational overhead — 15 persistent containers (9 services + postgres/redis/mongo/minio) down to 8. auth/ingestion/match/winprob/social/club/chat/notification became modules inside one `api-service` container (`services/api-service/app/<module>/`); chatbot-service stayed separate because of its heavy, distinct dependency footprint (torch, sentence-transformers) — merging it in would make every other request pull that weight and couple its stability to everything else. MongoDB and MinIO were deliberately *kept* rather than folded away too: chat's room/message data is a genuinely better fit for Mongo's document model than a relational schema, and MinIO now backs a real trained winprob model (§6) rather than sitting unused. Each module kept its own database/schema, router, and background consumer(s) exactly as if it were still standalone — see §3's note on module vs. container boundaries — so re-splitting any module back into its own container later is a deployment-only change (new Dockerfile/compose entry pointing at the same code), not a rewrite.

- **Postgres**: a single `pgvector/pgvector:pg16` container hosting **one logical database per module** (`authdb`, `matchdb`, `winprobdb`, `chatbotdb`, `socialdb`, `clubdb`, `notifdb`), each with its own DB role/credentials created by `infra/postgres-init/`. This preserves "each module strictly owns its DB" at the access-control level while keeping local dev to one container. Production can later split these into separate managed Postgres instances by only changing each module's own `<MODULE>_DATABASE_URL`.
- **MongoDB**: one `mongo:7` container for chat's module (`chatdb`) — kept as its own datastore technology deliberately (see Consolidation above), not merged into Postgres.
- **Redis**: one `redis:7-alpine` container, used for both Streams and Pub/Sub.
- **MinIO**: one container for the real winprob model artifact (§6), with a one-shot `minio-init` bucket-creation service.
- **`api-service`**: `build: ./services/api-service`, `env_file: .env`, `depends_on` with `condition: service_healthy` on postgres/redis/mongo/minio, bind-mounted `./services/api-service/app:/app/app` + `uvicorn --reload` for hot reload. `entrypoint.sh` runs `alembic upgrade head` for each of its 6 Postgres-backed modules in turn (each from inside its own `migrations/<module>/` directory, since Alembic's relative `script_location` resolves against the current working directory) before starting `uvicorn`.
- **`chatbot-service`**: unchanged from Phase 6/7 — its own `build`, own Postgres+pgvector DB, own Dockerfile with the ML dependencies api-service deliberately doesn't carry.
- **nginx**: mounts `gateway/nginx/`, `depends_on` api-service + chatbot-service, published on `localhost:8080`. Most routes proxy to api-service now (`$upstream_api`) regardless of which module they hit — only the upstream hostname changed when services merged, not nginx's per-path rewrite rules.
- **frontend**: Vite dev server (`vite --host`), bind-mounted `frontend/src`, `VITE_API_BASE_URL=http://localhost:8080`, published on `localhost:5173`.
- **`winprob-train`/`chatbot-kb-ingest`/`chatbot-eval`**: defined with `profiles: ["tools"]` so they never start on `docker compose up`, invoked explicitly via `docker compose run --rm <name>`. `winprob-train` reuses api-service's own image/Dockerfile (same DB access + now xgboost/minio deps already present), entrypoint overridden to `training/winprob/train.py`.
- **Local dev without a live feed**: ingestion's module defaults to `INGESTION_PROVIDER=mock`; the mock provider runs a scripted match timeline (kickoff → a few goals → halftime → fulltime over a few minutes of wall-clock) so the entire event pipeline (match/winprob/notification/chat/frontend live updates) is exercisable with zero external dependencies. A real provider is opted into via `INGESTION_PROVIDER=<name>` + API key env vars documented in `.env.example`.
- **Production overlay**: `docker-compose.prod.yml`, merged on top via `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build` — clears api-service's and chatbot-service's dev bind-mounts and dev-only Swagger ports (8001, 8009) and Postgres/Redis/Mongo/MinIO's host ports (only nginx and the frontend stay reachable from the host), sets `UVICORN_RELOAD=false` so `entrypoint.sh` runs multiple uvicorn workers instead of the reload watcher, and builds the frontend via `frontend/Dockerfile.prod` (static Vite build served by its own nginx) instead of the Vite dev server. api-service's `volumes:` override keeps the `auth_keys` named volume (auth's RS256 private key must persist across restarts) while still dropping the dev bind-mount — see the inline comment in `docker-compose.prod.yml` for why a bare empty-list override would silently break that. See `docs/deployment.md` for the full walkthrough.

---

## 10. Frontend Architecture

Visual design follows `docs/DESIGN_SYSTEM.md` (the "Playmaker" direction, locked v6) exactly — color tokens, typography, and component patterns (crest badges, the win-probability bar, filter pills, the AI chat dock) are all defined there; extend that file's token set and component patterns for any new screen rather than introducing new colors or a different visual style. `docs/DESIGN_SYSTEM.md` §9 records where FootRealm's implementation extends the spec (a three-way win-probability bar for the home/draw/away outcome space, "Playmaker" as chatbot-service's adopted in-app identity, etc.).

- React + Vite + TypeScript SPA. `features/` module per domain (auth, matches, chatbot, social, clubs, chat, notifications); `api/client.ts` wraps REST calls with the JWT attached. Server state is plain `useState`/`useEffect` per component, not a caching library — no React Query or similar is in the dependency tree.
- **Auth**: access token (short-lived, RS256, ~15 min) held in memory via a React context; refresh token issued by auth-service, silently refreshed via `/api/auth/refresh`. LocalStorage is acceptable for the demo with the standard XSS caveat; an httpOnly cookie is the documented upgrade path once frontend and gateway share a domain in a deployed instance.
- **Live updates — WebSocket, not polling**, consistent with the Redis-driven backbone. Each real-time concern is served by the service that owns that data, mirroring the backend's event-driven philosophy:
  - `WS /ws/matches/{match_id}` (match-service) → live score + win-probability updates on a match detail page (match-service forwards its own `match:{id}:state` pub/sub channel and can also relay `winprob:{match_id}` to the same socket to avoid a second connection).
  - `WS /ws/chat/{room_id}` (chat-service) → chat rooms, including auto-created match rooms.
  - `WS /ws/notifications` (notification-service) → global notification bell/toasts, opened once at app shell mount.
  All three are proxied through nginx per the routing table in §5.
- See §2 for the frontend secrets policy (no API keys, no signing keys — ever).

---

## See Also

- [plan.md](plan.md) — phased build roadmap (Phase 0 → 8) that turns this architecture into an implementation sequence.
