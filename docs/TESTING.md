# ESC testing guide

Documentation baseline: 27 November 2026. Commands below were not executed as part of creating these guides. Earlier chat results are not evidence that the current checkout has passed every scenario.

## Safe default

Read [AGENTS.md](../AGENTS.md) and inspect relevant tests before execution. Prefer mocked DB/SMTP/scheduler dependencies. A test that imports an application may initialize settings/connections or invoke lifespan. Do not point mutation tests at production/shared databases. Setting scheduler/mail false does not stop tests from writing SQL if their database calls are not mocked.

From `frontend/`:

```sh
npm run lint
npm run build
node --test tests/*.test.mjs
```

From `backend/`, after inspecting test side effects:

```sh
MAIL_ENABLED=false SCHEDULER_ENABLED=false .venv/bin/python -m unittest discover -s tests
```

Inspect suite-specific payroll flag handling too. Do not execute `server.sh` as a harmless test runner.

## Coverage selection

- UI-only text/layout: type/lint/build and focused render/interaction checks; no live Save needed.
- Wizard changes: both builders, new/edit, step navigation, validation, draft retention and unchanged payloads. Payroll has five steps, Retirement four.
- Save/query generation: mock writes, confirm field keys/labels, H/D/T and dataset ordering; no regeneration of existing live jobs without authorization.
- Export changes: all six formats and seven filename combinations; single/multiple clients, merge/collision behavior, historical files, structured FIXED values and unchanged content.
- Scheduler: isolated clocks, SQL and file mocks; due windows, frequency boundaries, flags, duplicate markers and failure behavior. Do not start a live scheduler to prove a unit assertion.
- Mail: mocked SMTP and recipients; false gate, MIME/filenames and merge behavior. No actual delivery.

## Live QA and evidence

A live Save/Run, browser mutation or local seed requires current explicit scope. Job 60 has a special [testing guide](../skills/retirement-builder-test-skills.md) that applies only when that test is authorized; read it for baseline/restoration and its scenario matrix. Never extend those permissions to payroll jobs.

Record what was inspected versus executed, exact safe commands/results and unresolved blockers. Distinguish render tests, browser interaction, live DB checks and generated-file comparisons. Native Excel behavior needs actual Excel verification. Preserve reports and QA artifacts; do not claim every dropdown/format/SP path passed because compilation passed.

## Test source evidence

The suite contains synthetic payroll fixtures that prohibit live pyodbc access in [test_payroll_builder.py](../backend/tests/test_payroll_builder.py) and mocked scheduler cases in [test_report_scheduler.py](../backend/tests/test_report_scheduler.py). These do not certify every other test's safety; inspect newly selected tests before running. Frontend rendering tests are in [builderApp.test.mjs](../frontend/tests/builderApp.test.mjs). The npm `lint` script runs TypeScript `--noEmit`, not ESLint; build writes `dist`.

For documentation-only changes, check local links, skill frontmatter, symlink destinations and `git diff --check`. There is no need to start services, connect to SQL, run frontend builds or execute report jobs merely to validate prose. Source review and document checks do not prove deployed behavior.

## Process Validator manual-run verification — 1 December 2026

12 mocked tests in backend/tests/test_process_validator_run.py cover prohibited statements/remote targets, missing sources, exact saved-text execution, one-snapshot insertion, empty results, row/XML/preview limits, duplicate columns, multiple results, XML null/escaping behavior, timeout restoration and mail guard. Frontend build and all 34 tests passed. One explicitly authorized browser Run of local Audit Case 2 produced Run 1 with one matching row; a SELECT verified the XML row and unchanged disabled scheduling status. No mail was sent. See manual_run_result.json in qa-results/process-validator-local-20261201 and the Run contract in API.md. Other SQL shapes, concurrent repeated requests and production execution were not live-tested.

## Notification integration checks — 3 December 2026

