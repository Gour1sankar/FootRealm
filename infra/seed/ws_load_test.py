"""WebSocket load test — plan.md Phase 8 "WebSocket load testing (match/
chat/notification sockets under concurrent connections)".

Opens N concurrent WebSocket connections to /ws/notifications (any
authenticated user's WS endpoint works for this; notifications is the
simplest one — no room/match_id to set up first) through the gateway, and
reports how many connected successfully vs. were rejected. This exercises
CLAUDE.md §5's per-IP `limit_conn ws_per_ip 20` cap directly — a real
finding either way: either the cap holds (rejections start exactly at 20)
or it doesn't (a bug worth knowing about before a demo).

Usage:
    pip install websockets   # not already a project dependency — dev tool only
    python3 infra/seed/ws_load_test.py --connections 40

Requires one real access token (grabbed via a normal login) — every
connection reuses it, which is fine for a connection-count stress test
(CLAUDE.md's rate limits are per-IP, not per-token, for WS).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import time
import urllib.request

import websockets


def http_post(base_url: str, path: str, body: dict) -> dict:
    req = urllib.request.Request(f"{base_url}{path}", method="POST")
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, data=json.dumps(body).encode()) as resp:
        return json.loads(resp.read())


async def one_connection(ws_url: str, index: int, results: dict, hold_seconds: float) -> None:
    try:
        async with websockets.connect(ws_url, open_timeout=10) as ws:
            results["connected"] += 1
            try:
                await asyncio.wait_for(ws.recv(), timeout=hold_seconds)
            except asyncio.TimeoutError:
                pass  # no message is fine — we're testing the connection itself
    except Exception as exc:
        results["rejected"] += 1
        results.setdefault("errors", []).append(f"#{index}: {type(exc).__name__}: {exc}")


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://localhost:8080")
    parser.add_argument("--connections", type=int, default=40)
    parser.add_argument("--hold-seconds", type=float, default=5.0)
    parser.add_argument("--username", default="alex")
    parser.add_argument("--password", default="demopass123")
    args = parser.parse_args()

    ws_base = args.base_url.replace("http", "ws", 1)

    print(f"Logging in as {args.username} ...")
    tokens = http_post(args.base_url, "/api/auth/login", {"username": args.username, "password": args.password})
    token = tokens["access_token"]

    ws_url = f"{ws_base}/ws/notifications?token={token}"
    results = {"connected": 0, "rejected": 0}

    print(f"Opening {args.connections} concurrent connections to /ws/notifications ...")
    start = time.monotonic()
    await asyncio.gather(
        *[one_connection(ws_url, i, results, args.hold_seconds) for i in range(args.connections)]
    )
    elapsed = time.monotonic() - start

    print(f"\nDone in {elapsed:.1f}s")
    print(f"Connected: {results['connected']} / {args.connections}")
    print(f"Rejected:  {results['rejected']} / {args.connections}")
    if results.get("errors"):
        print("\nSample rejection reasons:")
        for line in results["errors"][:5]:
            print(f"  {line}")

    expected_cap = 20  # gateway/nginx/conf.d/ratelimit.conf: limit_conn_zone ws_per_ip
    if args.connections > expected_cap:
        print(
            f"\nCLAUDE.md §5 configures a per-IP cap of {expected_cap} concurrent WS "
            f"connections — since {args.connections} were attempted from one IP, seeing "
            f"~{expected_cap} connected and the rest rejected is expected, not a bug."
        )


if __name__ == "__main__":
    asyncio.run(main())
