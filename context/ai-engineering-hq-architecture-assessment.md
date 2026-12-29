# AI Engineering HQ — Consolidated Phase 1 Architecture

**Status:** Architecture approved. Phase 0 security and infrastructure is the next authorized implementation task. Later units require separate authorization. Work on `ai-engineering-hq` only. Main, merges and production deployments require explicit authorization.

## Product and domain boundaries

AI Engineering HQ proposes adaptive learning activities across a 24-week roadmap with seven stages. The system evaluates readiness from completed required objectives, satisfied hard prerequisites and applicable self-confirmed deliverables, then proposes advancement for explicit approval or decline. Declining leaves the current stage in place. Targeted reinforcement can interrupt that sequence when a weakness or prerequisite gap justifies it. Show the nominal week ranges as guidance. Phase 1 uses self-assessment and activity evidence and leaves verified mastery unassessed. Phase 2 adds formal assessments and verified mastery.

A proposal becomes a session only through explicit acceptance, with optional edits. A manual session is confirmed through its own create action. Rejection affects the proposal alone. Learning uses separate tables and API contracts. Existing goal, task, rep, history, Calendar, notification and push behavior stays under the tracker. Calendar writes for learning belong to a dedicated later integration phase.

The active roadmap is 24 weeks, with stages in this order:

1. Production AI Backend
2. Advanced LLM Engineering
3. Enterprise RAG
4. Evaluation and Reliability
5. Autonomous Agents
6. Production Deployment
7. Applied Machine Learning

Prepare a reviewable seed manifest with stable IDs, stage and objective ordering, competency mappings, target levels, learning outcomes, completion criteria, estimated durations and prerequisite edges. Validate the original baseline as 17 Basic, 26 New, zero Intermediate and zero Advanced. Missing ratings must be identified individually once the competency roster is available. The repository audit did not locate a canonical roster with individual ratings.

## Persistence

Use the existing async SQLAlchemy session and PostgreSQL, typed models, bounded input, restrictive foreign keys and additive Alembic revisions. Use UUID IDs, timezone-aware timestamp columns, and application-local dates for day-based queries. Archive historical roadmaps and retain sessions, including cancelled ones.

| Foundational table | Contract |
| --- | --- |
| `roadmaps` | Title, description, status, target weeks, timestamps. Use a PostgreSQL unique partial index on status for rows where status is active. Activate or switch in one transaction. |
| `roadmap_stages` | Roadmap FK, sequence, name, description, nominal start/end week, status. Unique roadmap and sequence. Preserve seven ordered stages in the initial seed. |
| `learning_objectives` | Required stage FK, sequence, title, description, objective type, estimated duration, learning outcome, explicit completion criteria, required flag and applicable deliverable requirements. Unique stage and sequence, plus a unique target on `(id, stage_id)` for the session composite FK. |
| `competencies` | Stable unique key, display name, category, description, immutable original self-assessed level, separate target level and timestamps. Return the displayed Phase 1 level with `basis: self_assessment` and return verified mastery as null. Levels are `new`, `basic`, `intermediate`, and `advanced`. |
| `objective_competencies` | Composite primary key over objective and competency FKs. Index the reverse lookup. |
| `learning_sessions` | Required stage FK, optional objective FK constrained by `(objective_id, stage_id)`, title, description, `creation_source` of `manual` or `recommended`, planned local date, optional scheduled start, planned duration, timer fields, actual duration, lifecycle status, notes, and timestamps. Enforce positive planned duration and nonnegative recorded time. Validate the app-local date of a supplied start timestamp. |

Import the exact original 43 competency records through a repeatable seed keyed by stable identifiers. Verify 17 `basic` and 26 `new`. Keep the baseline outside editable API schemas and enforce immutability on stored baseline values. If later self-assessments are approved, store them separately with provenance. The aggregate counts cannot supply the names or the individual ratings.

## Recommendations and hybrid progression

### Prerequisites and objective progress

