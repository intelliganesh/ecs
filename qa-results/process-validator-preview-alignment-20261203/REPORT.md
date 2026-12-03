# Preview empty state and Back alignment

The modal lists pending notifications, not previously processed/sent messages. Run now attempts automatic delivery when mail is enabled, so an empty preview after a successful email is expected; no current DB status was inferred or changed during this task.

Fixed the footer inheriting the global page footer negative horizontal margins. The modal-specific rule resets margin/width/min-height/flex sizing. Improved empty-state wording to explain processed notifications are excluded.

Frontend build passed. Actual Chrome UI testing with an empty-preview response fixture confirmed footer margin 0, Back right edge 25px inside the modal, no horizontal overflow, and Back closes the dialog. Desktop viewport only; no mobile/zoom matrix claimed. No SQL/DB/SP/backend change, audit Run, database connection or mail send occurred. QA services stopped.

Files: frontend/src/styles.css, frontend/src/ProcessValidatorScreen.tsx, docs/API.md. Existing unrelated changes preserved.
