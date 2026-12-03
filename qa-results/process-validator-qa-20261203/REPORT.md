# Process Validator — Independent QA report

**Assessment date:** 3 December 2026. **Outcome:** The complete manual happy path works with simulated SMTP, but the module is not ready for unqualified production approval. Eight reproducible findings require review: six application-assignment items and two legacy SQL/function limitations. No bugs were fixed.

## Results

| Measure | Count |
|---|---:|
| Catalog scenarios (prior 144 plus two additional checks) | 146 |
| Executed to a pass/fail verdict | 117 |
| Passed | 107 |
| Failed | 10 |
| Blocked / incomplete / requirement-dependent | 26 |
| Not executed | 3 |
| Separate supporting backend mocked checks passed | 30 |
| Separate supporting frontend SSR checks passed | 2 |

The 10 failed scenarios consolidate into eight findings; three authentication scenarios share one finding. Supporting checks are not added to the catalog pass count. Blocked includes some partially executed probes whose complete scenario or acceptance requirement could not be established. This is not certification that all 144 original scenarios or every permutation passed.

[Scenario-by-scenario results](test-results.csv), [machine-readable ledger](case-status.json), [summary and timing data](summary.json), [complete assignable defect tickets](DEFECTS.md).

## Environment and safeguards

Actual source is React/TypeScript/Vite and FastAPI/SQLAlchemy/pyodbc, rather than the Next.js framework stated in the project context. Testing used `/Users/apple/Desktop/ESC`, loopback SQL Server database `ecs` and local PRISM source tables. Dedicated QA frontend/backend ports were 5176/8002; normal application services were not restarted or stopped.

The harness enforced local-only DB connections, blocked external SMTP/network delivery and used fictional rollback-enclosed fixtures. Existing SQL catalog statements and the existing notification procedure/function were exercised without changing their definitions. Some UI failure, large-list and dropdown cases used explicitly injected API response fixtures. The browser server serialized its bound SQL connection, so those tests do not establish real concurrent database behavior.

All fictional business rows were rolled back. Final baseline comparisons confirmed existing table data, application sources, environment files, SQL catalog, procedure/function definitions and schema metadata unchanged. SQL Server identity counters can advance even when inserts roll back; no original business record was changed. Existing working-tree changes were preserved. Only QA artifacts were created for this exercise.

**Actual email deliveries: 0. Automatic schedulers started: 0. Production connections: 0. QA servers: stopped.** [Final integrity evidence](evidence/final-integrity.json), [initial baseline](evidence/baseline.json).

## Actual manual workflow

**Save → Run → Store Results → Prepare Alert → Simulated Email Delivery → Mark Processed** passed through the real UI/API and local database, including actual notification SP execution. Fictional linked employee/benefit/earnings data was used to exercise the Optout and Medical rule. Results were stored as XML snapshots, preview content and recipients were checked, fake SMTP captured delivery, and successful processing changed snapshot flags to `Y`. These transactional fixtures were subsequently rolled back.

Rejected/failed SMTP simulations did not qualify as successful delivery. UI retry feedback and fresh Preview recovery were checked. Repeated executions, duplicate suppression, empty output, key changes and notification batch restrictions were separately exercised. No saved production validation or unrelated existing job was run.

[Before simulated delivery](evidence/browser-state-before-send.json), [after simulated delivery](evidence/browser-state-after-send.json), [browser API trace](evidence/browser-api.ndjson), [business rule results](business-results.json).

## Coverage achieved

