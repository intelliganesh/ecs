# Process Validator — pending notification batch fix

3 December 2026. **Fixed in application code.**

## Cause and change

The existing `syd_audit_return_data` procedure already reads all N snapshots for an audit, UNIONs its resulting alerts and compares them with prior processed output. The Python guard incorrectly rejected more than one pending snapshot before invoking it. That count restriction was removed; missing audit references remain rejected. Existing locking, recipients/header validation, preview rollback and unexpected-flag checks remain.

No snapshot is deleted, discarded, merged, hidden or manually marked processed. The original query 23 still acknowledges an audit's pending group only after every prepared message for that audit is fully accepted. A partial delivery failure leaves that audit pending. Legacy comparison/placeholder behavior is unchanged.

The frontend now ignores another click on the same audit within 750ms as well as while a request is in flight. Later intentional Runs remain available. This handles the fast-response double-click case identified in final QA. It is a UI click guard, not an exactly-once cross-tab/API execution guarantee; repeated pending results are supported by the backend batch.

## Verification

- **37 backend tests passed**, including multiple snapshots, success, partial delivery failure, no-alert flags, missing audit references and existing manual Run/input contracts. SQL/SMTP mocked for these tests.
- **Four frontend response/accessibility tests passed**; frontend production build passed (existing bundle-size advisory).
- Actual local SP Preview of audit 1's **three existing pending snapshots returned HTTP 200 and one prepared notification**. No SMTP connection was opened; pending count stayed three. No send was attempted for the existing records.
- Real browser fast double-click on a fictional audit produced **one** request/snapshot. A later intentional Run produced one additional snapshot. Preview then succeeded with both fictional results pending and the existing audit's pending group, preparing two notifications according to unchanged SP output.
- Browser test data was rolled back; before/after hashes confirmed existing records, SQL module definitions and column metadata unchanged. Queries and environment files unchanged. No production connection, scheduler or actual mail delivery.
- Multi-snapshot successful delivery and partial failure were verified with mocks. No actual SMTP/inbox delivery or production processing was attempted.

## Files

Application: `backend/app/process_validator_notifications.py`, `frontend/src/ProcessValidatorScreen.tsx`.
Tests: `backend/tests/test_process_validator_notifications.py`.
Documentation: `docs/API.md`, `docs/TESTING.md`, `CHANGELOG.md`.

Evidence: [local preview](evidence/local-preview.json), [backend tests](evidence/backend-tests.log), [frontend tests](evidence/frontend-tests.log), [browser request log](evidence/browser-api.ndjson), [browser fixture state](evidence/browser-state.json), [integrity](evidence/final-integrity.json).

The initial unit-test invocation used the wrong working directory and failed imports; rerunning from backend succeeded. Historical QA artifacts remain untouched, including earlier rejected-batch expectations. This focused result does not claim a new full 146-case pass.

## Use

Load the updated backend (restart if it does not auto-reload), refresh the screen and choose Preview Notifications. Review the all-pending preview before choosing Send Notifications. No email has been sent by this fix task. Your existing three pending results remain available.
