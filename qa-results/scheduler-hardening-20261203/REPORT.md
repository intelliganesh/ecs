# Scheduler implementation and controlled verification — 3 December 2026

Application-code changes cover Retirement Builder, Payroll Builder and Process Validator. No live scheduler was activated, no database connection was made and no email was sent. The backend autoreloader was stopped before editing to prevent the existing enabled settings from starting real work; port 8000 remains stopped. Environment files were not edited. Review settings before restarting.

## Issue status

| Issue | Status | Solution and remaining boundary |
|---|---|---|
| SCH-01 | Fixed, configuration dependent | Opt-in Process Validator scheduling supports D/W/B/M/Q/A, enabled status and configured timezone. Non-daily time and biweekly Monday anchor must be explicitly configured. |
| SCH-02 | Partially fixed | Durable per-recipient delivery recovery reuses generated files. Historical output without a trusted manifest is held for review rather than resent. |
| SCH-03 | Fixed | Separate generation and delivery states in scheduler health and the existing builder Status display. SMTP acceptance is not proof of inbox delivery. |
| SCH-04 | Partially fixed | Preserves existing five-minute eligibility, recovers known journaled work and logs discovery gaps. No invented beyond-window backfill; uncertain generation requires review. |
| SCH-05 | Fixed | Independent bounded worker pools, backpressure and fresh execution-time checks prevent a single slow module from occupying all module workers. |
| SCH-06 | Partially fixed | Shared durable filesystem claims prevent duplicate slots across two tested local processes. Separate state volumes are unsupported; multi-host/network filesystem and Windows behavior are unverified. |
| SCH-07 | Fixed | Committed generation plus output manifest/checksum required for trusted delivery recovery. Interrupted, partial or untracked legacy output requires review. |
| SCH-08 | Fixed in code | Login, pool and query timeouts; known pre-generation failures retry within limits. Actual SQL Server cancellation/recovery needs integration verification. |
| SCH-09 | Partially fixed | Persist SMTP intent and acceptance; skip accepted recipients, bound retries, hold uncertain outcomes. Exactly-once delivery is not guaranteed. |
| SCH-10 | Partially fixed | Durable Process Validator recipient acknowledgements, failure visibility and bounded recovery. Existing global procedure/table-lock coupling remains unchanged. |
| SCH-11 | Fixed/preserved | Existing database safety restrictions retained. Remote Process Validator mutation/execution remains blocked by existing guards. Deployment approval is separate. |
| SCH-12 | Fixed | Rotating scheduler logs, execution/listener status, discovery gaps and read-only GET /health/scheduler. Health scans at most 1,000 journal summaries and reports truncation as degraded. |
| SCH-13 | Fixed | Application calendar computes next execution dates independently of legacy SQL display dates. No query changes. |

## Execution architecture

APScheduler retains 30-second interval discovery; this is not a conversion to cron-only wake-ups. Each discovery callback reads existing scheduling queries, computes eligible slots in the configured timezone and submits bounded work to its module pool. Per-slot filesystem locks coordinate participating instances. The worker rechecks current job eligibility, executes existing application/SQL paths with a timeout, commits generation, then persists its output manifest and delivery plan. Delivery uses a recipient journal; recovery does not regenerate a completed report. A crash in an uncertain generation or SMTP phase is held for operator review.

Process Validator uses existing Run and notification services. Its six frequencies are Daily, Monday Weekly, alternate-Monday Biweekly, first-day Monthly, first-day Quarterly and January 1 Yearly. Daily retains the existing 14:00 default. Other frequencies require a configured time; Biweekly also requires a Monday anchor. Jobs must already have JOB_STATUS enabled. No records were activated or edited.

## Controlled test results

| Group | Passed | Failed |
|---|---:|---:|
| New scheduler hardening | 41 | 0 |
| Existing report scheduler | 5 | 0 |
| Retirement regression | 173 | 0 |
| Payroll regression | 33 | 0 |
| Process Validator regression | 41 | 0 |
| Logging regression | 9 | 0 |
| Report extension regression | 8 | 0 |
| Backend total | 310 | 0 |
| Frontend Node regression | 41 | 0 |

Frontend production build passed, with the existing large-bundle advisory. Git whitespace validation passed. See guarded-test-results.json, individual logs, test-safety.json and integrity.json in this directory.

