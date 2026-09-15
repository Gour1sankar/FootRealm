"""Demo seed data — CLAUDE.md §8 (`infra/seed/`), plan.md Phase 8 "Seed/demo
data for a compelling live demo".

Talks to the gateway over plain REST, the same way any real client would —
no direct DB access, no bypassing per-service business authorization
(CLAUDE.md §2). Safe to re-run: each step tolerates "already exists"
(409/400) responses from a prior run instead of failing.

Usage (from the repo root, with the stack already up):
    python3 infra/seed/seed_demo.py
    python3 infra/seed/seed_demo.py --base-url http://localhost:8080

Creates:
    - 4 demo users (alex, blair, casey, drew), all password "demopass123"
    - alex follows blair and casey; blair sends alex a friend request
    - a "The Twelfth Man" club owned by alex, joined by blair and casey
    - a welcome post in that club

Does NOT touch the KB (run `docker compose run --rm chatbot-kb-ingest`
separately) or the mock match timeline (`POST /ingestion/simulate/start`,
internal-only — see docs/deployment.md).
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.request

DEMO_USERS = [
    {"username": "alex", "email": "alex@footrealm.demo", "display_name": "Alex Rivera"},
    {"username": "blair", "email": "blair@footrealm.demo", "display_name": "Blair Novak"},
    {"username": "casey", "email": "casey@footrealm.demo", "display_name": "Casey Kim"},
    {"username": "drew", "email": "drew@footrealm.demo", "display_name": "Drew Souza"},
]
DEMO_PASSWORD = "demopass123"
# Deliberately not tied to "Riverside FC" — that name belongs to
# ingestion's mock_provider.py timeline, and reusing it for a demo club
# would reintroduce exactly the fake-data confusion already flagged once
# this session (a "live match" for a team that only exists in test fixtures).
CLUB_NAME = "The Twelfth Man"


def request(base_url: str, method: str, path: str, body: dict | None = None, token: str | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(f"{base_url}{path}", method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    data = json.dumps(body).encode() if body is not None else None
    try:
        with urllib.request.urlopen(req, data=data) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, {"raw": raw.decode(errors="replace")}


def register_and_login(base_url: str, user: dict) -> tuple[str, str]:
    status, _ = request(
        base_url,
        "POST",
        "/api/auth/register",
        {**user, "password": DEMO_PASSWORD},
    )
    if status not in (201, 409):
        print(f"  ! unexpected register status for {user['username']}: {status}")

    status, tokens = request(
        base_url, "POST", "/api/auth/login", {"username": user["username"], "password": DEMO_PASSWORD}
    )
    if status != 200:
        raise RuntimeError(f"Could not log in demo user {user['username']}: {status} {tokens}")

    status, me = request(base_url, "GET", "/api/auth/me", token=tokens["access_token"])
    return tokens["access_token"], me["id"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://localhost:8080")
    args = parser.parse_args()
    base_url = args.base_url

    print(f"Seeding demo data against {base_url} ...")

    accounts: dict[str, tuple[str, str]] = {}
    for index, user in enumerate(DEMO_USERS):
        if index > 0:
            # gateway/nginx/conf.d/ratelimit.conf's auth_login zone is
            # deliberately strict (5r/m) to blunt credential stuffing —
            # register+login for several accounts back-to-back is exactly
            # the burst it's meant to catch, so pace this like a real
            # operator would rather than weakening that limit for a
            # one-time seed script.
            time.sleep(25)
        token, user_id = register_and_login(base_url, user)
        accounts[user["username"]] = (token, user_id)
        print(f"  user ready: {user['username']} ({user_id})")

    alex_token, alex_id = accounts["alex"]
    blair_token, blair_id = accounts["blair"]
    casey_token, casey_id = accounts["casey"]

    for target_id, label in [(blair_id, "blair"), (casey_id, "casey")]:
        status, _ = request(base_url, "POST", f"/api/social/follow/{target_id}", token=alex_token)
        if status not in (201, 409):
            print(f"  ! unexpected follow status for alex -> {label}: {status}")
    print("  alex follows blair and casey")

    status, req_resp = request(
        base_url, "POST", "/api/social/friend-requests", {"addressee_id": alex_id}, token=blair_token
    )
    if status == 201:
        print("  blair sent alex a friend request (pending — accept it in the UI, or via the API, to demo the flow)")
    elif status == 409:
        print("  blair's friend request to alex already exists")
    else:
        print(f"  ! unexpected friend-request status: {status} {req_resp}")

    status, club = request(
        base_url,
        "POST",
        "/api/clubs",
        {"name": CLUB_NAME, "description": "For supporters who talk tactics, not just scorelines."},
        token=alex_token,
    )
    if status == 201:
        club_id = club["id"]
        print(f"  club created: {CLUB_NAME} ({club_id})")
    else:
        status, clubs = request(base_url, "GET", "/api/clubs", token=alex_token)
        existing = next((c for c in clubs if c["name"] == CLUB_NAME), None)
        if existing is None:
            raise RuntimeError(f"Could not create or find demo club: {status} {club}")
        club_id = existing["id"]
        print(f"  club already exists: {CLUB_NAME} ({club_id})")

    for token, label in [(blair_token, "blair"), (casey_token, "casey")]:
        status, _ = request(base_url, "POST", f"/api/clubs/{club_id}/join", token=token)
        if status not in (201, 409):
            print(f"  ! unexpected join status for {label}: {status}")
    print("  blair and casey joined the club")

    status, _ = request(
        base_url,
        "POST",
        f"/api/clubs/{club_id}/posts",
        {"content": "Welcome! Drop your predictions, post-match takes, and matchday plans here."},
        token=alex_token,
    )
    if status == 201:
        print("  welcome post created")

    print("\nDone. Demo login: username 'alex' (or blair/casey/drew), password 'demopass123'.")
    print("Next: docker compose run --rm chatbot-kb-ingest   (populates the chatbot's knowledge base)")
    print("      docker compose exec ingestion-service curl -X POST http://localhost:8000/ingestion/simulate/start")


if __name__ == "__main__":
    main()
