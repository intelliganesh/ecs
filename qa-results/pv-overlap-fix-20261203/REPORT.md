# Process Validator overlap classification fix — 2026-12-03

Status: **Fixed and retested.**

## Root cause and behavior

The scheduler's catch-all exception handler treated a known per-audit lock rejection as an uncertain snapshot/delivery outcome. The Run coordinator now signals known rejection explicitly. The existing per-audit filesystem lock and request-key protection remain in place.

| Outcome | Recorded behavior |
|---|---|
| Rejected before processing | `rejected` / `rejected_before_start`; no automatic replay |
| Another Run owns the lock | `rejected` / `already_in_progress`; no run ID, completion or automatic replay |
| Currently executing | `generating` / `in_progress` |
| Proven failure before snapshot write | `failed`; no automatic replay |
| Snapshot generation succeeds | `succeeded`; existing delivery status/recovery remains separate |
| Interrupted or possibly committed execution | `review_required` / `uncertain`; no snapshot replay |

Generic HTTP errors are not assumed to be lock rejections. Explicit snapshot stages establish the known pre-write boundary. Existing uncertain journals are not automatically repaired or replayed. A deliberate subsequent manual Run with a new request key remains permitted.

## Application files changed

- `backend/app/audit_execution.py`: typed outcomes and stage-aware request coordination.
- `backend/app/routers/process_validator.py`: marks preparation and successful commit boundaries.
- `backend/app/process_validator_run.py`: marks rule processing and the snapshot write boundary; SQL text unchanged.
- `backend/app/process_validator_scheduler.py`: records distinct terminal rejection/failure states and preserves uncertainty for ambiguous outcomes.
- `backend/app/scheduler_state.py`: exposes execution outcome metadata and prevents rejected-slot replay.
- `backend/app/scheduler_health.py`: recognizes validated rejection metadata without falsely classifying it as uncertain.

Added `backend/tests/test_audit_execution_outcomes.py` (12 focused tests). Updated the scheduler workflow reference. QA harnesses, results and logs are retained in this directory. Pre-existing unrelated working-tree changes were preserved.

## Verification

| Check | Result | Evidence |
|---|---|---|
| Actual manual/scheduled overlap across two isolated backend processes sharing state | Passed | `overlap-runtime-results.json` |
| Local SQL snapshot persistence and unchanged notification SP processing | Passed: first Run created snapshot 302, processed flag Y; later deliberate Run created 303 without another notification | `retest.py`, `events.jsonl`, `overlap-runtime-results.json` |
| Discovery and repeated worker invocation after rejection | Passed: one snapshot and one simulated message remained; no automatic replay | `overlap-runtime-results.json` |
| New deliberate manual execution after overlap | Passed | Same evidence |
| Focused backend regressions across all three modules | 357 passed, 0 failed/errors/skipped | `guarded-test-results.json` |
| Controlled-clock scheduler runtime regressions | 31 passed, 0 failed | `runtime-results.json` |
| All eight module combinations, configured frequencies, concurrent nine-job burst, claim/restart and schedule-window boundaries | Passed with simulated business execution and local SMTP sink | `runtime_probe.py`, `runtime-results.json` |
| Protected files and existing local business records | Unchanged | `integrity.json`, `shutdown.json` |

The 31 scheduler probes used simulated DB/report operations and 63 messages accepted only by a local SMTP sink. They do not establish actual Retirement or Payroll SP execution. The overlap retest used actual local SQL and the unchanged Process Validator notification path with a fake SMTP transport. No real emails were sent; YOPmail receipt was not tested.

The dedicated fictional audit 598 and its test snapshots were retained; the audit was disabled after testing. Existing unrelated records were fingerprinted before/after and remained unchanged. Isolated services were stopped. The normal backend was not restarted; port 8000 had no listener at final inspection.

## Restrictions and remaining blockers

- No database structures, existing SQL queries, `backend/query.brl`, stored procedures, functions or `.env` were changed. SQL module definitions were identical before/after. No production access occurred.
- Retirement's hardcoded `Syd` dependency remains a legacy/deployment blocker. It was neither invoked nor bypassed.
- Previously unresolved Process Validator non-daily timing/biweekly anchor and disabled-audit pending-notification policy require established business/deployment decisions; this fix does not invent those rules.
- Cross-host shared-folder locking and extended production-duration soak remain outside this focused retest.
- This defect is closed. Overall module go-live approval remains subject to the existing blockers and deployment checks; these tests do not grant blanket readiness.