Add `objective_prerequisites(roadmap_id, objective_id, prerequisite_objective_id, kind)`. A directed edge means the first objective depends on the second. Use `(objective_id, prerequisite_objective_id)` as the primary key, a reverse index starting with the prerequisite ID, a check rejecting equal IDs, and a learning-specific enum with `hard` and `soft`. Give objectives a roadmap ID with a composite FK to their stage and enforce both endpoints through composite FKs to `(id, roadmap_id)`. Stages expose a unique `(id, roadmap_id)` for that relationship.

Reject cycles across both edge kinds. On a graph write or seed import, lock the roadmap row, validate the complete proposed graph in the transaction, and commit all edits together. All graph writers must use that path so concurrent reciprocal edges cannot both succeed. A hard prerequisite requires an explicitly completed objective. A soft prerequisite never blocks eligibility and can promote the prerequisite itself as reinforcement. Objective completion is explicit progress recorded separately from the session lifecycle. Verified competency mastery remains null in Phase 1. Record user-confirmed objective completion with a server timestamp, typed completion basis, optional evidence reference, and confirmation for applicable deliverables. Validate the objective’s prerequisites and declared completion requirements in the write transaction. Stage readiness is rechecked when accepting a proposed advance. Completion and advancement have explicit typed API actions.

### Context, candidates and eligibility

Use separate backend modules for context retrieval, candidate generation, eligibility, scoring, optimization, explanation and policy configuration. Context retrieval loads the active roadmap, chosen stage, objectives and prerequisite graph, competency baseline and links, objective progress, session history, and the requested day's study budget and confirmed sessions. Pass an immutable snapshot to the pure scoring and optimization functions.

- Generate progression candidates from unfinished objectives in the current stage. Add eligible unfinished prerequisites of current-stage objectives, including those in earlier or later stages of the same roadmap. Follow chains to find eligible prerequisites when an intermediate objective is blocked.
- Generate reinforcement candidates from unmet soft prerequisites and objectives linked to a flagged or weakly rated competency. Completed objectives with relevant history may contribute review or reinforcement candidates. Use a flexible practice or review category for remaining eligible candidates with a documented reason.
- Use one candidate per objective for the day. If multiple rules nominate it, retain the strongest reason and combine supporting explanations. Classify each candidate once. Proposed precedence is critical prerequisite reinforcement, current-stage progression, other reinforcement, then flexible practice or review. Suppress objectives already confirmed for that day.
- Give each candidate a whole activity and a positive integer duration from the objective estimate or an approved practice template. Skip candidates without a valid duration. Never fabricate fragments to fit a budget.
- Reject inactive, archived, cross-roadmap and hard-blocked objectives before scoring. Future-stage candidates require a documented preparation or prerequisite reason. A prerequisite scheduled earlier on the same day remains unsatisfied until explicitly completed. Recheck hard prerequisites when accepting or modifying a proposal and when manually confirming a session linked to an objective. An optional unlinked manual session remains available and cannot claim progress against a blocked objective.

### Scoring policy v1

Store weights, constants, allocation targets, tie-break rules and limits in versioned backend configuration. Store the effective version, component values and final score with every proposal item. Keep these scoring defaults reviewable and independent of database access and LLMs. The proposed v1 formulas use the following normalized components.

| Component | Formula in [0, 1] |
| --- | --- |
| Roadmap relevance **R** | 1 for current stage, 0.75 for a direct or transitive prerequisite of an unfinished current-stage objective, 0.5 for any other earlier-stage activity, and 0.25 for other later-stage activity with documented preparation relevance. Use the highest applicable value. |
| Competency weakness **W** | For each linked competency, use `max(0, target_rank − baseline_rank) / target_rank`, with ranks 0–3 for new through advanced and zero when the target rank is zero. Aggregate as `0.7 × max + 0.3 × mean`. An explicit weakness flag raises the corresponding value to 1. Use 0 with no linked competency. This is provisional self-assessment and does not change verified mastery. |
| Prerequisite importance **P** | 1 for an unmet hard prerequisite on a path to an unfinished current-stage objective, 0.5 for an unmet soft prerequisite on such a path, and 0 otherwise. Use the highest applicable value. Only an eligible candidate can receive this score. |
| Urgency **U** | Use `max(milestone_urgency, reinforcement_urgency)`. Proposed normalization for each is `clamp(1 − days_until_due / horizon_days, 0, 1)` against an explicit milestone deadline or a due date backed by a documented review need, respectively. Missing or unjustified inputs contribute zero. Nominal roadmap weeks and elapsed time since study alone contribute zero. Version the horizons after validating fixtures. |

