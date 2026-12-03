---
name: testing
description: Plan or execute scoped ESC tests with isolated dependencies and explicit live QA boundaries.
---

# ESC testing workflow

Read the repository-root AGENTS.md first. This skill supports the current task and grants no additional execution permissions.

Read `docs/TESTING.md` and the actual tests before running commands. Separate static/render checks, mocked unit tests, browser behavior, live database validation, generated-file comparison and native Excel verification. Passing one layer does not establish the others.

Keep DB/SMTP/scheduler dependencies isolated by default. Flags alone do not prevent tests from issuing SQL writes. Inspect backend imports and test fixtures; no shared database mutation suites. Frontend commands run from `frontend/`; backend commands from `backend/`.

For an explicitly authorized job 60 edit/Run test, read `skills/retirement-builder-test-skills.md` from the repository root and follow its baseline/restoration workflow. Those job-specific permissions never authorize other jobs, payroll mutations or mail. Preserve QA evidence and generated reports.

Choose focused checks for the change. Export changes require the format/filename/client/merge/history matrix in AGENTS.md; scheduler and delivery checks use mocked clocks/files/SQL/SMTP. Report exact executed scope, results, blockers and remaining unverified scenarios.

Reference: [testing guide](../../docs/TESTING.md), [export and safety contract](../../AGENTS.md).

When the authorized work changes a documented contract or workflow, update the relevant README/docs/changelog/skill in the same task, following root AGENTS.md. Preserve dated historical evidence and distinguish source review from executed tests.
