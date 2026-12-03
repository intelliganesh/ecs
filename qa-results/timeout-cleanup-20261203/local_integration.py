"""Rollback-only dedicated fixtures; existing SQL/SPs unchanged; local ecs only."""
from pathlib import Path
import sys,os,json,hashlib,re,threading,smtplib
from contextlib import contextmanager,ExitStack
from datetime import datetime,UTC
from types import SimpleNamespace as NS
from unittest.mock import patch
from dotenv import dotenv_values
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).parent
local=dotenv_values(ROOT/'backend/local_demo/.env');assert local['DB_HOST']=='127.0.0.1' and local['DB_NAME']=='ecs'
os.environ.update({k:v for k,v in local.items() if v is not None});os.environ.update(SCHEDULER_ENABLED='false',MAIL_ENABLED='false',PAYROLL_SCHEDULER_ENABLED='false',PROCESS_VALIDATOR_SCHEDULER_ENABLED='false');sys.path.insert(0,str(ROOT/'backend'))
from app.db import engine
from app.core.config import Settings
from app.routers import payroll_builder as payroll,process_validator as api
from app import payroll_scheduler as scheduler,process_validator_scheduler as audits,report_mail
from app.scheduler_state import slot_file,read_state,execute_report_slot
from app.retirement_results import ReportFile
from sqlalchemy import text
from zoneinfo import ZoneInfo
ZONE=ZoneInfo('Asia/Kolkata');AT=datetime(2026,12,7,14,tzinfo=ZONE);RUN='FIXQA-'+datetime.now(UTC).strftime('%H%M%S');RESULT={};MAIL=[]
settings=Settings(_env_file=None,**{k.lower():v for k,v in local.items() if k in {'DB_HOST','DB_NAME','DB_USER','DB_PASSWORD','DB_PORT','MSSQL_DRIVER','MSSQL_TRUST_SERVER_CERTIFICATE'}},scheduler_enabled=True,payroll_scheduler_enabled=True,process_validator_scheduler_enabled=True,scheduler_timezone='Asia/Kolkata',process_validator_schedule_time='14:00',report_output_dir=OUT/'local-reports',scheduler_state_dir=OUT/'local-state')
class SandboxEngine:
 def __init__(self,connection):self.connection=connection;self.url=engine.url
 @contextmanager
 def begin(self):
  with self.connection.begin_nested():yield self.connection
 @contextmanager
 def connect(self):yield self.connection
REAL_OPEN_SMTP=report_mail.open_smtp
LIVE=os.environ.get('QA_REALMAIL')=='approved-yopmail-only'
class SMTP:
 def __enter__(self):return self
 def __exit__(self,*a):pass
 def login(self,*a):pass
 def send_message(self,msg,from_addr=None,to_addrs=None):
  assert to_addrs and set(to_addrs)<={'test@yopmail.com','new@yopmail.com'}
  index=len(MAIL);entry={'subject':str(msg['Subject']),'recipients':to_addrs,'accepted':False,'actual':LIVE};MAIL.append(entry)
  if LIVE:
   for attachment in msg.iter_attachments():
    content=attachment.get_payload(decode=True).decode();assert 'D00901' in content or 'Fictional' in content,'Attachment is not verified fictional data'
   if not list(msg.iter_attachments()):assert 'D00901' in msg.get_content() and 'Demo' in msg.get_content()
   (OUT/f'actual-mail-{RUN}-{index}.eml').write_bytes(msg.as_bytes())
   with REAL_OPEN_SMTP(settings) as smtp:
    report_mail.login_smtp(smtp,settings);refused=smtp.send_message(msg,from_addr=from_addr,to_addrs=to_addrs);assert not refused
  entry['accepted']=True;return {}

def fingerprint(c):
 names=[x for x, in c.execute(text("SELECT name FROM sys.tables WHERE name LIKE 'payroll%' OR name LIKE 'SYD_AUDIT%'"))]
 return {name:hashlib.sha256(json.dumps(sorted(json.dumps(row,sort_keys=True) for row in json.loads(''.join(x[0] or '' for x in c.execute(text('SELECT * FROM dbo.['+name+'] FOR JSON PATH'))) or '[]'))).encode()).hexdigest() for name in names}

