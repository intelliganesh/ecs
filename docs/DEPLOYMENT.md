# ESC deployment and operations

Source baseline: 27 November 2026. This is a preparation guide, not an instruction to start services or change a deployment.

## Local setup

Frontend: React/TypeScript/Vite; install dependencies from `frontend/package-lock.json`. Backend: Python virtual environment, pinned `backend/requirements.txt`, Microsoft ODBC Driver 18 and SQL Server access. Settings load from `backend/.env` and environment variables; use `.env.example` as the non-secret reference.

`server.sh` can install dependencies, create a venv/config and start Uvicorn plus Vite. It is side-effecting, not a diagnostic command. Normal Vite configuration uses 5173 and proxies `/api` to `127.0.0.1:8000`; it may choose another port when busy. Verify the actual listener. A colleague must use the host's LAN address, not their own localhost. Do not expose the demo-auth app publicly.

## Configuration to review

- DB dialect/host/port/name/user/password, driver and certificate settings.
- `RETIREMENT_REPORT_PROCEDURE` and `PAYROLL_REPORT_PROCEDURE`: independently selected source procedures; restart backend after environment changes.
- Input/output/log directories and service account permissions.
- `CORS_ORIGINS` and API routing.
- `SCHEDULER_ENABLED`, `PAYROLL_SCHEDULER_ENABLED`, `SCHEDULER_TIMEZONE`.
- `MAIL_ENABLED` and SMTP settings. Keep mail false during local QA.

Do not copy credentials into documentation, deployment output or commits. Environment file contents do not prove a running process's effective values.

## Scheduler lifecycle

FastAPI lifespan starts APScheduler 3.11.3 BackgroundScheduler when enabled and shuts it down on exit. The job store is in memory, not SQLAlchemyJobStore. One immediate then repeating 30-second Retirement checker is registered; payroll has a separate opt-in checker. The interval is hardcoded in `report_scheduler.py`, not an env value. Callbacks query enabled SQL schedules and use `_scheduled_slot`; no individual business-job CronTrigger is registered.

APScheduler internally waits dynamically on its next task. Here that next task is the discovery interval. API saves do not wake/register an individual APScheduler job; committed schedules are discovered on the next successful check. `max_instances=1` and coalescing limit overlapping/catch-up checker executions. Output markers and locks guard execution, but do not treat these as a general distributed exactly-once guarantee.

Run one intentional scheduler-owning backend process. Multiple application workers can start multiple independent schedulers and multiply SQL polling. Restart recreates checker jobs from source; the application reads business schedules from SQL. The five-minute due window is not unlimited missed-run recovery.

## Hosted frontend/backend

`npm run build` produces static frontend assets. Production hosting must serve SPA routes and reverse-proxy `/api`; Vite's development proxy is not included in the build. Inspect `frontend/public/web.config` and any service templates before adapting them. Configure TLS, real authentication, least-privilege DB access, durable reports/logs and an approved operational recovery plan before production use. Do not run historical migrations or execute live reports as deployment smoke tests without permission.

## Code defaults versus deployment values

Code defaults in `core/config.py` are scheduler on, payroll scheduler off, timezone UTC and mail off. Retirement procedure defaults to `dbo.usp_CompanyPayrollReport`; payroll defaults to `dbo.payrolljobbuilder`. These are compatibility defaults, not proof of the configured/installed procedures. `.env` and process environment can override settings; `get_settings()` is cached. Do not publish the live `.env` as deployment evidence.

The default engine URL remains SQL Server/pyodbc even though a dialect field exists. Code-default certificate trust is true; review it for the actual deployment. Default input/output/log directories are backend-relative; keep them durable and access-controlled. Source references: [config](../backend/app/core/config.py), [scheduler](../backend/app/report_scheduler.py), [payroll scheduler](../backend/app/payroll_scheduler.py), [bootstrap](../server.sh), [Vite proxy](../frontend/vite.config.ts).

## Process Validator notification configuration

`PROCESS_VALIDATOR_NOTIFICATION_PROCEDURE` defaults to `dbo.syd_audit_return_data` and accepts a validated local schema/procedure name. Notification delivery uses existing MAIL_* SMTP settings, independently from SCHEDULER_ENABLED. Preview never sends; explicit sending requires MAIL_ENABLED=true. MAIL_ENABLED was left false with the supplied demo credentials in ignored backend/.env. Restart the backend after environment edits. No Process Validator automatic scheduling was added. Remote Process Validator delivery remains blocked; refer to API.md before enabling anything.
# Timeout cleanup and legacy Retirement dependency — 3 December 2026

Timed-out SQL sessions are now invalidated and evicted from the connection pool.
Their owning transaction contexts unwind; no failure-history write is attempted
on a discarded connection. Healthy sessions still have their prior query timeout
restored. Cursor/timeout cleanup must preserve the primary failure. An uncertain
generation remains held for review, not automatically regenerated or emailed.

The existing local `dbo.rjobbuilder` includes a hardcoded `Syd` database reference.
This remains a **legacy/deployment blocker** under the standing prohibition on
accessing Syd. Do not rewrite its SQL, change the SP, redirect it through synonyms,
or bypass application database guards to make a deployment test pass. Retirement
SQL/SP go-live certification remains blocked; controlled application-worker tests
do not certify that dependency. No normal backend or live scheduling was started
for timeout verification. See `qa-results/timeout-cleanup-20261203/REPORT.md`.