| Area | Actual coverage and limits |
|---|---|
| Screens/actions | List, Add, Edit, Save, Cancel, reopening, selection, manual Run, notification Preview/Send and displayed feedback |
| Form validation | Required/optional fields, empty and boundary inputs, Unicode, SQL/template inputs and email validation; exact variants in the ledger |
| Frequencies | All six selections, all 36 edit transitions through API; search, no-match, keyboard and a synthetic 200-option catalog |
| Recipients | 25 To/CC input classes, multiple addresses, draft commit on Save, paste, removal and empty required To |
| Grid | Eight sorting actions, 16 filter-presence combinations, mixed statuses, selection reset, 0/1/9/10/11/20/21 row pagination boundaries |
| Persistence/API | Real local SQL calls, Add/Edit retrieval, correct parameters, duplicate name and rollback/error paths; query IDs 15–23 exercised |
| Execution | Real saved SELECT and XML persistence; local notification SP and return_email_data function; empty/repeated/key-changing results |
| Notification | Preview, placeholder rendering, recipient changes, simulated success/refusal/connect/login/DATA/timeout/QUIT failures and processed status |
| Browser interaction | Refresh, Back/Forward, two independent tabs, double-click Save/Run/Preview/Send, lost-response simulation and retry reconciliation |
| Failure resilience | HTTP 503 + Retry, malformed HTTP 200 payload, delayed responses and post-save response failure; not a real TCP disconnect |
| UI/usability | 390px form/dashboard, 768px and 1280px dashboard plus desktop; chip wrapping, horizontal overflow and sticky header check |
| Security | Unauthenticated endpoint access and markup rendering; not a full penetration test or credential/log leakage certification |

A table body scroll of 222px left the header at the same measured y-position (391px). Markup-like subject/body values rendered as text without injected image/script nodes. These checks passed, without implying complete accessibility or browser compatibility approval.

## Reproducible findings

Each linked ticket contains screen, classification, severity/priority, exact input, reproduction steps, expected/actual outcome, evidence, root cause where identifiable, source references and application-only fix feasibility.

| ID | Finding | Severity / priority | Classification / fix boundary |
|---|---|---|---|
| PV-APP-01 | Unauthenticated API requests can list, create and run cases | Critical before production / P0 | Application security gap; server-side protection possible in code, identity policy required |
| PV-APP-02 | Duplicate Audit Name returns HTTP 503 service-unavailable | Medium / P1 | Driver exception mapping; code-only fix |
| PV-APP-03 | Email Body help suggests `#3` although legacy expansion requires `#3#` | Low / P2 | UI help-text defect; code-only fix |
| PV-APP-04 | Empty required To error is not programmatically associated with the input | Medium / P2 | Accessibility state/association; code-only fix |
| PV-APP-05 | Malformed successful list response causes a white screen | Medium / P2 | Fault-injection resilience finding; response validation/error handling in code |
| PV-APP-06 | Unsupported Unicode is silently replaced with question marks on Save | High / P1 | Application validation gap plus legacy varchar storage limit; code can reject, full Unicode preservation needs an approved storage contract |
| PV-LEG-01 | Underscore in a placeholder value shifts/corrupts subsequent email substitutions | High / P1 | Existing return_email_data delimiter algorithm; cannot faithfully repair SP output under current constraints |
| PV-LEG-02 | Optout rule described as ACTIVE employee also returns fictional employee status `T` | High / P1 | Existing SQL projects employee status but does not filter it; business/legacy SQL owner decision |

See [all eight detailed tickets](DEFECTS.md). These are current-implementation findings, not proven regressions against an unavailable legacy UI. The malformed response was deliberately injected; normal backend emission of that payload was not observed. Production perimeter protections were not evaluated.

## Legacy limitations and business decisions

- **SQL_KEY behavior:** a non-key amount change (125 → 225) was suppressed by existing key-based comparison. Confirm whether this matches alert policy; do not silently replace SQL comparison in Python.
- **Rule scope:** past stop dates and a mismatched benefit Client_ID still produced results under the supplied joins/filters. Confirm authoritative status/date/client rules before calling this a migration defect.
- **Template substitution:** underscores break the legacy function. Current templates also apply to prior stored XML; historical versioning is not established.
- **Notification configurations:** multiple recipient configurations can participate in batch notification, while Edit/Run guards reject unsupported multi-configuration cases. Clarify intended maintenance behavior.
- **Pending snapshots:** multiple pending runs for one audit cause a guarded HTTP 409 batch rejection. Operational recovery requirements remain to be agreed.
- **Preview binding:** Send uses then-current recipient configuration, even if it changed after Preview. No immutable preview approval requirement was established.
- **Stale edits:** a later Save can overwrite an earlier edit. Conflict detection requirements and legacy parity remain unconfirmed.
- **Missing frequency:** a case can disappear from list/detail lookup through the existing frequency inner join if its reference value is absent.
- **Delivery/commit gap:** SMTP acceptance and database processing status are not a single transaction. Crash/commit failure can require reconciliation and may risk duplicate delivery on retry; actual process-kill testing was blocked.