`priority = 0.35R + 0.35W + 0.20P + 0.10U`. Quantize once to integer basis points with a specified half-up rule, then use exact integer comparison in the optimizer. Explanations show the main contributing factors, the estimated duration and any unmet soft prerequisites. Avoid inferring weakness from a rejected recommendation or time spent studying.

### Time allocation and hybrid progression

Use the authoritative persisted daily minute budget minus the planned minutes of already confirmed, non-cancelled sessions on that date. Clamp the remaining budget at zero. Optimize a 0–1 knapsack with one item per eligible objective and integer duration as item weight. Use a sparse dynamic program keyed by used progression, reinforcement and flexible minutes. Process each candidate once, iterate the prior state set per item, and retain the best state per key with stable objective-ID tie-breaking. Guard the CPU and memory budget with validated request and candidate limits. Choose limits using a benchmark of the intended roadmap before enabling the endpoint.

Before selecting an objective function, compare summed priority and time-weighted priority on representative learning plans. For time weighting, evaluate `Σ(priority_basis_points × duration_minutes / budget_minutes)` against `Σ(priority_basis_points)` for summed scoring. Calibrate or normalize the allocation penalty separately for each, since the two objectives have different scales. Include many short items versus a long activity, blocked current-stage progression, explicit review urgency, and empty or nearly full days. Keep 60%, 30% and 10% soft targets for progression, reinforcement and flexible work. Allow critical prerequisite reinforcement to dominate when meaningful progression is blocked. Avoid unconditional priority for the number of prerequisites. Record the selected formula, exact penalty, stable tie-break, candidate and budget bounds, and benchmark results before enabling the optimizer. Proposed tie-break after equal objective value and penalty is higher useful minutes, then ordered stable objective IDs. There are no benchmark results at architecture approval.

### Proposal persistence and decisions

Persist one `learning_daily_budgets` row per application-local date with nonnegative minutes, version and timestamps. Both session sources consume planned minutes. Generation reads the budget and cannot update it. Reducing it preserves every confirmed session and exposes the remaining and overcommitted quantities. Only a manual commitment can exceed it, with explicit confirmation of the current budget and overage. Revalidate confirmation under lock. If the totals changed, require renewed confirmation.


Propose a lightweight `learning_proposals` header plus `learning_proposal_items`. The header stores ID, roadmap/stage, local date, total budget, available minutes at generation, policy version, generation time, and an idempotency key with request fingerprint. Items store objective/stage, category, duration, original title and description, normalized scores, rationale, status, decision timestamp and unique nullable accepted-session FK. Unique objective per proposal prevents duplicate items. Keep only the contextual inputs needed to audit and revalidate a recommendation. Use item states pending, accepted, rejected and superseded. Modified acceptance is accepted with edited fields on the resulting session.

Generate and persist a proposal without creating sessions. Repeating generation with the same key and payload returns the same proposal. Reusing a key with different input returns 409. Explicit regeneration supersedes pending items from the previous active proposal for that date and retains all decided items for history.

