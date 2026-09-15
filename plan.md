# FootRealm Build Plan

This is the phased implementation roadmap for FootRealm. See [CLAUDE.md](CLAUDE.md) for the full architecture reference (service specs, event catalog, gateway config, ML/RAG design, repo layout) — this document sequences that architecture into buildable phases. Each phase lists its goal, deliverables, and exit criteria; later phases build strictly on earlier ones.

**Note on git**: no git commands are run as part of any phase below — the user handles all git operations (init, commits, branches, etc.) themselves once work is complete.

---

## Phase 0 — Infra Skeleton

**Goal**: a booting, empty shell for everything that follows.

- Scaffold the monorepo directory tree from CLAUDE.md §8.
- `docker-compose.yml` (repo root, so `docker compose up` needs no `-f` flag) with stub containers: Postgres (`pgvector/pgvector:pg16`), Redis, MongoDB, MinIO, nginx (empty config).
- `infra/postgres-init/` scripts to create the 7 per-service databases + roles.
- `shared/py-shared` skeleton package (empty modules for `jwt.py`, `events.py`, `logging.py`, `health.py`, installable editable).
- `.env.example`, `Makefile` with common commands (`make up`, `make down`, `make logs`).

**Exit criteria**: `docker compose up` boots all infra containers healthy, with no app services running yet.

---

## Phase 1 — auth-service + nginx Gateway

**Goal**: establish the auth pattern every other service will copy.

- `auth-service`: `users`/`refresh_tokens` tables, Alembic migration, register/login/refresh/logout/me/profile endpoints, RS256 key generation, `/auth/.well-known/jwks.json`.
- Flesh out `shared/py-shared/jwt.py`: the JWKS-fetching, caching, verification dependency every future service will import unchanged.
- `gateway/nginx/`: routing for `/api/auth/*`, WebSocket map block (even though no WS routes exist yet), base rate-limit zones.

**Exit criteria**: can register, log in, and hit an authenticated `/auth/me` through nginx at `localhost:8080` — this covers authentication. Authorization is covered once Phase 2 exists: match-service verifies a token via the cached JWKS with zero calls back to auth-service.

**Why first**: every one of the remaining 8 services imports the same JWT verification dependency — getting the pattern right once here means it's just reused, not redesigned, everywhere else.

---

## Phase 2 — Ingestion + Match + Winprob Core Loop

**Goal**: prove the Redis Streams event backbone end-to-end with real consumers.

- `ingestion-service`: `Provider` interface, `MockProvider` running a scripted match timeline, publisher writing the event envelope (CLAUDE.md §4) to `stream:match-events`.
- `match-service`: consumer group on the stream, `matches`/`match_events`/`teams`/`competitions` tables, `GET /matches/live`, `GET /matches/history`, `GET /matches/{id}`, `WS /ws/matches/{id}` relaying `match:{id}:state`.
- `winprob-service`: consumer group on the stream, a **deliberately simple baseline model first** (e.g. logistic regression on score/minute) before investing in the full XGBoost feature pipeline — validates the event→recompute→publish loop before optimizing prediction quality.
- Route `/api/matches/*`, `/ws/matches/*`, `/api/winprob/*` through nginx.

**Exit criteria**: starting the mock provider timeline produces live score updates and win-probability updates visible via REST/WS, with no polling anywhere in the loop.

**Why now, and why the riskiest phase**: this is the most novel plumbing in the whole system — Redis Streams, consumer groups, at-least-once delivery, real-time recomputation. De-risking it early means every phase after this is "just another consumer" of an already-proven pipeline, not new infrastructure.

---

## Phase 3 — Thin Frontend Slice for Live Matches

**Goal**: validate the WebSocket fan-out UX pattern while Phase 2's pipeline is still fresh, instead of deferring all frontend work to the end.

- `frontend/` scaffold (React + Vite + TS), `api/client.ts`, auth context wired to Phase 1.
- A single live-match view consuming `/ws/matches/{id}` for score + win-probability, and `/matches/live`/`/matches/history` for listing.

**Exit criteria**: a real browser session shows a live match's score and win probability updating in real time as the mock provider timeline plays out.

---

## Phase 4 — social-service + club-service

**Goal**: low-risk, parallelizable CRUD services; also exercises the "N services sharing one Postgres container with isolated DBs/roles" pattern at scale before chat-service introduces a second database technology.

- `social-service`: follow/friend-request/friendship/block tables and endpoints, publishes `social.follow_created`/`social.friend_request_accepted`.
- `club-service`: club/membership/post tables and endpoints, publishes `club.member_joined`.
- Route `/api/social/*`, `/api/clubs/*` through nginx.

**Exit criteria**: can follow a user, send/accept a friend request, create a club, and join it — all through the gateway.

---

## Phase 5 — chat-service + notification-service

**Goal**: introduce MongoDB and two more WebSocket patterns; wire up the notification triggers described in the product spec (before kickoff, half-time, goals, full-time).

- `chat-service`: MongoDB `rooms`/`messages`/`room_members`, `WS /ws/chat/{room_id}` (JWT via query param, verified on connect), consumer group on `stream:match-events` auto-creating/updating match rooms, internal pub/sub `chat:room:{id}` for multi-replica fan-out. Club chat rooms build on Phase 4's club-service.
- `notification-service`: `notifications`/`notification_preferences` tables, consumer group on `stream:match-events` for goal/kickoff/half/full-time alerts, subscriber on `social.*`/`club.*`, APScheduler job scheduling T-15min kickoff reminders from `match.scheduled`, `WS /ws/notifications`.
- Route `/api/chat/*`, `/ws/chat/*`, `/api/notifications/*`, `/ws/notifications` through nginx.

