# Outstanding scheduler runtime tests — 3 December 2026

**Completed feasible local tests without application-code, SQL, procedure or environment-file changes.** Results: **7 passed, 1 failed, 4 blocked scenario groups**. These are scoped scenario groups, not a rerun of the earlier unit-test catalog. No bugs were fixed.

## Results

| Scenario group | Result | Evidence/outcome |
|---|---|---|
| Two SQL-connected backend instances sharing durable state | Passed | Separate uvicorn processes, actual Payroll/PV routers and APScheduler initialization, same private state/report directories; one real scheduled payroll execution and one audit snapshot. |
| Retirement shared-state duplicate prevention | Passed, synthetic scope | Two backends requested the same synthetic report slot; one generation. Actual Retirement SP remained blocked and was never invoked. |
| Committed persistence and backend restart | Passed | Both backends stopped/restarted; saved history, XML results and Y flags persisted. Replaying an earlier request key returned the same committed Run ID without another snapshot or mail. |
| Payroll real manual/scheduled overlap | Passed | Two processes waited on the real SQL job-row lock. After release, both intended executions completed serially; SP entry/exit events did not overlap. |
| Process Validator real manual/scheduled overlap | **Failed status handling** | One manual snapshot only; scheduled request correctly rejected with 409, but was incorrectly classified as outcome-uncertain/review-required. Details below. |
| Ten-minute load/soak | Passed, bounded scope | 600.5 seconds, 120 paired PV cycles / 240 HTTP requests, 30 additional payroll manual Runs, no load-request failures. |
| Committed pending notification recovery after restart | Passed | Simulated rejection left the actual committed snapshot N. Two restarted instances retried delivery once, changed the same row to Y and created no replacement snapshot. |
| SQL connection, memory and thread stability | Passed, bounded scope | Backend SQL sessions stayed at 2–3 each, thread rows stayed at 9 each, post-warmup combined RSS range 68,172–84,440 KiB; no unbounded growth observed. |
| Deployment configuration/business readiness | Blocked | Explicit approved module flags/shared-state deployment and the PV timing/anchor/parity decisions remain necessary; no config was changed. |
| Real Retirement SP multi-instance/overlap | Blocked | Known hardcoded Syd dependency; no modification or bypass. |
| Cross-host/network filesystem and Windows coordination | Blocked | Only same-host macOS/POSIX shared-folder behavior was available. |
| Production-duration soak/capacity certification | Blocked | The bounded ten-minute run is not a multi-hour/day or production-load certification. Representative workload and duration/acceptance criteria are not established. |

Details: `consolidated-results.json`, `cases.json`, `soak-samples.json`, `events.jsonl`, `restart-recovery-results.json` and per-instance logs.

## Test environment and isolation

Two isolated FastAPI/uvicorn backend processes used the actual scheduler, API, query and procedure paths against **127.0.0.1:1433 / ecs**. The normal backend was not started. Test-only dependency injection supplied controlled application clocks, fixture-only schedule discovery, loopback simulated SMTP and procedure-entry tracing. Application source files were unchanged. This was not an unmodified production deployment or a production database test.

Dedicated committed fixtures were created through existing application queries, using known fictional local employees. Payroll jobs **7, 8, 9** and Audit Cases **595, 596, 597** carry prefix **DEPQA-3205721e**. All are now **disabled** and retained with their committed test results and evidence. Existing saved jobs, query rows and business records were not edited. New report-query rows were generated only for the new test jobs using the existing generator; existing SQL definitions were not changed.

Only the main dedicated schedules were automatically discovered. Other test fixtures were used for explicit manual/overlap/load actions. Retirement automatic SQL execution was disabled in the isolated configuration; its shared report-slot check used a clearly fictional synthetic CSV. No SQL Agent job-creation procedure was invoked.

All email used the local SMTP sink with the approved test@yopmail.com/new@yopmail.com recipient allowlist. **No actual emails were sent.** Real inbox testing was not repeated because it was unnecessary for these outstanding scenarios.

