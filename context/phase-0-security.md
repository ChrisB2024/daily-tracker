# Phase 0 security and infrastructure

## Authentication and session design

The existing Google OAuth and Google Auth libraries handle the code exchange,
PKCE S256 and ID-token signature, issuer, audience and expiry verification.
The application separately verifies the OIDC nonce and exact allowlisted
issuer/subject. Application sign-in requests only `openid`. Calendar keeps
its own OAuth client and credentials.

Sign-in POST requires the configured frontend Origin. The callback URL is
constructed from configuration. PostgreSQL stores the state digest, browser
binding digest, nonce, expiry and one of two return paths. Each state gets a separate
HTTP-only attempt cookie holding its random PKCE verifier for ten minutes. The
callback consumes a matching unexpired attempt atomically before exchanging the
code. A callback clears only the cookie for the attempt it consumes. The
server returns to Today or the weekly graph. A failed exchange
requires a new attempt.

PostgreSQL stores a SHA-256 digest of each random session identifier, the
verified issuer/subject and an absolute expiry. The browser holds the opaque
identifier in an HTTP-only, SameSite=Lax, host-only cookie. HTTPS uses the
`__Host-` prefix and Secure attribute. Loopback-only HTTP development uses an
unprefixed cookie. Sign-in rotates the current browser session and logout
deletes its row. The configured issuer/subject is checked on every protected
request, so changing the allowlist revokes access immediately. A request
already authorized before logout can finish. Session expiry is absolute
(default eight hours). The existing scheduler prunes up to 500 expired rows per auth table
every 15 minutes, skipping locked rows. This design adds a database read to authenticated requests and uses
the existing database for revocation and restart persistence.

The session endpoint returns a CSRF token derived separately from the session
identifier. The client keeps it in memory and supplies `X-CSRF-Token`.
Authenticated mutations need this token and the exact configured Origin.
Legacy `GET /debrief` can persist a weekly summary and also requires the token.
Browser cross-origin API access is disabled. The API uses private, no-store
responses and no-referrer, including on errors and redirects. Application
validation errors omit submitted inputs. The container disables Uvicorn proxy
headers and access logging. Provider-side access logs need separate review.

Public login and callback requests share deployment-wide limits of six and
30 requests per 60-second window, respectively. PostgreSQL updates at most
two counter rows atomically. Forwarded addresses and Origin are ignored for
throttling. Exhausted requests return 429 with `Retry-After` without consuming
an OAuth attempt. Capacity resets at expiry. Sustained traffic can exhaust
a public operation's budget while established sessions remain available.

## Route classification

| Class | API paths and methods |
| --- | --- |
| Public liveness | `GET /healthz` returns only status |
| Public OAuth entry and callback | `POST /auth/login` checks Origin. `GET /auth/callback` checks state, browser binding and the verified Google identity. |
| Authenticated session | `GET /auth/session` is also the protected infrastructure probe. `POST /auth/logout` checks Origin and CSRF. |
| Authenticated goals and rep types | `GET/POST /goals`, `GET/PATCH/DELETE /goals/{id}`, `GET/POST /goals/{id}/rep-types`, `GET/PATCH/DELETE /rep-types/{id}` |
| Authenticated reps | `GET/POST /reps`, `POST /reps/bulk`, `GET/PATCH/DELETE /reps/{id}`, `POST /reps/{id}/complete`, `POST /reps/mark-missed` |
| Authenticated tasks | `GET /tasks`, `GET /tasks/graph`, `POST /tasks/sync`, `POST /tasks/{id}/complete`, `POST /tasks/{id}/cancel-reason` |
| Authenticated reporting | `GET /summary`, `GET /summary/week`, `GET /summary/analytics`, `GET /history`, `GET /history/debriefs`, `GET /debrief` |
| Authenticated push configuration | `GET /push/config`, `POST/DELETE /push/subscribe`, `POST /push/test` |
| Internal | APScheduler calls services within the API process. No internal HTTP endpoints. OpenAPI and documentation endpoints are disabled. |

The Calendar job uses its existing credentials and does not need a web
session. Push delivery and notification clicks keep the existing service worker
and paths. The legacy unauthenticated `backend/scripts/smoke.py` cannot read
protected routes after this transition. Use the public health check for
liveness, an authenticated browser for hosted smoke tests, and the scratch
regression suite for scripted compatibility checks. Any external consumer
discovered in preview needs an explicit authorization design before release.

