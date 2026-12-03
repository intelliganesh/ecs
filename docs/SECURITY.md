# ESC security boundaries

Source review baseline: 27 November 2026. This is not a penetration test or a production-readiness certification.

## Identity and access

The current login is a frontend demo flow backed by constants/browser session storage. FastAPI does not gain authentication or authorization from this screen. CORS and a hidden button are not access control. Production exposure requires server-enforced identity, job/client permissions and transport security before treating payroll data as protected.

## Data and secrets

Treat employee records, payroll amounts, SSNs, report contents, addresses and credentials as sensitive. Keep `.env`, generated reports, logs and local inputs out of commits. Git ignore rules do not remove already-tracked secrets. Do not paste secrets or employee records into chat or shared QA reports. Use redacted/synthetic evidence. SQL Server and SMTP credentials are settings, not documentation content.

Procedure names are validated in `core/config.py`; bound parameters are used for runtime values. Preserve validation and identifier-quoting contracts. Existing dynamic SQL/report fragments require careful source tracing; do not assume parameter binding makes every generated fragment safe.

## Operational actions

Save/Run can mutate configuration/history/results; scheduled execution can generate reports and send mail. Read-looking SP names do not guarantee read-only behavior. Inspect effects before invocation. No live database changes, backups, seeding or cleanups are incidental QA. Local changes also require authorization.

`MAIL_ENABLED=false` is the local QA mail gate. `SCHEDULER_ENABLED` controls automatic job execution separately. Never enable email as a test convenience. Do not alter recipients or resend uncertain deliveries to diagnose another issue.

## Files and observability

Preserve source/output size limits and path handling in report modules. Protect output/log directory access and retention operationally; do not delete existing evidence as cleanup. `core/error_logging.py` writes rotating structured error logs with redaction; do not assume arbitrary new logs are automatically safe. Avoid broad SQL debug logging with payroll parameters. Inspect exports for formula/text handling through the existing serializer/Excel path.

Report confirmed security gaps separately from hypothetical risks. Fixes must stay within the requested task and require meaningful isolated verification.

## Security source references

Review [demo login](../frontend/src/LoginPage.tsx), [browser route guard](../frontend/src/main.tsx), [API registration](../backend/app/main.py), [settings validation](../backend/app/core/config.py), [mail gate](../backend/app/report_mail.py) and [log redaction](../backend/app/core/error_logging.py) when changing exposure or diagnostics. Demo credentials are intentionally not repeated here. Mail false blocks delivery but does not make report execution read-only.
