# Selected audit email-template preview

Implemented 3 December 2026. Selecting an audit and clicking Preview Notifications fetches the existing audit-details GET and displays its saved subject, To/CC and body in the modal. Original #N# placeholders remain visible, explained as SQL result column positions. No invented employee/column mapping is used, and saved templates/query/SP logic are unchanged. Preview is disabled without a selected row. Back returns to the same selection. Run and automatic sending are unchanged.

Six frontend tests and production build passed. Actual Chrome testing with a fictional API fixture verified pre-Run preview, placeholders #1#/#2#/#3#/#6#/#8#/#11#, recipients, Back and selection retention. Fixture logs show only GET /audit-cases and GET /audit-cases/90001 for this flow; no Run/notification POST occurred. No database or SMTP connections, actual mail, configuration changes or production operations. QA services stopped.

Files: frontend/src/ProcessValidatorScreen.tsx; frontend/tests/processValidatorFixes.test.mjs; docs/API.md; CHANGELOG.md. Historical QA reports preserved. This changes the dashboard action from pending-result preview to selected-template preview; the backend all-pending notification endpoint remains unchanged.