On acceptance or modified acceptance, lock the item and serialize with all writes affecting the target date's occupancy and relevant roadmap state. Use a shared transaction-scoped write lock for all relevant writers, including budget edits, generation snapshots and publication, proposal decisions, roadmap activation and advancement, graph and progress writes, and manual or recommended session scheduling, cancellation or rescheduling. Acquire it before per-row locks. Run expensive optimization outside the lock and revalidate the snapshot before publishing. Incompatible policy changes invalidate pending proposals. Preserve already accepted and rejected decisions. Re-read eligibility, active stage/roadmap, policy version, duplicate session and remaining daily budget before committing. A stale, blocked, duplicate or over-budget item returns 409 and requires a new proposal or a valid edit. Atomically insert the session with `creation_source: recommended` and mark the item accepted. Replaying the same normalized decision returns its existing result. Conflicting replays return 409. Rejection persists only the decision and has no effect on objective progress, session history, competency baseline or mastery. Apply these checks to any date or objective edit, with date changes limited to the proposal date in v1 unless a new budget is explicitly supplied.

### API contracts

All routes below are relative to `/learning/v1` and require the existing learning security boundary. Validate through typed Pydantic models.

| Route | Request and success response |
| --- | --- |
| `GET /budgets/{date}`, `PUT /budgets/{date}` | Read the date’s budget and committed, remaining and excess minutes. Write nonnegative minutes with expected version. |
| `POST /recommendations/generate` | Date as ISO local date, optional unique `weak_competency_ids`, and a required idempotency key. Returns a proposal with ID, date, stage, policy version, budget, remaining minutes, allocated minutes by category, and ordered items. Empty results return an empty item list and reason code. |
| `GET /recommendations?date=YYYY-MM-DD` | Returns the current proposal and decisions for that date using the same typed response. A date with no proposal returns an explicit empty value. |
| `POST /recommendations/{proposal_id}/items/{item_id}/accept` | Optional title, description, objective, planned minutes and scheduled start edits. Returns the decision and typed persisted session. Omitted edits preserve the proposal values. Validate stage membership, hard prerequisites, date and duration on the final activity. |
| `POST /recommendations/{proposal_id}/items/{item_id}/reject` | Empty body. Returns the persisted rejected decision with no session ID. |

Item responses include IDs, category, estimated minutes, component scores, total priority, rationale, unmet soft prerequisite IDs, status and optional accepted session ID. Use 422 for invalid input, 404 for unknown IDs, and typed 409 codes for stale or conflicting requests. Use authorization and redaction rules from the security section.

### Frontend and verification

On Learning Overview, collect available minutes and optional weakness flags, then show the selected proposals, total planned time and explanation per item. Keep Accept, Modify and Reject explicit, prevent duplicate submissions while pending, and preserve form edits when a conflict requires refresh. A successful acceptance refreshes Daily Sessions and the remaining budget. Rejection shows the decision without changing Skill Matrix or roadmap progress. Show a dedicated empty result when no eligible activity fits. Keep all calls in `api.js` and reuse existing dashboard styles and navigation.

| Verification level | Acceptance cases |
| --- | --- |
| Pure unit tests | Score boundaries and exact v1 fixtures, missing-history and missing-competency defaults, hard versus soft eligibility, multihop blockers, deterministic deduplication, and explanation inputs. Compare the DP against exhaustive subsets for small cases, including a greedy counterexample, equal-score ties, an oversized critical prerequisite and infeasible allocation targets. |
| Postgres/API integration | Reject self/cross-roadmap edges and mixed hard/soft cycles. Check phase baseline counts and immutability. Verify generated proposals never create sessions, accepted edits persist atomically, hard eligibility is rechecked, cross-date and duplicate/over-budget acceptance is rejected, policy version is retained, and rejection leaves progress and mastery untouched. Run the legacy suite against the additive migration. |
| Concurrency | Simultaneous reciprocal-edge edits cannot create a cycle. Concurrent generation replays return one proposal. Concurrent accepts cannot create duplicate sessions or exceed the date budget. Acceptance racing with rejection or regeneration yields one consistent outcome. A failed insert rolls back the decision. |
| Browser | Verify loading, empty, error, signed-out and stale-conflict states. Verify all decision controls, refresh persistence, session creation, timer visibility and existing tracker navigation. |

## Persistent timer

