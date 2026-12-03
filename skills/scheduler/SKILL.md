---
name: scheduler
description: Analyze or change ESC scheduled report discovery, due-time evaluation and scheduler lifecycle.
---

# ESC scheduler workflow

Read the repository-root AGENTS.md first. This skill supports the current task and grants no additional execution permissions.

Read `backend/app/report_scheduler.py`, `payroll_scheduler.py`, FastAPI lifespan and config. APScheduler 3.11.3 BackgroundScheduler uses a memory job store. The application registers immediate then 30-second interval discovery callbacks; business report schedules are evaluated in `_scheduled_slot`, not individual cron triggers.

Process Validator now has opt-in discovery in `process_validator_scheduler.py`.
Automatic recovery rechecks activation; its unchanged global notification batch
pauses when a pending audit is disabled/missing. Manual delivery keeps its existing
semantics. `audit_execution.py` coordinates overlapping Runs and optional request
keys in shared private files. Never clear journals to force replay. Scheduler
overlap rejection is terminal for that scheduled slot: record `rejected` with
`already_in_progress`, not completion or uncertainty, and do not automatically
retry snapshot creation. Explicit pre-start rejections and proven pre-write
failures remain distinct; interrupted or potentially committed work still needs
review. A deliberate later manual request remains supported. See
`qa-results/pv-overlap-fix-20261203/REPORT.md` for retest evidence.
Scheduler
health separately reports actual scheduler process state and execution readiness;
incomplete metadata must degrade readiness. See the dated API follow-up and
`qa-results/scheduler-fixes-20261203/REPORT.md` for verification boundaries.

Distinguish dynamic APScheduler Event waits from fixed application SQL polling. Trace enabled-job SELECTs, timezone, five-minute window, frequency rules, locks, output completion markers and mail handling. Save APIs update SQL; they do not currently reschedule an APScheduler job. Changing to cron requires an explicit design for edits, restarts, missed runs and multiple workers; do not silently change this architecture.

Use isolated clocks/DB/files/mail mocks. Do not start a live scheduler or enable flags to inspect it. `MAIL_ENABLED` is the send gate, not the scheduler flag. Payroll requires its additional scheduler flag. Consider each backend process's independent scheduler when reviewing deployment.

Reference: [deployment](../../docs/DEPLOYMENT.md), [testing](../../docs/TESTING.md).

When the authorized work changes a documented contract or workflow, update the relevant README/docs/changelog/skill in the same task, following root AGENTS.md. Preserve dated historical evidence and distinguish source review from executed tests.
