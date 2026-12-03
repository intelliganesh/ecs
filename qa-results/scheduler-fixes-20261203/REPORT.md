# Scheduler safety fixes and verification — 3 December 2026

The three requested issues are fixed and their focused retests passed. Scheduled go-live is **not unconditionally approved**: a separate real-driver timeout cleanup defect was discovered, Retirement Builder SQL execution remains blocked by its hardcoded Syd reference, and deployment/soak checks remain outstanding.

## Fix status

| Issue | Status | Application change and verified behavior |
|---|---|---|
| Disabled Process Validator recovery | Fixed | Fresh activation check before queued recovery. Automatic notification context also checks all pending audit IDs against the existing listing before procedure preparation/delivery. If any is disabled/missing, the whole legacy batch pauses without sending or acknowledging it. Manual delivery remains unchanged. |
| Duplicate manual Run requests | Fixed | Per-Audit Case cross-process filesystem lock rejects overlapping requests with HTTP 409. Optional Idempotency-Key stores completed responses and prevents replay after transport failure. UI retains its request key after failure, clears it after success and creates a new key for a deliberate later Run. Interrupted keyed work is held for review. |
| Misleading scheduler health | Fixed | Actual APScheduler process state, worker runtime state, discovery and execution readiness are separate. Incomplete/invalid metadata degrades health. Stopped or paused scheduler, disabled master or unsuccessful discovery cannot be execution-ready. |

Disabled-state clarification: the existing procedure is global, not per selected Audit Case. This fix does not filter its output, change SQL, mark excluded work processed or invent a new legacy rule. A pending disabled audit can therefore pause automatic delivery for other pending audits. Whether that legacy global batch should selectively ignore disabled cases remains a business decision. An SMTP submission already underway cannot be recalled by a later disable action.

## Changes

Application files:

- `/Users/apple/Desktop/ESC/backend/app/audit_execution.py` — new private request coordination/idempotency and automatic-delivery context.
- `/Users/apple/Desktop/ESC/backend/app/routers/process_validator.py` — Run header/coordination wrapper; existing Run/SQL behavior retained.
- `/Users/apple/Desktop/ESC/backend/app/process_validator_scheduler.py` — recheck activation and identify automatic notification calls.
- `/Users/apple/Desktop/ESC/backend/app/process_validator_notifications.py` — fail closed for automatic global batches containing disabled/missing audits, using existing listing query.
- `/Users/apple/Desktop/ESC/backend/app/scheduler_health.py` — metadata validation and distinct readiness fields.
- `/Users/apple/Desktop/ESC/backend/app/scheduler_runtime.py` and `report_scheduler.py` — expose actual APScheduler reference for health checks.
- `/Users/apple/Desktop/ESC/frontend/src/ProcessValidatorScreen.tsx` — request key lifecycle alongside existing synchronous click/in-flight guards.

Tests: new `backend/tests/test_scheduler_safety_fixes.py`; existing Process Validator Run/notification fixtures now isolate their coordination files. Targeted documentation updated in `docs/API.md` and `skills/scheduler/SKILL.md`. QA scripts/evidence are in this directory. Earlier unrelated working-tree edits were preserved.

No form fields or database objects were added. The new HTTP header is request coordination, not a business input. Coordination requires the same durable private state directory and reliable locks across all participating instances; separate volumes do not provide cross-instance protection. Responses in these files may contain sensitive preview data and must retain private filesystem permissions. There is no automatic journal-deletion policy or guaranteed exactly-once SMTP delivery.

## Test results

| Layer | Result |
|---|---|
| Backend regression and new safety tests | **326 passed, 0 failed** (16 new focused safety tests plus 310 existing tests) |
| Independent controlled scheduler runtime probes | **31 passed, 0 failed** |
| Frontend Node regression | **41 passed, 0 failed** |
| Frontend production build | Passed; existing large-bundle advisory remains |
| Concurrent HTTP manual Run retest | Five overlapping requests: **one HTTP 200, four HTTP 409, one snapshot-adapter call** |
| Browser rapid-click and subsequent Run | Double-click sent one request/created Run 1; subsequent deliberate click created Run 2. Keys differed. Replaying Run 1's key returned Run 1 without a third snapshot. |
| Local Payroll Builder SQL/SP integration | Passed with fictional transactional configuration, unchanged payrolljobbuilder, actual output and history |
| Local Process Validator SQL/SP integration | Passed with existing configuration queries, actual validation SELECT, snapshot storage, unchanged notification SP/functions and query 23 acknowledgement |
| Actual ODBC timeout | Timeout fired at approximately 1.007 seconds, but cleanup defect identified below; **not passed as complete recovery** |