Use `timer_started_at` for the current running segment, `accumulated_seconds` for closed segments, `actual_duration_seconds` for the completed total, `started_at` for the first start, and `completed_at` for completion. Durations are server-computed. Use planned, in progress, completed and cancelled lifecycle states. Paused is an in-progress session with a null running timestamp. Store a single row per session.

- Start sets the original start and opens the first segment. Pause adds the elapsed segment and clears its timestamp. Resume opens another segment. Complete settles any open segment, records the frozen total and closes the session. Cancel settles any open segment for historical activity and clears the running timestamp.
- Apply transitions in a transaction with a row lock or guarded update. Enforce at most one running timer across all sessions with a unique partial index on a constant expression for rows with a non-null `timer_started_at`. Use a persisted state version with each action so delayed retries cannot act on a later run. Two browsers competing to start different sessions get one success and one conflict.
- Return server time, timer fields and the state version. The UI interpolates elapsed time locally and rehydrates from the API on refresh. The elapsed interval continues across restarts until a server-side action stops it. An interval table is deferred. Correct terminal-session duration through a typed action with expected state version, corrected seconds and required reason. Append an audit record containing prior and corrected duration, actor and server timestamp. Keep the timer-derived total available for audit and apply corrections transactionally.

## API and frontend

Mount a protected `/learning/v1` router group with typed request and response models. Keep business rules and transactional writes in services. Use the existing session dependency and centralize HTTP calls in `frontend/src/api.js`.

| Relative API | Consumer and behavior |
| --- | --- |
| `GET /overview`, `GET /roadmaps`, `GET /roadmaps/{id}`, `GET /stages/{id}` | Learning Overview, ordered Roadmap and seven stage dashboards. Return current stage, objectives, prerequisites, session activity and recommendation summaries. |
| `GET /competencies` | Skill Matrix shows the original self-assessment basis, target and unassessed verified mastery separately. |
| `GET /sessions`, `POST /sessions`, `GET /sessions/{id}` | Daily Sessions lists by local date and creates confirmed manual sessions. Return timer state on reads. |
| `POST /sessions/{id}/{action}` | Explicit start, pause, resume, complete and cancel actions using the expected state version. |
| `POST /objectives/{id}/complete` | Typed completion basis, optional evidence reference and applicable deliverable confirmation. Returns explicit objective progress and timestamp. |
| `GET /roadmaps/{id}/advancement`, `POST /roadmaps/{id}/advancement/decision` | Read readiness and unmet requirements. Submit approval or decline against the proposed current and next stage. |
| `POST /sessions/{id}/duration-corrections` | Versioned correction with reason. Returns updated effective duration and audit reference. |
| Recommendation routes | Use the proposal and item contracts specified above. |

Keep Today as the tracker landing view and add a Learning entry to the existing React dashboard. Inside Learning, use Overview as the landing view and expose Roadmap, stage dashboards, Skill Matrix and Daily Sessions. Place budget entry and daily proposals on Overview and show the timer and session controls in Daily Sessions. Reuse the dark scoreboard tokens, local view state and existing navigation patterns. Cover loading, empty, error and signed-out states, confirmation for cancellation, and recovery from a stale write response. Preserve the existing weekly push deep link and service worker scope.

## Security and deployment

See [Phase 0 security and infrastructure](phase-0-security.md) for the
implemented route inventory, environment setup and remaining provider checks.

Keep Vercel, Railway and PostgreSQL on provider-generated domains. Use Google OIDC through an established library, authorizing exactly one verified issuer and subject independently of email. Validate issuer, signature, audience, expiry and nonce. Use a one-time, expiring state tied to the initiating browser and PKCE S256. Keep redirect URIs and return paths allowlisted. Store opaque, revocable server-managed sessions with expiry, and return the credential in a secure HTTP-only cookie. Protect unsafe cookie-authenticated requests with CSRF tokens and exact Origin validation. Keep auth endpoints, session expiration and logout coherent across the approved origins. Enforce authorization inside Railway on direct requests. Keep secrets and tokens server-side and scrub sensitive values from logs and errors.