## Configuration

Start from `backend/.env.example`. Never put identity credentials in a
frontend environment variable. Existing integration values are independent.

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | PostgreSQL asyncpg URL. Use a separate database and credential per environment. |
| `AUTH_PUBLIC_ORIGIN` | Exact browser origin, with no slash or path. Also the CSRF Origin and callback base. Use `http://localhost:5173` locally. |
| `AUTH_COOKIE_MODE` | `secure` for all hosted environments and `local` for loopback HTTP only. |
| `AUTH_GOOGLE_CLIENT_ID`, `AUTH_GOOGLE_CLIENT_SECRET` | Dedicated Google Web application client for app sign-in. |
| `AUTH_GOOGLE_ISSUER`, `AUTH_GOOGLE_SUBJECT` | Verified owner allowlist. Store the exact issuer and subject. |
| `AUTH_SESSION_SECONDS` | Absolute session lifetime in seconds. Defaults to 28800. |

There is no separate CSRF secret. The random session credential binds the CSRF
token. Without all identity values, sign-in is unavailable and protected
routes remain closed. The frontend uses relative `/api/` requests. Remove
the obsolete `VITE_API_URL` setting from the Phase 0 environment.

## Google Cloud setup and owner enrollment

1. In the isolated Google Cloud project, configure the OAuth consent screen
   and restrict testing to the intended account where applicable. Create a
   **Web application** OAuth client for sign-in. Register the exact redirect
   URI `<AUTH_PUBLIC_ORIGIN>/api/auth/callback`. Use a separate client for
   local development and each isolated hosted environment. [Google OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect)
2. To obtain the owner subject, create a temporary **Desktop app** OAuth client
   in a controlled Google project. Download its JSON outside the checkout.
   From `backend/`, run
   `.venv/bin/python scripts/google_identity_subject.py /private/path/to/client.json`.
   Select the account you intend to authorize. The local helper verifies the
   token and prints only the issuer and subject. Confirm these values and set
   them explicitly on Railway. Remove the temporary client and credential file
   when finished. The application never auto-enrolls an account.
3. Set the Web client ID and secret on Railway only. Avoid Calendar scopes and
   avoid copying Google authorization codes, callback queries or tokens into
   debugging tools, chat or logs.

## Vercel and Railway preview

Set the Railway service root and Docker build context to `backend/`. Set
`/healthz` as the Railway health path. The image copies only application,
migration and package files, and runs Alembic before Uvicorn. Use an isolated
database and keep one active scheduler. Start identity testing with Calendar,
push, SMTP and LLM integrations disabled. Add dedicated test credentials when
exercising the relevant integrations.

Set the Vercel root to `frontend/`. In the isolated preview deployment, copy
`frontend/vercel.json.example` to the project root as `vercel.json` and set
the external rewrite destination to that preview's Railway HTTPS origin.
Use one stable, exact Vercel preview URL as `AUTH_PUBLIC_ORIGIN` and on the
Google Web client's authorized redirect list. Do not use a preview alias
that changes during the flow. Keep the rewrite scoped to `/api/:path*`.
[Vercel external rewrites](https://vercel.com/docs/routing/rewrites)

Hosted acceptance is pending:

- Verify the authorized account can sign in and a different account is denied.
  Test expired, removed and replayed callbacks. Confirm the callback returns to
  the exact frontend origin and the cookie is scoped there with Secure,
  HTTP-only, SameSite=Lax and Path=/.
- Confirm the rewrite preserves callback queries, Set-Cookie, Origin, CSRF
  headers, HTTP methods and bodies. Exercise a goal create/update, task sync
  and completion with test Calendar credentials, and rep, history, summary
  and push subscription workflows with test data.
- Confirm direct Railway requests without a session get 401, including
  requests with spoofed forwarding headers. Confirm invalid Origin or CSRF
  gets 403. Verify logout and expiry invalidate the session.
- Confirm authenticated responses, callback redirects and errors never hit
  shared cache. Check signed-in and signed-out browsers against the same URL.
  Verify the providers' request logs and log drains exclude callback query
  parameters, credentials and cookies. Treat inability to keep them private
  as a release blocker.
- Check Today, weekly notification deep link, existing push registration and
  an actual notification on the isolated frontend. Verify separate preview
  database and integration credentials before enabling those integrations.

No preview or production deployment was performed by this task.
