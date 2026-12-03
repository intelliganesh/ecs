# ESC architecture

Source baseline: 27 November 2026. This guide describes repository code, not a certification of deployed services.

## Components and flow

```text
React / TypeScript / Vite
  -> /api/v1 via development /api proxy
  -> FastAPI routers
  -> SQLAlchemy + pyodbc -> Microsoft SQL Server
  -> saved source / configured procedure -> result handling
  -> report files -> download / optional subscription email
```

`frontend/src/App.tsx` owns shared builder UI, routing, draft state, client options, requests and feedback. `retirementBuilder.ts` handles mapping/import/validation/download helpers. `main.tsx` and `LoginPage.tsx` implement frontend demo sign-in; this is not backend authorization.

`backend/app/main.py` registers both routers and owns scheduler startup/shutdown. `core/config.py` loads environment settings; `db.py` builds the connection pool with pre-ping. `routers/retirement_builder.py` and `routers/payroll_builder.py` validate and persist each builder's jobs. Payroll reuses selected Retirement helpers and adapts read statements to its own table family.

`retirement_query_builder.py` and payroll query-building code generate saved projections. `query.brl` is an existing SQL catalog, separate from generated job queries. `retirement_procedure.py` and `retirement_results.py` interpret/format results. `report_files.py` manages source/output paths; `report_mail.py` handles delivery.

## Save versus Run

Save persists configuration; it does not itself execute the report. Manual Run or the scheduler uses the saved configuration, invokes the selected source path, generates files and records outcomes. Runs can write database history/results and send mail; they are not read-only checks.

## Scheduling

`report_scheduler.py` starts a BackgroundScheduler with a memory job store and a 30-second Retirement discovery callback. Payroll discovery is opt-in through `PAYROLL_SCHEDULER_ENABLED`. APScheduler waits on the next callback; callbacks query SQL schedules and evaluate business due times. See [DEPLOYMENT.md](DEPLOYMENT.md).

## Boundaries

Source/config options, labels, stored values and source keys are distinct contracts. Existing procedures and database schemas are external dependencies. Preserve multi-dataset identity, H/D/T ordering and filename behavior described in [AGENTS.md](../AGENTS.md). Older analysis under `retirement-builder-analysis/` is historical evidence and may differ from current source.

## Browser state and catalogs

Both builders share the application shell but have separate builder draft/create-attempt storage keys and API roots. Existing `ecs-` storage keys are retained intentionally across the ESC branding rename. Browser demo-login cookies/session storage are not backend identity. Client-side routing and static-host SPA rewrites must preserve edit/new URLs.

Dropdown values come from SQL catalogs and XML configuration through options endpoints; source keys and human labels are transported separately. Mapping workbooks are parsed in the browser for definitions, not uploaded as employee transactions. Payroll wage mappings remain in the same root draft/API payload after moving the form to step 5.

Source references: [UI and routing](../frontend/src/App.tsx), [bootstrap/login state](../frontend/src/main.tsx), [mapping/download helpers](../frontend/src/retirementBuilder.ts), [payroll query generator](../backend/app/payroll_query_builder.py), [file publication](../backend/app/report_files.py).

## Process Validator UI-only phase — 1 December 2026

`frontend/src/ProcessValidatorScreen.tsx` renders `/process-validator` and the
`/process-validator/audit-cases/new` and `/process-validator/audit-cases/edit`
form layouts. The list has four business columns (Audit Name, Mail Subject,
Frequency, Status) plus a disabled selection checkbox, with no Actions column.
Add and Cancel navigate between layouts; Edit/Run/Save remain disabled pending
backend integration. Direct Edit is only an empty layout, not a loaded record.

The form has the nine confirmed fields, the requested #3 helper text, a temporary
six-option frequency dropdown and existing email-tag inputs. Sidebar, searchable
selects and email tags are reused from App.tsx via passed components, without a
runtime circular import. Existing builder routes/handlers remain unchanged.

