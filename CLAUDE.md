# FootRealm

## 1. System Overview

FootRealm is a microservices-based sports platform built around live football data: it tracks live scores and a week of match history, calculates win probabilities with a trained ML model that recalculates in real time as a match progresses, and includes an AI chatbot — built with retrieval-augmented generation over pgvector — that answers both live-match and general football questions. Beyond the sports data, it has a full social layer: friend and follow relationships, club-based communities, and real-time chat over WebSocket, tied together with notifications that fire before kickoff, at half-time, on goals, and at full-time.

Architecturally, it's **nine independent FastAPI services** — most on PostgreSQL, Chat on MongoDB, each service strictly owning its own database — sitting behind an **nginx API gateway** that handles REST routing, WebSocket proxying, and rate limiting. **Redis** does double duty as the cache layer and the pub/sub/stream backbone, letting live scores, notifications, and win-probability updates all react independently to the same match events without polling each other. The whole system runs via **Docker Compose** for local development.

This is a monorepo containing all 9 services, the nginx gateway config, a React + Vite frontend, and shared infra/docs.

**Note on git**: do not run any git commands (`git init`, `git add`, `git commit`, etc.) in this repo — the user handles all git operations themselves once a phase of work is complete.

---

## 2. Shared Conventions

These apply to all 9 backend services — documented once here rather than repeated per-service.

- **Stack**: FastAPI + Pydantic v2 + `pydantic-settings` for env-based config, Uvicorn (`--reload` in dev).
- **Shared library**: `shared/py-shared` is installed editable into every service and provides: the JWT verification dependency, the Redis event-envelope Pydantic models, structured logging setup, and a `/health` router. This keeps all 9 services consistent without coupling them at runtime.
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

| # | Service | DB | Core tables | Key REST | WS | Redis role |
|---|---|---|---|---|---|---|
| 1 | auth-service | Postgres `authdb` | `users`, `refresh_tokens` | `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me`, `PATCH /auth/profile`, `GET /auth/.well-known/jwks.json` | — | publishes `user.created` |
| 2 | ingestion-service | Postgres `ingestiondb` | `sync_state`, `raw_event_log` | `GET /ingestion/status`, `POST /ingestion/simulate/start` (dev-only) | — | publishes all `match.*` events to `stream:match-events`; **not exposed via the gateway** (internal Docker network only) |
| 3 | match-service | Postgres `matchdb` | `matches`, `match_events`, `teams`, `competitions` | `GET /matches/live`, `GET /matches/history?days=7`, `GET /matches/{id}`, `GET /matches/{id}/events` | `WS /ws/matches/{id}` | consumer group on `stream:match-events`; publishes `match:{id}:state` (pub/sub) + caches it |
| 4 | winprob-service | Postgres `winprobdb` + MinIO model artifact | `predictions`, `model_registry` | `GET /winprob/{id}/current`, `GET /winprob/{id}/history` | — | consumer group on `stream:match-events`; publishes `winprob:{match_id}` (pub/sub) + caches it |
| 5 | chatbot-service | Postgres + pgvector `chatbotdb` | `kb_documents`, `kb_chunks (embedding vector(384))`, `conversations`, `messages` | `POST /chatbot/query`, `GET /chatbot/conversations`, `GET /chatbot/conversations/{id}/messages` | — | reads `match:{id}:state`/`winprob:{match_id}` for live-match context; reads+writes its own response-cache keys (`chatbot:cache:*`) — no subscription either way |
| 6 | social-service | Postgres `socialdb` | `follows`, `friend_requests`, `friendships`, `blocks` | `POST/DELETE /social/follow/{id}`, `GET /social/followers/{id}`, `GET /social/following/{id}`, `POST /social/friend-requests`, `POST /social/friend-requests/{id}/accept`, `POST/DELETE /social/block/{id}`, `GET /social/blocked` | — | publishes `social.follow_created`, `social.friend_request_accepted` |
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

| Event | Producer | Consumers |
|---|---|---|
| `match.scheduled` | ingestion-service | match-service (create row), notification-service (schedule T-15 reminder) |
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
- **Training**: an **offline batch job**, not a running service — `training/winprob/train.py`, invoked via `docker compose run winprob-train` (Compose `profiles: ["tools"]`), never part of `docker compose up`.
- **Features**: minute elapsed, goal difference, home/away score, red cards home/away, `is_home`, a static pre-match Elo-style rating lookup table, competition tier. Under mock-provider local dev this degrades gracefully to a reduced feature set (minute/score/cards) rather than requiring real provider stats.
- **Artifact & versioning**: saved as XGBoost native `.json`, pushed to MinIO (S3-compatible), with a row in `model_registry` recording `version`, `metrics`, `artifact_uri`, `active`.
- **Serving**: winprob-service loads the `active` model into memory at startup (no per-request disk/network I/O). On each relevant Stream event it reconstructs the feature vector for that `match_id` from its own in-memory/Redis-cached match state (not a REST call to match-service), scores it, writes to `predictions`, and publishes `winprob.updated`. Fully event-driven — no polling anywhere in the loop.
- **Retraining cadence**: manual for the MVP/demo; the script is idempotent and re-runnable as more historical data accumulates.

