# Deployment

FootRealm ships as one deployment artifact: the Docker Compose stack at the
repo root. There's no separate build pipeline or packaging step per
service — `docker compose build` builds every image from the same source
tree. This doc covers taking that stack from local dev to a single-host
production deployment. Platform choice (a VM, a bare server, etc.) is left
open per CLAUDE.md — this is the generic "how", not a specific host's
"where".

## Dev vs. production

| | Dev (`docker-compose.yml` alone) | Production (`+ docker-compose.prod.yml`) |
|---|---|---|
| Backend code | Bind-mounted `app/` dirs, `uvicorn --reload` | Baked into the image, multiple uvicorn workers |
| Postgres/Redis/Mongo/MinIO | Host ports published (5432/6379/27017/9000-9001) | Not published — reachable only inside the Docker network |
| Swagger ports (api-service 8001, chatbot-service 8009) | Published, for `/docs` convenience | Not published — nginx is the only entry point |
| Frontend | Vite dev server | Static build served by its own nginx |
| Restart policy | `unless-stopped` | `always` |

The override only changes *how* things run, never *what* — no service
gains or loses functionality between the two.

## Running in production mode

```bash
cp .env.example .env
# Edit .env: replace every *_dev_password value with a real secret, set a
# real ANTHROPIC_API_KEY if using LLM_PROVIDER=anthropic, set
# VITE_API_BASE_URL to the gateway's real public URL.

docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

Migrations run automatically (each service's `entrypoint.sh` runs
`alembic upgrade head` before starting uvicorn, prod or dev). The KB and
demo data are not seeded automatically — run them explicitly once the
stack is healthy:

```bash
docker compose run --rm chatbot-kb-ingest
python3 infra/seed/seed_demo.py --base-url http://localhost:8080   # optional
```

Check everything came up healthy:

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml ps
```

## What's still a manual operator decision

These are genuinely deployment-target-specific, so the compose files don't
guess at them:

- **TLS**: nginx here terminates plain HTTP on port 8080. A production
  deployment sitting behind a public domain needs TLS — either put a
  reverse proxy / load balancer in front that terminates TLS (common on
  most hosting platforms), or add a `443` server block with a certificate
  to `gateway/nginx/nginx.conf` yourself. Not included here because it's
  inherently tied to a specific domain and certificate source.
- **Secrets**: `.env` is gitignored and read locally by Compose. For a
  real deployment, don't hand-edit `.env` on the server with the repo's
  placeholder passwords still in it — generate real random passwords for
  every `*_DB_PASSWORD`, `POSTGRES_SUPERUSER_PASSWORD`,
  `MONGO_INITDB_ROOT_PASSWORD`, `MINIO_ROOT_PASSWORD`, and set a real
  `ANTHROPIC_API_KEY` if not using the mock LLM provider. See CLAUDE.md §2
  "Secrets and the frontend" for what must never end up in a `VITE_*` var.
- **A real football data provider**: `INGESTION_PROVIDER=mock` (the
  default) runs the scripted demo timeline forever — fine for a demo, not
  for tracking real matches. Swapping in a real provider means
  implementing `MatchDataProvider` (see
  `services/api-service/app/ingestion/providers/base.py`) against whatever API
  you choose and setting `INGESTION_PROVIDER=<name>` — no other service
  changes, since every downstream consumer only ever sees the same event
  envelope (CLAUDE.md §4). No specific provider is wired up yet; this is a
  deliberate "bring your own" point, not an oversight.
- **Backups**: `pg_data`, `mongo_data`, and `minio_data` are named Docker
  volumes. Back them up the way you'd back up any Docker volume on your
  chosen host (volume snapshot, `pg_dump`/`mongodump` on a schedule,
  etc.) — not something a generic compose file can prescribe.
- **Horizontal scaling**: this compose file is single-host. Nothing in the
  architecture assumes that (every service is stateless except its own
  DB, and cross-instance fan-out already goes through Redis pub/sub —
  CLAUDE.md §4), but actually running multiple hosts means moving
  Postgres/Redis/Mongo off single containers onto managed or
  replicated services, which is a bigger step than this doc's scope.

