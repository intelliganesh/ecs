---
name: code-review
description: Review ESC changes for behavior regressions and contract violations without modifying the application.
---

# ESC code review workflow

Read the repository-root AGENTS.md first. This skill supports the current task and grants no additional execution permissions.

Review the diff against the user's intended scope and preserve unrelated work. Trace affected UI values through validation, persistence and downstream source/report/mail consumers. Review both builders when shared helpers change. Distinguish current source from dated docs and installed procedures.

Prioritize actionable bugs: wrong source keys, stale state after saves, weakened idempotency/validation, unsafe SQL fragments, ambiguous dataset identity, filename/content mismatches, duplicate scheduler execution and mail-gate bypasses. Check backend auth limitations when exposure changes. Do not invent unsupported SP behaviors or equate checked grouping UI with applied SQL grouping.

Use existing isolated tests when safe and relevant. No live Save/Run/DB mutation is authorized by review. Report file/line evidence, trigger and practical consequence; distinguish confirmed defects, unexecuted scenarios and optional suggestions. Do not fix unrelated findings without scope.

Reference: [root instructions](../../AGENTS.md), [API](../../docs/API.md), [testing](../../docs/TESTING.md).

When the authorized work changes a documented contract or workflow, update the relevant README/docs/changelog/skill in the same task, following root AGENTS.md. Preserve dated historical evidence and distinguish source review from executed tests.