The 31 runtime probes started actual isolated APScheduler instances for all eight module combinations and all builder D/W/B/M/MD and Process Validator D/W/B/M/Q/A fixture frequencies. All three ran together against simulated adapters and local SMTP, including bounded nine-job discovery, slow work and duplicate slot replay. Health readiness was checked against the actual scheduler reference. SQL-backed integration below was sequential, not a simultaneous three-module SQL Server certification. Boundary probes use controlled application clocks; SQL Server GETDATE was not changed.

Detailed evidence: `guarded-test-results.json`, `runtime-results.json`, `http-rapid-evidence.json`, `http-results.json`, `browser-evidence.json`, `browser-run.png`, build/test logs and individual safety tests. No unexecuted scenario is marked passed.

## Actual local SQL/SP verification

Only `127.0.0.1:1433`, database `ecs`, was connected. Local Prism source employees were checked to contain only the three known fictional IDs D00901/D00902/D00903. The global notification queue had no existing N snapshots before the test. Definitions were inspected before execution; SQL Agent job-creation procedures were not called.

New dedicated configurations were created with existing application SQL inside outer rollback-only transactions. Existing saved jobs/queries were not edited. The application transaction scopes used nested savepoints inside that test boundary. The normal backend/schedulers were not started.

**Payroll Builder:** a new fictional Bi-Weekly job used four existing mapping columns (employee ID, last/first name, earnings), client 901, and the two approved recipients. The real scheduler worker called unchanged `dbo.payrolljobbuilder` with scheduled run type S, generated two Detail rows and saved Success history with “Generated 2 rows.” The actual file contained fictional D00901/Avery Demo/1000.00 and D00902/Jordan Sample/1200.00. Store Results to Table was false, so this verifies report files and history, not a separate payroll result-table persistence contract. A YOPmail-downloaded copy matched the SQL-generated file byte-for-byte (`attachment-check.json`).

**Process Validator:** a new active fictional audit used existing query 17 and notification query 20 without changing their text. The existing validation SELECT read the fictional Prism sources and inserted one XML snapshot into SYD_AUDIT_DATA. Unchanged `syd_audit_return_data` and its existing functions prepared the message. Existing query 23 changed the dedicated snapshot's AUDIT_FLAG from N to Y after SMTP acceptance. Scheduler state became complete. The actual alert showed Avery Demo, D00901, Demo Medical Plan, $125.00 and CLID=000901.

Both the simulated-delivery and real-delivery integration passes completed. All dedicated configurations, history and snapshot rows were rolled back afterward. Original table-content fingerprints matched before/after. Consequently, real storage and flag transitions were observed **within a real transaction**; durable committed persistence across a restart remains unverified. SQL Server identity allocation can advance even when inserted test rows are rolled back; no identity reseed or cleanup SQL was performed.

Evidence: `local-integration.json`, `local-integration-real-mail.json`, local logs, report files and `integrity.json`. Earlier harness attempts failed before seeding (JSON fingerprint handling), or were rolled back (fictional sender configuration); no such fixture errors are counted as application failures.

**Retirement Builder:** real SQL execution was skipped. The existing local `rjobbuilder` definition contains hardcoded `syd.dbo.rjob_schedule_info` references. Executing it would violate the standing “never access Syd” instruction even though old local compatibility synonyms exist. No synonym, procedure, query or database setting was changed to bypass that restriction. Its application scheduler and delivery pipeline passed controlled fictional-source tests only.

## Actual approved YOPmail delivery

Real delivery was enabled only inside the isolated test process. Every envelope was restricted to test@yopmail.com and new@yopmail.com. Attachments/body were checked to contain the known fictional data before submission. `.env` remained unchanged. Failure and concurrency tests used simulated SMTP.

Run identifier: **FIXQA-113905**.

