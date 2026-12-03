# Local Process Validator configuration verification — 2026-12-01

Target: local `127.0.0.1:1433`, database `ecs`. The supplied **Optout and Medical** case was saved as Audit ID **1**, with one notification configuration. A missing Daily frequency reference was added locally. The case remains inactive and has no SQL Agent job identifier.

Verified through the isolated configuration API: Create, GET reload of every supplied field, Edit/Save, and restoration of the original description. SQL text, multiline email body and numbered placeholders round-tripped unchanged. See `result.json` for counts and assertions; `fixture.json` contains the supplied form values.

The SQL statement was stored as text and never executed. No stored procedure, scheduler job or SMTP delivery was invoked. The audit result table remained empty. The four local audit routine definitions, `backend/query.brl`, and the shared backend `.env` were unchanged. No production database connection was made by this verification.

This verifies configuration persistence only. Browser interaction, validation execution, scheduling and notification delivery were not tested. The supplied description says ACTIVE employees, while the supplied SQL does not explicitly filter `EC.EE_STATUS_CODE`; the SQL was preserved exactly as supplied.

## Local source setup

Four missing PRISM.EXPORT tables and one linked demo row per table were added on localhost on 1 December 2026. All 218 newly created columns were checked for exact names/order/types/nullability against the supplied definitions. Existing employee/client rows, query.brl and ecs routine definitions were preserved. See source_setup_result.json and source_tables.sql. No saved rule or procedure was executed; Run functionality remains unimplemented.

## Authorized demo delivery verification — 3 December 2026

The real local notification SP preview prepared one message for Audit Case 2 (Optout and Medical - Browser Test); preview rolled back its effects. Under explicit user authorization, an isolated process then used the demo SMTP account to send that notification to the previously supplied test To/CC addresses. Gmail accepted one message without recipient refusal. Existing catalog query 23 marked local snapshot 1 (MASTER_AUDIT_ID=2) from N to Y after acceptance. No test database repair or schema/SP/query-file change occurred. Production was not accessed.

The main backend/.env remains MAIL_ENABLED=false; only the isolated delivery process had mail enabled, with both scheduler flags false. The four local audit routine hashes match the earlier recorded baseline; all ecs module definitions and table column metadata matched before/after this delivery, and query.brl retains SHA256 5367100c29b4c825e1fbb2f6f79761881f19569885f5ef78603e0de155ea9981. See qa-results/process-validator-local-20261201/notification-delivery-20261203.json (contains no password).

This supersedes the earlier untested-real-SP/SMTP limitation for this one demo delivery. SMTP acceptance does not prove inbox arrival, which was not checked. The successful path covers saved local results, SP preparation, SMTP acceptance and processed flag update. Process Validator automatic scheduling, production execution and exhaustive legacy-rule/duplicate/retry compatibility remain incomplete or unverified. No code fixes were needed in this verification.
