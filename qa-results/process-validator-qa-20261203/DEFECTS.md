# Process Validator — Reproducible findings

Date: 3 December 2026. No fixes made. Reproduction must use isolated fictional fixtures, never production. Screenshots of the mobile form and blank-screen case are in the CUA conversation; saved API/DOM/DB evidence is linked below.

Six application-assignment items and two legacy-rule/function findings. These are present-implementation findings, not proof of regressions against an unavailable legacy UI. Stale-edit and preview-binding observations are intentionally listed as business clarifications in REPORT.md, not invented migration defects.

## PV-APP-01 — API does not enforce server-side authentication

- **Screen:** All Process Validator APIs
- **Classification:** Confirmed application security gap; legacy parity unknown
- **Severity / priority:** Critical before production exposure / P0
- **Input:** Requests without Authorization/cookies to GET list, POST create and POST run

**Steps to reproduce**

1. Use isolated QA API without signing in.
2. GET /api/v1/process-validator/audit-cases.
3. POST a fictional valid case, then POST its /run route.

**Expected:** Protected business APIs reject unauthenticated requests before reading sensitive rules or mutating/executing.

**Actual:** GET returned 200, Create returned 201 and Run returned 200 without server-side credentials.

**Evidence:** [evidence/TC003.json](evidence/TC003.json), [evidence/TC004.json](evidence/TC004.json), [evidence/TC005.json](evidence/TC005.json)

**Root cause:** Router has no authentication/authorization dependency. Frontend sessionStorage gate is not server authentication.

**Relevant source:** backend/app/routers/process_validator.py:137; backend/app/routers/process_validator.py:189; backend/app/routers/process_validator.py:201; frontend/src/main.tsx:9; backend/app/main.py:31

**Application-code-only fix?** Yes for server enforcement, once identity/role policy is defined. No SQL/SP/schema change is required to enforce authentication. Production perimeter protections were not evaluated.

## PV-APP-02 — Duplicate Audit Name is reported as service unavailable

- **Screen:** Add Audit Case / Save API
- **Classification:** Confirmed application error-mapping defect
- **Severity / priority:** Medium / P1
- **Input:** POST the identical fictional auditName twice

**Steps to reproduce**

1. Create one valid fictional case.
2. Repeat the same POST with the same name.

**Expected:** HTTP 409 or equivalent actionable duplicate-name validation; database remains available.

**Actual:** Second request returned HTTP 503: Unable to access Audit Case configuration.

**Evidence:** [evidence/TC062.json](evidence/TC062.json), [evidence/browser-observations.json](evidence/browser-observations.json)

**Root cause:** Identity insert uses a raw pyodbc cursor. pyodbc.IntegrityError reaches the generic OdbcError handler instead of the SQLAlchemy IntegrityError conflict branch.

**Relevant source:** backend/app/routers/process_validator.py:72; backend/app/routers/process_validator.py:174; backend/app/routers/retirement_builder.py:679

**Application-code-only fix?** Yes. Classify the existing driver constraint error correctly; preserve the existing unique constraint and queries.

## PV-APP-03 — Placeholder help suggests unsupported #3 syntax

- **Screen:** Add/Edit Audit Case — Email Body
- **Classification:** Confirmed application help-text defect
- **Severity / priority:** Low / P2
- **Input:** Email Body = Name #3

**Steps to reproduce**

1. Follow the displayed help and save body Name #3.
2. Run a fictional four-column result.
3. Preview through the real local notification SP.

**Expected:** Help documents valid syntax; intended third-column substitution can be achieved by following it.

**Actual:** Preview body remained Name #3. The implemented legacy syntax needs #3#.

**Evidence:** [evidence/TC023.json](evidence/TC023.json), [evidence/browser-observations.json](evidence/browser-observations.json)

**Root cause:** UI help omits the closing hash required by the existing function.

**Relevant source:** frontend/src/ProcessValidatorScreen.tsx:212; local ecs.dbo.return_email_data definition lines 7–30

**Application-code-only fix?** Yes. Correct the help text without changing the function or fields.

## PV-APP-04 — Empty required To error is not exposed on its input

- **Screen:** Add/Edit Audit Case — required To
- **Classification:** Confirmed application accessibility defect
- **Severity / priority:** Medium / P2
- **Input:** Blank form; click Save with To empty

**Steps to reproduce**

1. Open Add.
2. Leave To empty and click Save.
3. Inspect the To input accessibility attributes and visible validation error.

**Expected:** Required-To error is associated with the input and invalid state is exposed.

**Actual:** Visible This field is required.; input aria-invalid=false and aria-describedby=null.

**Evidence:** [evidence/browser-observations.json](evidence/browser-observations.json)

**Root cause:** EmailTagsInput checks invalid addresses, not missing required values; parent required error is not passed to the reusable input.

**Relevant source:** frontend/src/ProcessValidatorScreen.tsx:215; frontend/src/App.tsx:179; frontend/src/App.tsx:217

**Application-code-only fix?** Yes. Propagate required/error state and association; no new form field is necessary.

## PV-APP-05 — Malformed successful list response blanks the entire screen

