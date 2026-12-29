from __future__ import annotations

import hashlib
import secrets
from math import ceil
from datetime import UTC, datetime, timedelta

from sqlalchemy import case, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.auth import AuthRateWindow, AuthSession, OAuthAttempt

OAUTH_SECONDS = 600
RATE_WINDOW = timedelta(minutes=1)
AUTH_RATE_LIMITS = {"login": 6, "callback": 30}
PRUNE_BATCH_SIZE = 500


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def csrf_token(session_token: str) -> str:
    return digest(f"csrf:{session_token}")


async def start_attempt(db: AsyncSession, return_path: str) -> tuple[str, str, str]:
    state, verifier, nonce = (secrets.token_urlsafe(32) for _ in range(3))
    db.add(
        OAuthAttempt(
            state_hash=digest(state),
            browser_hash=digest(verifier),
            nonce=nonce,
            return_path=return_path,
            expires_at=datetime.now(UTC) + timedelta(seconds=OAUTH_SECONDS),
        )
    )
    await db.commit()
    return state, verifier, nonce


async def consume_attempt(db: AsyncSession, state: str, verifier: str) -> OAuthAttempt | None:
    attempt = await db.scalar(
        delete(OAuthAttempt)
        .where(
            OAuthAttempt.state_hash == digest(state),
            OAuthAttempt.browser_hash == digest(verifier),
            OAuthAttempt.expires_at > datetime.now(UTC),
        )
        .returning(OAuthAttempt)
    )
    await db.commit()
    return attempt


async def create_session(
    db: AsyncSession, issuer: str, subject: str, previous_token: str | None = None
) -> str:
    now = datetime.now(UTC)
    if previous_token:
        await db.execute(delete(AuthSession).where(AuthSession.token_hash == digest(previous_token)))
    token = secrets.token_urlsafe(32)
    db.add(
        AuthSession(
            token_hash=digest(token),
            issuer=issuer,
            subject=subject,
            expires_at=now + timedelta(seconds=settings.auth_session_seconds),
        )
    )
    await db.commit()
    return token


async def revoke_session(db: AsyncSession, token: str) -> None:
    await db.execute(delete(AuthSession).where(AuthSession.token_hash == digest(token)))
    await db.commit()


async def claim_auth_request(db: AsyncSession, operation: str) -> int | None:
    """Consume capacity, or return the seconds until this operation can retry."""
    limit = AUTH_RATE_LIMITS[operation]
    now = func.statement_timestamp()
    expired = AuthRateWindow.expires_at <= now
    statement = (
        insert(AuthRateWindow)
        .values(operation=operation, hits=1, expires_at=now + RATE_WINDOW)
        .on_conflict_do_update(
            index_elements=[AuthRateWindow.operation],
            set_={
                "hits": case((expired, 1), else_=AuthRateWindow.hits + 1),
                "expires_at": case((expired, now + RATE_WINDOW), else_=AuthRateWindow.expires_at),
            },
            where=or_(expired, AuthRateWindow.hits < limit),
        )
        .returning(AuthRateWindow.hits)
    )
    retry_after = None
    if await db.scalar(statement) is None:
        remaining = await db.scalar(
            select(AuthRateWindow.expires_at - func.statement_timestamp()).where(
                AuthRateWindow.operation == operation
            )
        )
        retry_after = max(1, ceil(remaining.total_seconds()))
    await db.commit()
    return retry_after


async def prune_expired_auth(db: AsyncSession) -> None:
    """Remove one batch per table. Active rows do not participate."""
    for model, key in ((OAuthAttempt, OAuthAttempt.state_hash), (AuthSession, AuthSession.token_hash)):
        expired_keys = (
            select(key)
            .where(model.expires_at <= func.statement_timestamp())
            .order_by(model.expires_at, key)
            .limit(PRUNE_BATCH_SIZE)
            .with_for_update(skip_locked=True)
        )
        await db.execute(delete(model).where(key.in_(expired_keys)))
    await db.commit()
