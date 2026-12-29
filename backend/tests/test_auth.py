from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import select, update

from app.auth_dependencies import cookie_name
from app.config import settings
from app.models.auth import AuthRateWindow, AuthSession, OAuthAttempt
from app.routers.auth import _attempt_cookie
from app.services import auth, google_identity

ORIGIN = {"Origin": "https://test"}


@pytest.fixture
def google(monkeypatch):
    class Provider:
        claims = {}
        exchanges = 0

    provider = Provider()

    def fetch_token(flow, *, code, timeout):
        assert code == "test-code"
        assert timeout == 10
        assert len(flow.code_verifier) == 43
        provider.exchanges += 1
        return {"id_token": "provider-token"}

    def verify(token, request, *, audience):
        assert token == "provider-token"
        assert audience == settings.auth_google_client_id
        if isinstance(provider.claims, Exception):
            raise provider.claims
        return provider.claims

    monkeypatch.setattr(google_identity.Flow, "fetch_token", fetch_token)
    monkeypatch.setattr(google_identity.id_token, "verify_oauth2_token", verify)
    return provider


async def start(client, google):
    response = await client.post("/auth/login", headers=ORIGIN, json={"destination": "week_graph"})
    assert response.status_code == 200
    assert "HttpOnly" in response.headers["set-cookie"]
    assert "Secure" in response.headers["set-cookie"]
    query = parse_qs(urlsplit(response.json()["authorization_url"]).query)
    assert query["scope"] == ["openid"]
    assert query["code_challenge_method"] == ["S256"]
    assert query["redirect_uri"] == ["https://test/api/auth/callback"]
    google.claims = {
        "iss": settings.auth_google_issuer,
        "sub": settings.auth_google_subject,
        "nonce": query["nonce"][0],
    }
    return {"state": query["state"][0], "code": "test-code"}


@pytest.mark.parametrize("bad_state", [None, "x" * 43])
async def test_state_must_match(anonymous_client, google, bad_state):
    query = await start(anonymous_client, google)
    cookie = cookie_name(_attempt_cookie(query.pop("state")))
    if bad_state:
        query["state"] = bad_state
    response = await anonymous_client.get("/auth/callback", params=query)
    assert response.headers["location"].endswith("auth_error=invalid_request")
    assert "set-cookie" not in response.headers
    assert anonymous_client.cookies.get(cookie)
    assert google.exchanges == 0


@pytest.mark.parametrize("problem", ["nonce", "expired_token", "invalid_token", "account", "issuer"])
async def test_callback_denials_are_generic_and_one_time(anonymous_client, google, problem):
    query = await start(anonymous_client, google)
    verifier = anonymous_client.cookies.get(cookie_name(_attempt_cookie(query["state"])))
    if problem == "nonce":
        google.claims["nonce"] = "invalid"
    elif problem in {"expired_token", "invalid_token"}:
        google.claims = ValueError(problem)
    elif problem == "issuer":
        google.claims["iss"] = "accounts.google.com"
    else:
        google.claims["sub"] = "another-account"
    response = await anonymous_client.get("/auth/callback", params=query)
    error = "account_denied" if problem in {"account", "issuer"} else "sign_in_failed"
    assert response.headers["location"] == f"https://test/?view=week-graph&auth_error={error}"
    assert (await anonymous_client.get("/auth/session")).status_code == 401
    response = await anonymous_client.get(
        "/auth/callback", params=query, headers={"Cookie": f"{cookie_name(_attempt_cookie(query['state']))}={verifier}"}
    )
    assert response.headers["location"].endswith("auth_error=invalid_request")
    assert google.exchanges == 1
    assert "set-cookie" not in response.headers


async def test_attempt_requires_browser_cookie(anonymous_client, google):
    query = await start(anonymous_client, google)
    anonymous_client.cookies.clear()
    response = await anonymous_client.get("/auth/callback", params=query)
    assert response.headers["location"].endswith("auth_error=invalid_request")
    assert google.exchanges == 0


