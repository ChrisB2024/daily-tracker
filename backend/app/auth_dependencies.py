from __future__ import annotations

import hmac
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.session import get_session
from app.models.auth import AuthSession
from app.services.auth import csrf_token, digest

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def cookie_name(purpose: str) -> str:
    prefix = "__Host-" if settings.auth_cookie_mode == "secure" else ""
    return f"{prefix}tracker-{purpose}"


def require_origin(request: Request) -> None:
    if request.headers.getlist("origin") != [settings.auth_public_origin]:
        raise HTTPException(403, "Request origin denied")


async def require_session(
    request: Request, db: Annotated[AsyncSession, Depends(get_session)]
) -> str:
    token = request.cookies.get(cookie_name("session"))
    if not token or len(token) != 43:
        raise HTTPException(401, "Sign in required")
    record = await db.get(AuthSession, digest(token))
    if record is None or record.expires_at <= datetime.now(UTC):
        raise HTTPException(401, "Sign in required")
    if not settings.auth_configured or (record.issuer, record.subject) != (
        settings.auth_google_issuer,
        settings.auth_google_subject,
    ):
        raise HTTPException(403, "Account denied")
    return token


async def authorize_request(
    request: Request, token: Annotated[str, Depends(require_session)]
) -> None:
    origins = request.headers.getlist("origin")
    if request.method not in SAFE_METHODS or origins:
        require_origin(request)

    if request.method not in SAFE_METHODS:
        await require_csrf(request, token)


async def require_csrf(
    request: Request, token: Annotated[str, Depends(require_session)]
) -> None:
    values = request.headers.getlist("x-csrf-token")
    if len(values) != 1 or not hmac.compare_digest(values[0].encode(), csrf_token(token).encode()):
        raise HTTPException(403, "CSRF validation failed")