## Committed persistence and recovery

The initial two-instance run produced one payroll SP execution, Success history (“Generated 2 rows”), one PV XML snapshot and processed flag Y. Both backends then restarted against the same durable state. Counts and flags stayed unchanged. The same manual request key, replayed on the other restarted backend, returned committed Run **179** without a new snapshot or SMTP attempt.

A separate recovery phase created committed pending Run **301** for the dedicated main audit. The first simulated SMTP attempt was explicitly rejected. Both backends stopped. The controlled application clock advanced two minutes, preserving the original scheduled slot and its journal. Two restarted backends recovered the existing outbox/snapshot: **two SMTP attempts total (one rejected, one accepted), zero replacement snapshots, N → Y on the same row**. This verifies an acknowledged rejection path, not the uncertain-SMTP/crash-after-acceptance case; exactly-once delivery is not claimed.

The controlled application clock was in 2070 solely to exercise due-time/restart behavior without altering host/database time. SQL Server GETDATE remained real. This does not certify all legacy SQL date-calculation branches. No existing scheduling rule was changed.

## Load and stability

The soak issued paired same-key PV requests to both processes every five seconds, creating exactly one snapshot per logical cycle. **121 committed load-audit snapshots** remained: one pre-restart execution plus 120 deliberate soak executions. Accepted duplicate requests returned the cached result; overlapping conflicts could return 409. No unexpected request failures occurred. Thirty deliberately separate payroll Runs also completed.

The two backend SQL connection ranges were **2–2** and **2–3**. Thread rows remained **9–9**. After the first third of the run, RSS across both instances ranged **68,172–84,440 KiB**. The bounded QA criteria were a less-than-64-MiB RSS range and fewer than 12 additional thread rows after warmup; these are test criteria, not a production SLA. CPU capacity, production peak volumes and multi-day leak behavior were not certified.

Health correctly remained degraded because the known PV overlap review record was retained; the independent API/report workload still completed. That degraded state was not hidden or counted as healthy readiness.

## New application finding

**DEP-APP-01 — Known manual-overlap rejection is labelled uncertain scheduled execution**

- Module: Process Validator. Severity **Medium**, priority **P2**. Application-code fix is possible; no SQL/SP change is required.
- Reproduction: on instance A, start a manual Run for dedicated Audit Case 596. The test delays the real snapshot operation's return for two seconds while its transaction/request lock remains active. During that interval, invoke the actual scheduled worker for the same audit/slot on instance B.
- Actual: the manual request returned 200 and committed one snapshot (Run 180). The scheduled attempt returned 409 (“already running”) before its own snapshot execution. Nevertheless, its journal became `review_required` with “Audit outcome uncertain”. No duplicate snapshot or email resulted.
- Expected: accurately distinguish a known not-started overlap from an unknown database outcome. Whether the scheduled slot should then be skipped/coalesced or retried requires an established policy; this audit does **not** invent one.
- Root cause: `/Users/apple/Desktop/ESC/backend/app/process_validator_scheduler.py:47` catches every Run exception and marks uncertainty at line 51. `/Users/apple/Desktop/ESC/backend/app/audit_execution.py:25` rejects the conflicting request before calling its execution function.
- Impact: an avoidable review hold and degraded scheduler health for work whose own execution is known not to have started. The slot does not automatically recover after the manual lock is released.
- Evidence: `audit-overlap-evidence.json`, shared journal/metadata and instance logs. **No fix was made.**

## Process Validator legacy-rule investigation

The actual local module definitions were read from SQL Server metadata and exported as `legacy-create-job-current.txt` and `legacy-notifications-current.txt`. Related local SQL Agent schedule metadata was inspected read-only; it returned **no linked schedules** (`legacy-schedule-metadata.json`). No legacy .NET/Java dispatcher implementation was found in the repository. No production metadata was accessed, so effective production schedules cannot be inferred from this local copy alone.

