---
name: debugging
description: Diagnose ESC UI, API, report, connection or scheduling failures using bounded evidence.
---

# ESC debugging workflow

Read the repository-root AGENTS.md first. This skill supports the current task and grants no additional execution permissions.

Start with the observed symptom, affected builder/job/source and actual URL/port. Inspect the working tree and trace the shortest relevant path through UI, request, validation, SQL/source and output. Use logs/GETs or authorized SELECTs; distinguish failed catalogs from genuine empty data.

Check config file/defaults separately from running-process overrides. Never print `.env`, raw connection URLs, SSNs or report contents. `core/error_logging.py` logs warning/error events; scheduler DEBUG output may need a separate approved diagnostic configuration. Do not enable broad SQL parameter logging.

An SP call or report Run can write/send even when described as a check. Do not restart with `server.sh`, seed, save jobs or trigger schedulers incidentally. Reproduce with isolated mocks first. Identify whether the defect is UI/application code, SQL/SP, fixture/schema or deployment before proposing a fix. Scope fixes to the request and report concrete blockers honestly.

Reference: [architecture](../../docs/ARCHITECTURE.md), [security](../../docs/SECURITY.md), [testing](../../docs/TESTING.md).

When the authorized work changes a documented contract or workflow, update the relevant README/docs/changelog/skill in the same task, following root AGENTS.md. Preserve dated historical evidence and distinguish source review from executed tests.
