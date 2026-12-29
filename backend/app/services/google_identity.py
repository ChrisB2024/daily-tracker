"""Google sign-in uses its own OAuth client and the openid scope."""

from __future__ import annotations

import hmac

from google.auth import exceptions as google_errors
from google.auth.transport.requests import Request
from google.oauth2 import id_token
from google_auth_oauthlib.flow import Flow
from oauthlib.oauth2 import OAuth2Error
from requests import RequestException, Session

from app.config import settings


class InvalidIdentity(Exception):
    """The exchange or identity verification failed."""


class AccountDenied(Exception):
    """Google verified an account outside the configured allowlist."""


def _flow(state: str, verifier: str) -> Flow:
    return Flow.from_client_config(
        {
            "web": {
                "client_id": settings.auth_google_client_id,
                "client_secret": settings.auth_google_client_secret.get_secret_value(),
                "auth_uri": "https://accounts.google.com/o/oauth2/v2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
            }
        },
        scopes=["openid"],
        redirect_uri=f"{settings.auth_public_origin}/api/auth/callback",
        state=state,
        code_verifier=verifier,
        autogenerate_code_verifier=False,
    )


def authorization_url(state: str, verifier: str, nonce: str) -> str:
    flow = _flow(state, verifier)
    with flow.oauth2session:
        # Flow adds the S256 challenge from the configured verifier.
        url, _ = flow.authorization_url(state=state, nonce=nonce, access_type="online")
        return url


class _GoogleRequest(Request):
    def __call__(self, *args, **kwargs):
        kwargs["timeout"] = 10
        return super().__call__(*args, **kwargs)


def verify_callback(code: str, state: str, verifier: str, nonce: str) -> tuple[str, str]:
    flow = _flow(state, verifier)
    try:
        with flow.oauth2session:
            token = flow.fetch_token(code=code, timeout=10)
        with Session() as transport:
            claims = id_token.verify_oauth2_token(
                token["id_token"],
                _GoogleRequest(session=transport),
                audience=settings.auth_google_client_id,
            )
    except (KeyError, ValueError, OAuth2Error, RequestException, google_errors.GoogleAuthError):
        raise InvalidIdentity from None

    received_nonce = claims.get("nonce")
    if not isinstance(received_nonce, str) or not hmac.compare_digest(
        received_nonce.encode(), nonce.encode()
    ):
        raise InvalidIdentity
    issuer, subject = claims.get("iss"), claims.get("sub")
    if issuer != settings.auth_google_issuer or subject != settings.auth_google_subject:
        raise AccountDenied
    return issuer, subject
