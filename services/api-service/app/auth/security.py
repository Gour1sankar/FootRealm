"""Password hashing and JWT issuance — CLAUDE.md §2 "Authentication"."""
from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from passlib.context import CryptContext

from app.auth.config import settings
from app.auth.keys import load_or_generate_keys

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

_private_key: rsa.RSAPrivateKey | None = None
_public_key: rsa.RSAPublicKey | None = None


def init_keys() -> None:
    global _private_key, _public_key
    _private_key, _public_key = load_or_generate_keys()


def get_public_key() -> rsa.RSAPublicKey:
    if _public_key is None:
        raise RuntimeError("Signing key not initialized — init_keys() must run at startup")
    return _public_key


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return pwd_context.verify(password, hashed)


def create_access_token(
    user_id: uuid.UUID, username: str, email: str, roles: list[str] | None = None
) -> tuple[str, int]:
    if _private_key is None:
        raise RuntimeError("Signing key not initialized — init_keys() must run at startup")

    now = datetime.now(timezone.utc)
    ttl = timedelta(minutes=settings.access_token_ttl_minutes)
    payload = {
        "sub": str(user_id),
        "username": username,
        "email": email,
        "roles": roles or [],
        "iat": now,
        "exp": now + ttl,
        "iss": settings.jwt_issuer,
    }
    token = jwt.encode(payload, _private_key, algorithm="RS256", headers={"kid": settings.jwt_kid})
    return token, int(ttl.total_seconds())


def generate_refresh_token() -> tuple[str, str, datetime]:
    """Returns (raw_token_for_client, sha256_hash_to_store, expires_at)."""
    raw = secrets.token_urlsafe(48)
    token_hash = hash_refresh_token(raw)
    expires_at = datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_ttl_days)
    return raw, token_hash, expires_at


def hash_refresh_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()
