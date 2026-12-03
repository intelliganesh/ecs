from common import *
from dotenv import dotenv_values
raw=dotenv_values(ROOT/'backend/.env');keys=['scheduler_enabled','retirement_scheduler_enabled','payroll_scheduler_enabled','process_validator_scheduler_enabled','scheduler_timezone','scheduler_state_dir','scheduler_coordination_key','scheduler_workers_per_module','scheduler_db_timeout_seconds','process_validator_schedule_time','process_validator_biweekly_anchor','mail_enabled']
review={key:{'envFileValue':raw.get(key.upper()),'sourceDefault':str(Settings.model_fields[key].default)} for key in keys};save('configuration-review.json',review)
with engine.connect() as c:
 save('local-clock-metadata.json',dict(c.execute(text('SELECT SYSDATETIMEOFFSET() local_server_time,SYSUTCDATETIME() utc_time')).mappings().one()))
 engine_definitions=[dict(x) for x in c.execute(text('SELECT o.name,m.definition FROM sys.objects o JOIN sys.sql_modules m ON m.object_id=o.object_id')).mappings()]
 for item in engine_definitions:
  if item['name']=='syd_audit_create_job':(OUT/'legacy-create-job-current.txt').write_text(item['definition'])
  if item['name']=='syd_audit_return_data':(OUT/'legacy-notifications-current.txt').write_text(item['definition'])
print(json.dumps(review,indent=2));engine.dispose()
