from common import *
import uuid
assert not (OUT/'fixtures.json').exists(),'Do not duplicate committed fixtures'
with engine.connect() as c:
 assert c.execute(text('SELECT DB_NAME()')).scalar_one()=='ecs'
 assert c.execute(text("SELECT COUNT(*) FROM dbo.SYD_AUDIT_DATA WHERE AUDIT_FLAG='N'")).scalar_one()==0,'Existing pending notifications: do not run global SP'
 assert c.execute(text("SELECT COUNT(*) FROM PRISM.EXPORT.EMPLOYEE_PER WHERE EE_ID NOT IN ('D00901','D00902','D00903') OR EE_ID IS NULL")).scalar_one()==0
 before=original_fingerprints();save('original-data-before.json',before)
 definition=[dict(x) for x in c.execute(text('SELECT o.name,m.definition FROM sys.objects o JOIN sys.sql_modules m ON m.object_id=o.object_id')).mappings()];save('definitions-before.json',definition)
 legacy=[dict(x) for x in c.execute(text("SELECT j.name,s.active_start_date,s.active_start_time,s.freq_type,s.freq_interval,s.freq_recurrence_factor FROM msdb.dbo.sysjobs j JOIN msdb.dbo.sysjobschedules js ON js.job_id=j.job_id JOIN msdb.dbo.sysschedules s ON s.schedule_id=js.schedule_id WHERE j.job_id IN (SELECT CONVERT(uniqueidentifier,JOB_ID) FROM dbo.SYD_AUDIT_INFO WHERE JOB_ID IS NOT NULL AND DATALENGTH(JOB_ID)=16)")).mappings()];save('legacy-schedule-metadata.json',legacy)
 original=payroll._read_job(c,1)
f={'run':'DEPQA-'+uuid.uuid4().hex[:8],'payroll':{},'audits':{},'at':AT.isoformat()};save('fixtures.json',f)
try:
 for role in ['main','overlap','load']:
  data=original.model_dump();data.pop('id',None);data.pop('queryLocked',None);data['queryConfiguration']=[]
  data['general'].update(fileName=f['run']+'-'+role,description='Dedicated isolated committed scheduler QA',storeResultsToTable=False,enable=True)
  data['schedule'].update(startDate=AT.date(),buildFrequency='Bi-Weekly' if role=='main' else 'Daily',scheduleType='B' if role=='main' else 'D',week='Monday',hour='2',minute='00',meridiem='PM')
  data['mapping']['rows']=[x for x in data['mapping']['rows'] if x['mappingColumn'] in {'PrismID','lastname','firstname','earnings'}]
  for i,row in enumerate(data['mapping']['rows']):row.update(dataSetNo=1,colSeqNo=i+1,recordType='D')
  data['subscriptions']['rows']=[{**data['subscriptions']['rows'][0],'client':'901','email':'test@yopmail.com;new@yopmail.com'}]
  data['fileSettings']['sortingOrder']=[];data['fileSettings']['conditionalStatements']=[];data['wageMappings']=[x for x in data['wageMappings'] if x['clientId']==901]
  job=payroll._create(payroll.PayrollJobInput(**data));f['payroll'][role]=job.id;save('fixtures.json',f)
 for role in ['main','overlap','load']:
  payload=json.loads((ROOT/'qa-results/process-validator-local-20261201/fixture.json').read_text());payload.update(auditName=f['run']+'-'+role,emailSubject='Fictional '+f['run']+' '+role+' #1#',sqlKey=f['run']+role+'#1#-#5#-#7#',frequency='D')
  with engine.begin() as c:
   statement,values=api._statement(17,params(payload,role=='main'));id=api._execute_identity_query(c,str(statement),values)
   api._execute(c,20,{'AUD_ID':id,'NOTIFY_NAME':'Fictional QA','NOTIFY_TO_MAIL':'test@yopmail.com','NOTIFY_CC_MAIL':'new@yopmail.com'})
  f['audits'][role]={'id':id,'payload':payload};save('fixtures.json',f)
 print(json.dumps({'run':f['run'],'payrollIds':f['payroll'],'auditIds':{k:x['id'] for k,x in f['audits'].items()}}))
except BaseException:disable_fixtures();raise
