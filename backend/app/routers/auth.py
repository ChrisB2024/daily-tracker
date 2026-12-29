from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.routing import APIRoute
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth_dependencies import authorize_request, cookie_name, require_origin, require_session
from app.config import settings
from app.db.session import AsyncSessionLocal, get_session
from app.schemas.auth import LoginRequest, LoginResponse, SessionRead
from app.services import auth, google_identity

class PublicAuthRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()
        operation = self.name

        async def rate_limited(request: Request) -> Response:
            # Share one budget per operation across direct traffic and every proxy.
            async with AsyncSessionLocal() as db:
                retry_after = await auth.claim_auth_request(db, operation)
            if retry_after is not None:
                raise HTTPException(
                    429, "Too many authentication requests",
                    headers={"Retry-After": str(retry_after)},
                )
            return await handler(request)

        return rate_limited


router = APIRouter(prefix="/auth", tags=["auth"])
public_router = APIRouter(route_class=PublicAuthRoute)
Database = Annotated[AsyncSession, Depends(get_session)]
SessionToken = Annotated[str, Depends(require_session)]
RETURN_PATHS = {"today": "/", "week_graph": "/?view=week-graph"}


def _set_cookie(response: Response, purpose: str, value: str, seconds: int) -> None:
    response.set_cookie(
        cookie_name(purpose),
        value,
        max_age=seconds,
        httponly=True,
        secure=settings.auth_cookie_mode == "secure",
        samesite="lax",
        path="/",
    )


def _clear_cookie(response: Response, purpose: str) -> None:
    _set_cookie(response, purpose, "", 0)


def _attempt_cookie(state: str) -> str:
    return f"attempt-{auth.digest(state)[:32]}"


def _redirect(
    path: str, error: str | None = None, *, consumed_cookie: str | None = None
) -> RedirectResponse:
    if path not in RETURN_PATHS.values():
        path = "/"
    if error:
        path += ("&" if "?" in path else "?") + f"auth_error={error}"
    response = RedirectResponse(f"{settings.auth_public_origin}{path}", status_code=303)
    if consumed_cookie is not None:
        _clear_cookie(response, consumed_cookie)
    return response


@public_router.post("/login", dependencies=[Depends(require_origin)], response_model=LoginResponse)
async def login(payload: LoginRequest, response: Response, db: Database) -> LoginResponse:
    if not settings.auth_configured:
        raise HTTPException(503, "Sign-in is unavailable")
    state, verifier, nonce = await auth.start_attempt(db, RETURN_PATHS[payload.destination])
    url = google_identity.authorization_url(state, verifier, nonce)
    _set_cookie(response, _attempt_cookie(state), verifier, auth.OAUTH_SECONDS)
    return LoginResponse(authorization_url=url)


@public_router.get("/callback", response_class=RedirectResponse)
async def callback(request: Request, db: Database) -> RedirectResponse:
    states = request.query_params.getlist("state")
    codes = request.query_params.getlist("code")
    errors = request.query_params.getlist("error")
    has_code = len(codes) == 1 and 0 < len(codes[0]) <= 4096 and not errors
    has_error = len(errors) == 1 and bool(errors[0]) and not codes
    if len(states) != 1 or len(states[0]) != 43 or not (has_code or has_error):
        return _redirect("/", "invalid_request")

    state = states[0]
    purpose = _attempt_cookie(state)
    verifier = request.cookies.get(cookie_name(purpose), "")
    if len(verifier) != 43:
        return _redirect("/", "invalid_request")
    attempt = await auth.consume_attempt(db, state, verifier)
    if attempt is None:
        return _redirect("/", "invalid_request")

    if not settings.auth_configured or has_error:
        return _redirect(attempt.return_path, "sign_in_failed", consumed_cookie=purpose)
    try:
        issuer, subject = await asyncio.to_thread(
            google_identity.verify_callback, codes[0], state, verifier, attempt.nonce
        )
    except google_identity.InvalidIdentity:
        return _redirect(attempt.return_path, "sign_in_failed", consumed_cookie=purpose)
    except google_identity.AccountDenied:
        return _redirect(attempt.return_path, "account_denied", consumed_cookie=purpose)

    token = await auth.create_session(
        db, issuer, subject, request.cookies.get(cookie_name("session"))
    )
    response = _redirect(attempt.return_path, consumed_cookie=purpose)
    _set_cookie(response, "session", token, settings.auth_session_seconds)
    return response


@router.get("/session", response_model=SessionRead, dependencies=[Depends(authorize_request)])
async def read_session(token: SessionToken) -> SessionRead:
    return SessionRead(csrf_token=auth.csrf_token(token))


@router.post("/logout", status_code=204, dependencies=[Depends(authorize_request)])
async def logout(response: Response, token: SessionToken, db: Database) -> None:
    await auth.revoke_session(db, token)
    _clear_cookie(response, "session")


router.include_router(public_router)