**Exit criteria**: a goal event during the mock timeline produces both a chat-room system message and a push notification, with no polling.

---

## Phase 6 — chatbot-service / RAG

**Goal**: the most self-contained piece of the system — safe to build last since nothing else depends on it.

- `chatbot-service`: pgvector schema (`kb_documents`, `kb_chunks` with HNSW index, `conversations`, `messages`), `EmbeddingProvider`/`LLMProvider` adapter interfaces, `POST /chatbot/query` implementing the full query lifecycle from CLAUDE.md §7 (cache check → input guardrail → retrieval → re-rank → LLM → output guardrails → write-back → persist).
- Rate limiting (Redis token-bucket per `user_id`) and the input guardrail (topic gate, prompt-injection–resistant context blocks) implemented as part of this service — not deferred.
- **Cache short-circuit**: Redis-backed exact + near-duplicate (embedding cosine similarity) lookup before retrieval, with live-match-state scoping so cached answers never serve a stale score.
- **Re-ranking**: local cross-encoder (`cross-encoder/ms-marco-MiniLM-L-6-v2`) reordering pgvector's top ~20 candidates down to the final 4–6 handed to the LLM.
- **Output groundedness guardrail**: verifies the LLM's answer is supported by the retrieved/injected context, falling back to a fixed "I don't have information on that" response instead of returning an ungrounded guess — alongside the existing no-fabricated-live-facts check.
- **Response cache write-back**: once an answer passes the output guardrails, written into the same cache structure the short-circuit reads from.
- `training/chatbot-kb-ingest/ingest_kb.py`: offline embedding of curated `kb-content/` markdown into `kb_chunks`.
- **Offline evaluation**: `services/chatbot-service/eval/golden_set.jsonl` (~20–50 football Q&A pairs) plus `training/chatbot-eval/run_eval.py` (Compose `profiles: ["tools"]`), scoring retrieval hit-rate and answer quality — not part of the live request path.
- Route `/api/chatbot/*` through nginx.

**Exit criteria**: the chatbot answers a general football question from the KB, answers a live-match question using injected Redis state, refuses an off-topic question, gets rate-limited after exceeding its per-user quota, answers a repeated question from cache without a second LLM call, falls back to "I don't have information on that" for an ungrounded answer, and the offline eval script runs and reports retrieval hit-rate / answer-quality scores for the golden set.

---

## Phase 7 — Full Frontend Integration

**Goal**: wire every remaining backend contract into the SPA now that all 9 services are stable.

- `features/social`, `features/clubs`, `features/chat`, `features/notifications`, `features/chatbot` built out against their respective REST/WS APIs.
- Global notification bell/toast mounted at app shell (opens `/ws/notifications` once).

**Exit criteria**: a full user journey — register, follow a friend, join a club, chat in a match room, get a goal notification, ask the chatbot a question — works end-to-end in the browser.

---

## Phase 8 — Polish + Deploy

**Goal**: harden and prepare for the live demo instance.

- Rate-limit tuning (including the deferred per-JWT-subject nginx limiting via njs/Lua, and optional `auth_request` gateway hardening).
- A real ingestion provider adapter, if one has been chosen by this point (swapped in via `INGESTION_PROVIDER`, no other code changes needed).
- Seed/demo data for a compelling live demo.
- Production Compose profile/override.
- Generic deployment docs (platform left open per earlier decision — Docker Compose is the deployment mechanism; specific hosting choice is a separate decision when made).
- WebSocket load testing (match/chat/notification sockets under concurrent connections).
- Security pass: token expiry/rotation, secrets handling audit against CLAUDE.md §2, dependency audit.

**Exit criteria**: the system runs a full demo scenario reliably outside a developer's laptop.

---

## Post-Phase-8 — Consolidation to 8 containers + real winprob model (2026-09-14)

All 8 phases above were completed and verified before this addendum. This is a deliberate post-MVP architecture change, not a new numbered phase — the roadmap above stays as the historical build record; this section just explains what changed afterward and why.

**What changed**: the 9 independent backend services (auth, ingestion, match, winprob, social, club, chat, notification, chatbot) plus postgres/redis/mongo/minio ran as 15 persistent containers — more operational overhead than the project needed. auth/ingestion/match/winprob/social/club/chat/notification were merged into one `api-service` container (`services/api-service/app/<module>/`, each module keeping its own DB/schema/router/background-consumer exactly as if still standalone); chatbot-service stayed separate given its heavy ML dependency footprint (torch, sentence-transformers). MongoDB and MinIO were deliberately kept, not folded away — chat's data is a genuinely better fit for Mongo than Postgres, and MinIO now backs a real trained winprob model rather than sitting unused. Net: **15 → 8 persistent containers** (`postgres`, `redis`, `mongo`, `minio`, `api-service`, `chatbot-service`, `nginx`, `frontend`).

Alongside the consolidation, winprob-service's closed-form baseline heuristic (shipped in Phase 2, deliberately deferred replacing until this point) was replaced with a real trained XGBoost model — `training/winprob/train.py`, trained on synthetic simulated-match data (no real historical dataset is available in this environment), uploaded to MinIO, served via `services/api-service/app/winprob/model_loader.py`. The baseline heuristic remains in the codebase as the automatic fallback when no model has been trained yet.

See CLAUDE.md §1/§3/§6/§9 for the full updated architecture description, and `docs/adr/` for the reasoning behind specific implementation choices made during this change.
