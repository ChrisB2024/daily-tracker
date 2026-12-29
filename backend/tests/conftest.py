"""
Test fixtures.

Every test runs against a throwaway database created and dropped per session.
The real DATABASE_URL is overridden **before app.config is imported**, so there
is no path by which a test can reach the development or production database —
the rep history is the product, and a test suite must not be able to touch it.
"""

import asyncio
import getpass
import os
import subprocess
import uuid
from pathlib import Path
from urllib.parse import urlencode

import pytest

TEST_DB = f"daily_tracker_test_{uuid.uuid4().hex}"
TEST_SOCKET = os.environ.get("TRACKER_TEST_PG_SOCKET", "")
if not TEST_SOCKET or not Path(TEST_SOCKET).is_absolute():
    raise RuntimeError("Set TRACKER_TEST_PG_SOCKET to an isolated local PostgreSQL socket directory")
TEST_ROLE = getpass.getuser()
TEST_PORT = "55471"
TEST_URL = f"postgresql+asyncpg:///{TEST_DB}?" + urlencode(
    {"host": TEST_SOCKET, "port": TEST_PORT, "user": TEST_ROLE}, safe="/"
)
PG_ARGS = ["-h", TEST_SOCKET, "-p", TEST_PORT, "-U", TEST_ROLE, "--maintenance-db=postgres"]
PG_ENV = {key: value for key, value in os.environ.items() if not key.startswith("PG")}

# Must happen at import time, before anything reads settings.
os.environ["DATABASE_URL"] = TEST_URL
os.environ["APP_TIMEZONE"] = "America/New_York"
os.environ["AUTH_PUBLIC_ORIGIN"] = "https://test"
os.environ["AUTH_COOKIE_MODE"] = "secure"
os.environ["AUTH_GOOGLE_CLIENT_ID"] = "test-client"
os.environ["AUTH_GOOGLE_CLIENT_SECRET"] = "test-placeholder"
os.environ["AUTH_GOOGLE_ISSUER"] = "https://accounts.google.com"
os.environ["AUTH_GOOGLE_SUBJECT"] = "test-owner"
os.environ["AUTH_SESSION_SECONDS"] = "28800"
# No third-party calls from tests, ever.
os.environ["GOOGLE_REFRESH_TOKEN"] = ""
os.environ["CLAUDE_API_KEY"] = ""
os.environ["ELEVENLABS_API_KEY"] = ""
os.environ["SMTP_USER"] = ""
os.environ["SMTP_PASSWORD"] = ""
os.environ["VAPID_PRIVATE_KEY"] = ""


@pytest.fixture(scope="session", autouse=True)
def _database():
    subprocess.run(["createdb", *PG_ARGS, TEST_DB], check=True, env=PG_ENV)
    try:
        subprocess.run(
            ["alembic", "upgrade", "head"],
            check=True,
            env={**os.environ, "DATABASE_URL": TEST_URL},
        )
        yield
    finally:
        asyncio.run(_dispose())
        subprocess.run(["dropdb", *PG_ARGS, "--if-exists", TEST_DB], check=True, env=PG_ENV)


async def _dispose():
    from app.db.session import engine

    await engine.dispose()


@pytest.fixture
async def clean_tables():
    """
    Truncate before a test that touches the database, so each starts from a known
    state and order cannot matter. Deliberately not autouse — pure-function tests
    should not open a connection at all.
    """
    from sqlalchemy import text

    from app.db.session import AsyncSessionLocal

    async with AsyncSessionLocal() as s:
        await s.execute(
            text(
                "TRUNCATE auth_rate_windows, auth_sessions, auth_oauth_attempts, push_subscriptions, "
                "tasks, reps, rep_types, goals, weekly_summaries RESTART IDENTITY CASCADE"
            )
        )
        await s.commit()
    yield


@pytest.fixture
async def session(clean_tables):
    """A session against the test database, with tables truncated first."""
    from app.db.session import AsyncSessionLocal

    async with AsyncSessionLocal() as s:
        yield s


@pytest.fixture
async def anonymous_client(clean_tables):
    from httpx import ASGITransport, AsyncClient

    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="https://test") as client:
        yield client


@pytest.fixture
async def client(anonymous_client, session):
    """Legacy compatibility tests exercise the real authorization dependency."""
    from app.auth_dependencies import cookie_name
    from app.config import settings
    from app.services.auth import create_session, csrf_token

    token = await create_session(session, settings.auth_google_issuer, settings.auth_google_subject)
    anonymous_client.cookies.set(cookie_name("session"), token)
    anonymous_client.headers.update(
        {"Origin": settings.auth_public_origin, "X-CSRF-Token": csrf_token(token)}
    )
    yield anonymous_client


@pytest.fixture
async def factory(session):
    """Builds a goal, a rep type and reps without going through the API."""
    from datetime import date, time

    from app.models import Goal, Rep, RepStatus, RepType

    class Factory:
        def __init__(self, s):
            self.s = s

        async def goal(self, title="Goal", **kw):
            g = Goal(title=title, **kw)
            self.s.add(g)
            await self.s.commit()
            await self.s.refresh(g)
            return g

        async def rep_type(self, goal, name="Rep type", **kw):
            kw.setdefault("criterion", "one line")
            kw.setdefault("duration_minutes", 30)
            kw.setdefault("daily_floor", 1)
            rt = RepType(goal_id=goal.id, name=name, **kw)
            self.s.add(rt)
            await self.s.commit()
            await self.s.refresh(rt)
            return rt

        async def rep(self, rep_type, on: date, at=time(9, 0), **kw):
            kw.setdefault("status", RepStatus.pending)
            r = Rep(
                rep_type_id=rep_type.id,
                goal_id=rep_type.goal_id,
                scheduled_date=on,
                scheduled_time=at,
                duration_minutes=30,
                **kw,
            )
            self.s.add(r)
            await self.s.commit()
            await self.s.refresh(r)
            return r

    return Factory(session)
