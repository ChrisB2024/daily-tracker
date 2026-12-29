# Codex Decisions

The [consolidated Phase 1 architecture specification](context/ai-engineering-hq-architecture-assessment.md) contains the approved product decisions, repository audit findings, proposed implementation, and remaining approval items. It supersedes the earlier proposal and duplicate audit in this file.

The architecture is approved. Phase 0 security and infrastructure was implemented and verified locally. Hosted acceptance is pending. Each Phase 1 implementation unit requires separate authorization.

## Phase 0 implementation report

Phase 0 was implemented in the working tree on branch `ai-engineering-hq` at base commit `6e5b5c4de4e66aff0ef9f046c10c095318aebf8c`. Existing working-tree changes were preserved. Verification used scratch PostgreSQL. No production access, deployment, merge, or Phase 1 work occurred.

### Implementation

- Google authorization-code sign-in uses PKCE S256, one-time browser-bound state, nonce validation, and verified token signature, issuer, audience, and expiry. The configured issuer and subject identify the single authorized account. The separate sign-in client requests only `openid`.
- PostgreSQL stores session credential hashes. The browser receives a host-only HTTP-only cookie with SameSite=Lax and, in hosted environments, Secure and the `__Host-` prefix. Sign-in rotates the session, logout revokes it, and sessions expire after eight hours by default.
- FastAPI protects tracker routes, including direct Railway requests. Missing or expired sessions return 401. Disallowed accounts, origins, and CSRF checks return 403 where applicable. Mutations require the exact configured Origin and a session-bound CSRF token. The legacy debrief GET also requires the token because it can persist a summary. Responses use private, no-store caching.
- `/healthz` is public. Login and callback are public OAuth entry points with their own checks. Session, logout, and tracker routes require authentication. Scheduler jobs call services internally. The [Phase 0 route inventory](context/phase-0-security.md#route-classification) lists individual routes.
- Additive Alembic revision `79bd48c32a10` adds `auth_oauth_attempts` and `auth_sessions` after `7e91a98edff9`. The React auth shell uses the same-origin API path and preserves Today and the weekly graph deep link.

### Verification and tracker compatibility

| Check | Result |
| --- | --- |
| Baseline `python -m pytest -q --tb=short` | 98 passed before application edits |
| Baseline `npm run build` | Passed after installing declared dependencies |
| Final `python -m pytest -q tests/test_auth.py --tb=short` | 28 passed |
| Final `python -m pytest -q --tb=short` | 126 passed |
| Alembic upgrade, downgrade, and re-upgrade | Passed on scratch PostgreSQL. A sample tracker goal survived and `alembic check` reported no drift. |
| Final `npm ci` and `npm run build` | Passed with the tracked lockfile and the existing 3D bundle size warning |
| Headless Chrome with Vite | Passed loading, error and retry, signed-out UI, sign-in initiation, Today, weekly graph, service worker, logout, and session loss. Used scratch sessions and intercepted Google navigation. |
| Static configuration review | Local environment files are ignored and Docker exclusions were reviewed. Docker daemon unavailable for an image build. |

Initial dependency checks surfaced missing local installations of `pywebpush` and `3d-force-graph`. Test database cleanup now drops only the current run's UUID-named database. The production-only npm audit reported zero findings. The full audit reported 13 development dependency findings.

Authenticated regression tests covered Calendar sync, task completion, goals, reps, history, analytics, and push subscriptions. The anonymous legacy smoke script receives 401 on protected routes. Use `/healthz` for public liveness and an authenticated browser for hosted tracker checks.

### Configuration and acceptance

Set `DATABASE_URL`, `AUTH_PUBLIC_ORIGIN`, `AUTH_COOKIE_MODE`, `AUTH_GOOGLE_CLIENT_ID`, `AUTH_GOOGLE_CLIENT_SECRET`, `AUTH_GOOGLE_ISSUER`, and `AUTH_GOOGLE_SUBJECT`. Set `AUTH_SESSION_SECONDS` to override the default lifetime. The public origin also defines the CSRF Origin. Register the exact preview origin plus `/api/auth/callback` on a dedicated Google Web client. Verify the owner's issuer and subject with the [enrollment helper](backend/scripts/google_identity_subject.py), then apply the [Vercel rewrite template](frontend/vercel.json.example) to the isolated Railway preview. See the [setup and hosted verification procedure](context/phase-0-security.md).

- [x] Verify the checkout, dependency installation, isolated PostgreSQL, and baseline tests.
- [x] Implement and test identity, sessions, authorization, CSRF, the local proxy, and the React auth shell.
- [x] Run focused and full backend tests, the frontend build, browser checks, and the migration round trip.
- [ ] Verify real Google owner enrollment and hosted sign-in, callback and cookie forwarding, cache behavior, provider log redaction, and preview Calendar and push integrations. Production release remains pending.

### Change inventory

Phase 0 added 12 files covering the auth dependency, model, schemas, router, services, migration, enrollment helper, tests, Docker ignore rules, Vercel rewrite example, and Phase 0 guide. The tracked diff carried Phase 0 edits across 15 files covering backend configuration and startup, migration wiring, test fixtures, frontend authentication and API routing, and documentation. The [progress tracker](context/progress-tracker.md#working-on) records implementation and verification details.