Phase 0 must validate a same-origin Vercel proxy path with the actual preview provider domains, including forwarding of cookies and callbacks, exact origin rules, safe redirects and prevention of direct Railway bypass. Keep isolated preview databases and credentials, and use a protected probe without learning data. Use private/no-store responses for user data. Legacy API authorization is mandatory before production release. Inventory every legacy route and exercise legitimate authenticated workflows, including Calendar, task and rep behavior, notifications and push. No production configuration change or deploy is implied by this work.

Deploy the compatible API before the learning UI. Run migrations through one controlled execution path and preserve one active scheduler for existing jobs. Roll back by disabling the learning surface and reverting compatible application code while retaining new tables and records. Test destructive downgrade only on scratch Postgres. Preserve existing revisions, enums, tables, and records. Any legacy hardening, including hard deletion and push subscription authorization, requires its own compatibility review.

## Implementation units and open verification

1. **Phase 0 only, next authorized unit.** Prove the Google identity/session boundary, CSRF protection, direct Railway protection, isolated database and preview routing. Exercise legacy authorization through existing entry points and record compatibility results. A production release requires separate authorization.
2. **Phase 1, subsequent authorizations.** Build the additive schema and reviewable seed. Add readiness, objective completion, roadmap and Skill Matrix. Add day budgets and session transitions including timer corrections. Build scoring and benchmark optimizer alternatives before selection. Add proposal decisions and Overview controls. Run migration round trips on scratch data, the backend regression suite, a frontend build and browser checks.
3. **Later phases.** Formal assessments, verified mastery, Calendar scheduling, spaced repetition and advanced analytics.

Open implementation inputs are the approved Google account issuer/subject configuration and preview credentials and origins, the canonical individual competency ratings and source roadmap details, and optimizer benchmark evidence. The exact urgency horizons, optimizer objective and runtime bounds must be resolved with fixtures and benchmarks during the authorized recommendation unit. No infrastructure stack expansion is approved without a demonstrated need.

## Repository audit evidence

Audit baseline is the local `ai-engineering-hq` checkout at `6e5b5c4`. Findings were established by source inspection. Runtime tests, deployment settings and production data were not verified.

### Existing architecture and compatibility

