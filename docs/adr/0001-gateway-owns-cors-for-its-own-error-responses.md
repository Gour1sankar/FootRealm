# ADR 0001: nginx sets CORS headers on its own error responses

## Status

Accepted (Phase 8).

## Context

CLAUDE.md §2 established that each backend service owns its own CORS
policy via FastAPI's `CORSMiddleware`, and nginx "does not verify JWTs —
it passes the `Authorization` header through untouched" — the gateway was
meant to be a pure pass-through for anything auth/CORS-related.

That held for every response a backend service actually produces. It broke
down for responses nginx generates *itself* — specifically a `429` from
`limit_req` (CLAUDE.md §5's rate limiting) and `502/503/504` if an
upstream is unreachable. Those never reach a backend service's
`CORSMiddleware`, so they carried no CORS headers at all. A browser then
reports a generic "blocked by CORS policy" error instead of the real
status code, and — this is what surfaced the bug — a caller like the
frontend's token-refresh error handling (`AuthContext.tsx`) couldn't
distinguish "rate limited, safe to retry" from "actually unauthorized,"
and was clearing a perfectly valid refresh token in response to what was
really just a rate-limit hit.

Discovered during Phase 7 end-to-end browser testing: two concurrent
sessions (a two-user test) legitimately tripped the rate limit, and the
resulting CORS-masked failure logged a user out on page reload.

## Decision

nginx (`gateway/nginx/nginx.conf`) sets CORS headers on responses it
generates itself, via named locations reached through `error_page`:

```nginx
error_page 429 = @rate_limited;
error_page 502 503 504 = @gateway_unavailable;

location @rate_limited {
    add_header 'Access-Control-Allow-Origin' $http_origin always;
    add_header 'Access-Control-Allow-Credentials' 'true' always;
    default_type application/json;
    return 429 '{"detail":"Too many requests"}';
}
```

Reflecting `$http_origin` is safe here specifically because these are
generic, non-sensitive error bodies — there's no per-origin data to leak.

Two named locations, not one, because `return` needs a literal status
code — a single location can't reproduce whichever of 429/502/503/504
actually triggered it. (502/503/504 all collapse to a `503` response body,
which is an acceptable simplification — all three represent "the gateway
had a problem talking to an upstream.")

**Pitfall hit during implementation**: a named location reached via
`error_page ... = @location;` needs its own content-producing directive
(`return`, in this case). A location containing only `add_header` has no
content handler, so nginx silently falls through to its *default*
static-file handler using the request's current (already rewritten by an
earlier `rewrite ... break;`) URI — producing a confusing **404** instead
of the intended status. This is exactly what happened on the first
attempt at this fix, and cost real debugging time to track down (the
add_header directives themselves worked fine; only the fallthrough
content-handling was broken). Anyone extending this pattern to more status
codes should remember the explicit `return`.

## Consequences

- A rate-limited or gateway-error response is now indistinguishable, from
  the frontend's error-handling code's perspective, from any other
  properly-CORS'd error — it can inspect the real status code
  (`err.message` in `api/client.ts` starts with the actual HTTP status).
- This is the one place nginx does more than blind pass-through for
  cross-cutting concerns. It's scoped narrowly (only nginx's *own*
  generated error responses) — every real backend response still carries
  only that service's own CORS headers, unchanged.
