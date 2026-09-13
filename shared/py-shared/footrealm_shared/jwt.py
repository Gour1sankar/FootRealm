"""
Decentralized JWT verification — CLAUDE.md §2 "Auth model".

auth-service signs tokens with its RS256 private key and never shares it.
Every other service imports this module to fetch+cache auth-service's public
key (via JWKS) and verify tokens locally, with zero synchronous calls back
to auth-service per request.
"""
from __future__ import annotations

import time
from typing import Any

import httpx
import jwt
from fastapi import HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict

_bearer_scheme = HTTPBearer(auto_error=False)


class JWTSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="", extra="ignore")

    jwks_url: str
    jwks_cache_ttl_seconds: int = 600
    jwt_issuer: str = "footrealm-auth-service"
    jwt_algorithm: str = "RS256"


class UserClaims(BaseModel):
    sub: str
    username: str
    email: str
    roles: list[str] = []


class JWKSCache:
    """Fetches and caches auth-service's public JWKS so verification never
    needs a per-request round trip. A cache miss (unknown kid) triggers one
    refresh, to pick up key rotation without a restart."""

    def __init__(self, settings: JWTSettings) -> None:
        self._settings = settings
        self._keys: dict[str, Any] = {}
        self._fetched_at: float = 0.0

    def _is_stale(self) -> bool:
        return (time.monotonic() - self._fetched_at) > self._settings.jwks_cache_ttl_seconds

    async def _refresh(self) -> None:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(self._settings.jwks_url)
            resp.raise_for_status()
            jwks = resp.json()

        keys: dict[str, Any] = {}
        for jwk in jwks.get("keys", []):
            kid = jwk.get("kid")
            if not kid:
                continue
            keys[kid] = jwt.algorithms.RSAAlgorithm.from_jwk(jwk)

        self._keys = keys
        self._fetched_at = time.monotonic()

    async def get_key(self, kid: str) -> Any | None:
        if self._is_stale() or kid not in self._keys:
            await self._refresh()
        return self._keys.get(kid)


_settings: JWTSettings | None = None
_cache: JWKSCache | None = None


def _get_cache() -> JWKSCache:
    global _settings, _cache
    if _cache is None:
        _settings = JWTSettings()
        _cache = JWKSCache(_settings)
    return _cache


async def verify_token(token: str) -> UserClaims:
    cache = _get_cache()
    assert _settings is not None

    try:
        header = jwt.get_unverified_header(token)
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token header") from exc

    kid = header.get("kid")
    if not kid:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token missing key id")

    key = await cache.get_key(kid)
    if key is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown signing key")

    try:
        claims = jwt.decode(
            token,
            key=key,
            algorithms=[_settings.jwt_algorithm],
            issuer=_settings.jwt_issuer,
            options={"require": ["exp", "sub"]},
        )
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"Invalid token: {exc}") from exc

    return UserClaims(
        sub=claims["sub"],
        username=claims.get("username", ""),
        email=claims.get("email", ""),
        roles=claims.get("roles", []),
    )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Security(_bearer_scheme),
) -> UserClaims:
    """FastAPI dependency every service imports for authenticated routes.
    Proves *who* the caller is (authentication). Whether they may perform
    the specific action is a per-service business-logic check the route
    handler makes itself — see CLAUDE.md §2 "per-service business
    authorization" (e.g. chat-service checking room membership)."""
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token")
    return await verify_token(credentials.credentials)