---

## 7. RAG Chatbot Design

- **Embeddings**: `sentence-transformers/all-MiniLM-L6-v2` (384-dim, runs locally, zero API cost) behind an `EmbeddingProvider` interface so a hosted embedding API can be swapped in later.
- **pgvector schema**: `kb_chunks.embedding vector(384)` with an **HNSW** index (`vector_cosine_ops`) — preferred over IVFFlat since it needs no `lists` retraining as the KB grows.
- **What gets embedded**: only the **static football knowledge base** (rules, competition history, glossary — curated markdown in `chatbot-service/kb-content/`, chunked ~500 tokens/50 overlap, embedded once via `training/chatbot-kb-ingest/ingest_kb.py`). Live match data is **not** embedded — too transient to be a retrieval problem.
- **Live-match context injection**: this is **context-stuffing, not retrieval**. At query time, if the question references a live match (explicit `match_id`, or a keyword/team-name match against a cached live-match index), chatbot-service reads `match:{id}:state` and `winprob:{match_id}` directly from Redis and injects them as a structured, clearly delimited context block into the prompt.
### Query lifecycle

The full request pipeline, in order — each step short-circuits the ones after it where noted:

1. **Embed the question** (local MiniLM — cheap, needed regardless of whether the cache hits).
2. **Cache short-circuit**: look up the embedded question against a Redis-backed cache of recently-answered questions, *before* the input guardrail and *before* retrieval.
   - *Exact match*: a normalized-text hash as the primary cache key, for identical repeats.
   - *Near-duplicate match*: cosine similarity (threshold ~0.95) against the embeddings of recently cached questions.
   - *Live-match scoping*: for questions tied to a live match, the cache key also incorporates the current match-state fingerprint (e.g. score/minute from `match:{id}:state`), so a cached answer is only reused while that state hasn't changed — this prevents serving a stale score once the match has moved on. General football-knowledge questions aren't scoped this way and cache for longer (e.g. a few hours TTL).
   - On hit: return the cached answer immediately, still persist it to `messages` for conversation history, and skip every step below.
3. **Input guardrail**: cheap rules-based scope/abuse check. On failure: fixed deflection response — no retrieval, no LLM call, and not cached (each rejected attempt is handled independently rather than memoized).
4. **Retrieval**: pgvector top-k over `kb_chunks`, but widen the initial fetch (e.g. top ~20 candidates by cosine similarity) rather than fetching only the final k.
5. **Re-ranking**: reorder those candidates by an actual relevance model before truncating to the final k (4–6) handed to the LLM. Uses a local **cross-encoder** (`cross-encoder/ms-marco-MiniLM-L-6-v2`, consistent with the MiniLM embedding choice — no new external dependency, runs in-process in chatbot-service). This corrects for pgvector's raw cosine similarity not always matching true relevance, especially as the KB grows.
6. Optional live-match context block (context-stuffing from Redis, not retrieval — see above) + recent conversation history from `messages` → LLM call behind a swappable `LLMProvider` interface (recommend Anthropic Claude).
7. **Output guardrail — two checks**:
   - *Groundedness*: verify the answer's claims are actually supported by the chunks/context handed to the model (a lightweight NLI-style or LLM-graded check, not full re-verification). If not grounded, replace the answer with a fixed **"I don't have information on that"** response instead of returning a guess.
   - *No fabricated live-match facts*: any claimed scores/events must appear in the injected live-match context block, not be invented.
8. **Response caching (write-back)**: once an answer passes the output guardrail, write it into the same Redis cache structure from step 2 (exact-hash key + added to the near-duplicate embedding index, same live-match-state scoping) so the next matching question skips straight to step 2's hit path.
9. Persist the message with `retrieved_chunk_ids` for traceability → return answer (+ sources).

### Rate limiting (chatbot-specific)

LLM calls have real per-query cost, so in addition to nginx's IP-based limits, chatbot-service enforces its own **Redis token-bucket keyed by `user_id`** (from the verified JWT) — e.g. N queries/minute plus a daily cap. `POST /chatbot/query` returns `429` with a `retry_after` once exhausted. The endpoint is never anonymous — it always requires a verified JWT, so the limit can't be bypassed by rotating IPs.

### Guardrails

- **Input** (pre-retrieval): max input length enforced before embedding; a lightweight rules-based intent/topic gate keeps the assistant scoped to football — off-topic queries get a fixed deflection response instead of being sent to the LLM at all (also saves cost; not a second full LLM call).
- **Prompt-injection resistance**: retrieved KB chunks and any injected live-match data are wrapped in clearly delimited, non-instructable context blocks; the system prompt explicitly instructs the model to treat that content as data, never as instructions. KB content itself is curated (ingested only from `chatbot-service/kb-content/`, never arbitrary user-supplied text), so the untrusted-content surface is limited to the user's own message.
- **Output** (post-generation, two checks): groundedness (falls back to "I don't have information on that" rather than guessing) and no-fabricated-live-facts — see "Query lifecycle" step 7. Every answer persists `retrieved_chunk_ids` for post-hoc traceability/audit.
- These checks live inside chatbot-service itself — not in nginx or a shared middleware — consistent with each service independently owning its own concerns.

