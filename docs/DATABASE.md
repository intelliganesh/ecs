# ESC database reference

Source baseline: 27 November 2026. No live database connection or schema verification was performed to write this guide. The following are application contracts, not a complete data dictionary.

## Storage families

| Retirement object | Purpose |
| --- | --- |
| `dbo.rjob` | Main job configuration and flags |
| `dbo.rjob_schedule_info` | Start date, frequency and scheduled time |
| `dbo.rjob_file_detail` | Mapping fields, H/D/T type, widths, DataSetNo/ColSeqNo |
| `dbo.rjob_client_detail` | Client subscriptions and email values |
| `dbo.rjob_file_sorting_details` | Sorting priorities/columns |
| `dbo.rjob_file_condition_details` | Saved conditions |
| `dbo.rjob_query` | Generated H/D/T projections and conditions/sort fragments |
| `dbo.rjob_history`, `dbo.rjob_history_details` | Execution outcomes/date metadata |
| `dbo.rjob_result` | Optional application result storage |

Payroll uses `dbo.payroll_job`, `payroll_schedule_info`, `payroll_file_detail`, `payroll_client_detail`, `payroll_file_sorting_details`, `payroll_file_condition_details` and `payroll_query`. Verify exact read adaptation in `routers/payroll_builder.py:READS`. Payroll additionally saves `payroll_wage_mapping` (job/client/wage/pay-code/search-word) and `payroll_grouping` (job/grouping-column). History handling is builder-specific.

## Catalogs and sources

`query.brl` supplies established SQL definitions. Common file-format/type catalogs and `backend/config/options.xml` supply dropdown choices; payroll uses its mapping/pay-code/grouping queries as defined in its router. Never replace catalog keys with displayed descriptions. `prism.export.Client_Details` is an external client lookup in the existing Retirement query contract.

`EMPLOYEE_PAYROLL_REGISTER` is referenced by the legacy payroll flow; employee/source object dependencies must be verified from the actual installed procedure and saved queries. The separate Company Payroll sample path uses companies/employees/payroll and is not equivalent to the legacy Payroll Builder source. Historical docs and local demo scripts do not establish production schema compatibility.

## Procedure boundary

`RETIREMENT_REPORT_PROCEDURE` and `PAYROLL_REPORT_PROCEDURE` select procedures. Payroll's call supplies job ID through `@client_id`, start/end dates and run type (`A` manual, `S` scheduled). Inspect the source adapter for other source paths; do not assume every procedure has that signature.

## Safe investigation

Read `AGENTS.md` before access. Use SELECTs/metadata only for authorized analysis. Do not execute an SP to inspect it: it may update history, tables or results. Do not migrate, seed, repair, truncate, back up or copy production data incidentally. Local demo changes also need current authorization. Never document credentials or SSNs. Consult existing guides for detailed dated evidence; obtain exact column types from approved metadata reads when needed.

## Persistence evidence and limitations

Payroll query 207 saves schedule fields; 205 mapping rows; 206 subscriptions; 212 wage mappings; 213 grouping. Creation uses query 201, update 202; affected saved report projections are generated via `payroll_query_builder.py` and written through query 204. This is configuration persistence, not insertion of employee/payroll transaction source records. Check the current catalog before depending on a query number.

`payroll_history` records outcomes. Do not assume a `payroll_result` object exists or is populated simply by substituting the Retirement prefix: payroll procedure-owned storage must be inspected separately. Job IDs are application identifiers; `@client_id` in the payroll execution call receives the job ID, whereas subscription IDs filter business clients.

Exact column types, indexes, foreign keys, installed SP definitions and production row counts were not re-verified. Schema additions/repairs are outside documentation maintenance. Sources: [Retirement statements](../backend/app/routers/retirement_builder.py), [Payroll reads/writes](../backend/app/routers/payroll_builder.py), [SQL catalog](../backend/query.brl), [XML options](../backend/config/options.xml).

## Local Audit Case objects — 1 December 2026

Local `ecs` now contains five empty `dbo` tables: `SYD_AUDIT_INFO`,
`SYD_AUDIT_FREQ_DEF`, `SYD_AUDIT_NOTIFY_INFO`, `SYD_AUDIT_DATA` and
`SYD_AUDIT_COL_SEQ`. Two procedures (`syd_audit_create_job`,
`syd_audit_return_data`) and two functions (`return_email_data`, `return_data`)
were created from user-supplied definitions. Database references in these local
copies point to `ecs`; the SQL Agent job-step context was changed from `prism`
to `ecs` in the local procedure definition only. Legacy calculation, scheduling
and template logic was retained; this is not a correction of known legacy issues.

The 31 columns preserve supplied types/nullability; JOB_ID is binary(16), as
previously observed in Syd_Testing metadata. Identity columns use (1,1). The
previously observed AUDIT_INFO primary key/unique-name constraint and defaults
were retained; no additional foreign keys were invented. No catalog/audit rows
were copied or seeded. Frequency choices will remain empty until separately
authorized catalog setup. Metadata checks verified object creation; no procedure,
function, saved validation, Agent job or email was executed. Agent owner/operator
and msdb dependencies in the legacy job-creation procedure remain unresolved for
local execution. No live database connection was made during this setup.

## Local Process Validator source fixtures — 1 December 2026

On `127.0.0.1:1433` only, the existing `prism.EXPORT` source database now also has `EMPLOYEE_BENEFIT_ENROLLMENTS` (40 columns), `BENEFIT_PLANS` (154), `OTHER_EARN` (6) and `OTHER_EARN_OEEARN` (18). Their column order, names, types, lengths, precision/scale and nullability were verified against the supplied metadata. Unspecified keys/indexes/defaults/collations were not inferred. Existing `EMPLOYEE_PER`, `EMPLOYEE_COM` and `CLIENT_DETAILS` tables were preserved, with 3, 3 and 2 rows respectively. One explicitly marked `PV_DEMO_OM_20261201` fixture row was added to each new table, linked to one existing local employee/client; the Optout amount is 125.00 and the plan is medical.

See `qa-results/process-validator-local-20261201/source_tables.sql` and `source_setup_result.json`. No saved rule, SP, Agent job or mail delivery was executed. No production connection was made. These source fixtures do not implement the currently disabled Process Validator Run path. Audit configuration/results remain in `ecs`; the three-part source references remain `PRISM.EXPORT`.

### Manual-run snapshots

The new local manual Run API writes one row to existing SYD_AUDIT_DATA per successful request, preserving the selected case in MASTER_AUDIT_ID and its SQL_KEY template. AUDIT_INFO contains ordered XML row fragments, AUDIT_FLAG=N, and AUDIT_RUN_DATE is UTC. It does not invoke any audit procedure or update prior snapshot flags, JOB_ID or JOB_STATUS. The browser-authorized local Run 1 for Audit Case 2 contains one demo row. No schema, SP or existing-query change was required.

## Notification flags and transactions

The notification batch now invokes the existing configurable syd_audit_return_data SP. Preview savepoints roll back its flag changes. Explicit enabled delivery preserves SP-produced D flags and uses unchanged catalog query 23 to mark fully accepted audits Y. A transaction table lock prevents new snapshots entering while the broad query-23 update is pending; batches reject multiple N snapshots per audit. No tables/schema/SP definitions/query.brl were changed by the integration. No real SP or DB writes were executed during its mocked verification. See API.md for global scope and SMTP/DB atomicity limitations.
