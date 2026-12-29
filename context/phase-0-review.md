# Phase 0 review and Friday checklist

Reviewed the Phase 0 working tree on `ai-engineering-hq` at base commit
`6e5b5c4`. Phase 0 remains open. Railway billing, deployment, and hosted
end-to-end verification are deferred until Friday. The initial review and subsequent remediation used local services and scratch data.

## Manual local authentication acceptance

Chris confirmed all seven checks passed against the running local frontend,
backend, and PostgreSQL with the dedicated Google Web OAuth client and
Desktop identity enrollment configured.

- Real Google sign-in succeeded for the authorized account.
- Unauthenticated API access was denied.
- The session persisted across page refresh.
- The session persisted after closing and reopening the browser.
- Logout returned to the sign-in screen.
- Sign-in with a different Google account was denied.
- Existing Daily Tracker workflows remained operational.

Read-only `alembic current` against local PostgreSQL and `alembic heads`
both returned `821a60c7217e (head)`. This additive revision follows
`79bd48c32a10` and creates `auth_rate_windows`, with one counter and
expiry per public auth operation for atomic rate limiting. It does not
alter existing tracker or authentication tables.

The latest automated results remain 39 focused backend tests and 137 full
backend tests passed, with zero findings in both npm audits. The implementation
checkpoint is `6340e94` on `ai-engineering-hq`. Hosted verification
remains deferred until Friday.

## Local remediation checkpoint

- Each OAuth state has its own HTTP-only PKCE cookie. A callback clears
  only the cookie for the attempt it consumed. Malformed, expired, unmatched,
  throttled, and replayed callbacks leave other attempts usable. A test
  holds an older callback open while a newer login sets its cookie.
- The debrief GET declares its CSRF dependency on the route. Missing and
  invalid tokens return 403, and a valid token preserves the existing response.
- PostgreSQL atomically enforces deployment-wide budgets of six login
  requests and 30 callbacks per 60-second window. Requests are counted
  before body parsing, regardless of proxy, Origin, or forwarded IP. On
  exhaustion, the operation returns 429 with `Retry-After` in seconds. Each
  window resets on the next request after expiry. The table holds at most
  two rows and stores no requester identifiers. A throttled callback can
  be retried with its original state and cookie until that attempt expires.
  Sustained traffic can temporarily exhaust public sign-in capacity.
  Established sessions and protected tracker operations use neither budget.
- The existing scheduler prunes up to 500 expired attempts and 500 expired
  sessions every 15 minutes. Batches skip locked rows and keep active records.
  The request path independently enforces expiry. Keep the existing
  single-active-scheduler rule.
- Applied the vetted, in-range frontend lockfile candidate. The 13 versions
  in the audit table are now installed. The package manifest and all runtime
  lock entries match their previous values. No force upgrade was used.
- Local verification passed 39 focused and 137 full backend tests.
  The migration round trip to `821a60c7217e` preserved a scratch goal and
  active session, and `alembic check` found no drift. `npm ci`, full and
  production-only `npm audit` (zero findings), `npm run build`, and lint of
  Phase 0 frontend files passed. Full lint reported the same three existing
  findings in Analytics, GoalsManagement, and History. Local Chrome passed
  with the updated attempt cookie and the existing scheduler registered
  the auth cleanup job.

The findings below record the original review. Local remediation addresses
the callback, debrief CSRF, rate limit, and retention findings. Provider
logging and caching checks and legacy provider log sanitization remain open.

## Security review

