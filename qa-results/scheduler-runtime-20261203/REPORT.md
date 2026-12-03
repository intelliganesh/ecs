# Independent scheduler runtime QA — 3 December 2026

**Result: not ready for unconditional scheduled go-live.** Controlled scheduler/transport tests passed broadly, but two confirmed application concerns and one duplicate-request requirement question remain. Real SQL Server/SP end-to-end execution was not tested. No application fixes were made.

## Results and scope

| Runtime scenario inventory | Count |
|---|---:|
| Total planned/reportable scenarios | 64 |
| Executed | 51 |
| Passed | 48 |
| Failed expectations | 3 |
| Blocked | 11 |
| Pending, unexecuted | 2 |

Additional regression rerun: **310 backend tests and 41 frontend tests passed**. These 351 existing tests are separate from the 51 new runtime scenarios and do not prove live database correctness. No browser full-flow pass is claimed.

See `consolidated-results.json` and `scenario-results.csv` for every scenario, outcome and limitation. Each enabled/disabled combination is one scenario; each module/frequency is another. This is a scoped inventory, not a claim of exhaustive coverage.

Actual runtime components used: APScheduler BackgroundScheduler threads and date/interval registrations, bounded module worker pools, real loopback SMTP protocol server and smtplib clients, real report files/journals/checksums, real concurrent HTTP requests to an isolated uvicorn service, two separate Python processes contending for a filesystem slot and termination/restart of one generation process. All SQL-dependent adapters used fictional in-memory results; pyodbc connections were prohibited. Existing unit tests were supplemental, not the sole test evidence.

Controlled business clocks were set to 14:00 Asia/Kolkata / 08:30 UTC. APScheduler's own wall clock remained real so the immediate discovery callbacks actually ran. Selected callbacks were advanced through the isolated scheduler API for repeated discovery; no production schedule was altered. Pure boundary probes checked one second early, on time, 299 seconds late and the exclusive 300-second boundary. These prove application eligibility calculations, not SQL Server timing accuracy.

## Individual and combined module results

| Module | Confirmed controlled runtime results | Remaining qualification |
|---|---|---|
| Retirement Builder | Automatic discovery/dispatch; D/W/B/M/MD fixtures; fictional CSV generation and local SMTP acceptance; rejection recovery without regeneration; uncertain send held; incomplete output held; pre-execution failure recovery; real inbox/attachment transport check | Database reader/report generation adapter simulated. SP calculations, real saved history and database manual/scheduled lock interaction blocked. |
| Payroll Builder | Same five recurrence flags, independent discovery/pool, fictional CSV/local SMTP pipeline, bounded rejection recovery, uncertainty/incomplete output handling, real inbox/attachment transport check | Real payroll SP, source data, totals and saved statuses blocked. Existing manual process guard regression passed; real SQL overlap unverified. |
| Process Validator | All D/W/B/M/Q/A fixtures; actual notification rendering with fake procedure cursor; local SMTP delivery and simulated processed acknowledgement; SMTP rejection recovery without new snapshot; actual YOPmail To/CC receipt | Real validation SQL/SP and stored XML/processed flag unverified. Recovery-after-disable and rapid-request concerns below remain. |

All eight module flag combinations executed through the actual scheduler initializer. Enabled callbacks ran automatically; disabled modules did not generate their fictional jobs. All three enabled together completed their per-module fixture runs. A nine-job burst completed after repeated discovery with one worker per module; bounded queue rejection deferred excess jobs until the next scan rather than losing them. A 0.2-second fictional slow job and independent worker failure did not stop other modules. This is not a production load/long-running-SP benchmark.

Twenty overlapping filesystem-slot requests generated one report; a later replay did not regenerate. Two separate Python processes generated one slot once using the same private state directory. A terminated generation process left partial output held for review on restart. These are genuine process/filesystem tests, not full multi-host backend/database tests.

The scheduler remains **30-second application discovery polling**. Tests did not convert it to dynamic per-business-job cron execution. Exact-to-the-second execution is not guaranteed by a polling architecture; discovery can occur up to roughly the polling interval later, with additional queue/SQL/SMTP time.

## Actual YOPmail delivery

Run identifier: **ESC-QA-20261203T110726-27c49**. All three isolated SMTP callbacks were scheduled for **3 December 2026, 16:37:28.995936 Asia/Kolkata**. Gmail accepted the messages; both approved YOPmail inboxes were opened and the exact identifier, content and corresponding messages inspected.

| Module | Expected SMTP messages | Submitted | SMTP accepted | Inbox copies observed | Duplicates observed | Missing observed |
|---|---:|---:|---:|---:|---:|---:|
| Retirement Builder | 2 | 2 | 2 | 2 | 0 | 0 |
| Payroll Builder | 2 | 2 | 2 | 2 | 0 | 0 |
| Process Validator | 1 | 1 | 1 | 2 | 0 | 0 |
| Total | 5 | 5 | 5 | 6 | 0 | 0 |

