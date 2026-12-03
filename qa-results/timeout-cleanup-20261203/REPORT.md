# Database timeout cleanup fix — 3 December 2026

**RT-NEW-01: Fixed through application code.** The original HYT00 error is preserved, failed physical connections are evicted, and owning transaction contexts unwind without attempting history writes on a broken session. No database/SP/query changes were required.

## Root cause and change

The ODBC driver could close a timed-out connection before the application's finally block restored its timeout. Restoration then raised ProgrammingError and hid the original OperationalError. Raw procedure/result readers had the same pattern, and cursor.close could also mask the primary failure.

`database_timeout` now recognizes HYT00/HYT01 through wrapped exceptions, invalidates timed-out SQLAlchemy connections and skips restoration on invalidated sessions. Healthy connections still regain their original timeout. The shared `database_cursor` context attempts cursor closure, preserves an existing primary failure if cleanup fails, and handles raw-cursor timeouts before transaction/savepoint cleanup. SQLAlchemy invalidation closes the physical session and discards it from the pool; closing the SQL session rolls back uncommitted SQL. The outer transaction contexts clear their application transaction state.

Both builder failure handlers re-raise timeout/invalidated-connection failures rather than writing a Failed history record through a broken transaction. Identity fetching also propagates timeout instead of treating it as an absent identity result. Existing successful SQL, result formatting, business calculations, scheduling and retry rules are unchanged.

## Files changed

Application:

- `/Users/apple/Desktop/ESC/backend/app/scheduler_runtime.py` — shared timeout detection, invalidation and cursor lifecycle.
- `/Users/apple/Desktop/ESC/backend/app/payroll_source.py` — Retirement/report procedure cursor uses shared cleanup.
- `/Users/apple/Desktop/ESC/backend/app/process_validator_run.py` — snapshot SELECT cursor cleanup.
- `/Users/apple/Desktop/ESC/backend/app/process_validator_notifications.py` — notification preparation cursor cleanup.
- `/Users/apple/Desktop/ESC/backend/app/routers/payroll_builder.py` — procedure cursor and failure-history handling.
- `/Users/apple/Desktop/ESC/backend/app/routers/retirement_builder.py` — raw query/identity cursors and failure-history handling.

Tests: `backend/tests/test_database_timeout_cleanup.py` (19 focused tests). Documentation: `docs/DEPLOYMENT.md` and `docs/TESTING.md`. QA scripts, fictional fixtures and logs reside in this directory. No frontend or form fields changed. Earlier unrelated working-tree changes were preserved.

## Verification

| Check | Result |
|---|---|
| Backend tests, including 19 new timeout tests | **345 passed, 0 failed** |
| Controlled three-module scheduler runtime suite | **31 passed, 0 failed** |
| Exact original local SQLAlchemy timeout reproduction | Passed; original OperationalError preserved |
| Actual local raw-cursor timeout inside a savepoint | Passed; primary driver error preserved |
| Fictional audit and snapshot writes before timeout | Rolled back; neither persisted afterward |
| Cursor / connection / transaction state | Cursor unusable after cleanup, connection closed, application transaction ended |
| Actual transactional data locks after timeout | **0** for the timed-out session |
| Real database timeouts in all three worker pools concurrently | Passed; subsequent diagnostic jobs executed in all three pools |
| Application lock/running-state release | Passed focused report-slot, audit-request, retirement active-state, payroll running-set and worker-capacity tests |
| Uncertain generation replay and mail suppression | Passed; same slot was held for review and not regenerated/emailed |
| Local unchanged Payroll Builder procedure regression | Passed; completion, output and Success history verified with simulated SMTP |
| Local unchanged Process Validator procedure regression | Passed; stored snapshot, notification preparation and processed flag verified with simulated SMTP |
| Real Retirement SP regression | **Blocked** by prohibited hardcoded Syd reference |

Evidence: `guarded-test-results.json`, `runtime-results.json`, `local-runtime-results.json`, `local-integration.json`, individual logs and `summary.json`.

The real database test used only loopback `ecs` and known fictional local Prism employees. It created dedicated audit/snapshot fixtures with existing application SQL inside a transaction, then used the read-only diagnostic `WAITFOR DELAY '00:00:03'; SELECT 1` under a one-second timeout. This diagnostic did not replace or modify an application query. A fresh connection verified fixture rollback, unchanged original table-content fingerprints, released transactional locks and successful SELECT execution. An initial probe counted ordinary database-level locks on a reused session ID; the corrected check distinguishes transactional data locks and records session ID reuse. That fixture correction was not an application defect.

Real worker-pool checks issued diagnostic SQL, not live business jobs. The 31 scheduler scenarios used fictional adapters/controlled clocks and simulated SMTP. These layers are distinct from the successful local Payroll/PV business-procedure regressions, which ran sequentially within rollback-only transactions. All dedicated business-test rows were rolled back; committed persistence across application restart was not established by those tests. SQL Server identity allocation may advance despite rollback; no reseeding or cleanup DML was performed.

## Retry and delivery safety

No new automatic retry was introduced. Existing pre-execution bounded retries remain; a timeout after generation has started remains an uncertain result held for review. A disconnected session is never transparently reconnected to continue the old transaction. A later job obtains a usable pool connection and runs independently. Accepted-recipient/outbox retry regressions passed with simulated mail.

Snapshot, report, notification and request journals/locks retain their existing protection. The tests verified release and subsequent legitimate work; they did not force an uncertain business SP to replay. Invalidation cannot undo work a stored procedure may already have committed internally. Such outcomes still require review. Exactly-once delivery is not claimed.

No actual SMTP connection or email delivery was used in this task. The healthy local integration produced three simulated messages. The controlled scheduler suite used its local SMTP sink; no message left the test services.

## Legacy/deployment blocker and readiness

`dbo.rjobbuilder` still references `Syd`. It was not executed, modified, rewritten or redirected through synonyms. Application safety restrictions were not bypassed. This is a **legacy/deployment dependency**, not part of the timeout fix; it remains documented in `docs/DEPLOYMENT.md`.

| Module | Current readiness |
|---|---|
| Retirement Builder | Timeout cleanup, application state and controlled scheduler regression passed. **SQL/SP go-live remains blocked** by the Syd dependency. |
| Payroll Builder | Timeout cleanup, worker recovery and local procedure/output/history regression passed. Production scheduling remains conditional on the existing deployment/shared-state and operational checks. |
| Process Validator | Timeout cleanup, worker recovery and local snapshot/notification/processed-state regression passed. Existing global-batch/disabled-audit behavior and deployment restrictions still apply. |

Outstanding checks remain: multi-host/network-filesystem and Windows coordination, long-duration load/soak, real SQL-backed manual/scheduled overlap, committed restart recovery, and full simultaneous SQL-backed execution across all three modules. They are not newly marked passed. No production go-live certification is implied by local tests.

## Integrity and shutdown

`backend/query.brl`, `.env` and `.env.example` match their task-start hashes. Local table-column metadata and all SQL module definition hashes match the prior verified snapshot. No database structures, existing saved SQL, stored procedures, functions, views or triggers were changed. No production or Syd database was accessed. Existing rows were preserved; only new rollback-only fictional fixtures were used.

All isolated scheduler/SMTP/worker test services stopped after completion. The normal backend was not started, and no live scheduled business jobs were activated. Port 8000 has no listener. The local SQL Server container itself was left running.
