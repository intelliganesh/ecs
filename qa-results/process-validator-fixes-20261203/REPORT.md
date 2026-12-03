# Process Validator — fixes and retest report

3 December 2026. **PV-APP-02–06: Fixed and retested.** Authentication and legacy findings were intentionally left unchanged. No fix required a database or SQL change.

## Fix results

| Bug | Status | Changes | Retest |
|---|---|---|---|
| PV-APP-02 | Fixed | Recognize SQL Server duplicate-key errors through both raw pyodbc and SQLAlchemy paths; return HTTP 409 with `Audit Name already exists`. Other integrity errors retain a generic conflict message. | Real local duplicate Create and Edit returned the exact message; same-record unchanged Save still worked; failed rename preserved original saved data. Driver/wrapped 2601/2627 and nonduplicate 547 tested. Browser showed exact message. |
| PV-APP-03 | Fixed | Correct Email Body help example to `#3#`. No template parsing/business rule changed. | Browser displayed corrected help; real notification procedure expanded `Name #3#` to the expected fictional column value. |
| PV-APP-04 | Fixed | Pass the Process Validator To/CC field error IDs to the existing email control; expose `aria-invalid` and associated descriptions. Optional prop preserves existing callers. | Empty Save produced `aria-invalid=true`, `aria-describedby=audit-to-error`; referenced error read `This field is required.` Supported multiple To/CC Save/reopen passed. Render tests also cover internal+external errors and unchanged optional callers. |
| PV-APP-05 | Fixed | Validate JSON response structures before storing/rendering list, catalog, detail, Save, Run and notification data. Reject malformed JSON/payloads into existing visible error handling. | Injected HTTP 200 object instead of array displayed a readable error and Retry, with navigation/grid shell intact. Restored response + Retry loaded records; filters/sort/pagination remained functional; no browser console errors. Unit checks cover null/object/string/bad row/invalid JSON/network failure and valid data. |
| PV-APP-06 | Fixed | Backend input validation rejects characters that cannot be encoded in the existing Windows-1252 varchar storage, before Save executes. No replacement, truncation or transliteration. | All nine fields rejected unsupported characters on POST and PUT; original saved record remained unchanged. Supported Western punctuation/accented text and exact length limits round-tripped; over-limit input rejected. Browser rejected Chinese/emoji, while `résumé € “QA”` reopened unchanged. Read-only column metadata confirmed code page 1252. |

## Files changed

Application sources:

- `backend/app/routers/process_validator.py`: duplicate exception mapping and character validation.
- `frontend/src/ProcessValidatorScreen.tsx`: placeholder example and Process Validator email error IDs.
- `frontend/src/processValidatorApi.ts`: runtime response validation and readable invalid-response errors.
- `frontend/src/App.tsx`: optional error-ID support on the shared EmailTagsInput. Only Process Validator supplies the new prop; other callers' behavior is unchanged.

Focused tests added:

- `backend/tests/test_process_validator_validation.py`.
- `frontend/tests/processValidatorFixes.test.mjs`.

QA harnesses, evidence and this report are under `qa-results/process-validator-fixes-20261203/`. Pre-existing user changes were preserved. No other module implementation was changed.

## Verification executed

| Layer | Result |
|---|---|
| Local API/database regression | **69 scenarios passed**, zero failed/blocked in this scoped rerun |
| Additional real local retest groups | **3 passed**: exact duplicate Create/Edit behavior, all-field character POST/PUT and Western/length boundaries, storage metadata verification |
| Backend Process Validator unit tests | **33 passed** |
| New frontend response/accessibility tests | **4 passed** |
| Existing Process Validator frontend render tests | **2 passed**; nine unrelated tests intentionally skipped |
| Frontend production build | Passed; Vite emitted its existing large-chunk advisory |
| Working-tree whitespace check | Passed (`git diff --check`) |
| Actual Chrome checks | Five requested defects retested; Save/Edit/Cancel/reopen, multiple recipients, Run, Preview, simulated Send, processed flag, malformed-response recovery, filtering/sorting/pagination passed |

Counts describe separate test layers and parameterized groups, not a new claim that all 146 original QA scenarios passed. The 69-scenario rerun excluded explicitly deferred authentication, the underscore legacy finding and unconfirmed stale-edit conflict policy. Two relevant test expectations were updated to the requested behavior: corrected placeholder syntax and unsupported-character rejection.

Commands included:

- Backend: `MAIL_ENABLED=false SCHEDULER_ENABLED=false PAYROLL_SCHEDULER_ENABLED=false .venv/bin/python -m unittest discover -s tests -p 'test_process_validator*.py'`.
- Frontend: `npm run build`; `node --test tests/processValidatorFixes.test.mjs`; `node --test --test-name-pattern='Process Validator' tests/builderApp.test.mjs`.
- Local transaction-enclosed QA: `suite.py` and `fix_retests.py` in this evidence directory.

A metadata-only QA probe initially hit the driver's unsupported sql_variant output type. Casting the metadata result to int in the QA probe resolved that harness issue. Application SQL, catalog and database objects were not changed.

## Complete manual workflow

Actual browser form Save → Edit/reopen → Run → Store XML Results → existing notification SP Preview → fake SMTP acceptance → original query 23 processing update **passed**.

The fictional browser case had two To recipients and one CC. Run returned one fictional employee row and amount 125.00. Snapshot 107 for fictional audit 358 was `N` before simulated delivery and `Y` afterward. Fake SMTP captured one message with the expected recipients, subject and expanded body. The mail-enabled flag was changed only in the isolated fake-SMTP test process to exercise the delivery branch; `.env` stayed unchanged. Schedulers stayed disabled. No actual email was sent.

[Before fake delivery](evidence/browser-before-send.json), [after fake delivery](evidence/browser-after-send.json), [browser HTTP trace](evidence/browser-api.ndjson).

## Restrictions and integrity

Final before/after comparisons confirm:

- Existing audit/source table records, column/index metadata and SQL module definitions unchanged.
- `backend/query.brl` unchanged: SHA256 `5367100c29b4c825e1fbb2f6f79761881f19569885f5ef78603e0de155ea9981`.
- Stored procedures, functions, views and triggers unchanged.
- No alternative application SQL introduced; original catalog queries and execution/notification logic retained.
- Environment files unchanged; no production connections or automatic scheduling.
- All fictional test rows rolled back; SQL Server identity counters can advance despite rollback.
- QA browser tab and QA servers closed/stopped; normal application services were not restarted.

[Final integrity evidence](evidence/final-integrity.json), [browser rollback integrity](evidence/integrity-after-browser.json).

## Remaining issues and limits

PV-APP-01 authentication is **deferred**, as requested. PV-LEG-01 underscore substitution and PV-LEG-02 active-employee filtering remain unchanged. Earlier business questions, real concurrency/crash/soak, full accessibility/zoom, production and actual inbox delivery were not newly certified by this task. There were no unresolved failures in the executed fix scope.

Windows-1252 validation deliberately rejects unsupported Unicode rather than promising full Unicode support; preserving those characters would require an approved storage contract change and was not attempted. The code page was verified locally; production was not accessed. Browser screenshots/DOM observations are present in the testing conversation; saved evidence contains API and DB results.

## Detailed evidence

- [69-scenario results](api-results.json), [regression log](evidence/regression.log).
- [Additional targeted API retests](fix-retests.json), [targeted log](evidence/fix-retests.log).
- [Verified storage code page](evidence/storage-codepage.json).
- Individual `evidence/TC*.json` retain request/response/assertion evidence.