A Process Validator message has `To: test@yopmail.com` and `Cc: new@yopmail.com`, producing two inbox copies. Existing builder mail semantics send a separate To message to each subscription recipient, so each builder produced two messages. They have **no CC header**: the requested builder To/CC contract cannot be passed against the current existing recipient model without a functionality decision. No existing recipient configurations were modified.

Retirement and payroll CSV attachments were present in both inbox messages. One attachment per module was downloaded from the `test` inbox and matched the expected fictional CSV **byte-for-byte**, including the unique run identifier and 125.00 fixture amount. Copies are `received-retirement.csv` and `received-payroll.csv`; hashes are in `attachment-verification.json`. The `new` inbox attachment content was not separately downloaded/byte-checked. Process Validator body correctly contained fictional QA001, Medical/Optout and $125.00.

These are **scheduled SMTP transport checks, not database-driven end-to-end passes**. Builder callbacks used the existing `report_mail.send_report_email` with its supported `builder_name` argument containing a unique QA identifier. The regular hardened scheduler mail path has a fixed subject; its unchanged default subject was exercised in the local SMTP pipeline, not the real uniquely-labelled mail test. Process Validator used the real notification rendering/SMTP function with an in-memory procedure result. Real DB snapshots/history/flags were not updated. The Process Validator processed flag was simulated only.

Actual SMTP was allowed only inside the isolated delivery process. Every outbound envelope was checked against the two approved recipients before submission, including To/CC. Only fictional data was sent. Failure, timeout and concurrency probes used local simulated SMTP. The sender credentials were read privately from existing configuration, never printed or changed. Inbox duplicate counts are observations during this bounded verification window, not an exactly-once guarantee.

Screenshots: `yopmail-test-audit.png`, `yopmail-test-retirement.png`, `yopmail-test-payroll.png`, and corresponding `yopmail-new-*.png`. Cropped evidence excludes unrelated public inbox messages. Outgoing fictional MIME messages and transport records are retained in this directory.

## Findings — no fixes made

### RT-BUG-01 — Disabled audit can still enter queued notification recovery

- Module: Process Validator; severity Medium, priority P2; application code fix possible.
- Input: enabled daily audit 1201, initial notification failure, then status changed to false before its queued recovery worker executes.
- Reproduce: run `_run_audit` once at the controlled due slot with a saved run and notification error; make the current audit status false; invoke the already-queued recovery at +2 minutes.
- Expected: automatic worker rechecks activation and does not retry delivery after disable.
- Actual: `notification_batch(send=True)` was invoked even though the current mocked audit status was false.
- Evidence: `process-results.json`, case `RT-DISABLED-AUDIT-RECOVERY`.
- Root cause: `/Users/apple/Desktop/ESC/backend/app/process_validator_scheduler.py:34` checks status only for a new slot. Recovery at line 51 goes straight to the global notification batch at line 54.
- Practical boundary: normal discovery skips a row that was already disabled before discovery. This finding concerns stale queued/recovery work or a disable race, not every disabled row. The batch also has legacy global scope; eliminating all disabled-audit delivery effects may need a business decision consistent with that fixed contract.

### RT-RISK-02 — Concurrent manual Run requests create separate snapshots

- Module: Process Validator; severity Medium, priority P2; **business clarification / application-level duplicate-request risk**, not a proven change from legacy behavior.
- Input: five simultaneous HTTP POST requests for fictional audit 99101.
- Reproduce: run `http_probe.py`; it starts isolated uvicorn with actual routes and an in-memory snapshot adapter, then sends five concurrent requests.
- Expected by this QA duplicate-click assertion: one accepted execution or an explicit conflict for overlapping identical requests.
- Actual: five HTTP 200 responses, five distinct run IDs and five snapshot-adapter calls.
- Evidence: `http-rapid-evidence.json` and `http-results.json`. No real snapshots were inserted.
- Root cause: `/Users/apple/Desktop/ESC/backend/app/routers/process_validator.py:222` runs each request independently at lines 225–226 without request idempotency or an application overlap guard. Scheduled filesystem claims do not cover this route.
- Can application code address it? Yes, after agreeing whether identical concurrent manual requests are duplicates. Sequential intentional re-runs may be valid; no missing new feature is classified as a confirmed legacy defect. Browser-button suppression itself was not retested here.

### RT-BUG-03 — Scheduler health can report running with incomplete execution metadata

- Module: shared scheduler health; severity Low, priority P3; application code fix possible.
- Input: all enabled module discovery statuses healthy; a private fixture `.meta` file containing `{}`.
- Reproduce: run `health_probe.py`; keep an actual runtime active, record successful discovery and request `scheduler_health` with that fixture.
- Expected: incomplete execution metadata classified as degraded/unreadable.
- Actual: health returned `running`; execution fields were null.
- Evidence: `health-results.json`, `health-invalid-metadata-evidence.json`.
- Root cause: `/Users/apple/Desktop/ESC/backend/app/scheduler_health.py:21` accepts any dict and reads optional keys; line 28 flags only explicit review/unreadable phases. Required metadata fields are not validated.
- Impact: operator monitoring can miss incomplete/corrupt journal summaries. This test did not demonstrate duplicate execution or a corrupted actual report.

## Retest of SCH-01 through SCH-13