The raw probes for stale edits and preview binding originally asserted proposed safeguards. Their raw assertion failures are retained, but the final ledger correctly classifies them as blocked business clarifications rather than confirmed defects.

## UI/UX suggestions within existing functionality

Correct placeholder examples; make duplicate-name errors actionable; associate required-email errors with their field; recover visibly from malformed responses. Preserve the working labeled actions, chip wrapping, pagination and sticky headers. Unknown subroutes currently render Add; clarify desired fallback. Full keyboard and screen-reader reviews remain necessary. These suggestions were not implemented.

Persistent execution/notification history, status editing, deletion and automatic scheduling should not be invented as bugs without an existing requirement. Response-only results disappear on refresh. Automatic scheduling was neither enabled nor certified.

## Performance evidence

398 saved ASGI requests had median **13.07ms**, P95 **531.18ms** and maximum **2214.42ms**. These include actual local DB work and deliberate fault simulations through a warm bound connection. They are not browser/network latency measurements, a production SLA or a load/concurrency test. No production capacity conclusion is justified.

## Blocked and unexecuted work

The ledger records 26 blocked scenarios with individual reasons. Major constraints were unavailable legacy UI/role policy, prohibited actual email/scheduling, no independently provisioned SQL instance for destructive failure/concurrency tests, and incomplete screen-reader, zoom, full keyboard, crash/restart and resource-soak matrices. Partial probes do not receive a blanket pass.

Three scenarios were not executed: **TC059** comprehensive long-grid-text readability, **TC117** actual main-application logging/failure diagnosis, and **TC140** credential exposure across client/errors/logs. True simultaneous cross-connection Runs/notification batches, DB lock pressure and large-catalog/load SLAs remain uncertified. The two browser tabs tested independent UI state, not DB concurrency.

The test harness and isolated API process do not reproduce every production middleware, perimeter, deployment or scheduler condition. No runnable legacy clone was supplied or found; comparisons were limited to existing SQL/SP contracts. Screenshots of relevant UI states were captured in the browser conversation; local evidence includes API, DOM and DB observations, not exported PNG screenshots.

## Evidence and reproducibility

- [API execution results](api-results.json), [business results](business-results.json), [error-path results](error-results.json)
- [Browser observations](evidence/browser-observations.json), [HTTP trace](evidence/browser-api.ndjson)
- [Supporting checks](evidence/supporting-checks.json)
- Individual `evidence/TC*.json` files contain request/response/assertion evidence.
- Harnesses: `harness.py`, `suite.py`, `business_suite.py`, `error_suite.py`, `browser_server.py`, `vite.qa.mjs`. These are QA artifacts, not application fixes.

Source areas inspected include `frontend/src/ProcessValidatorScreen.tsx`, `processValidatorApi.ts`, `App.tsx`, `main.tsx`; `backend/app/routers/process_validator.py`, `process_validator_run.py`, `process_validator_notifications.py`; and query IDs 15–23 in `backend/query.brl`. Exact relevant source line references are supplied in each defect ticket.

**Release recommendation:** Resolve the authentication exposure and silent data/content corruption findings, obtain business decisions for legacy rule behavior, then retest the assigned fixes and blocked high-risk scenarios in a dedicated isolated environment. The successful happy path alone is insufficient for production sign-off.