30 focused mocked tests passed via `MAIL_ENABLED=false SCHEDULER_ENABLED=false PAYROLL_SCHEDULER_ENABLED=false .venv/bin/python -m unittest discover -s tests -p "test_process_validator*.py"`. All DB/SMTP calls in these tests are mocked or prohibited. Frontend build and all 34 Node tests passed. No live procedure execution, browser notification test, SMTP authentication or real email delivery was performed. See API.md for preview savepoint rollback, global batch scope, per-audit acceptance, ambiguous pending records and retry limitations. User-supplied demo SMTP is configured only in ignored backend/.env; mail remains false.

## Authorized demo delivery verification — 3 December 2026

The real local notification SP preview prepared one message for Audit Case 2 (Optout and Medical - Browser Test); preview rolled back its effects. Under explicit user authorization, an isolated process then used the demo SMTP account to send that notification to the previously supplied test To/CC addresses. Gmail accepted one message without recipient refusal. Existing catalog query 23 marked local snapshot 1 (MASTER_AUDIT_ID=2) from N to Y after acceptance. No test database repair or schema/SP/query-file change occurred. Production was not accessed.

The main backend/.env remains MAIL_ENABLED=false; only the isolated delivery process had mail enabled, with both scheduler flags false. The four local audit routine hashes match the earlier recorded baseline; all ecs module definitions and table column metadata matched before/after this delivery, and query.brl retains SHA256 5367100c29b4c825e1fbb2f6f79761881f19569885f5ef78603e0de155ea9981. See qa-results/process-validator-local-20261201/notification-delivery-20261203.json (contains no password).

This supersedes the earlier untested-real-SP/SMTP limitation for this one demo delivery. SMTP acceptance does not prove inbox arrival, which was not checked. The successful path covers saved local results, SP preparation, SMTP acceptance and processed flag update. Process Validator automatic scheduling, production execution and exhaustive legacy-rule/duplicate/retry compatibility remain incomplete or unverified. No code fixes were needed in this verification.

## Pending snapshot fix verification — 3 December 2026

37 focused Process Validator backend tests passed, including multiple pending snapshots, all-message acceptance before marking, partial failure, no-alert flags and missing audit references. Four frontend response/accessibility tests and frontend build passed. Real local SP preview succeeded with the three existing pending results (HTTP 200, one prepared notification, zero SMTP connections), leaving data unchanged. Browser testing confirmed one Run request for a fast double-click, a later intentional Run, and successful preview with both fictional snapshots pending. Fictional browser fixtures were rolled back. Existing table data, module/column metadata, query.brl and environment hashes matched the pre-fix baseline. No actual mail was sent. This focused fix does not certify the entire original 146-case catalog or resolve unrelated deferred findings.

## Automatic manual-Run delivery and modal preview — 3 December 2026

41 mocked Process Validator backend tests and five frontend tests passed, plus frontend build and whitespace check. Coverage includes committed Run followed by gated notification delivery, no-mail path, failed preparation preserving results, partial acceptance, mock SMTP/query23 acknowledgement and the new response contract. Browser UI fixtures verified a Back-only native preview modal, body scrolling with visible footer, Back/Escape close and automatic-delivery feedback. No DB or SMTP was connected during these checks; real automatic delivery and inbox arrival were not tested. See qa-results/process-validator-auto-mail-modal-20261203/REPORT.md. This supersedes earlier statements that Run never sends: it now attempts delivery when MAIL_ENABLED=true; scheduling remains separate.
# Timeout cleanup retest — 3 December 2026

`backend/tests/test_database_timeout_cleanup.py` covers cursor/timeout cleanup,
invalidation, primary error preservation, report-state/lock release and suppression
of replay after uncertain generation. `qa-results/timeout-cleanup-20261203` contains
the separate local SQL Server diagnostic: unchanged existing configuration SQL and
fictional rollback-only snapshot rows, followed by a one-second timeout. Verify
rollback and transactional lock release through a fresh connection. A server may
reuse the disconnected session ID, and a normal database-level lock on that new
session is not a retained transaction lock from the timed-out session.

Real diagnostic worker timeouts and subsequent SELECTs are not real business-SP
executions. Keep mail and normal scheduler startup disabled. Never run the
Retirement SP's prohibited Syd dependency as an incidental regression check.

