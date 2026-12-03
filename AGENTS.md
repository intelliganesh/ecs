# ESC project instructions

These instructions apply throughout this repository. Follow the current user's
task and restrictions; a documentation or analysis request does not authorize
application edits, database writes, report Runs or email delivery.

## Project map

- `frontend/`: React, TypeScript and Vite. `src/App.tsx` contains the application
  UI; `src/retirementBuilder.ts` contains Retirement Builder models/helpers.
- `backend/`: FastAPI, SQLAlchemy and Microsoft SQL Server through pyodbc.
  `app/main.py` is the API entrypoint; `app/core/config.py` loads settings.
- `backend/app/routers/retirement_builder.py`: Retirement Builder endpoints,
  validation, options and persistence.
- `backend/app/retirement_query_builder.py`: generated report-query fragments.
- `backend/app/retirement_procedure.py`, `retirement_results.py`: procedure output
  handling, formatting, grouping and report serialization.
- `backend/app/report_scheduler.py`, `report_mail.py`, `report_files.py`:
  scheduling, mail delivery and report files.
- `backend/query.brl`: existing SQL query definitions. `backend/config/options.xml`:
  configurable options, including Output File Name Format.
- `backend/tests/`, `frontend/tests/`: automated tests. `docs/`, `qa-results/`,
  `qa-evidence/`: analysis and QA documentation/evidence.
- `skills/`: project workflow and domain-reference documents. Use
  [retirement-builder-test-skills.md](skills/retirement-builder-test-skills.md)
  for authorized job 60 QA and
  [payroll-builder-skills.md](skills/payroll-builder-skills.md) for Payroll Builder
  analysis and implementation planning. These are project documents, not installed
  Codex skills; reading them grants no additional execution permissions.
- `README.md`: setup and historical behavior notes. Verify behavior against
  current source/runtime; some older descriptions may no longer match the code.

## Change boundaries

- Make only changes needed for the current task. Inspect the working tree first;
  preserve existing user changes and unrelated files. Do not reset, clean or
  revert them as part of another task.
- For read-only analysis, inspect code, files, logs, API GETs or DB SELECTs only.
  A stored procedure or API with a read-looking name may still write or send mail;
  inspect its effects before invoking it.
- Do not change DB values, schema, migrations, stored procedures or existing SQL
  queries unless the current task explicitly authorizes those changes. A code fix
  does not implicitly authorize a migration, data repair or live job execution.
- Do not create jobs, execute reports, trigger scheduled work, send email or
  perform manual database cleanup as an incidental verification step. Use the
  scope and authorization of the current task.
- Keep `MAIL_ENABLED=false` for local QA. Never enable or send mail for testing
  without an explicit task authorizing that delivery. Check effective settings
  before a live Run; do not silently modify `.env` to make a test proceed.
- Preserve generated reports and existing evidence. Do not delete them as cleanup.
  Keep credentials, `.env` secrets and sensitive payroll/SSN values out of commits,
  shared reports and chat output.
- Documentation-only tasks change documentation only. Do not start services,
  change configuration, connect to the DB or run jobs merely to edit a guide.

## Implementation and verification

- Read the affected flow before editing. Trace UI values through requests,
  validation, persistence and consumers; preserve compatibility with existing jobs
  unless a requested behavior change requires otherwise.
- Treat labels, stored values, source column names, client IDs and job IDs as
  distinct. Check the existing mapping/lookup contract rather than guessing.
- For Retirement Builder saves, preserve H/D/T record-type requirements and field
  ordering. Verify current procedure parameters, query fragments, date handling,
  sorting and formatting from code instead of assuming a historical contract.
- Keep query/config sources centralized where already designed. Do not introduce
  hardcoded substitutes for DB/XML dropdown values as a routine fix.
- Prefer focused tests with mocked DB/SMTP/scheduler dependencies. Inspect tests
  for side effects before running them; never point mutation tests at the shared
  database. Report blockers instead of bypassing restrictions.
- Existing commands, when relevant and safe for the requested work:
  - Backend, from `backend/`: `MAIL_ENABLED=false SCHEDULER_ENABLED=false .venv/bin/python -m unittest discover -s tests`.
  - Frontend, from `frontend/`: `npm run lint`, `npm run build`, and
    `node --test tests/*.test.mjs`.
