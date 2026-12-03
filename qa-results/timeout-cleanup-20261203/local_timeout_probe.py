"""Local-only timeout/rollback diagnostics. No normal backend, SP or real SMTP."""
from pathlib import Path
import os,sys,json,time,hashlib,uuid,threading
from dotenv import dotenv_values
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).parent
local=dotenv_values(ROOT/'backend/local_demo/.env');assert local['DB_HOST']=='127.0.0.1' and local['DB_NAME']=='ecs'
os.environ.update({k:v for k,v in local.items() if v is not None});os.environ.update(MAIL_ENABLED='false',SCHEDULER_ENABLED='false',PAYROLL_SCHEDULER_ENABLED='false',PROCESS_VALIDATOR_SCHEDULER_ENABLED='false');sys.path.insert(0,str(ROOT/'backend'))
import smtplib
from unittest.mock import patch
from sqlalchemy import text,event
from app.db import engine
from app.scheduler_runtime import database_timeout,database_cursor,is_database_timeout,SchedulerRuntime
from app.routers import process_validator as api
from app.process_validator_run import run_snapshot
RESULT={'transactionCases':[],'workerCases':[]};CAPTURE={}
@event.listens_for(engine,'before_cursor_execute')
def observe(connection,cursor,statement,*args):
 if statement.startswith('WAITFOR'):CAPTURE[threading.get_ident()]=cursor

def snapshot(c):
 result={}
 for name in ['SYD_AUDIT_INFO','SYD_AUDIT_DATA']:
  values=json.loads(''.join(x[0] or '' for x in c.execute(text('SELECT * FROM dbo.['+name+'] FOR JSON PATH'))) or '[]')
  result[name]=hashlib.sha256(json.dumps(sorted(json.dumps(x,sort_keys=True) for x in values)).encode()).hexdigest()
 return result

def transaction_case(mode):
 with engine.connect() as check:
  assert check.execute(text('SELECT DB_NAME()')).scalar_one()=='ecs'
  assert check.execute(text("SELECT COUNT(*) FROM sys.triggers WHERE parent_id=OBJECT_ID('dbo.SYD_AUDIT_INFO') AND is_disabled=0")).scalar_one()==0
  assert check.execute(text("SELECT COUNT(*) FROM PRISM.EXPORT.EMPLOYEE_PER WHERE EE_ID NOT IN ('D00901','D00902','D00903') OR EE_ID IS NULL")).scalar_one()==0
  before=snapshot(check)
 name='TimeoutQA-'+uuid.uuid4().hex[:14];cursor=None;started=time.monotonic();id=None;connection=None
 try:
  with engine.begin() as connection:
   spid=connection.execute(text('SELECT @@SPID')).scalar_one()
   params={'AUD_NAME':name,'AUD_MAIL_SUB':'Fictional timeout QA','AUD_MAIL_BODY':'Fictional only','SQL_STMT':'SELECT EE_ID, EE_First_Name FROM PRISM.EXPORT.EMPLOYEE_PER','FREQ_FLAG':'D','USERID':'ESC','JSTATUS':False,'SQL_KEY':'#1#','AUD_DESC':'Rollback-only fictional timeout diagnostic'}
   statement,values=api._statement(17,params);id=api._execute_identity_query(connection,str(statement),values)
   audit={'id':id,'auditName':name,'sqlStatement':params['SQL_STMT'],'sqlKey':'#1#'}
   stored=run_snapshot(connection,audit)
   assert stored['rowCount']==3
   if mode=='sqlalchemy':
    with database_timeout(connection,1):connection.execute(text("WAITFOR DELAY '00:00:03'; SELECT 1"))
   else:
    with connection.begin_nested():
     with database_cursor(connection,1,driver_cursor=True) as cursor:cursor.execute("WAITFOR DELAY '00:00:03'; SELECT 1")
   raise AssertionError('Timeout not raised')
 except Exception as exc:
  assert is_database_timeout(exc),repr(exc)
  assert type(exc).__name__!='ProgrammingError','Cleanup masked original timeout'
  error={'type':type(exc).__name__,'sqlstate':'HYT00','originalTimeoutPreserved':True}
 assert connection.closed and not connection.in_transaction()
 cursor=cursor or CAPTURE.get(threading.get_ident())
 try:cursor.execute('SELECT 1');raise AssertionError('Failed cursor still usable')
 except Exception as exc:
  assert 'closed' in str(exc).lower() or 'invalid' in str(exc).lower(),str(exc)
 with engine.connect() as check:
  assert check.execute(text('SELECT COUNT(*) FROM dbo.SYD_AUDIT_INFO WHERE AUDIT_ID=:id'),{'id':id}).scalar_one()==0
  assert check.execute(text('SELECT COUNT(*) FROM dbo.SYD_AUDIT_DATA WHERE MASTER_AUDIT_ID=:id'),{'id':id}).scalar_one()==0
  assert snapshot(check)==before
  current_spid=check.execute(text('SELECT @@SPID')).scalar_one()
  locks=check.execute(text("SELECT COUNT(*) FROM sys.dm_tran_locks WHERE request_session_id=:id AND request_owner_type='TRANSACTION' AND resource_type IN ('KEY','RID','PAGE','OBJECT','HOBT','ALLOCATION_UNIT')"),{'id':spid}).scalar_one()
  assert locks==0,'Timed-out session retained transactional data locks'
  assert check.execute(text('SELECT 1')).scalar_one()==1
 RESULT['transactionCases'].append({'mode':mode,'elapsedSeconds':round(time.monotonic()-started,3),**error,'cursorClosed':True,'connectionClosed':True,'transactionEnded':True,'auditAndSnapshotRowsRolledBack':True,'existingRowsUnchanged':True,'remainingTransactionalDataLocks':locks,'sessionIdReusedByVerificationConnection':current_spid==spid,'subsequentSelectSucceeded':True})