async def test_attempt_expires(anonymous_client, google, session):
    query = await start(anonymous_client, google)
    await session.execute(update(OAuthAttempt).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    await session.commit()
    new_query = await start(anonymous_client, google)
    new_cookie = cookie_name(_attempt_cookie(new_query["state"]))
    response = await anonymous_client.get("/auth/callback", params=query)
    assert response.headers["location"].endswith("auth_error=invalid_request")
    assert "set-cookie" not in response.headers
    assert anonymous_client.cookies.get(new_cookie)
    assert google.exchanges == 0
    response = await anonymous_client.get("/auth/callback", params=new_query)
    assert response.headers["location"] == "https://test/?view=week-graph"


@pytest.mark.parametrize("problem", ["missing_code", "duplicate_code", "mixed_response", "wrong_cookie"])
async def test_invalid_callback_preserves_attempt(anonymous_client, google, problem):
    query = await start(anonymous_client, google)
    cookie = cookie_name(_attempt_cookie(query["state"]))
    invalid_query = dict(query)
    headers = {}
    if problem == "missing_code":
        invalid_query.pop("code")
    elif problem == "duplicate_code":
        invalid_query["code"] = [query["code"], query["code"]]
    elif problem == "mixed_response":
        invalid_query["error"] = "access_denied"
    else:
        headers["Cookie"] = f"{cookie}={'x' * 43}"
    response = await anonymous_client.get("/auth/callback", params=invalid_query, headers=headers)
    assert response.headers["location"].endswith("auth_error=invalid_request")
    assert "set-cookie" not in response.headers
    assert anonymous_client.cookies.get(cookie)
    assert google.exchanges == 0
    response = await anonymous_client.get("/auth/callback", params=query)
    assert response.headers["location"] == "https://test/?view=week-graph"


async def test_delayed_callback_can_only_clear_its_own_cookie(anonymous_client, google, monkeypatch):
    import asyncio
    from threading import Event

    old_query = await start(anonymous_client, google)
    old_cookie = cookie_name(_attempt_cookie(old_query["state"]))
    old_nonce = google.claims["nonce"]
    exchange_started = Event()
    finish_exchange = Event()
    verify = google_identity.verify_callback

    def delayed_verify(code, state, verifier, nonce):
        if nonce == old_nonce:
            exchange_started.set()
            assert finish_exchange.wait(timeout=5)
            raise google_identity.AccountDenied
        return verify(code, state, verifier, nonce)

    monkeypatch.setattr(google_identity, "verify_callback", delayed_verify)
    old_callback = asyncio.create_task(anonymous_client.get("/auth/callback", params=old_query))
    try:
        assert await asyncio.to_thread(exchange_started.wait, 5)
        new_query = await start(anonymous_client, google)
        new_cookie = cookie_name(_attempt_cookie(new_query["state"]))
        assert new_cookie != old_cookie
    finally:
        finish_exchange.set()
        old_response = await old_callback
    assert old_response.headers["location"].endswith("auth_error=account_denied")
    assert old_response.headers["set-cookie"].startswith(f"{old_cookie}=")
    assert anonymous_client.cookies.get(old_cookie) is None
    assert anonymous_client.cookies.get(new_cookie)
    replay = await anonymous_client.get("/auth/callback", params=old_query)
    assert replay.headers["location"].endswith("auth_error=invalid_request")
    assert "set-cookie" not in replay.headers
    new_response = await anonymous_client.get("/auth/callback", params=new_query)
    assert new_response.headers["location"] == "https://test/?view=week-graph"


async def test_login_rotates_session_and_logout_revokes_it(anonymous_client, google):
    query = await start(anonymous_client, google)
    response = await anonymous_client.get("/auth/callback", params=query)
    assert response.headers["location"] == "https://test/?view=week-graph"
    assert "private, no-store" == response.headers["cache-control"]
    first = anonymous_client.cookies.get(cookie_name("session"))
    query = await start(anonymous_client, google)
    await anonymous_client.get("/auth/callback", params=query)
    second = anonymous_client.cookies.get(cookie_name("session"))
    assert first and second and first != second
    response = await anonymous_client.get(
        "/auth/session", headers={"Cookie": f"{cookie_name('session')}={first}"}
    )
    assert response.status_code == 401
    session_info = await anonymous_client.get("/auth/session")
    assert session_info.status_code == 200
    assert set(session_info.json()) == {"csrf_token"}
    response = await anonymous_client.post(
        "/auth/logout", headers={**ORIGIN, "X-CSRF-Token": session_info.json()["csrf_token"]}
    )
    assert response.status_code == 204
    assert "Max-Age=0" in response.headers["set-cookie"]
    response = await anonymous_client.get(
        "/goals", headers={"Cookie": f"{cookie_name('session')}={second}"}
    )
    assert response.status_code == 401


@pytest.mark.parametrize(
    "path",
    ["/goals", "/reps", "/tasks", "/history", "/summary", "/push/config", "/debrief"],
)
async def test_direct_access_is_protected(anonymous_client, path):
    response = await anonymous_client.get(
        f"https://railway.example{path}",
        headers={"X-Forwarded-Host": "test", "X-Forwarded-Proto": "https"},
    )
    assert response.status_code == 401
    assert response.headers["cache-control"] == "private, no-store"


async def test_expired_or_invalid_session(client, session):
    assert (await client.get("/goals")).status_code == 200
    await session.execute(update(AuthSession).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    await session.commit()
    assert (await client.get("/goals")).status_code == 401
    assert (
        await client.get("/goals", headers={"Cookie": f"{cookie_name('session')}={'x' * 43}"})
    ).status_code == 401


async def test_reconfigured_account_is_denied(client, monkeypatch):
    monkeypatch.setattr(settings, "auth_google_subject", "new-owner")
    assert (await client.get("/goals")).status_code == 403


async def test_mutations_require_origin_and_csrf(client):
    csrf = client.headers.pop("X-CSRF-Token")
    payload = {"title": "Phase 0"}
    assert (await client.post("/goals", json=payload)).status_code == 403
    client.headers["X-CSRF-Token"] = "wrong"
    assert (await client.post("/goals", json=payload)).status_code == 403
    client.headers["X-CSRF-Token"] = csrf
    assert (await client.post("/goals", json=payload, headers={"Origin": "https://other"})).status_code == 403
    client.headers.pop("Origin")
    assert (await client.post("/goals", json=payload)).status_code == 403
    assert (await client.post("/goals", json=payload, headers=ORIGIN)).status_code == 201
    assert (await client.get("/history")).status_code == 200
    assert (await client.get("/summary/analytics")).status_code == 200
    client.headers.pop("X-CSRF-Token")
    assert (await client.get("/debrief")).status_code == 403


async def test_public_health_and_login_origin(anonymous_client):
    assert (await anonymous_client.get("/healthz")).json() == {"status": "ok"}
    assert (await anonymous_client.get("/docs")).status_code == 404
    assert (await anonymous_client.post("/auth/login", json={})).status_code == 403
    response = await anonymous_client.post(
        "/auth/login", headers=ORIGIN, json={"destination": "https://other"}
    )
    assert response.status_code == 422


async def test_simultaneous_callbacks_consume_attempt_once(anonymous_client, google):
    import asyncio

    query = await start(anonymous_client, google)
    verifier = anonymous_client.cookies.get(cookie_name(_attempt_cookie(query["state"])))
    headers = {"Cookie": f"{cookie_name(_attempt_cookie(query['state']))}={verifier}"}
    responses = await asyncio.gather(
        anonymous_client.get("/auth/callback", params=query, headers=headers),
        anonymous_client.get("/auth/callback", params=query, headers=headers),
    )
    assert {response.headers["location"] for response in responses} == {
        "https://test/?view=week-graph",
        "https://test/?auth_error=invalid_request",
    }
    assert google.exchanges == 1


@pytest.mark.parametrize("failure", [None, "signature", "expired", "audience"])
def test_google_signatures_and_required_claims(monkeypatch, failure):
    import json
    from types import SimpleNamespace

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from google.auth import crypt, jwt

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    signing_key = (
        rsa.generate_private_key(public_exponent=65537, key_size=2048)
        if failure == "signature"
        else key
    )
    public_pem = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    now = int(datetime.now(UTC).timestamp())
    token = jwt.encode(
        crypt.RSASigner(signing_key, "test-key"),
        {
            "iss": settings.auth_google_issuer,
            "sub": settings.auth_google_subject,
            "aud": "wrong-audience" if failure == "audience" else settings.auth_google_client_id,
            "iat": now - 600,
            "exp": now - 60 if failure == "expired" else now + 60,
            "nonce": "expected-nonce",
        },
    ).decode()
    monkeypatch.setattr(
        google_identity.Flow, "fetch_token", lambda self, **kwargs: {"id_token": token}
    )
    monkeypatch.setattr(
        google_identity._GoogleRequest,
        "__call__",
        lambda *args, **kwargs: SimpleNamespace(
            status=200, data=json.dumps({"test-key": public_pem.decode()}).encode()
        ),
    )
    arguments = ("test-code", "test-state", "x" * 43, "expected-nonce")
    if failure:
        with pytest.raises(google_identity.InvalidIdentity):
            google_identity.verify_callback(*arguments)
    else:
        assert google_identity.verify_callback(*arguments) == (
            settings.auth_google_issuer, settings.auth_google_subject
        )


async def test_authenticated_calendar_sync_and_completion(client, monkeypatch):
    from app.routers import tasks

    now = datetime.now(settings.tz)
    start_time = now.replace(hour=8, minute=0, second=0, microsecond=0)
    end_time = start_time + timedelta(minutes=30)

    class Calendar:
        def __init__(self, *args):
            pass

        async def list_events(self, start, end):
            return [{
                "id": "phase-zero-event",
                "summary": "[Backend] Verify Calendar sync",
                "start": {"dateTime": start_time.isoformat()},
                "end": {"dateTime": end_time.isoformat()},
            }]

        async def patch_color(self, *args, **kwargs):
            return True

    monkeypatch.setattr(tasks, "GoogleCalendarClient", Calendar)
    monkeypatch.setattr(settings, "google_client_id", "test")
    monkeypatch.setattr(settings, "google_client_secret", "test")
    monkeypatch.setattr(settings, "google_refresh_token", "test")
    assert (await client.post("/goals", json={"title": "Backend"})).status_code == 201
    day = now.date().isoformat()
    response = await client.post(f"/tasks/sync?date={day}")
    assert response.status_code == 200
    response = await client.get(f"/tasks?date={day}")
    task, = response.json()
    response = await client.post(f"/tasks/{task['id']}/complete")
    assert response.status_code == 200
    assert response.json()["status"] == "completed"


async def test_unexpected_exchange_errors_do_not_expose_provider_data(
    anonymous_client, google, monkeypatch, caplog
):
    def fail(*args, **kwargs):
        raise RuntimeError("private provider error")

    query = await start(anonymous_client, google)
    monkeypatch.setattr(google_identity.Flow, "fetch_token", fail)
    response = await anonymous_client.get("/auth/callback", params=query)
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}
    assert response.headers["cache-control"] == "private, no-store"
    assert "private provider error" not in caplog.text


@pytest.mark.parametrize("token", [None, "invalid", "valid"])
async def test_debrief_csrf_is_required_on_route(client, token):
    csrf = client.headers.pop("X-CSRF-Token")
    headers = {}
    if token is not None:
        headers["X-CSRF-Token"] = csrf if token == "valid" else token
    response = await client.get("/debrief", headers=headers)
    assert response.status_code == (200 if token == "valid" else 403)


async def test_auth_limits_are_shared_and_retry_after_expiry(anonymous_client, google, session):
    headers = {**ORIGIN, "X-Forwarded-For": "192.0.2.1"}
    query = await start(anonymous_client, google)
    for index in range(auth.AUTH_RATE_LIMITS["login"] - 1):
        response = await anonymous_client.post(
            "https://railway.example/auth/login",
            content="{",
            headers={**headers, "Content-Type": "application/json", "X-Forwarded-For": f"192.0.2.{index}"},
        )
        assert response.status_code == 422
    response = await anonymous_client.post("/auth/login", headers=headers, json={})
    assert response.status_code == 429
    assert 1 <= int(response.headers["retry-after"]) <= 60
    assert response.headers["cache-control"] == "private, no-store"
    for _ in range(auth.AUTH_RATE_LIMITS["callback"]):
        assert (await anonymous_client.get("https://railway.example/auth/callback")).status_code == 303
    response = await anonymous_client.get("/auth/callback", params=query)
    assert response.status_code == 429
    assert 1 <= int(response.headers["retry-after"]) <= 60
    assert "set-cookie" not in response.headers
    assert google.exchanges == 0

    await session.execute(update(AuthRateWindow).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    await session.commit()
    assert (await anonymous_client.get("/auth/callback", params=query)).status_code == 303
    assert google.exchanges == 1
    assert (await anonymous_client.post("/auth/login", headers=headers, json={})).status_code == 200
    windows = (await session.scalars(select(AuthRateWindow))).all()
    assert {window.operation: window.hits for window in windows} == {"login": 1, "callback": 1}


async def test_concurrent_login_requests_cannot_exceed_limit(anonymous_client):
    import asyncio

    responses = await asyncio.gather(
        *(anonymous_client.post("/auth/login", headers=ORIGIN, json={}) for _ in range(12))
    )
    statuses = [response.status_code for response in responses]
    assert statuses.count(200) == auth.AUTH_RATE_LIMITS["login"]
    assert statuses.count(429) == 12 - auth.AUTH_RATE_LIMITS["login"]


async def test_cleanup_batches_preserve_active_attempts_and_sessions(
    anonymous_client, google, session, monkeypatch
):
    from app.scheduler import run_auth_cleanup

    monkeypatch.setattr(auth, "PRUNE_BATCH_SIZE", 1)
    active_query = await start(anonymous_client, google)
    active_token = await auth.create_session(
        session, settings.auth_google_issuer, settings.auth_google_subject
    )
    now = datetime.now(UTC)
    for index in range(2):
        session.add(OAuthAttempt(
            state_hash=auth.digest(f"old-state-{index}"),
            browser_hash=auth.digest("old-binding"),
            nonce="test-nonce",
            return_path="/",
            expires_at=now - timedelta(seconds=index + 1),
        ))
        session.add(AuthSession(
            token_hash=auth.digest(f"old-session-{index}"),
            issuer=settings.auth_google_issuer,
            subject=settings.auth_google_subject,
            expires_at=now - timedelta(seconds=index + 1),
        ))
    await session.commit()
    await run_auth_cleanup()
    assert len((await session.scalars(select(OAuthAttempt))).all()) == 2
    assert len((await session.scalars(select(AuthSession))).all()) == 2
    await run_auth_cleanup()
    assert (await session.scalar(select(OAuthAttempt.state_hash))) == auth.digest(active_query["state"])
    assert (await session.scalar(select(AuthSession.token_hash))) == auth.digest(active_token)
    assert (await anonymous_client.get("/auth/callback", params=active_query)).status_code == 303
    response = await anonymous_client.get(
        "/auth/session", headers={"Cookie": f"{cookie_name('session')}={active_token}"}
    )
    assert response.status_code == 200