- Check the actual running URL/port; Vite's configured default is 5173, while the
  commonly used local testing instance is 5174. Do not assume either is active.
  `server.sh` can install dependencies/create configuration/start services; do not
  execute it as a harmless inspection command.
- Verify outcomes appropriate to the change. Distinguish code inspection, mocked
  tests, UI behavior, live DB verification and actual generated-file checks.
  Do not claim an unexecuted scenario passed or a UI wait is an API measurement.
- Report changes, checks, confirmed issues, limitations and remaining work. Do not
  fix newly discovered unrelated issues without scope to do so.

## Retirement Builder report export contract

- Multiple Detail datasets have separate cards and `DataSetNo`/`ColSeqNo` order.
  Each card collapses independently, retains its visible field count when closed,
  and opens when Add Row is used.
  New D SELECTs carry a reserved fourth metadata projection (`__ecs_dataset_N`),
  removed before export, so SP cursor order is never used as dataset identity.
  Preserve business aliases and H/D/T record types: one H/T query per job and
  one D per dataset. Legacy results require unique confirmed query/column
  evidence; do not infer calculated field names or ambiguous result order.
  Automatic headers label each populated section, separated by a blank line.
  H/T queries and File Settings remain job-level. The exporter places configured
  trailer fields immediately after the Detail section with the same DataSetNo;
  a dataset without T mappings gets no trailer. This changes placement, not the
  SP's client/file totals calculation. Multiple datasets require the
  rjobbuilder source with Store Results to Table OFF; reject unsupported paths
  before invoking the SP. Generated-query metadata is an application contract,
  not a schema, query.brl or stored-procedure modification.
- Automatic headers use `RETIREMENT_HEADER_SOURCE=DETAIL_ALIGNED` by default.
  When Include Header Row is checked, labels and field formatting follow the
  confirmed D output column order so a stale/reordered H query cannot mislabel
  Detail values. Preserve validation for ambiguous mappings; never invent aliases.
  Unchecked retains configured H output. `SAVED_H` restores the former H-result
  behavior after backend restart. Existing H queries and the SP contract remain
  intact; this is a file-rendering policy, not a DB/query migration.
- Preserve the centralized `REPORT_FORMAT_EXTENSIONS` mapping in
  [retirement_results.py](backend/app/retirement_results.py): CSV/COMMA → `.csv`,
  PIPE → `.txt`, SEMICOLON → `.txt`, TAB → `.tsv`, TILDE → `.txt`, FIXED → `.txt`.
  The configured File Format selects the extension; do not assume all reports
  use `.csv` or change delimiters/content to match an extension.
- For changes to the report writers in `retirement_results.py` and
  [retirement_procedure.py](backend/app/retirement_procedure.py), verify filenames
  and serialization separately. Preserve H/D/T ordering, field formatting,
  FIXED positions/widths, all seven filename combinations, single/multiple-client
  grouping, merged names and collision handling. Replace only a supported final
  suffix; avoid duplicate extensions and preserve historical `.csv` files/access.
- In [report_scheduler.py](backend/app/report_scheduler.py), completion detection
  must recognize `.csv`, `.txt`, `.tsv` and the existing `.complete` marker.
  Verify with isolated mocks; do not trigger the scheduler incidentally.
- In [report_mail.py](backend/app/report_mail.py), preserve backend report names
  and attachment MIME metadata: `.csv` uses `text/csv`, `.tsv` uses
  `text/tab-separated-values`, `.txt` uses `text/plain`, with UTF-8 encoding.
  Historical FIXED output with structured fields retains `text/plain` metadata.
  Do not change recipients or delivery behavior as part of filename changes.
- In [App.tsx](frontend/src/App.tsx) and
  [retirementBuilder.ts](frontend/src/retirementBuilder.ts), use the filename
  supplied by the backend for normal downloads and the appropriate MIME type.
  Preserve the separate Download Excel conversion and `.xlsx` naming for input
  names ending in `.csv`, `.txt` or `.tsv`. Text exports do not guarantee automatic
  Excel column separation; native Excel PASS requires actual Excel verification.