| Finding | Independent retest result |
|---|---|
| SCH-01 PV scheduling | Passed controlled six-frequency automatic dispatch and opt-in combinations; real SQL execution blocked; non-daily time/biweekly anchor must be configured. |
| SCH-02 Email recovery | Passed rejection recovery for both builders and PV without regeneration; real SMTP transport passed separately; uncertain outcomes held. Historical untracked output remains restricted. |
| SCH-03 Separate generation/delivery outcomes | Passed journal distinctions and saved-run response after notification DB connection failure using the real application connection wrapper. Live database history and UI full-flow display blocked. |
| SCH-04 Missed schedules | Passed existing exclusive five-minute eligibility boundaries and interrupted-work hold. No beyond-window backfill assumed or tested as supported. |
| SCH-05 Slow job isolation | Passed bounded worker, independent-module and nine-job repeated-discovery probes. Production slow-SP/load behavior unverified. |
| SCH-06 Duplicate scheduled execution | Passed 20-thread and two-process shared-directory slot claims. Full backend instances/multi-host locking blocked. |
| SCH-07 Incomplete generation | Passed interrupted writer and killed-process recovery; no automatic replay. Real SP partial-commit outcome blocked. |
| SCH-08 Timeout/recovery | Passed injected pre-execution failure recovery and driver-timeout restoration. Real SQL Server timeout cancellation blocked. |
| SCH-09 Duplicate mail risk | Passed known rejection retry, uncertain acceptance hold and bounded inbox observation. No exactly-once claim. Concurrent manual Run risk remains. |
| SCH-10 PV failure handling | Passed notification rejection recovery with one generation and simulated acknowledgement. Recovery-after-disable defect remains. Global legacy batch/lock coupling remains. |
| SCH-11 Safety restrictions | No real DB connections; production/Syd never accessed; existing application guards unchanged. Existing guarded regressions passed. |
| SCH-12 Visibility/logging | Runtime failure isolation/status/log evidence passed; incomplete metadata health defect remains. |
| SCH-13 Next execution | Existing controlled regression cases passed and next-execution entries were generated during runtime discovery. Full database/UI date display blocked. |

No finding is declared fully production-certified merely because its source or mocked test passed.

## Blocked and pending verification

The 11 blocked cases are listed individually in `scenario-results.csv`: real SQL/SP outputs, real audit snapshots/processed flags, builder history, retirement and payroll database overlap, full browser rapid-click flow, actual driver timeout cancellation, two full SQL-connected backends, multi-host shared storage, builder CC contract and complete database-driven scheduled YOPmail flow. A local SQL Server container was present, but it was not a dedicated approved isolated dataset; shared records were not mutated and schemas/objects were not created to make testing proceed.

Two pending unexecuted cases: long duration capacity/soak and Windows locking compatibility. They are not passed. Remote Process Validator writes remain restricted; production deployment approval is not inferred.

Legacy limits remain: five-minute schedule window; 30-second discovery polling; global Process Validator notification/acknowledgement scope and DB locking; SMTP and DB commits are non-atomic; uncertain outcomes need review. All instances need the same durable private state directory with working locks. Separate volumes are unsupported. No DB/SQL/SP changes are recommended here.

## Test-harness corrections and false-positive control

Initial harness attempts were retained rather than presented as product bugs. Patching the business clock originally moved APScheduler's initial wake-up into the future; the harness was corrected to keep APScheduler wall time real. A burst probe initially waited without a second discovery pass despite queue backpressure; the rescan retest passed. A concurrent claim probe reused an earlier output directory; a fresh isolated fixture passed. An SMTP harness patched the superclass initialization incorrectly; it sent zero messages before correction. A direct SQLAlchemy injection bypassed the real connection wrapper and falsely suggested a saved-run exception; retesting through the actual wrapper returned the saved run plus notification error correctly. The incomplete-metadata health probe was repeated with an active runtime to avoid a false pass caused by the runtime already being stopped. None of these corrections changed application code.

## Integrity, shutdown and readiness

All application/frontend source files, `backend/query.brl`, environment files and requirements captured at task start match their initial SHA-256 hashes; see `integrity.json`. Only QA scripts, fictional fixtures, reports and evidence were added under this QA directory; two attachment downloads also remain in Downloads. No database records or structures, SPs, functions, views or triggers were changed. No real database connection was made, so no live database metadata comparison is claimed. Existing working-tree edits were preserved.

All isolated schedulers, local SMTP servers and the isolated HTTP service were stopped. The normal backend was never started; port 8000 has no listener. `.env` remains unchanged.

| Module | Scheduled go-live readiness |
|---|---|
| Retirement Builder | Controlled application/SMTP checks passed; **blocked for final sign-off** pending real isolated SQL/SP, persistence/overlap and deployment checks. |
| Payroll Builder | Controlled application/SMTP checks passed; **blocked for final sign-off** pending real isolated SQL/SP, persistence/overlap and deployment checks. |
| Process Validator | **Not signed off**: real SQL/SP/status verification blocked, disable/recovery defect remains and concurrent manual Run semantics need clarification. |

No bug was fixed during this testing exercise.
