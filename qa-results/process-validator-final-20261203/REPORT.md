# Process Validator — final regression verification

**Date:** 3 December 2026. **Decision: do not close full development/functional QA yet.** The five approved fixes pass, and the normal manual workflow passes, but a fast double-click Run failure was discovered. No code was changed during this verification.

## Original 146-case catalog

| Final status | Scenarios |
|---|---:|
| Passed | 89 |
| Failed | 1 |
| Blocked | 22 |
| Deferred / excluded | 9 |
| Pending final re-verification | 25 |
| **Total** | **146** |

These are final-verification counts, not a replacement for the historical test execution record. Earlier passed cases not fully rerun in this final exercise are conservatively **Pending**, not automatically carried forward as passes. Partial UI checks are not counted as complete multi-variant scenarios. This explains why this count differs from the earlier consolidated report. Previous outcomes are retained in the `previousStatus` column of the [146-case ledger](test-results.csv).

Executed this turn: **78 local API/database catalog scenarios passed**, 11 browser catalog scenarios passed, and one browser catalog scenario failed. Additionally, three parameterized targeted local retest groups, 33 backend unit tests and six frontend tests passed. Supporting tests are not added to the 146-case catalog count.

## Approved bugs

| Bug | Final result | Evidence |
|---|---|---|
| PV-APP-02 | Fixed, retest passed | Duplicate Create/Edit returns 409 with exact `Audit Name already exists`; unchanged self-save succeeds. Browser duplicate rename shows that message. |
| PV-APP-03 | Fixed, retest passed | Browser help shows `#3#`; existing procedure expands positional values correctly. |
| PV-APP-04 | Fixed, retest passed | Empty To exposes `aria-invalid=true` and `aria-describedby=audit-to-error`; referenced required-field error exists. |
| PV-APP-05 | Fixed, retest passed | Injected malformed successful list response shows error/Retry instead of white screen; Retry recovers after valid response is restored; console errors absent. |
| PV-APP-06 | Fixed, retest passed | Unsupported characters rejected in all nine input fields for POST/PUT; supported Western characters and length boundaries round-trip; rejected edits leave saved data unchanged. |

[Additional targeted retests](fix-retests.json), [browser observations](evidence/browser-observations.json), [backend tests](evidence/backend-tests.log), [frontend fixes](evidence/frontend-fixes.log).

## Core regression results

- Existing nine form fields preserved; required/optional, empty, invalid-type, multiline, whitespace and length boundary scenarios passed.
- All six frequency values, **36 frequency edit transitions** and **25 broad To/CC combinations** passed through the local API/database. Browser dropdown search/no-match recovery and basic keyboard selection also worked; the full original keyboard matrix is still incomplete.
- Save/Edit/reopen, exact field persistence, multiple recipients, duplicate handling and rollback/error paths passed. Browser Cancel discarded an unsaved Description edit.
- Result counts, columns, values, XML, empty/repeated output, key-based comparison and execution caps passed for the executed original scenarios.
- Existing original-rule positive and four exclusion fixtures passed. The two explicitly excluded legacy findings were not retested or modified.
- Notification preparation, disabled-mail guard, simulated SMTP acceptance/refusal/fault handling and processed flags passed in the safe API suites.
- Fresh browser malformed-response recovery, filtering/no-match and basic sorting/page transitions passed. Complete original grid matrices, mobile/zoom/accessibility and other listed pending cases were not relabelled as passed based on these partial checks.

[API scenarios](api-results.json), [business/output scenarios](business-results.json), [error paths](error-results.json), [execution log](evidence/regression.log).

## Complete single-click manual workflow — passed

A fresh fictional local case was saved through the browser, then Run was clicked once. The real saved SELECT produced one fictional row: EmployeeId `QA261203A`, FirstName `Avery`, LastName `Tester`, Amount `125.00`. The application stored XML, invoked the existing notification procedure for Preview, and then exercised simulated SMTP delivery. One message was accepted by fake SMTP, and the original processing query marked snapshot 164 for fictional audit 569 as `Y`.

