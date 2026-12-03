# Process Validator — automatic Run delivery and preview modal

Implemented 3 December 2026.

- Manual Run commits the saved validation results, then automatically invokes the existing **all-pending-audits** notification delivery when MAIL_ENABLED=true.
- With MAIL_ENABLED=false, Run saves results without preparing/sending notifications.
- Response includes notificationBatch/notificationError and accurate SMTP acceptance counts. Failed preparation/delivery does not discard the completed Run. Existing SMTP/commit uncertainty and possible partial-send retries remain; no exactly-once guarantee was added.
- Preview always posts send=false and opens a native modal displaying subject, To, CC and body. Content scrolls independently; header/footer remain visible. Back/Escape closes it. No Send button remains.
- The backend notification endpoint remains for compatibility. No automatic scheduler integration was added.

## Verification

41 Process Validator backend tests passed, including Run→notification orchestration→mock SMTP→original query23 acknowledgement, disabled mail, partial failure and notification error after committed Run. Five frontend tests passed, including automatic-delivery response validation and Back-only modal rendering. Frontend production build passed with the existing bundle-size advisory; git diff --check passed.

Actual Chrome testing used fictional API response fixtures only: modal showed two long notifications, body scrolled, footer stayed visible (dialog height712.8px within810px viewport), Back/Escape closed, no Send buttons found, and Run displayed automatic-delivery acceptance feedback. Browser fixtures did not connect to SQL or SMTP. Preview fixture rejected any request other than send=false.

No real email, live Run, DB write, SP execution, production connection or environment-file change was performed for this task. The SQL catalog SHA256 remained 5367100c29b4c825e1fbb2f6f79761881f19569885f5ef78603e0de155ea9981. No SQL/SP/function/schema changes were made. QA services stopped. Existing user changes preserved.

This is scoped unit/integration-with-doubles and UI-fixture verification, not a live SMTP or full original 146-case certification. Initial frontend test invocation used repository-root cwd and failed module resolution; rerun from frontend passed.

Application files: backend/app/routers/process_validator.py; frontend/src/ProcessValidatorScreen.tsx; frontend/src/processValidatorApi.ts; frontend/src/styles.css. Tests: backend/tests/test_process_validator_run.py; backend/tests/test_process_validator_notifications.py; frontend/tests/processValidatorFixes.test.mjs. Contributor/API/testing/changelog documentation updated to reflect the new contract.