- When changing export behavior, cover all six formats and all seven Output File
  Name Format choices, including single/multiple clients, merges, collisions,
  historical files and unchanged content. Follow current authorization and the
  testing guide; this contract grants no live Save/Run/mail permission. Database
  schemas, queries, stored procedures and mappings require explicit authorization.

## Job 60 testing workflow

For an authorized Retirement Builder edit/manual-Run test of **job 60**, read
[the job 60 testing guide](skills/retirement-builder-test-skills.md) before acting.
That guide contains its specific UI-only mutation rules, no-new-job restriction,
scenario matrix, mail controls, fresh-baseline capture and mandatory restoration.
Those job-specific permissions do not authorize edits or Runs for other jobs and
do not apply automatically to unrelated project work. The guide is a project
workflow document, not an installed Codex skill.

## Shared workflow skills and maintenance guides

Use the relevant `skills/<domain>/SKILL.md` for backend, frontend, database,
scheduler, report-generation, debugging, code-review or testing work. These workflow
skills are distinct from the existing dated domain-reference Markdown files.
`.claude/skills` and `.agents/skills` link to the same canonical directory.
Read `docs/ARCHITECTURE.md` and the matching focused guide for current source context.
No skill grants permission for DB/SQL/SP changes, job Saves/Runs or mail delivery.
Preserve all earlier safety, export and job 60 requirements in this file.

## Keep documentation aligned with changes

For every future requested change, check whether it changes the documented UI,
API/payload, validation, business rules, tables/queries/SP contract, configuration,
scheduling, exports, security, deployment, testing or workflow. Update the affected
README, focused `docs/*.md`, CHANGELOG and/or `skills/*/SKILL.md` in the same task
when necessary. Update AGENTS.md or CLAUDE.md when contributor instructions change.
Do not edit every document for an unrelated change or turn historical QA reports
into claims of newly executed tests. Record source evidence and verification limits;
never document planned behavior as implemented. Documentation maintenance does not
authorize application/DB changes, service startup, live Save/Run or mail delivery.

## Process Validator database boundary

Never access the Syd database, including read-only queries. Process Validator GET APIs may read configured Syd_Testing. POST/PUT remain
local-ecs-only; other targets including Syd stay blocked. The user authorized replacing only the [Syd]
database qualifier with the approved configured target ([ecs] locally or
[Syd_Testing] for GET-only live reference) at runtime for existing query IDs 15–23; this does
not authorize editing query.brl or SP definitions. Configuration APIs currently
use 15–22 only. Run, SP execution, SQL Agent operations, mail and frequency seeding
are separate work requiring current task authorization. At the user's request,
testing of the latest API integration was deferred; do not infer it passed from
the older UI-only checks.

### Local Process Validator manual Run boundary

A local manual POST /audit-cases/{audit_id}/run and UI Run action now exist. Follow docs/API.md for the limited seven-source SELECT subset, caps and snapshot semantics; tests are in backend/tests/test_process_validator_run.py. Actual local Run writes SYD_AUDIT_DATA and still requires current task authorization. MAIL_ENABLED=false keeps it results-only. With MAIL_ENABLED=true it commits the Run and automatically invokes the all-pending notification batch. It does not start SQL Agent or schedulers. Remote Run remains prohibited. Earlier deferred-test statements refer to the initial CRUD phase; dated evidence now includes the specifically authorized local manual Run, not production execution.

### Process Validator notification integration

The explicit all-pending notification batch and preview UI are now implemented; see docs/API.md. Manual Run now automatically processes notifications when MAIL_ENABLED=true; no automatic scheduler integration exists. The UI Preview is read-only in a modal with Back only. MAIL_ENABLED=false blocks send and preview rolls back procedure effects. The configured notification procedure can write flags; never treat it as read-only or invoke it incidentally. Query 23 may run only after full SMTP acceptance for that audit under the batch lock. Do not enable real delivery or test credentials against SMTP without current delivery authorization. SMTP acceptance and DB commits are not atomic; partial-send retries may duplicate messages without a durable outbox.
