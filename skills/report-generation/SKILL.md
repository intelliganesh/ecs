---
name: report-generation
description: Implement or investigate ESC report serialization, dataset identity, formatting, downloads and attachment metadata.
---

# ESC report generation workflow

Read the repository-root AGENTS.md first. This skill supports the current task and grants no additional execution permissions.

Read the report export contract in root AGENTS.md before editing `retirement_results.py`, `retirement_procedure.py`, `report_files.py`, `report_mail.py` or frontend download helpers. Trace the source path: CSV input, Company Payroll compatibility or configured procedure. Do not assume all sources share one schema/calculation contract.

Preserve H/D/T types, business aliases, DataSetNo/ColSeqNo, reserved identity metadata stripping and supported multiple-dataset/store-results restrictions. Keep trailer placement tied to dataset identity and automatic Detail-aligned headers. Never infer ambiguous dataset order from SP cursor order.

Keep six output formats and seven filename combinations, backend filenames, collision handling, historical downloads, FIXED structured values and separate Excel conversion. Scheduler completion must recognize txt/tsv/csv and markers; mail MIME types follow the actual filename/content contract. Verify names and bytes independently with synthetic/mocked sources.

Do not execute a live report or regenerate an existing job merely to investigate formatting. Source SP calculations and selected grouping behavior need evidence, not assumptions.

Reference: [business rules](../../docs/BUSINESS_RULES.md), [testing matrix](../../docs/TESTING.md).

When the authorized work changes a documented contract or workflow, update the relevant README/docs/changelog/skill in the same task, following root AGENTS.md. Preserve dated historical evidence and distinguish source review from executed tests.
