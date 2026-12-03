exec(open(__file__.replace('local_payload.py','inspect_local.py')).read().split('with engine.connect() as c:')[0])
from app.routers import payroll_builder as p
with engine.connect() as c:
 job=p._read_job(c,1)
 print('mapping',[(x.field,x.mappingColumn,x.recordType) for x in job.mapping.rows][:15]);print('subscribers',[(x.client,x.companyId) for x in job.subscriptions.rows]);print('general',job.general.model_dump());print('schedule',job.schedule.model_dump(mode='json'))