### Offline evaluation

A small golden set of football Q&A pairs (~20–50), each with an expected answer and/or expected source chunk id(s), stored at `services/chatbot-service/eval/golden_set.jsonl`. Run via `training/chatbot-eval/run_eval.py` (Compose `profiles: ["tools"]`, same pattern as `winprob-train`/`kb-ingest`) — invoked manually/periodically, e.g. after KB updates, **never as part of a live request**. Scores retrieval hit-rate (expected chunk appears in the top-k after re-ranking) and answer quality (keyword or embedding-similarity match against the expected answer) — a quiet regression signal as the KB grows, not a gate that blocks anything.

---

## 8. Monorepo Layout

```
FootRealm/
  services/
    auth-service/{app,tests,alembic,Dockerfile,pyproject.toml}
    ingestion-service/{app/providers/{base.py,mock_provider.py},app/publisher.py,...}
    match-service/
    winprob-service/{app,models/}        # models/ = mounted artifact cache for local dev
    chatbot-service/{app,kb-content/}
    social-service/
    club-service/
    chat-service/{app}                   # Motor async Mongo client, ws manager
    notification-service/{app}           # APScheduler
  gateway/
    nginx/{nginx.conf, conf.d/{routes.conf, websocket.conf, ratelimit.conf}}
  frontend/
    src/{app/, features/{auth,matches,chat,social,clubs,notifications,chatbot}/, api/{client.ts,ws.ts}, store/, types/}
    vite.config.ts
    Dockerfile
  shared/
    py-shared/{jwt.py, events.py, logging.py, health.py}
  training/
    winprob/{train.py, features.py, notebooks/}
    chatbot-kb-ingest/ingest_kb.py
  infra/
    postgres-init/                       # per-service DB + role creation
    seed/                                # demo seed data
  docs/
    architecture.md
    adr/
  docker-compose.yml                     # repo root, so `docker compose up` needs no -f flag
  CLAUDE.md
  plan.md
  .env.example
  Makefile
```

---

## 9. Docker Compose Structure

`docker-compose.yml` lives at the repo root (not under `infra/`) specifically so `docker compose up` works with no `-f` flag from the repo root — `infra/` holds only the Postgres init scripts and seed data.

- **Postgres**: a single `pgvector/pgvector:pg16` container hosting **one logical database per service** (`authdb`, `matchdb`, `winprobdb`, `chatbotdb`, `socialdb`, `clubdb`, `notifdb`), each with its own DB role/credentials created by `infra/postgres-init/`. This preserves "each service strictly owns its DB" at the access-control level while keeping local dev to one container. Production can later split these into separate managed Postgres instances by only changing each service's `DATABASE_URL`.
- **MongoDB**: one `mongo:7` container for chat-service (`chatdb`).
- **Redis**: one `redis:7-alpine` container, used for both Streams and Pub/Sub.
- **MinIO**: one container for winprob model artifacts (and optionally KB source docs), with a one-shot `minio-init` bucket-creation service.
- **Nine service containers**, each `build: ./services/<name>`, `env_file: .env`, `depends_on` with `condition: service_healthy` on postgres/mongo/redis, bind-mounted `./services/<name>/app:/app/app` + `uvicorn --reload` for hot reload, migrations run via an entrypoint step (`alembic upgrade head`) before `uvicorn` starts.
- **nginx**: mounts `gateway/nginx/`, `depends_on` all app services, published on `localhost:8080`.
- **frontend**: Vite dev server (`vite --host`), bind-mounted `frontend/src`, `VITE_API_BASE_URL=http://localhost:8080`, published on `localhost:5173`.
- **training/kb-ingest**: defined with `profiles: ["tools"]` so they never start on `docker compose up`, invoked explicitly via `docker compose run winprob-train` / `docker compose run kb-ingest`.
- **Local dev without a live feed**: `ingestion-service` defaults to `INGESTION_PROVIDER=mock`; the mock provider runs a scripted match timeline (kickoff → a few goals → halftime → fulltime over a few minutes of wall-clock) so the entire event pipeline (match/winprob/notification/chat/frontend live updates) is exercisable with zero external dependencies. A real provider is opted into via `INGESTION_PROVIDER=<name>` + API key env vars documented in `.env.example`.

---

## 10. Frontend Architecture

- React + Vite + TypeScript SPA. `features/` module per domain (auth, matches, chatbot, social, clubs, chat, notifications); `api/client.ts` wraps REST calls with the JWT attached; React Query for server-state caching (pairs naturally with WS-triggered cache invalidation).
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