| Priority | Finding | Recommended correction |
| --- | --- | --- |
| Before hosted acceptance | Vercel and Railway see OAuth callback URLs. `--no-access-log` disables Uvicorn access logs, and application responses use `no-referrer` and `private, no-store`. These settings do not show what the providers record or forward. | Use synthetic callback parameters to verify provider log handling first. Verify that application and provider logs and drains exclude callback queries, cookies, CSRF headers, and credential-bearing errors. Require private, no-store responses end to end. |
| Medium | The public login endpoint accepts a caller-supplied Origin header. A browser cannot set it arbitrarily, but an HTTP client can. Each accepted login writes an OAuth attempt, and a correctly bound callback can trigger upstream work. There is no application-side request limit. | Add bounded request limits for login and callback that also apply on direct Railway access. Avoid basing a limit on arbitrary forwarded headers. |
| Low | An invalid or replayed callback clears the browser's current attempt cookie even when it did not consume that attempt. A stray cross-site navigation or an older callback can interrupt a newer sign-in. | Only clear the attempt cookie after consuming the matching attempt. Check that invalid or stale callbacks leave an unrelated pending login usable. |
| Low | CSRF protection for the state-changing legacy `GET /debrief` depends on matching `request.url.path`. The current prefix-stripping proxy meets that condition. A future mount or routing change could invalidate the match. | Attach a CSRF requirement directly to the debrief route and retain its existing GET contract. |
| Low | Cleanup is indexed and opportunistic. Login removes expired attempts and session creation removes expired sessions. An idle deployment can retain expired rows beyond their usability window. | If an explicit retention window is needed, prune both tables periodically in bounded batches using existing infrastructure. Expiration must continue to be enforced at read and consume time. |
| Legacy logging | Calendar failure paths log provider exception text, and debrief and SMTP paths can log provider exceptions or metadata. The OAuth handler returns generic failures, but its behavior does not sanitize these separate integrations. | Log error classes and safe status codes before enabling isolated preview integrations. Keep provider payloads and account metadata out of logs. |

**Controls verified locally.** The login POST requires the exact frontend
Origin. State is random and stored as a digest, bound to the attempt cookie,
checked against a ten-minute expiry, and consumed by one atomic delete.
The Google library adds the PKCE S256 challenge and sends the verifier during
exchange. Google ID-token signature, audience, issuer, and expiry are checked
before the app matches the nonce and configured issuer and subject. Callback
destinations come from a two-path allowlist and the configured frontend origin.

Sessions use random opaque cookies with digests in PostgreSQL and an absolute
expiration. Sign-in rotates the existing browser session and logout revokes
it. An already authorized request can finish after logout. Hosted cookie flags
are Secure, HTTP-only, SameSite=Lax, host-only, Path=/ and the `__Host-`
prefix. The HTTP exception is explicitly loopback-only. Every tracked mutation
requires the exact Origin and a session-bound CSRF token. A route inventory
probe confirmed all 35 protected HTTP operations returned 401 and private,
no-store without a session. Liveness stayed public and OpenAPI stayed
unavailable. The local review found no authentication bypass in those routes.

## npm audit

The checked-in lockfile reproduced **13 affected package entries**. Some
entries group multiple advisories, and two entries inherit the same
`minimatch` issue. The production-only audit returned zero findings. All
13 entries below are in the development toolchain. They can still affect
developer machines or builds that process untrusted inputs.

