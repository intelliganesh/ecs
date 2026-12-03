"""Dedicated local QA harness; never imports normal application lifespan."""
from pathlib import Path
import os,sys,json,hashlib
from dotenv import dotenv_values
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).parent
v=dotenv_values(ROOT/'backend/local_demo/.env');assert v['DB_HOST']=='127.0.0.1' and v['DB_NAME']=='ecs'
os.environ.update({k:x for k,x in v.items() if x is not None});os.environ.update(MAIL_ENABLED='false',SCHEDULER_ENABLED='false',RETIREMENT_SCHEDULER_ENABLED='false',PAYROLL_SCHEDULER_ENABLED='false',PROCESS_VALIDATOR_SCHEDULER_ENABLED='false');sys.path.insert(0,str(ROOT/'backend'))
import pyodbc
ORIGINAL_CONNECT=pyodbc.connect
actor=os.environ.get('QA_ACTOR','controller')
def local_connect(value,*a,**k):
 import re
 assert re.search(r'Server=127\.0\.0\.1,1433(?:;|$)',value,re.I) and re.search(r'Database=ecs(?:;|$)',value,re.I),'Only loopback ecs allowed'
 return ORIGINAL_CONNECT(value+';APP=ESC_DEPLOY_QA_'+actor,*a,**k)
pyodbc.connect=local_connect
from sqlalchemy import text
from app.db import engine
from app.core.config import get_settings,Settings
from app.routers import payroll_builder as payroll,process_validator as api
from datetime import datetime,timedelta,UTC
from zoneinfo import ZoneInfo
ZONE=ZoneInfo('Asia/Kolkata');AT=datetime(2070,1,1,14,tzinfo=ZONE);AT+=timedelta(days=(0-AT.weekday())%7)

def save(name,value):(OUT/name).write_text(json.dumps(value,indent=2,default=str))
def load(name):return json.loads((OUT/name).read_text())
def params(payload,enabled):return {'AUD_NAME':payload['auditName'],'AUD_MAIL_SUB':payload['emailSubject'],'AUD_MAIL_BODY':payload['emailBody'],'SQL_STMT':payload['sqlStatement'],'FREQ_FLAG':payload['frequency'],'USERID':'ESC','JSTATUS':enabled,'SQL_KEY':payload['sqlKey'],'AUD_DESC':payload['description']}
def audit_status(id,payload,enabled):
 with engine.begin() as c:api._execute(c,18,{**params(payload,enabled),'AUD_ID':id})
def original_fingerprints(fixtures=None):
 fixtures=fixtures or {'payroll':{},'audits':{}};payids={int(x) for x in fixtures['payroll'].values()};auditids={int(x['id']) for x in fixtures['audits'].values()}
 with engine.connect() as c:
  names=[x for x, in c.execute(text("SELECT name FROM sys.tables WHERE name LIKE 'payroll%' OR name LIKE 'SYD_AUDIT%'"))];result={}
  for name in names:
   rows=json.loads(''.join(x[0] or '' for x in c.execute(text('SELECT * FROM dbo.['+name+'] FOR JSON PATH'))) or '[]');kept=[]
   for row in rows:
    normalized={k.lower():val for k,val in row.items()}
    if name=='SYD_AUDIT_INFO' and normalized.get('audit_id') in auditids:continue
    if name=='SYD_AUDIT_DATA' and normalized.get('master_audit_id') in auditids:continue
    if name in {'SYD_AUDIT_NOTIFY_INFO','SYD_AUDIT_COL_SEQ'} and normalized.get('audit_id') in auditids:continue
    if name.lower().startswith('payroll') and (normalized.get('jobid') in payids or normalized.get('job_id') in payids):continue
    kept.append(json.dumps(row,sort_keys=True))
   result[name]=hashlib.sha256(json.dumps(sorted(kept)).encode()).hexdigest()
  return result

def disable_fixtures():
 if not (OUT/'fixtures.json').exists():return
 f=load('fixtures.json')
 for id in f['payroll'].values():
  with engine.begin() as c:
   job=payroll._read_job(c,id);job.general.enable=False;payroll._execute(c,202,{**payroll._main_values(job),'jobid':id})
 for item in f['audits'].values():audit_status(item['id'],item['payload'],False)
 save('fixtures-disabled.json',{'payroll':list(f['payroll'].values()),'audits':[x['id'] for x in f['audits'].values()],'allDisabled':True})

if __name__=='__main__' and len(sys.argv)>1 and sys.argv[1]=='disable':disable_fixtures()
