"""
CLAUDE.md §3 auth-service REST surface:
register, login, refresh, logout, me, profile, jwks, users (search).

`/me` and `/profile` are verified the same way every other FootRealm
service verifies a token — via footrealm_shared.jwt.get_current_user,
which fetches auth-service's own JWKS over HTTP and caches it. Even though
this is auth-service itself, it deliberately dogfoods the shared decentralized
verification path rather than special-casing itself.
"""
import asyncio
import io
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from footrealm_shared.jwt import UserClaims, get_current_user
from minio import Minio
from minio.error import S3Error
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import security
from app.auth.config import settings
from app.auth.db import get_db
from app.auth.keys import build_jwks
from app.auth.models import RefreshToken, User
from app.auth.schemas import (
    LoginRequest,
    ProfileUpdateRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
    UserSearchResult,
)

router = APIRouter(prefix="/auth", tags=["auth"])

# Profile-picture storage — same MinIO instance winprob already uses for
# model artifacts (app/winprob/model_loader.py), just a different bucket.
# The object key is always the user's own id, so a re-upload overwrites the
# previous picture in place rather than accumulating orphaned files.
_ALLOWED_AVATAR_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}
_MAX_AVATAR_BYTES = 3 * 1024 * 1024


def _minio_client() -> Minio:
    return Minio(
        settings.minio_endpoint,
        access_key=settings.minio_root_user,
        secret_key=settings.minio_root_password,
        secure=False,
    )


def _put_avatar_sync(user_id: str, data: bytes, content_type: str) -> None:
    _minio_client().put_object(
        settings.minio_bucket_avatars,
        user_id,
        io.BytesIO(data),
        length=len(data),
        content_type=content_type,
    )


def _get_avatar_sync(user_id: str) -> tuple[bytes, str]:
    client = _minio_client()
    response = client.get_object(settings.minio_bucket_avatars, user_id)
    try:
        data = response.read()
        content_type = response.headers.get("content-type") or "application/octet-stream"
    finally:
        response.close()
        response.release_conn()
    return data, content_type


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest, db: AsyncSession = Depends(get_db)) -> User:
    existing = await db.execute(
        select(User).where((User.email == payload.email) | (User.username == payload.username))
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Email or username already registered")

    user = User(
        email=payload.email,
        username=payload.username,
        hashed_password=security.hash_password(payload.password),
        display_name=payload.display_name,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def _issue_tokens(user: User, db: AsyncSession) -> TokenResponse:
    access_token, expires_in = security.create_access_token(user.id, user.username, user.email)
    raw_refresh, refresh_hash, refresh_expires = security.generate_refresh_token()

    db.add(RefreshToken(user_id=user.id, token_hash=refresh_hash, expires_at=refresh_expires))
    await db.commit()

    return TokenResponse(access_token=access_token, refresh_token=raw_refresh, expires_in=expires_in)


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    result = await db.execute(select(User).where(User.username == payload.username))
    user = result.scalar_one_or_none()
    if user is None or not security.verify_password(payload.password, user.hashed_password):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username or password")

    return await _issue_tokens(user, db)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(payload: RefreshRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    token_hash = security.hash_refresh_token(payload.refresh_token)
    result = await db.execute(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    stored = result.scalar_one_or_none()

    if stored is None or stored.revoked_at is not None or stored.expires_at < datetime.now(timezone.utc):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired refresh token")

    user = await db.get(User, stored.user_id)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User no longer exists")

    # Rotate on use: the presented refresh token is single-use.
    stored.revoked_at = datetime.now(timezone.utc)
    await db.commit()

    return await _issue_tokens(user, db)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(payload: RefreshRequest, db: AsyncSession = Depends(get_db)) -> None:
    token_hash = security.hash_refresh_token(payload.refresh_token)
    result = await db.execute(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    stored = result.scalar_one_or_none()
    if stored is not None and stored.revoked_at is None:
        stored.revoked_at = datetime.now(timezone.utc)
        await db.commit()


@router.get("/me", response_model=UserResponse)
async def me(
    claims: UserClaims = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> User:
    user = await db.get(User, uuid.UUID(claims.sub))
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    return user


@router.patch("/profile", response_model=UserResponse)
async def update_profile(
    payload: ProfileUpdateRequest,
    claims: UserClaims = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    user = await db.get(User, uuid.UUID(claims.sub))
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")

    if payload.display_name is not None:
        user.display_name = payload.display_name
    if payload.avatar_url is not None:
        user.avatar_url = payload.avatar_url

    await db.commit()
    await db.refresh(user)
    return user


@router.post("/profile/avatar", response_model=UserResponse)
async def upload_avatar(
    file: UploadFile = File(...),
    claims: UserClaims = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    if file.content_type not in _ALLOWED_AVATAR_CONTENT_TYPES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Avatar must be a JPEG, PNG, or WebP image")

    data = await file.read()
    if len(data) > _MAX_AVATAR_BYTES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Avatar image must be under 3MB")

    user = await db.get(User, uuid.UUID(claims.sub))
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")

    await asyncio.to_thread(_put_avatar_sync, str(user.id), data, file.content_type)

    user.avatar_url = f"/api/auth/avatars/{user.id}"
    await db.commit()
    await db.refresh(user)
    return user


@router.get("/avatars/{user_id}")
async def get_avatar(user_id: uuid.UUID) -> Response:
    """Public — same visibility as username search (GET /auth/users);
    an avatar isn't security-sensitive, so this deliberately skips auth
    rather than making every <img src> in the app carry a bearer token."""
    try:
        data, content_type = await asyncio.to_thread(_get_avatar_sync, str(user_id))
    except S3Error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No avatar uploaded for this user")
    return Response(content=data, media_type=content_type, headers={"Cache-Control": "no-cache"})


@router.get("/.well-known/jwks.json")
async def jwks() -> dict:
    return build_jwks(security.get_public_key())


@router.get("/users", response_model=list[UserSearchResult])
async def search_users(
    q: str = "",
    claims: UserClaims = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[User]:
    """Username lookup — needed by the frontend's social/chat features
    (CLAUDE.md §10) to find another user to follow, friend-request, or
    start a DM with, since no user directory endpoint previously existed
    anywhere in the system. Requires auth (any signed-in user) so the user
    directory isn't world-readable; still only exposes public profile
    fields, nothing security-sensitive."""
    query = select(User).order_by(User.username).limit(20)
    if q:
        query = query.where(User.username.ilike(f"%{q}%"))
    result = await db.execute(query)
    return list(result.scalars().all())


@router.get("/users/{user_id}", response_model=UserSearchResult)
async def get_user(
    user_id: uuid.UUID,
    claims: UserClaims = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Single-user lookup — lets the frontend resolve a bare user_id (as
    returned by social/club/chat services, which store ids only, never
    profile data — CLAUDE.md §2 database ownership) into a display name."""
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    return user