**Save → Run → Store Results → Prepare Alert → Simulated Delivery → Mark Processed: passed.** Real mail was never sent. [Captured workflow state](evidence/workflow-state.json).

## Failed scenario: TC121 / PV-REG-01

**Title:** Fast double-click Run creates two pending snapshots and blocks notification preparation.

**Severity / priority:** High / P1. **Classification:** Application interaction/execution reliability finding. Newly uncovered timing variant; it is not established that the five recent fixes caused this behavior.

**Reproduction:** In the isolated browser fixture, save/select fictional `QA261203 Final Regression`, then rapidly double-click Run with normal fast local responses and no artificial delay. Select Preview Notifications afterward.

**Expected:** One user double-click should not unintentionally enqueue two runs and leave the notification batch unusable. The original TC121 tested duplicate-click protection under artificial delay; that narrower variant was insufficient.

**Actual:** Two POST requests to `/api/v1/process-validator/audit-cases/568/run` returned HTTP 200 in 36.67ms and 20.04ms. They produced snapshots 162 and 163, both `N`, for fictional audit 568. Preview then rejected the batch: `Multiple pending snapshots exist for an audit. This legacy batch cannot safely distinguish them; no mail was sent.` No email was sent in this failed scenario.

**Evidence:** [Two pending snapshots](evidence/double-run-state.json), [two Run requests](evidence/browser-api.ndjson). Relevant browser interaction and displayed error are captured in the testing conversation.

**Identifiable cause:** `frontend/src/ProcessValidatorScreen.tsx:68–76` guards only while a request is in flight. A fast first response releases the guard before the second click; the second POST is then allowed. `backend/app/routers/process_validator.py:219` invokes `run_snapshot`; each accepted request stores a snapshot in `backend/app/process_validator_run.py:118`.

The existing ambiguous-batch safety rejection behaves as designed. The new failure is the unintended duplicate Run action, not a request to change that legacy batch guard. Application-level prevention should be reviewed in a separate authorized fix task. No SQL/SP change is proposed or made here.

After retaining this evidence, the isolated fixture transaction was rolled back and recreated. The clean single-click workflow above passed. No existing record was repaired or deleted.

## Blocked, deferred and pending

**22 blocked:** unknown-route/key/deduplication/versioning policies, preview binding and stale-edit business decisions; missing-source destructive tests; true concurrent/lock/crash/load behavior; incomplete keyboard/screen-reader/zoom environments; unavailable legacy UI. Individual reasons are in the ledger. These are not all confirmed bugs.

**9 deferred/excluded:** authentication/roles (TC003–006), automatic scheduling (TC048), the two legacy findings (TC092/095), actual external email delivery (TC120), and persistent history with no established existing requirement (TC132).

**25 pending:** TC009, TC011, TC028, TC032, TC041, TC046, TC049–053, TC055–057, TC059, TC070, TC117–118, TC122, TC127, TC135, TC137–140. Some had prior passing evidence or partial checks this turn; none receives a fresh full pass without completing its original scope. TC059/117/140 were never certified in the original audit either.

## Integrity and closure

No application code, configuration, database schema, existing SQL catalog, stored procedure, function, view or trigger was changed. No production connection, real email or scheduler execution occurred. Fictional fixtures were transaction-enclosed and rolled back. Existing table data and object metadata match the starting baseline. SQL Server identity counters may advance despite rollback. QA services were stopped; normal application services were not restarted.

[Final integrity verification](evidence/final-integrity.json).

**Closure:** The five-bug fix scope can be accepted. **The manual module should not receive unconditional development/functional closure yet**, because TC121 remains failed and the catalog still contains blocked/pending verification. Normal single-click functionality is working; this is not a clean 146-case sign-off.
