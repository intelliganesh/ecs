# ESC changelog

This is a source-review baseline dated 27 November 2026, not a reconstructed release history. Entries describe the checkout and do not assert deployment or live database verification.

## Unreleased

- Preview Notifications now displays the selected audit's saved email template with original #N# placeholders, using the existing details GET without running a validation or notification batch.

- Process Validator manual Run automatically attempts all-pending notification delivery when MAIL_ENABLED=true, preserving saved results if notification preparation fails. Preview moved into a modal with Back only; the Send button was removed.

- Process Validator now permits the existing SP to process multiple pending snapshots per audit as one locked group; partial delivery still prevents processing acknowledgement. A 750ms same-audit Run click guard prevents rapid duplicate clicks. SQL catalog, SPs, database objects and existing pending records remain unchanged.

- Application branding is ESC; frontend package is `esc-frontend`.
- Retirement Builder provides General, Schedule, Mapping and Subscriptions steps.
- Payroll Builder adds Wage Mappings as step 5; Finish saves the complete job there.
- Shared controls include editable dataset mappings, File Settings, sorting and conditions. Payroll grouping is configured in File Settings.
- Tables/modal bodies have bounded scrolling and persistent headers; everyday text and feedback have readability improvements.
- Exports preserve the configured format extension and support separate Excel conversion.
- Scheduler uses APScheduler 3.11.3 with 30-second database-discovery callbacks, not per-report cron registrations.
- Added architecture, database, API, business, deployment, security and testing guides; shared workflow skills and agent-discovery links.

Future entries should identify behavior changes, verification and any compatibility impact. Do not record secrets, employee data or unverified production outcomes.

### Documentation audit — 27 November 2026

Clarified Payroll date/body and catalog contracts, wage validation, query rebuilding, source-specific dataset restrictions, code defaults, source evidence and test limitations. Added a same-task documentation maintenance rule to agent entrypoints and every shared workflow skill. No application or database changes.

### Local Audit Case schema — 1 December 2026

Created five empty audit tables, two procedures and two functions in local ecs
from supplied definitions. Local references target ecs, including the future
Agent step context. Verified metadata only; no execution, jobs, mail, live access
or application/query.brl changes. See docs/DATABASE.md for limitations.

### Process Validator UI — 1 December 2026

Added native ESC Audit Case listing and Add/Edit layouts using shared sidebar,
searchable dropdown and email-tag components. Four business table columns and
nine form fields; Add/Cancel navigation only. Per final user scope, no mock record
store, CRUD, simulated Run, API/DB/SP/query/config/scheduler/mail changes.
TypeScript lint, build and 34 frontend tests passed; desktop/mobile browser
checks covered menu/list/Add/Cancel, dropdown, email-tag and multiline controls.
The existing Vite chunk-size warning remains.

### Process Validator configuration APIs — 1 December 2026

Implemented frequency/list/detail/create/update endpoints and connected the UI.
Preserved query.brl/SPs; authorized runtime database qualifier remaps to local ecs.
Added single-notification editing guard, field/email validation and transactional
saves. Database labels provide frequency descriptions. Run remains disabled.
No seed, database query, API call, build, lint or test execution was performed
because the user explicitly deferred testing.

### Process Validator GET target selection — 1 December 2026

Allowed GET reads from configured Syd_Testing, retaining local-only writes and
blocking Syd. The approved runtime database-qualifier mapping now follows the
configured target. No query.brl, database, SP or configuration changes; no tests,
builds, API calls or database reads were executed.

### Process Validator module resolution fix — 1 December 2026

Renamed the API helper to processValidatorApi.ts to avoid a case-insensitive
resolution collision with ProcessValidatorScreen.tsx on macOS. The collision caused
a missing-export startup error and blank page. No database/config/query/SP
changes or API logic changes.

### Process Validator presentation — 1 December 2026

- Applied existing subscription email tag/input styling to Audit Case To/CC controls, including wrapping for narrow layouts.
- Added builder-style pagination for 10 Audit Cases per page with counts, Previous/Next controls and selection reset.
- Updated stale UI-loading assertions for the existing API integration. Build and all 34 frontend tests passed; browser rendering was not verified. No API, query, SP or database changes in this update.

- Process Validator audit-name shortcuts now reuse the builder `file-name-link` styling instead of an unstyled button. Edit navigation is unchanged.

### Local Process Validator source setup — 1 December 2026

- Added four missing source tables to local `prism.EXPORT` from supplied metadata, with one linked demo row each. Preserved the three existing employee/client tables. Exact column metadata verification passed. Production, application code, saved queries, query.brl and SPs were unchanged; no Run or mail occurred.

### Process Validator local manual Run

- Added POST audit-cases/{audit_id}/run, guarded local saved-SELECT execution and XML snapshot persistence. Connected the Run button with busy/error/success feedback and a result preview. Added sqlglot 30.36.0 for T-SQL validation.
- Verified 12 mocked backend tests, 34 frontend tests, build, and browser Run of local Audit Case 2: Run 1, one matching row. No mail, Agent job, SP invocation or production access. query.brl and saved rule SQL unchanged. Scheduling and notifications remain separate.

### Process Validator notification integration — 3 December 2026

- Added explicit all-pending preview/delivery API and UI using the existing configurable notification SP, existing SMTP helpers and catalog query 23. Preview rolls back flag changes; disabled mail prevents delivery. Successful audits are marked only after full SMTP acceptance. No scheduler added.
- Configured user-supplied demo SMTP in ignored backend/.env and commented previous active mail connection values; MAIL_ENABLED remains false. No real mail or procedure execution during development.
- 30 focused mocked backend tests, 34 frontend tests and frontend build passed. Existing queries/SP definitions unchanged. Live SP/browser/SMTP/inbox checks remain unperformed.

### Authorized local notification delivery verification — 3 December 2026

- Real local SP preview and one demo SMTP notification succeeded; Gmail accepted one message and unchanged query 23 marked snapshot 1 processed (Y). SP/module definitions, table column metadata and query.brl were unchanged. Main mail flag remains false; no production access. Inbox receipt and automatic scheduling remain unverified/incomplete. See the dated delivery evidence.