| Package and locked version | Severity | What makes it reachable in this project | Tested candidate |
| --- | --- | --- | --- |
| `@eslint/config-array` 0.23.5 | Moderate | Inherits `minimatch` during lint configuration and glob processing. | 0.23.7 with patched `minimatch` |
| `baseline-browser-mapping` 2.10.32 | Moderate | Invalid input to the build-time mapping library can terminate the process. The deployed app does not pass user input to it. | 2.11.46. [Advisory](https://github.com/advisories/GHSA-w5vr-8v7q-w6rv) |
| `brace-expansion` 5.0.6 | High | Crafted glob patterns can exhaust CPU, memory, or stack during tooling runs. | 5.1.6. [Representative advisory](https://github.com/advisories/GHSA-rgw5-rvv9-x895) |
| `browserslist` 4.28.2 | High | Untrusted browser queries or custom statistics can exhaust memory or disrupt build tooling. | 4.30.0. [Query advisory](https://github.com/advisories/GHSA-c83g-rgw3-j3cx) · [Statistics advisory](https://github.com/advisories/GHSA-73wf-gq98-2v4g) |
| `cross-spawn` 7.0.6 | Critical | Windows process spawning can interpret untrusted arguments as commands in affected paths. The local review ran on macOS. | 7.1.2. [Representative advisory](https://github.com/advisories/GHSA-ghv9-86vm-4v8m) |
| `eslint` 10.4.0 | Moderate | Inherits `minimatch` during lint operations. | 10.17.0 with patched `minimatch` |
| `minimatch` 10.2.5 | Moderate | Crafted glob input can slow tooling or cause escaping to match unintended paths. | 11.0.30 through compatible parent upgrades. [DoS advisory](https://github.com/advisories/GHSA-g3hv-75wg-m249) · [Escaping advisory](https://github.com/advisories/GHSA-c859-jr93-m5j4) |
| `nanoid` 3.3.15 | High | Invalid size inputs to tooling generators can hang the process. The auth service uses Python's `secrets` independently. | 3.3.20. [Representative advisory](https://github.com/advisories/GHSA-2v37-7h3g-55p8) |
| `postcss` 8.5.16 | High | A build processing untrusted CSS and source-map references can disclose local source-map files. | 8.5.35. [Original advisory](https://github.com/advisories/GHSA-r28c-9q8g-f849) · [Follow-up](https://github.com/advisories/GHSA-fxqj-rqcc-2cmp) |
| `semver` 6.3.1 | Moderate | Parsing a crafted version range can stall the tooling process. | 6.3.2. [Advisory](https://github.com/advisories/GHSA-rfgr-cjwv-66j6) |
| `source-map-js` 1.2.1 | High | Tooling that consumes a crafted indexed source map can stall the event loop. | 1.3.0. [Advisory](https://github.com/advisories/GHSA-68fv-2mgg-jv7q) |
| `vite` 8.1.2 | Critical | The critical finding applies to a network-exposed development server. Other advisories cover editor, middleware, and dev-file handling. Vercel serves a built frontend. | 8.4.6. The critical advisory is fixed from 8.1.7. [Critical advisory](https://github.com/advisories/GHSA-p4f5-76q4-ffq7) |
| `zod` 4.4.3 | High | A development validation path processing oversized collections can exhaust memory. FastAPI request validation uses Pydantic. | 4.6.7. [Advisory](https://github.com/advisories/GHSA-mrhx-c7xc-m3w5) |

Prioritize Vite and keep the development server bound to loopback until it is
patched. Prioritize `cross-spawn` when Windows development or CI is in use.
An in-range remediation tested in a temporary lockfile returned zero findings
and passed `npm ci --ignore-scripts`, the production build, and lint for the
Phase 0 frontend files. Both `npm audit fix --package-lock-only --ignore-scripts`
and targeting the 13 entries resolved to 77 changed development lockfile
entries and zero changed production entries. Treat that candidate as a
separate, reviewable lockfile change. The local remediation subsequently adopted the tested lockfile.

## Google Cloud preparation

### Can be done now

1. In a dedicated Google Cloud project, open **Google Auth Platform → Branding**. Set an app name, support email, and developer contact. Under **Audience**, use External/Testing for a personal Google account or Internal for an eligible Workspace account. Add the intended owner as a test user where available. Keep Data Access limited to the OIDC sign-in scope `openid`.
2. Under **Clients → Create client**, select **Web application** and name it for local sign-in. Add exactly `http://localhost:5173/api/auth/callback` under **Authorized redirect URIs**. Leave **Authorized JavaScript origins** empty for this server-side flow. Keep its secret in the ignored local backend environment. Set `AUTH_PUBLIC_ORIGIN=http://localhost:5173` and `AUTH_COOKIE_MODE=local`.
3. Create a temporary **Desktop app** client for owner enrollment. Keep its JSON outside the checkout. From `backend/` run `.venv/bin/python scripts/google_identity_subject.py /private/path/to/client.json`. Select the intended owner, then set the printed `AUTH_GOOGLE_ISSUER` and `AUTH_GOOGLE_SUBJECT`. Delete the temporary client and JSON after enrollment. Local real-provider sign-in can then run against a local scratch database. Google may let other users finish an identity-only consent flow in Testing. App-side issuer and subject validation controls access.
4. Leave the existing Calendar OAuth client, refresh token, and `GOOGLE_*` Calendar settings alone. App sign-in uses only `AUTH_GOOGLE_*`. [Google Auth Platform setup](https://support.google.com/cloud/answer/15544987) · [Audience settings](https://support.google.com/cloud/answer/15549945) · [Server-side OAuth](https://developers.google.com/identity/protocols/oauth2/web-server)

### Requires the preview origin

Create a separate Web application client for preview. Once the stable
Vercel HTTPS origin is known, register exactly
`https://<preview>.vercel.app/api/auth/callback`. Put this client's ID and
secret and the verified issuer and subject in the isolated Railway service.
Set the exact HTTPS origin without a trailing slash as `AUTH_PUBLIC_ORIGIN`
and set `AUTH_COOKIE_MODE=secure`. Match the Google callback to Vercel, not
Railway.

## Vercel and Friday Railway checklist

1. **Prepare Vercel now.** Use an isolated preview project or environment and
   root `frontend/`. Use `npm ci` and `npm run build`, with output `dist`.
   Reserve the stable preview alias. Clear obsolete `VITE_API_URL`. Put no
   Google or database credentials in Vercel frontend configuration.
2. **After billing is restored.** Confirm the target is an isolated preview
   service on the approved Phase 0 revision. Set root/build context to
   `backend/`, use the checked-in Dockerfile, and connect a new preview
   PostgreSQL database via an asyncpg `DATABASE_URL`. Keep Calendar, push,
   SMTP, and LLM credentials out of the initial preview. Set `PORT=8000`
   and route to port 8000 because the image binds that port explicitly.
   Configure HTTP healthcheck `/healthz`.
   [Railway build root](https://docs.railway.com/builds/build-configuration) · [Railway healthcheck port](https://docs.railway.com/deployments/healthchecks)
3. **Build and migrate.** Static review confirmed a Docker allowlist and
   secret exclusions, and the startup command runs Alembic before Uvicorn.
   A Docker daemon was unavailable locally, so verify the real image build,
   package installation, and effective context in preview. Confirm head
   `821a60c7217e` on the preview database. Use one migration path and one
   active scheduler. Check deployment overlap when enabling integrations.
   Roll back preview application code and retain additive tables if needed.
4. **Wire Vercel.** Copy `frontend/vercel.json.example` as `vercel.json` in
   the preview project root. Set the destination to the isolated Railway
   HTTPS origin and keep the rewrite limited to `/api/:path*`. Verify the
   frontend forwards method, body, query, Origin, Cookie, and CSRF header
   and preserves Set-Cookie and Location on the response.
   [Vercel external rewrites and caching](https://vercel.com/docs/routing/rewrites)
5. **Run hosted acceptance.** Confirm redacted logs and no shared cache
   before using real credentials. Test authorized and wrong-account
   sign-in, callback replay and expiry, cookie flags, 401 on direct
   unauthenticated API access, CSRF denials, logout, and refresh. Then use
   isolated integration credentials to verify tracker workflows, Calendar,
   push subscription and delivery, and the weekly deep link.

## Original review checks

- Scratch PostgreSQL: `python -m pytest -q tests/test_auth.py` passed 28
  tests. `python -m pytest -q` passed 126. The auth migration round trip
  preserved a sample goal. `alembic check` reported no schema drift.
- Local ASGI route inventory: 35 protected operations returned 401 and
  private, no-store without a session. `/healthz` returned 200 and
  `/openapi.json` returned 404.
- Local Chrome and Vite proxy: passed loading, retry, signed-out, callback
  error, Google sign-in navigation, Today, weekly graph, service worker,
  logout, session loss, and direct API denial. Used scratch sessions and
  intercepted navigation to Google.
- Frontend locked production build and lint of Phase 0 files passed. Full
  `npm run lint` reported three findings in existing Analytics, History,
  and GoalsManagement components. `npm audit --json` reported 13 findings.
  `npm audit --omit=dev --json` reported zero. Python `pip check`, enrollment
  helper help output, and diff whitespace checks passed.
- Docker image build, real Google owner enrollment, Vercel/Railway
  forwarding, provider logging and cache behavior, and hosted integrations
  are still pending. Railway billing blocks the hosted work until Friday.