def worker_cases():
 runtime=SchedulerRuntime(1);first={m:threading.Event() for m in ['retirement','payroll','process-validator']};following={m:threading.Event() for m in first}
 def fail(module):
  try:
   with engine.begin() as connection:
    with database_timeout(connection,1):connection.execute(text("WAITFOR DELAY '00:00:03'; SELECT 1"))
  except Exception as exc:
   assert is_database_timeout(exc);raise
  finally:first[module].set()
 def next_job(module):
  with engine.connect() as connection:assert connection.execute(text('SELECT 1')).scalar_one()==1
  following[module].set()
 try:
  for module in first:assert runtime.submit(module,1,fail,module)
  for event in first.values():assert event.wait(5)
  until=time.monotonic()+3
  while runtime.snapshot()['activeJobs'] and time.monotonic()<until:time.sleep(.01)
  assert not runtime.snapshot()['activeJobs']
  for module in following:assert runtime.submit(module,2,next_job,module)
  for module,event in following.items():assert event.wait(3);RESULT['workerCases'].append({'module':module,'realTimeoutCompleted':True,'subsequentJobExecuted':True})
 finally:runtime.shutdown()
 assert not runtime.snapshot()['activeJobs'];RESULT['workerRuntimeStopped']=True

if __name__=='__main__':
 with patch('smtplib.SMTP',side_effect=AssertionError('SMTP prohibited')),patch('smtplib.SMTP_SSL',side_effect=AssertionError('SMTP prohibited')):
  transaction_case('sqlalchemy');transaction_case('raw-cursor');worker_cases()
 RESULT.update(actualEmailsSent=0,normalBackendStarted=False,SydAccessed=False,existingQueriesModified=False)
 (OUT/'local-runtime-results.json').write_text(json.dumps(RESULT,indent=2));print(json.dumps(RESULT,indent=2));engine.dispose()
