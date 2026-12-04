# ESC builder business rules

Verified against source on 27 November 2026; installed procedures and live data were not inspected for this documentation task.

## User flows

Retirement: General -> Schedule -> Mapping -> Subscriptions -> Finish.
Payroll: General -> Schedule -> Mapping -> Subscriptions -> Wage Mappings -> Finish.

General captures file name/format/naming, description and flags. Schedule captures optional execution timing. Mapping selects output fields, source columns, record types/defaults and formatting. File Settings holds sorting/conditions and payroll grouping. Subscriptions selects clients and email recipients. Payroll wage mappings associate subscribed clients' earning codes/search terms with wage fields. Finish saves; Run is a separate action.

## Data and output

The UI configures an export; it is not a payroll tax or retirement-benefit calculator. Numerical aggregation depends on the selected source and existing procedure/query. The backend applies supported output formatting, mapping/default behavior, date filtering for supported sources and serialization. Do not invent calculation formulas from UI labels.

When a field uses a decimal format or a numeric mask with decimal places, a missing value is exported as `0.00` unless its mapping supplies a default. This applies to Retirement Builder and Payroll Builder exports. Missing text, dates, and identifier fields retain their existing empty-field and explicit-default behavior.

H/D/T means Header/Detail/Trailer. Multiple Detail datasets retain independent identity and column order. H/T queries and File Settings are job-level; trailer placement follows the matching dataset. Preserve reserved dataset metadata removal before export and the supported procedure/store-results restrictions in `AGENTS.md`.

File formats: CSV/COMMA `.csv`, PIPE/SEMICOLON/TILDE/FIXED `.txt`, TAB `.tsv`. Filename choices combine file name, client and payday in seven supported nonempty combinations. Normal download uses the server filename; Download Excel converts separately to `.xlsx`. FIXED output preserves positions/widths. These extensions do not guarantee native Excel delimiter recognition.

## Wage mappings and grouping

Wage mappings are configuration consumed by the payroll flow, not extra Run parameters. Grouping selections are persisted in `payroll_grouping`; persistence does not prove that an installed SP applies them. Earlier procedure analysis found fixed grouping rather than application of the checklist. Reconfirm the installed SP under read-only authorization before making a stronger claim or changing grouping behavior.

## Scheduling and delivery

Blank schedules support manual-only jobs under current validation. Enabled scheduled jobs are discovered every 30 seconds; due time is evaluated in Python with a five-minute window. Daily, weekly, biweekly and monthly checks are implemented in `_scheduled_slot`. `SCHEDULER_ENABLED` controls scheduler startup; payroll additionally requires `PAYROLL_SCHEDULER_ENABLED`. `MAIL_ENABLED` independently gates sending. Merge Files affects recipient attachment handling; preserve original generated reports. See `report_mail.py` for matching/merging rules.

Database queries, procedures and live data remain protected by the current task's authorization boundaries.

## Payroll validation and compatibility

Subscriptions require distinct positive client IDs; Company Payroll `companyId` subscriptions are not accepted in the legacy Payroll Builder. A wage mapping must use a subscribed client, a groupable wage field and a distinct `(clientId, wageColumn, payCode)` combination. New/changed earning codes must belong to that client; an unchanged historical mapping may retain a code absent from the active catalog. Search terms have a 50-character model limit. Wage mappings are optional; up to 1,000 entries are accepted by the model. Grouping values must be distinct configured query-219 keys (up to 100 model entries).

Payroll manual Run requires both dates and rejects uploaded data. A completely blank schedule is manual-only; partially configured payroll schedules require a start date. Multiple datasets require Store Results to Table off; automatic headers across datasets require `DETAIL_ALIGNED`. Payroll applies these validations in its own router; Retirement's additional source restrictions must not be assumed identical.

Editing Payroll can rebuild generated saved-query fragments when `_query_inputs` changes; unrelated edits preserve existing projections. This does not edit the static `query.brl` catalog or SP source. UI relocation/text removal does not change payloads or persistence. The explanatory schedule/date/dataset/wage helper paragraphs removed in November are no longer displayed; the fields and validation remain.

Source references: [UI](../frontend/src/App.tsx), [Payroll normalization and query inputs](../backend/app/routers/payroll_builder.py), [Payroll generator](../backend/app/payroll_query_builder.py), [Retirement generator](../backend/app/retirement_query_builder.py), [format/name contracts](../backend/app/retirement_results.py).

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