| Area | Observed in this checkout | Phase 1 implication |
| --- | --- | --- |
| Backend entry points | `app/main.py` mounts goals, rep types, reps, summary, debrief, history, tasks and push. `db/session.py` provides an async session per request. Services own Calendar, sweeps, graph and metric computation, debrief, email, and push. Some legacy transactions and lifecycle checks live in routers, including task completion. | Add a learning router group, typed schemas and small transaction-owning services. Use the existing engine and session dependency. |
| Storage | The checked-in Alembic chain is `bdb61d265314 → 1657675823e1 → c994ebad8bfa → 8fcad7e710dc → 7e91a98edff9`. Its six tables hold goals, rep types, reps, weekly summaries, tasks, and push subscriptions. `alembic/env.py` discovers models through `app.models`. | Register learning models there and create a single additive revision from the actual branch head at implementation time. Review generated SQL for any operation on tracker tables or enum types. Use the task migration's explicit enum cleanup pattern for scratch downgrades. |
| Historical data | `Task.calendar_event_id` is unique, and task goal references are required. Goal archival preserves children. `routers/goals.py` blocks hard deletion if tasks exist, but otherwise deletes reps, rep types and associated rep calendar events. `routers/reps.py` also permits deletion of pending reps. | Treat these as existing data-loss paths requiring an explicit legacy decision. No learning table references a tracker table. Preserve existing routes, migrations, foreign keys and records during this initiative. |
| Calendar | `services/google_calendar.py` uses the primary calendar, refresh-token credentials, paginated event listing and synchronous SDK calls through `asyncio.to_thread`. Rep events carry private `rep_id`. `services/task_sync.py` skips those, matches bracket tags against active goal titles, and updates only pending tasks. A missing listing entry triggers a lookup. Cancelled or 404/410 events cancel pending rows. An unknown response or lost tag alone leaves the row pending. | Keep Calendar out of Phase 1. A later integration needs a private learning marker and a title format without a leading goal tag. Test both list and lookup paths before writing any learning events. A marker by itself has no effect on today's parser. |
| Calendar outcomes | Completion commits before the green patch. The sweep updates pending rows on or before the cutoff and commits before red patches. Color writes are best effort. All-day duration follows Google's exclusive end date. Timed events are converted to the app zone before calculating duration, which deserves DST regression coverage. | Preserve existing date, duration and status contracts. Learning session timestamps should be timezone-aware instants, with day boundaries derived server-side. Keep learning time out of task graphs and reports. |
| Scheduling | `app/main.py` starts APScheduler in the lifespan. `scheduler.py` runs the task sweep at midnight, syncs today and tomorrow every 15 minutes when configured, and schedules push for 08:00, 21:00 and Sunday 20:00 when configured. Old rep sweep and debrief have manual routes. | Keep Phase 1 request-driven. Scheduler limits are process-local. The manual sync can overlap scheduled sync and the unique event key protects inserts, not all concurrent status updates. Keep a single active scheduler deployment, including during rollout. Future review generation needs durable deduplication in Postgres. |
| Frontend | `App.jsx → Dashboard.jsx` uses local view state and button-based `Nav.jsx`. Today calls `/summary` for the server date and mounts `TodayTasks`, which syncs on entry. Goals embeds PushSettings. History and Analytics use legacy read endpoints. Week links into the lazy-loaded TaskGraph. | Keep Today as the default and add a Learning entry under the existing shell. Use real learning API data and add scoped styles to `styles/dashboard.css` using its dark tokens and status colors. |
| Deployment and push | The documented topology is Railway API and Vercel UI with separate deploys. The Docker command migrates before Uvicorn starts. `api.js` uses `VITE_API_URL` or Vite's local proxy. `main.jsx` registers `/sw.js`, which handles push and navigation without caching. The weekly notification launches `/?view=week-graph`. | Deploy compatible backend first, then enable the learning entry in the UI. Preserve the web manifest, service worker path, push click URL, and the underlying frontend origin during initial rollout. Give previews a separate database and disable integration credentials there. Check Docker build context exclusions before shipping because the Dockerfile uses `COPY . .`. |

### Test coverage and verification gaps

- `tests/conftest.py` overrides `DATABASE_URL` before importing settings, creates a UUID-suffixed database on local PostgreSQL, applies Alembic head, and truncates legacy tables between database tests. HTTP tests use HTTPX ASGI transport without starting the FastAPI lifespan. Calendar tests fake Google at the boundary while persisting real rows. The fixture has a hard-coded local role and a stale-database cleanup that can drop another concurrent run's database. Use an isolated PostgreSQL instance for verification or make cleanup run-owned before parallelizing.
- Existing cases cover task constraints, parser/sync behavior, terminal outcomes, check-off and cancel-reason rules, task graph aggregation, scheduler trigger times for push, push lifecycle, rep archiving and lifecycle, chains, sweep recovery, first-rep rate and debrief inputs. The assertion in CLAUDE.md that there is no test suite is stale.
- The tree has no frontend test harness or checked-in CI workflows. The suite has no migration round-trip or learning authorization tests. Scheduler trigger and service tests leave process startup, shutdown, missed executions and multi-process behavior unverified. The sync tests establish sequential idempotency. Add explicit concurrency checks for learning writes and preserve the existing tracker suite as a regression gate.
- Run focused persistence and API tests first, then the full tracker suite, an upgrade/downgrade/re-upgrade against scratch Postgres with representative legacy rows, and a Vite production build. In a browser verify Today sync, Goals and Push settings, Week and the notification graph link, plus learning authentication and all view states. Use test-owned data and substitute external integrations at their boundaries.
