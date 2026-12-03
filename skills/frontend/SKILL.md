---
name: frontend
description: Implement or review ESC React builder screens, accessibility, routing and form state.
---

# ESC frontend workflow

Read the repository-root AGENTS.md first. This skill supports the current task and grants no additional execution permissions.

Read `frontend/src/App.tsx`, `retirementBuilder.ts` and affected styles before editing. Retirement has four steps; Payroll adds Wage Mappings as step 5. Finish there submits the same job configuration sections. Keep wage/client catalog keys separate from display labels and retain draft values through Back/Next/edit refresh.

Preserve source-driven DB/XML dropdown options; do not hardcode replacements. UI changes should not alter SQL payloads, mapping order or Save/Run side effects unless requested. Keep accessible names for icon controls, keyboard focus, modal focus handling and validation associations. Removing help text also requires removing dangling aria-describedby references.

Maintain readable everyday text, touch targets and independent table/modal scrolling with sticky headers. Verify narrow and desktop layouts proportionately. Run frontend checks from `frontend/`; browser tests must use a separate draft/tab and avoid Finish/Run unless authorized.

Reference: [business rules](../../docs/BUSINESS_RULES.md), [testing](../../docs/TESTING.md).

When the authorized work changes a documented contract or workflow, update the relevant README/docs/changelog/skill in the same task, following root AGENTS.md. Preserve dated historical evidence and distinguish source review from executed tests.