- **Screen:** Audit Cases dashboard
- **Classification:** Confirmed application response-validation/resilience defect under fault injection
- **Severity / priority:** Medium / P2
- **Input:** HTTP 200 body {"unexpected":"not an array"} for audit-cases GET

**Steps to reproduce**

1. Use the isolated fault-response fixture.
2. Return the stated HTTP 200 body.
3. Reload Process Validator.

**Expected:** Show a controlled list error/retry state; preserve the shell rather than crash.

**Actual:** Blank screen; console TypeError: rows.filter is not a function. HTTP 503 recovery works separately.

**Evidence:** [evidence/browser-observations.json](evidence/browser-observations.json), [browser_server.py](browser_server.py)

**Root cause:** Client only casts JSON to a TypeScript type. Screen stores the object as rows and immediately calls rows.filter without runtime schema validation/error boundary.

**Relevant source:** frontend/src/processValidatorApi.ts:24; frontend/src/ProcessValidatorScreen.tsx:43; frontend/src/ProcessValidatorScreen.tsx:47

**Application-code-only fix?** Yes. Validate response shape and contain rendering failures. No evidence that the normal backend currently emits this malformed shape; this is fault-path hardening.

## PV-APP-06 — Unsupported Unicode is silently accepted and stored as question marks

- **Screen:** Add/Edit Audit Case — text fields
- **Classification:** Confirmed silent-data-loss behaviour; application validation gap over legacy varchar storage
- **Severity / priority:** High / P1
- **Input:** auditName/description/emailBody = QA261203 中文 العربية 😀

**Steps to reproduce**

1. Submit the Unicode fictional payload.
2. Read the API create/detail response backed by the database.
3. Compare with the submitted text.

**Expected:** Preserve input or explicitly reject unsupported characters; never return Save success with silent alteration.

**Actual:** HTTP 201 with stored name QA261203 ?? ??????? ?? and similarly altered description/body.

**Evidence:** [evidence/TC024.json](evidence/TC024.json)

**Root cause:** Master text columns are varchar with SQL_Latin1_General_CP1_CI_AS; application accepts unrestricted Unicode without storage-compatibility validation.

**Relevant source:** backend/app/routers/process_validator.py:78; frontend/src/ProcessValidatorScreen.tsx:208; local ecs.sys.columns/collation metadata

**Application-code-only fix?** Partly. An application guard can reject unsupported input without schema changes. Full arbitrary-Unicode storage is not promised under the fixed legacy schema; encoding/reinterpretation must not be introduced as an unauthorized workaround.

## PV-LEG-01 — Legacy placeholder function truncates and shifts underscore-containing values

- **Screen:** Notification preview / email body
- **Classification:** Reproduced legacy database-function limitation
- **Severity / priority:** High / P1 for legacy owner review
- **Input:** FirstName result = Avery_QA; template Employee #2# #3# (#1#) amount #4#.

**Steps to reproduce**

1. Create fictional rule returning Avery_QA, Tester, QA261203A and 125.00 in the established positions.
2. Run it.
3. Preview using unchanged syd_audit_return_data/return_email_data.

**Expected:** Full Avery_QA value and correct Tester/employee/amount substitutions.

**Actual:** Body: Employee  Avery   QA  ( Tester ) amount  QA261203A . — value split and later substitutions shifted.

**Evidence:** [evidence/TC095.json](evidence/TC095.json)

**Root cause:** return_email_data concatenates extracted values using underscore, then splits on underscore without escaping source values.

**Relevant source:** local ecs.dbo.return_email_data definition lines 22,27,31; backend/app/process_validator_notifications.py:85

**Application-code-only fix?** Not as a faithful correction to the fixed SP-produced content. Application can detect/block unsafe output; replacing its substitution semantics requires explicit business/legacy-contract approval. Do not modify the function under current restrictions.

## PV-LEG-02 — Saved active-employee rule returns terminated-status employee

- **Screen:** Manual Run — Optout and Medical
- **Classification:** Reproduced legacy saved-SQL/business-description mismatch
- **Severity / priority:** High / P1 for business/legacy owner review
- **Input:** Fictional employee status T, active MED enrollment and active OPTOUT payment

**Steps to reproduce**

1. Create fictional linked source rows only.
2. Set that fictional employee company status to T.
3. Run the supplied rule, with a fictional-employee isolation predicate on a new QA case.

**Expected:** If the stated active-employee description is authoritative, exclude this employee.

**Actual:** One matching row returned, including EE_STATUS_CODE=T.

**Evidence:** [evidence/TC092.json](evidence/TC092.json), [evidence/TC085.json](evidence/TC085.json)

**Root cause:** The saved SELECT projects EC.EE_STATUS_CODE but never filters it. The Python executor returns the SQL result as supplied.

**Relevant source:** saved Optout and Medical SQL in local SYD_AUDIT_INFO.SQL_TEXT; qa-results/process-validator-local-20261201/fixture.json; backend/app/process_validator_run.py:101

**Application-code-only fix?** No, under the preserve-business-logic restriction. Do not add a Python filter to secretly change the legacy rule. Business owner must confirm status semantics; any SQL correction is outside permitted fixes.

