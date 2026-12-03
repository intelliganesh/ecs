---
name: backend
description: Implement or analyze ESC FastAPI endpoints, validation and persistence while preserving builder contracts.
---

# ESC backend workflow

Read the repository-root AGENTS.md first. This skill supports the current task and grants no additional execution permissions.

Read `backend/app/main.py`, the affected router and its Pydantic models. Trace each UI value through normalization, transaction writes and Run consumers; source labels are not stored keys. Payroll and Retirement share helpers but use separate table families and procedure settings.

Preserve POST create idempotency and PUT update semantics. Inspect `_write_details`, `_query_inputs` and Retirement query generation before changing saves. An application fix does not authorize altering `query.brl`, SPs or existing jobs. Source lookup GETs and Save/Run endpoints have different side effects.

Use mocked engine/cursor/SMTP dependencies for focused tests; inspect imports/lifespan before executing. Do not invoke a live Save/Run to verify an API refactor. Report compatibility and validation behavior separately from SQL/SP limitations.

Reference: [API](../../docs/API.md), [database](../../docs/DATABASE.md).

When the authorized work changes a documented contract or workflow, update the relevant README/docs/changelog/skill in the same task, following root AGENTS.md. Preserve dated historical evidence and distinguish source review from executed tests.