Tests actually exercised isolated APScheduler instances for all eight module flag combinations, controlled clocks for all six Process Validator frequencies, builder recurrence boundaries, real bounded worker threads, all three discovery adapters together, slow/failing workers, filesystem manifests, two spawned processes competing for one slot, and a killed generation process followed by restart recovery. Database/API adapters and SMTP were simulated. Positive, disabled, retry, exhaustion, uncertain acknowledgement, altered template, pending snapshot, timeout restoration and manual/payroll process overlap paths were covered. These results do not constitute a live SQL Server or full browser end-to-end pass.

## Files changed for this task

Backend additions: app/scheduler_calendar.py, scheduler_state.py, scheduled_mail.py, scheduler_runtime.py, process_validator_scheduler.py, audit_delivery_state.py and scheduler_health.py.

Backend updates: app/core/config.py, core/error_logging.py, db.py, main.py, report_scheduler.py, payroll_scheduler.py, payroll_source.py, routers/retirement_builder.py, routers/payroll_builder.py, routers/process_validator.py and process_validator_notifications.py.

Frontend updates: src/App.tsx and src/retirementBuilder.ts, using existing Status presentation without changing form fields.

Tests: backend/tests/test_scheduler_hardening.py, test_report_scheduler.py, test_retirement_procedure.py, test_report_extensions.py and frontend/tests/retirementBuilder.test.mjs. Evidence files reside in this directory. Other pre-existing working-tree changes were preserved.

## Configuration and operational requirements

No values below were applied to environment files. New Process Validator scheduler defaults off. Suggested non-daily time is 14:00 in the configured scheduler timezone, with Monday 2026-12-07 as the suggested biweekly anchor; these are recommendations awaiting deployment selection, not activated rules.

- PROCESS_VALIDATOR_SCHEDULER_ENABLED: opt-in; default false.
- PROCESS_VALIDATOR_SCHEDULE_TIME: explicit HH:MM for non-daily schedules.
- PROCESS_VALIDATOR_BIWEEKLY_ANCHOR: explicit Monday YYYY-MM-DD.
- RETIREMENT_SCHEDULER_ENABLED: default true, subject to master SCHEDULER_ENABLED.
- SCHEDULER_STATE_DIR: durable private shared location; default report output directory/scheduler-state. Every participating instance must see the same files and reliable advisory locks.
- SCHEDULER_COORDINATION_KEY: optional common identity for database aliases; identical database targets must share the coordination namespace.
- SCHEDULER_WORKERS_PER_MODULE: default 2, bounded 1–4.
- SCHEDULER_DB_TIMEOUT_SECONDS: default 30.
- SCHEDULER_MAIL_MAX_ATTEMPTS: default 3; SCHEDULER_MAIL_RETRY_SECONDS default 60.
- SCHEDULER_NOTIFICATION_BATCH_SECONDS: default 60, soft budget. Individual SMTP timeout and graceful shutdown still apply; active threads are not forcibly killed.
- DB_CONNECT_TIMEOUT_SECONDS and DB_POOL_TIMEOUT_SECONDS: default 10.
- AUDIT_DELIVERY_JOURNAL_ENABLED: default true.

MAIL_ENABLED remains the delivery switch. Journals contain sensitive report payloads and recipient information; protect and retain private state. Do not delete state or use isolated volumes expecting duplicate prevention. Historical output without a journal/manifest is deliberately not automatically migrated or resent. Existing manual report delivery is not retroactively converted into a guaranteed durable scheduled outbox.

## Blocked or unexecuted verification

Real SQL Server/SP execution, database row-lock overlap between manual and scheduled work, actual timeout cancellation, real SMTP acceptance/restart ambiguity, full browser workflows, multi-host/NFS/Windows locking, production capacity and soak testing remain unexecuted. No scenarios in this list are marked passed. Two local processes sharing one directory do not prove two complete deployed backends with independent volumes are safe.

Process Validator retains its existing global notification preparation and acknowledgement contract. Its database lock can still couple notification work; the application cannot remove that safely without changing the fixed legacy contract. Recovery beyond the original five-minute schedule window needs an explicit business policy. Uncertain SMTP outcomes need operator review rather than automatic resend.

## Integrity and go-live assessment

backend/query.brl, backend/.env and backend/.env.example match this task's initial hashes. No database records, structures, stored procedures, functions, views or triggers were changed through this work. No alternative SQL was introduced to bypass existing query behavior. No live schema comparison was performed because tests made no database connections.

All three modules have passing controlled application tests. Scheduled production go-live is **not yet signed off** for any module: complete the blocked integration checks and deployment configuration review first. Process Validator additionally requires explicit opt-in/time/anchor decisions and retains its remote-write restrictions. The backend remains intentionally stopped; current environment values must be reviewed before restarting. Standard project documentation was not revised under the application-code-only scope; this report records the new operational contract.