| Question | Confirmed evidence | Unresolved decision |
|---|---|---|
| Non-daily time | The copied job procedure passes `@active_start_time=140000` in both create/update paths (lines 184 and 232): 2pm for all supported frequencies. | Confirm the intended business timezone relative to the original SQL Agent host. The current application is configured Asia/Kolkata; the local SQL Server reports UTC. Production host timezone is unknown. |
| Weekly / biweekly | Weekly interval bit 2 is Monday; biweekly recurrence factor is 2 (lines 84, 99–111). | A reliable concrete Monday anchor cannot be established. No linked local SQL Agent start date exists. The copied start-date expression is malformed for B/M (line 117); do not invent an anchor. |
| Monthly / quarterly / yearly dates | The copied procedure uses monthly frequency type 16 and interval 2, with recurrence factors 1/3/12. That encodes day 2, not day 1. Its quarter-date CASE also repeats July–September and omits October–December (lines 120–123). | The current app uses first-day dates, matching the earlier stated UI requirement (`scheduler_calendar.py:73`). Resolve this legacy-code/current-requirement conflict; neither production effective dates nor author intent are proven. No code was changed. |
| Disabled audits with pending notifications | The legacy update disables the SQL Agent job (`legacy-create-job-current.txt:209`). The notification procedure still selects all N snapshots and contains no JOB_STATUS filter (`legacy-notifications-current.txt:6`, joins at 17–20). | This proves disabling future collection does not itself clear pending rows. Whether the missing legacy dispatcher suppressed, drained or held those notifications cannot be established. Confirm the operational policy. Current application automatic delivery pauses the global batch when disabled pending work is present; manual semantics remain unchanged. |

SQL Agent argument meanings were checked against [Microsoft's sp_add_jobschedule documentation](https://learn.microsoft.com/en-us/sql/relational-databases/system-stored-procedures/sp-add-jobschedule-transact-sql?view=sql-server-ver17). These findings describe the copied definition, not a claim that production currently runs the same effective schedules. No SQL Agent registration procedure was executed.

## Configuration and go-live readiness

The local `.env` review found master scheduling and mail enabled, Retirement scheduling enabled by default, Payroll/PV module flags unset (default false), PV non-daily time and anchor unset, and no explicit shared state path. These are local file/default findings, not an inspection of production deployment configuration. The test services used their own isolated settings; `.env` was not edited. Starting the normal backend was deliberately avoided.

Before deployment, approve enabled modules, the persistent shared state/report paths and permissions, timezone and PV rule decisions. Every supported instance must use the same coordination namespace and storage with functioning locks. Same-host success does not prove NFS/Windows behavior or separate-volume safety.

| Module | Go-live readiness |
|---|---|
| Payroll Builder | Passed feasible same-host multi-instance, real SQL overlap, committed restart and bounded stability checks. **Conditional** on approved deployment configuration and representative longer-duration/capacity acceptance. |
| Process Validator | **Not signed off:** overlap-status finding, biweekly anchor, timezone/date parity and disabled-pending policy remain unresolved. Committed restart recovery itself passed. |
| Retirement Builder | **Blocked** by the unchanged hardcoded Syd dependency. Synthetic shared-state behavior passed; real SP/overlap certification remains unavailable. |

## Integrity and shutdown

All 46 captured application/source/protected-file hashes matched the task baseline. No application code, `.env`, existing SQL/query.brl, database structures, SPs or functions were changed. Local module definitions matched before/after and existing business-record fingerprints matched, excluding only the newly committed QA fixtures. No production or Syd access occurred.

All isolated backend and SMTP services stopped. Final SQL metadata showed **zero remaining test-backend sessions**. The six committed QA configurations are disabled; new test data/results are retained intentionally for evidence. The normal backend remained stopped. See `final-integrity.json`, `shutdown.json` and `recovery-shutdown.json`.