The user's later instruction narrowed the original Phase 1 prompt: no mock
records, in-memory record CRUD, simulated Run, persistence, API requests, scheduler
or mail integration was added. Ordinary field/dropdown/tag/filter state is only
for displaying controls and is discarded with the screen. No browser storage is
used for Audit Cases. The live SP's #3# replacement syntax is not implemented or
changed by this UI helper; template execution is deferred to a later phase.

## Process Validator configuration API implementation — 1 December 2026

Supersedes the preceding UI-only boundary: backend/app/routers/process_validator.py
now exposes GET /api/v1/process-validator/frequencies, GET/POST /audit-cases and
GET/PUT /audit-cases/{audit_id}. The router is registered in app/main.py.
Frontend ProcessValidatorScreen.tsx and processValidatorApi.ts connect list/filter/sort,
single-row selection, Add/Edit prefill, validation, Save/Cancel and error/loading
states. Frequency labels come from FREQ_NAME, including scheduling descriptions,
while stored values use FREQ_FLAG. There is no temporary replacement frequency
catalog after integration. The local frequency table must be populated separately
under explicit authorization; this implementation does not seed any data.

The original query.brl is unchanged. Queries 15–22 supply configuration operations;
only the [Syd] database qualifier is replaced by [ecs] at runtime, as explicitly
authorized. Values are bound separately using the established query preparation
pattern. Every endpoint checks settings and the existing engine URL for local ecs
before opening a connection. No queries target Syd or Syd_Testing.

Create uses queries 17/20, update 18 with 20 or 21, reads 15/16/19/22. Saves are
transactional. Because query 21 updates by AUDIT_ID, cases with more than one
notification configuration are rejected by the single-form editor rather than
overwriting all recipients. Existing notification names and status values are
retained; newly created cases have JOB_STATUS=false. USERID is written as the
service marker ESC, not a verified human identity. No visible status/user fields
were added. SQL/template text is stored as entered, not executed or expanded.

Query 23 is not called. Run remains disabled. No execution endpoint, Agent job,
SP invocation, scheduler registration, notification-state write or SMTP operation
was added. MAIL_ENABLED and other configuration were not changed. Existing demo
authentication limitations still apply; this phase adds no authorization system.

Implementation only: the user explicitly deferred all tests. No build, lint, unit
tests, browser checks, API requests or database queries were executed for this
change. The earlier UI-only SSR expectations need updating as part of the deferred
test work. This section is not a claim of a passing or live-tested flow.

## Process Validator remote GET access — 1 December 2026

Supersedes the local-only GET restriction described above. Process Validator
GET endpoints may read the configured Syd_Testing connection. Runtime qualifier
mapping replaces [Syd] with the approved configured database name; the static
query.brl, statement logic, values and SP definitions remain unchanged. Reads
use query IDs 15/16/19/22 only. Local ecs continues to support configuration CRUD;
POST/PUT against Syd_Testing return 403 before connection/writes. Other targets,
including Syd, are rejected. Settings/engine target mismatches require restart.

This does not change the shared scheduler or mail flags. Before a deliberate
restart with live credentials, separately ensure automatic schedulers and mail
are disabled; the Process Validator read guard does not control other modules.
No configuration was edited and no database connection, request, test, build or
lint was run for this change, as requested.

## Process Validator shared presentation (1 December 2026)

Process Validator To/CC reuse `EmailTagsInput` and its subscription chip, remove-button, input and focus styles. The Audit Cases list paginates filtered/sorted results in the frontend, 10 rows per page, using the builders’ `jobs-pagination` presentation. Filtering, sorting, navigation and refresh reset page/selection; page changes clear selection. Counts reflect matching cases; an empty/loading/error list has no pagination controls. This does not change API requests or SQL. Frontend build and all 34 Node tests passed; these checks do not verify browser rendering or live database behavior.