| Module | Expected messages | SMTP accepted | Inbox copies observed | Duplicates/missing observed |
|---|---:|---:|---:|---|
| Payroll Builder | 2 | 2 | 2 | 0 / 0 |
| Process Validator | 1, with To + CC | 1 | 2 | 0 / 0 |
| Retirement Builder transport-only | 2 | 2 | 2 | 0 / 0 |

The existing builder contract sends separate To messages to subscribed recipients; it has no separate CC header. That behavior was preserved. Process Validator used the requested To and CC headers. Five messages produced six inbox copies. Both inboxes were opened, exact current audit identifier and matching attachment names inspected; screenshots for the new inbox are retained. Inbox observations are bounded, not a duplicate-delivery guarantee.

Payroll Builder and Process Validator used the actual SQL-backed worker paths described above. Retirement's actual-email check used a clearly labelled fictional synthetic CSV through the hardened report slot/delivery pipeline; it did not execute its blocked SP. Real delivery was exercised sequentially; simultaneous three-module scheduling/delivery used the isolated simulated services, not three concurrent real SQL/SP executions.

## Newly discovered issue — not changed outside the three-fix scope

**RT-NEW-01: timeout cleanup masks original driver timeout.** Severity Medium, application-code fix possible.

A read-only local diagnostic ran `WAITFOR DELAY '00:00:03'; SELECT 1` under the application's one-second `database_timeout` context. This is test SQL, not an alternative application query or a modified query definition. ODBC reported HYT00 at approximately 1.007 seconds and closed the connection. At `/Users/apple/Desktop/ESC/backend/app/scheduler_runtime.py:19`, restoring `driver.timeout` raised ProgrammingError (“Attempt to use a closed connection”), masking the original OperationalError. A fresh pool connection successfully executed SELECT 1 after the test invalidated the closed handle.

Evidence: `actual-timeout.json`, `actual-timeout-final.log` and the original timeout log. This is not an SP or schema issue. It was reported rather than fixed because this task authorizes the three named fixes and repository instructions require reporting unrelated new findings. No complete actual timeout-recovery pass is claimed. The appropriate follow-up is an application cleanup/error-preservation fix, not SQL/SP changes.

## Earlier blocked/pending scenarios

| Earlier scenario | Current outcome |
|---|---|
| Real payroll SQL/SP output and history | Now verified for the dedicated rollback-only fixture |
| Real PV stored XML and processed flags | Now verified for the dedicated rollback-only fixture |
| Full browser rapid Run behavior | Now verified for PV with isolated in-memory SQL adapter; no real DB behind browser |
| Actual driver timeout cancellation | Executed; new cleanup defect remains, recovery partially verified only |
| Real retirement SP and its history | Blocked by hardcoded Syd access restriction |
| Durable committed storage/restart | Unverified; test rows deliberately rolled back |
| Real database manual/scheduled row-lock overlap | Still unverified; application Run guard/browser/HTTP and existing regression tests passed |
| Two full SQL-connected backend instances / cross-host shared storage | Still unverified; earlier two-process filesystem tests do not certify this deployment |
| Builder CC header scenario | Existing contract limitation, unchanged; no new field introduced |
| Full simultaneous SQL-backed three-module flow | Blocked by retirement dependency; simulated combined scheduling passed |
| Long-duration soak / Windows locking | Pending/unexecuted; current host cannot establish Windows behavior |

## Go-live readiness and integrity

All three requested application fixes are closed by their focused tests. Payroll Builder and Process Validator have stronger local SQL/SP evidence now, but **unconditional scheduled go-live remains blocked** by the newly discovered driver cleanup issue and the deployment checks above. Retirement additionally lacks permitted SQL/SP certification because of its Syd reference. Process Validator automatic delivery may pause behind a disabled audit's global pending batch; operator/business guidance is needed for that case rather than silently changing legacy semantics.

Local table-column metadata and all SQL module definition hashes matched before/after. `backend/query.brl`, `.env` and `.env.example` retained their task-start hashes. No database structures, existing SQL queries, saved existing report SQL, stored procedures or functions were modified. No production or Syd database was accessed. Test data writes were confined to newly created transactional fictional fixtures and were rolled back.

All isolated scheduler/SMTP/HTTP services have stopped. The browser QA service on 5186 was terminated, and the normal backend on 8000 was never restarted. Existing unrelated application changes and historical evidence were preserved.