def main():
 with engine.connect() as c:
  assert c.execute(text('SELECT DB_NAME()')).scalar_one()=='ecs'
  assert c.execute(text("SELECT COUNT(*) FROM PRISM.EXPORT.EMPLOYEE_PER WHERE EE_ID NOT IN ('D00901','D00902','D00903') OR EE_ID IS NULL")).scalar_one()==0
  assert c.execute(text("SELECT COUNT(*) FROM dbo.SYD_AUDIT_DATA WHERE AUDIT_FLAG='N'")).scalar_one()==0,'Unrelated pending batch exists; unsafe to execute global procedure'
  before=fingerprint(c);c.rollback();outer=c.begin();sandbox=SandboxEngine(c)
  try:
   with ExitStack() as stack:
    for owner in [payroll,api]:stack.enter_context(patch.object(owner,'engine',sandbox));stack.enter_context(patch.object(owner,'get_settings',return_value=settings))
    stack.enter_context(patch.object(report_mail,'open_smtp',return_value=SMTP()))
    from app import process_validator_notifications as notice
    stack.enter_context(patch.object(notice,'open_smtp',return_value=SMTP()))
    original=payroll._read_job(c,1)
    data=original.model_dump();data.pop('id',None);data.pop('queryLocked',None);data['queryConfiguration']=[]
    data['general'].update(fileName=RUN,description='Fictional rollback-only scheduler integration',storeResultsToTable=False,enable=True)
    data['schedule'].update(startDate=AT.date(),buildFrequency='Bi-Weekly',scheduleType='B',week='Monday',hour='2',minute='00',meridiem='PM')
    data['mapping']['rows']=[row for row in data['mapping']['rows'] if row['mappingColumn'] in {'PrismID','lastname','firstname','earnings'}]
    for i,row in enumerate(data['mapping']['rows']):row.update(dataSetNo=1,colSeqNo=i+1,recordType='D')
    data['subscriptions']['rows']=[{**data['subscriptions']['rows'][0],'client':'901','email':'test@yopmail.com;new@yopmail.com'}]
    data['fileSettings']['sortingOrder']=[];data['fileSettings']['conditionalStatements']=[]
    data['wageMappings']=[row for row in data['wageMappings'] if row['clientId']==901]
    pjob=payroll._create(payroll.PayrollJobInput(**data))
    with patch.object(scheduler,'datetime',wraps=datetime) as clock:
     clock.now.return_value=AT
     settings.mail_enabled=True;settings.mail_from_address='qa@example.invalid';settings.mail_username='fictional';settings.mail_password=__import__('pydantic').SecretStr('fictional')
     if LIVE:
      demo=dotenv_values(ROOT/'backend/.env')
      for key in ['mail_host','mail_port','mail_username','mail_from_address','mail_from_name','mail_encryption']:
       setattr(settings,key,int(demo[key.upper()]) if key=='mail_port' else demo[key.upper()])
      settings.mail_password=__import__('pydantic').SecretStr(demo['MAIL_PASSWORD'])
     scheduler._run_scheduled_job(settings,pjob.id,AT.astimezone(UTC),AT)
    state=read_state(slot_file(settings,'payroll',pjob.id,AT))
    history=[dict(x) for x in c.execute(payroll.READ_LIST).mappings() if x['jobid']==pjob.id]
    RESULT['payroll']={'jobId':pjob.id,'state':state,'history':history,'reports':[p.name for p in settings.report_output_dir.rglob('*.csv')]}
    payload=json.loads((ROOT/'qa-results/process-validator-local-20261201/fixture.json').read_text());payload.update(auditName=RUN,emailSubject='Fictional '+RUN+' Employee #1#',sqlKey=RUN+'#1#-#5#-#7#')
    p=api.AuditCaseInput(**payload)
    params={'AUD_NAME':p.auditName,'AUD_MAIL_SUB':p.emailSubject,'AUD_MAIL_BODY':p.emailBody,'SQL_STMT':p.sqlStatement,'FREQ_FLAG':'D','USERID':'ESC','JSTATUS':True,'SQL_KEY':p.sqlKey,'AUD_DESC':p.description}
    stmt,values=api._statement(17,params);id=api._execute_identity_query(c,str(stmt),values)
    api._execute(c,20,{'AUD_ID':id,'NOTIFY_NAME':'Fictional QA','NOTIFY_TO_MAIL':'test@yopmail.com','NOTIFY_CC_MAIL':'new@yopmail.com'})
    audits._run_audit(settings,id,AT.astimezone(UTC),now=AT)
    snapshots=[dict(x) for x in c.execute(text('SELECT AUDIT_ID,MASTER_AUDIT_ID,AUDIT_FLAG,CONVERT(nvarchar(max),AUDIT_INFO) xml FROM dbo.SYD_AUDIT_DATA WHERE MASTER_AUDIT_ID=:id'),{'id':id}).mappings()]
    RESULT['process-validator']={'auditId':id,'state':read_state(slot_file(settings,'process-validator',id,AT)),'snapshots':snapshots}
    assert snapshots and all(x['AUDIT_FLAG']=='Y' for x in snapshots),'Processed acknowledgement not verified'
  finally:outer.rollback()
  assert fingerprint(c)==before,'Existing data changed despite rollback';RESULT['rollbackVerified']=True
 if LIVE:
  output=settings.report_output_dir/'retirement-transport'
  def fictional():
   output.mkdir(parents=True,exist_ok=True);name='Fictional-Retirement-'+RUN+'.csv';content='Employee,Amount\r\nFictional QA,125.00\r\n';(output/name).write_text(content)
   job=NS(id=990099,subscriptions=NS(rows=[NS(companyId=None,client='1',email='test@yopmail.com;new@yopmail.com')],mergeFiles=False))
   return job,[ReportFile(name,[],content,frozenset({'1'}))]
  with patch.object(report_mail,'open_smtp',return_value=SMTP()):execute_report_slot(settings,'retirement',990099,datetime.now(UTC),output,fictional)
 RESULT['mail']=MAIL;RESULT['realEmailsSent']=sum(x['actual'] and x['accepted'] for x in MAIL);RESULT['runIdentifier']=RUN
 (OUT/('local-integration-real-mail.json' if LIVE else 'local-integration.json')).write_text(json.dumps(RESULT,indent=2,default=str));print(json.dumps({'payrollPhase':RESULT['payroll']['state']['phase'],'auditPhase':RESULT['process-validator']['state']['phase'],'rollbackVerified':RESULT['rollbackVerified'],'simulatedMessages':len(MAIL)}))
if __name__=='__main__':
 try:main()
 except Exception as exc:
  (OUT/'local-integration-error.json').write_text(json.dumps({'type':type(exc).__name__,'message':str(exc)},indent=2));raise