## Rate limiting in production

`gateway/nginx/conf.d/ratelimit.conf` ships with values tuned for a real
multi-panel SPA session (see the comments in that file for the reasoning).
If you're deploying behind a shared corporate NAT or a proxy that makes
many real users look like one IP, `limit_req_zone`'s per-IP key may need
raising further — it's a config file, not code, so this is a one-line
edit and an `nginx -t && docker compose restart nginx`, no rebuild needed.

Per-JWT-subject rate limiting (rather than per-IP) is a further hardening
option noted in CLAUDE.md §5 but deliberately not implemented — it needs
either nginx's njs module (not present in the plain `nginx:1.27-alpine`
image this project uses) or an `auth_request` subrequest to a service that
can inspect the JWT. Worth adding if per-IP limiting proves too coarse in
practice; not required for the current single-host demo deployment.

## Load-tested limits

`infra/seed/ws_load_test.py` opens N concurrent WebSocket connections
through the gateway and reports how many connected vs. were rejected —
run it against your own deployment to confirm the per-IP cap behaves as
expected before a real demo:

```bash
pip install websockets   # not a project dependency — this script only
python3 infra/seed/ws_load_test.py --connections 40
```

Confirmed during Phase 8: with `limit_conn_zone ... ws_per_ip:10m;` +
`limit_conn ws_per_ip 20;` (`gateway/nginx/conf.d/ratelimit.conf`/
`routes.conf`), 40 concurrent connection attempts from one IP produced
exactly 20 connected and 20 correctly rejected with `503` (see
`docs/adr/0001-gateway-owns-cors-for-its-own-error-responses.md` for why
that's a clean `503` now rather than a CORS-masked failure).

## Security pass (Phase 8)

- **Token expiry/rotation**: access tokens expire in 15 minutes
  (`AUTH_ACCESS_TOKEN_TTL_MINUTES`), refresh tokens in 30 days
  (`AUTH_REFRESH_TOKEN_TTL_DAYS`) and rotate on every use (auth-service
  revokes the presented refresh token the instant it's redeemed —
  `services/api-service/app/auth/routers/auth.py`). A real bug in the
  frontend's handling of this was found and fixed during Phase 7: React
  StrictMode's double-invoked mount effect could race two refresh calls
  against the same single-use token, with the losing call's failure
  handler wiping out the *winning* call's freshly-rotated token —
  logging a user out on an ordinary page reload. See
  `frontend/src/features/auth/AuthContext.tsx`'s `hasAttemptedRefresh`
  guard.
- **Secrets never reach the frontend** (CLAUDE.md §2): audited — the only
  `VITE_*` variable anywhere is `VITE_API_BASE_URL` (public gateway URL,
  not a secret), confirmed via `grep -rn "import.meta.env" frontend/src/`
  and a scan of `.env.example` for stray `VITE_` prefixes on real
  credentials. `.env` is gitignored (confirmed with
  `git check-ignore -v .env`) and never committed.
- **Private key handling**: auth-service's RS256 private key is written
  to a Docker volume with `0o600` permissions and is never read by, or
  transmitted to, any other service or the frontend — every other service
  only ever fetches the *public* JWKS
  (`services/api-service/app/auth/keys.py`).
- **Dependency versions**: every service pins dependency floors
  (`>=`) to current-generation major versions (FastAPI 0.115+, Pydantic
  v2, SQLAlchemy 2.0+, PyJWT 2.9+) with no legacy major-version pins.
  The one upper-bound pin (`bcrypt<4.0` in auth-service) is a documented
  compatibility constraint with `passlib`, not a security workaround.
- **Gateway CORS on its own errors**: see
  `docs/adr/0001-gateway-owns-cors-for-its-own-error-responses.md` — a
  rate-limited or gateway-error response now carries proper CORS headers
  and a real status code instead of presenting as an opaque, misleading
  browser-side CORS failure.
