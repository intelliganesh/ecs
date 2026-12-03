---
name: database
description: Trace ESC SQL Server storage, catalog queries and stored-procedure dependencies for an authorized database task.
---

# ESC database workflow

Read the repository-root AGENTS.md first. This skill supports the current task and grants no additional execution permissions.

Separate configuration tables, generated saved queries, catalog definitions and employee/payroll source data. Read both builder routers plus `backend/query.brl`; do not infer payroll table names from a UI label. Compare source keys, aliases, datatype and null behavior using authorized metadata reads when necessary.

Read-only means SELECT/metadata only. Inspect SP effects without executing it. Do not mutate schema/data, run migrations/seeders, back up, truncate or repair a database as an incidental check. A request for application changes does not authorize existing-query or SP changes. Production and local permissions are distinct; establish the actual target without exposing credentials.

For explicitly authorized changes, preserve existing rows/contracts and prepare a narrowly scoped reviewable plan. Never use historical local demo schema or earlier job permissions as evidence of present production state.

Reference: [database contract](../../docs/DATABASE.md), [security](../../docs/SECURITY.md).

When the authorized work changes a documented contract or workflow, update the relevant README/docs/changelog/skill in the same task, following root AGENTS.md. Preserve dated historical evidence and distinguish source review from executed tests.
