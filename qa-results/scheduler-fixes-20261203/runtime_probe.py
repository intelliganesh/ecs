"""Independent runtime probes. No app source changes and no database connections."""
import os,sys,json,time,threading,socketserver,smtplib,logging,hashlib
from pathlib import Path
from contextlib import ExitStack,contextmanager
from datetime import datetime,UTC,timedelta
from types import SimpleNamespace as NS
from unittest.mock import patch,MagicMock
from itertools import product
from email import policy
from email.parser import BytesParser
ROOT=Path(__file__).resolve().parents[2]; OUT=Path(__file__).parent
os.environ.update(MAIL_ENABLED='false',SCHEDULER_ENABLED='false',DB_HOST='127.0.0.1',DB_NAME='ecs')
sys.path.insert(0,str(ROOT/'backend'))
import pyodbc
pyodbc.connect=lambda *a,**k:(_ for _ in ()).throw(AssertionError('QA prohibits database connections'))
from app.core.config import Settings
from app import report_scheduler as r,payroll_scheduler as p,process_validator_scheduler as v,scheduler_runtime as w,report_mail as mail,process_validator_notifications as n
from app.routers import process_validator as api
from app.scheduler_state import execute_report_slot,slot_file,read_state,write_state
from app.scheduler_calendar import builder_slot,audit_slot
from app.retirement_results import ReportFile
from app.scheduler_health import scheduler_health
from zoneinfo import ZoneInfo
ZONE=ZoneInfo('Asia/Kolkata'); AT=datetime(2026,12,7,14,tzinfo=ZONE)
logging.basicConfig(filename=OUT/'runtime.log',level=logging.INFO,format='%(asctime)s %(threadName)s %(name)s %(levelname)s %(message)s')
RESULTS=[];MESSAGES=[]; COUNTS={}; lock=threading.Lock()
class SMTPHandler(socketserver.StreamRequestHandler):
 def handle(self):
  self.wfile.write(b'220 isolated QA sink\r\n');to=[]
  while True:
   line=self.rfile.readline()
   if not line:return
   cmd=line.decode(errors='replace').strip();verb=cmd.split(' ',1)[0].upper()
   if verb in ['EHLO','HELO']:self.wfile.write(b'250 localhost\r\n')
   elif verb=='MAIL':to=[];self.wfile.write(b'250 OK\r\n')
   elif verb=='RCPT':
    address=cmd.split(':',1)[1].strip().strip('<>')
    if address.lower() not in {'test@yopmail.com','new@yopmail.com'}:self.wfile.write(b'550 QA allowlist\r\n')
    else:to.append(address);self.wfile.write(b'250 OK\r\n')
   elif verb=='DATA':
    self.wfile.write(b'354 End with dot\r\n');buf=[]
    while True:
     b=self.rfile.readline()
     if b==b'.\r\n' or not b:break
     buf.append(b[1:] if b.startswith(b'..') else b)
    message=BytesParser(policy=policy.default).parsebytes(b''.join(buf))
    with lock:MESSAGES.append({'to':list(to),'message':message})
    self.wfile.write(b'250 queued simulated delivery\r\n')
   elif verb=='QUIT':self.wfile.write(b'221 bye\r\n');return
   elif verb in ['RSET','NOOP']:self.wfile.write(b'250 OK\r\n')
   else:self.wfile.write(b'502 unsupported\r\n')
class Server(socketserver.ThreadingTCPServer):allow_reuse_address=True;daemon_threads=True

def cfg(name,**kw):
 vals=dict(db_host='127.0.0.1',db_name='ecs',report_output_dir=OUT/'fixtures-final-v2'/name/'reports',scheduler_state_dir=OUT/'fixtures-final-v2'/name/'state',scheduler_enabled=True,retirement_scheduler_enabled=True,payroll_scheduler_enabled=True,process_validator_scheduler_enabled=True,scheduler_timezone='Asia/Kolkata',process_validator_schedule_time='14:00',process_validator_biweekly_anchor='2026-12-07',mail_enabled=True,mail_host='127.0.0.1',mail_username='fictional',mail_password='fictional',mail_from_address='qa@example.invalid')
 vals.update(kw);return Settings(_env_file=None,**vals)
def record(id,fn):
 start=time.monotonic()
 try: detail=fn();status='passed'
 except Exception as e:detail=repr(e);status='failed';logging.exception(id)
 RESULTS.append(dict(id=id,status=status,detail=detail,seconds=round(time.monotonic()-start,3)));print(id,status,flush=True)
def check(value,msg='assertion failed'):
 if not value:raise AssertionError(msg)
def wait(fn,timeout=4):
 until=time.monotonic()+timeout
 while time.monotonic()<until:
  if fn():return
  time.sleep(.01)
 raise AssertionError('Runtime wait timed out')
def job(id):return NS(id=id,general=NS(enable=True,reportSource='csv'),subscriptions=NS(rows=[NS(companyId=None,client='1',email='test@yopmail.com;new@yopmail.com')],mergeFiles=False))
def gen(module,id,output,delay=0):
 with lock:COUNTS[(module,id)]=COUNTS.get((module,id),0)+1
 if delay:time.sleep(delay)
 output.mkdir(parents=True,exist_ok=True);content=f'Employee,Amount\r\nFictional {module} {id},125.00\r\n';name=f'{module}-{id}.csv';(output/name).write_text(content)
 return job(id),[ReportFile(name,[],content,frozenset({'1'}))]

@contextmanager
def environment(settings,at=AT,rows=None,slow=False):
 rows=rows or [{'jobid':101,'startDateTime':at.replace(tzinfo=None),'ScheduleType':'D'}]
 audits=[{'id':x['jobid'],'status':True,'frequency':x.get('frequency','D')} for x in rows]
 with ExitStack() as st:
  for adapter in [r,p,v]:
   clock=st.enter_context(patch.object(adapter,'datetime',wraps=datetime))
   clock.now.side_effect=(lambda tz=None: datetime.now(UTC) if tz is UTC else at) if adapter is r else (lambda tz=None:at)
  for adapter,owner,reader,attempt,module in [(r,r,'_read_full_job','_attempt_report_run','retirement'),(p,p.payroll,'_read_job','_attempt_run','payroll')]:
   engine=st.enter_context(patch.object(owner,'engine'))
   conn=engine.connect.return_value.__enter__.return_value
   conn.execute.return_value.mappings.return_value.all.return_value=rows
   tx=engine.begin.return_value.__enter__.return_value
   def execute(sql,params=None,rows=rows):
    res=MagicMock();res.scalar_one_or_none.return_value=1
    row=next((x for x in rows if x['jobid']==(params or {}).get('jobid')),rows[0]);res.mappings.return_value.first.return_value={**row,'isEnabled':True};return res
   tx.execute.side_effect=execute
   st.enter_context(patch.object(owner,reader,side_effect=lambda connection,id:job(id)))
   def generate(*args,_module=module,**kw):
    output=kw.get('output') or args[3];j=args[1];_,reports=gen(_module,j.id,output,.2 if slow and j.id==101 else 0);return NS(rowCount=1),reports
   st.enter_context(patch.object(owner,attempt,side_effect=generate))
  st.enter_context(patch.object(api,'list_audit_cases',return_value=audits))
  st.enter_context(patch.object(api,'get_audit_case',side_effect=lambda id:next(x for x in audits if x['id']==id)))
  def run(id):
   with lock:COUNTS[('process-validator',id)]=COUNTS.get(('process-validator',id),0)+1
   connection=MagicMock();flag=[{'AUDIT_ID':id,'MASTER_AUDIT_ID':id,'AUDIT_FLAG':'N'}]
   def execute(sql,params=None):
    value=MagicMock();value.mappings.return_value.all.return_value=flag if 'SYD_AUDIT_DATA' in str(sql) else [{'NOTIFY_TO_MAIL':'test@yopmail.com','NOTIFY_CC_MAIL':'new@yopmail.com'}];return value
   connection.execute.side_effect=execute
   notice={'MASTER_AUDIT_ID':id,'EMAIL_HEADER':f'QA runtime audit {id}','EMAIL_BODY':f'Fictional employee QA{id} has Medical and Optout $125.00.','NOTIFY_TO_MAIL':'test@yopmail.com','NOTIFY_CC_MAIL':'new@yopmail.com'}
   marks=[]
   class Rows(list):
    def all(self):return self
   def execute(sql,params=None):
    rows=flag if 'SYD_AUDIT_DATA' in str(sql) else [{'NOTIFY_TO_MAIL':'test@yopmail.com','NOTIFY_CC_MAIL':'new@yopmail.com'}]
    return NS(mappings=lambda:Rows(rows))
   connection.execute.side_effect=execute
   cursor=connection.connection.driver_connection.cursor.return_value
   cursor.description=[(key,) for key in notice];cursor.fetchmany.return_value=[tuple(notice.values())];cursor.nextset.return_value=False
   try:
    batch=n.process_notifications(connection,settings,lambda c,a:marks.append(a),send=True)
   except Exception as exc:
    return {'runId':id,'notificationBatch':None,'notificationError':str(exc)}
   check(marks==[id],'Simulated processed acknowledgement absent')
   return {'runId':id,'notificationBatch':batch,'notificationError':None}
  st.enter_context(patch.object(api,'run_audit_case',side_effect=run));yield

def combination(flags,index):
 settings=cfg(f'combination-{index}',retirement_scheduler_enabled=flags[0],payroll_scheduler_enabled=flags[1],process_validator_scheduler_enabled=flags[2]);before=len(MESSAGES);counts=dict(COUNTS)
 with environment(settings):
  scheduler=r.start_scheduler(settings)
  try:
   enabled=[m for m,f in zip(['retirement','payroll','process-validator'],flags) if f]
   wait(lambda:all(read_state(slot_file(settings,m,101,AT)) and read_state(slot_file(settings,m,101,AT))['phase']=='complete' for m in enabled))
   check(len(scheduler.get_jobs())==sum(flags),'wrong discovery callback registration')
   check(scheduler_health(settings)['executionReady']==bool(sum(flags)),'scheduler health readiness mismatch')
   for m,f in zip(['retirement','payroll','process-validator'],flags):check(COUNTS.get((m,101),0)-counts.get((m,101),0)==int(f),f'{m} enabled/disabled execution mismatch')
   check(len(MESSAGES)-before==sum([2 if m!='process-validator' else 1 for m in enabled]),'message count mismatch')
   for j in scheduler.get_jobs():scheduler.modify_job(j.id,next_run_time=datetime.now(UTC))
   time.sleep(.15)
   for m in enabled:check(COUNTS[(m,101)]-counts.get((m,101),0)==1,'duplicate generation')
   return {'flags':flags,'generatedModules':enabled,'smtpMessages':len(MESSAGES)-before,'database':'simulated adapters','automaticCallback':True}
  finally:scheduler.shutdown()

def scheduled_frequency(module,freq,at,index):
 settings=cfg(f'freq-{module}-{freq}');row={'jobid':index,'startDateTime':at.replace(tzinfo=None),'ScheduleType':freq,'ScheduleWeek':1};row['frequency']=freq
 before=COUNTS.get((module,index),0)
 with environment(settings,at,[row]):
  # Start actual scheduler with just one module; callbacks are unmodified.
  settings.retirement_scheduler_enabled=module=='retirement';settings.payroll_scheduler_enabled=module=='payroll';settings.process_validator_scheduler_enabled=module=='process-validator'
  scheduler=r.start_scheduler(settings)
  try:
   wait(lambda:read_state(slot_file(settings,module,index,at)) and read_state(slot_file(settings,module,index,at))['phase']=='complete')
   check(COUNTS[(module,index)]-before==1)
   return {'frequency':freq,'localClock':at.isoformat(),'slotUTC':at.astimezone(UTC).isoformat(),'delivery':'local SMTP protocol sink','generation':'fictional adapter'}
  finally:scheduler.shutdown()

def burst():
 settings=cfg('burst',scheduler_workers_per_module=1);rows=[{'jobid':i,'startDateTime':AT.replace(tzinfo=None),'ScheduleType':'D'} for i in range(101,104)];base=dict(COUNTS)
 with environment(settings,rows=rows,slow=True):
  scheduler=r.start_scheduler(settings)
  try:
   def done():return all((read_state(slot_file(settings,m,i,AT)) or {}).get('phase')=='complete' for m in ['retirement','payroll','process-validator'] for i in range(101,104))
   for _ in range(12):
    if done():break
    time.sleep(.15)
    for j in scheduler.get_jobs():scheduler.modify_job(j.id,next_run_time=datetime.now(UTC))
   wait(done)
   check(all(COUNTS[(m,i)]-base.get((m,i),0)==1 for m in ['retirement','payroll','process-validator'] for i in range(101,104)))
   return {'jobs':9,'slowDelaySeconds':.2,'allComplete':True}
  finally:scheduler.shutdown()

def restart():
 settings=cfg('restart');output=OUT/'fixtures-v2/restart/output';slot=AT.astimezone(UTC)
 threads=[threading.Thread(target=execute_report_slot,args=(settings,'retirement',600,slot,output,lambda:gen('retirement',600,output,.1))) for _ in range(20)]
 for t in threads:t.start()
 for t in threads:t.join()
 execute_report_slot(settings,'retirement',600,slot,output,lambda:(_ for _ in()).throw(AssertionError('restart regenerated')))
 check(COUNTS[('retirement',600)]==1)
 return {'concurrentRequests':20,'generations':1,'restartReplay':False,'scope':'scheduled filesystem claim, not HTTP manual clicks'}

def boundary(offset,expected):
 at=AT+timedelta(seconds=offset);row={'startDateTime':AT.replace(tzinfo=None),'ScheduleType':'D'}
 check((builder_slot(row,at) is not None)==expected);check((audit_slot('D',at,cfg('boundaries')) is not None)==expected)
 return {'offsetSeconds':offset,'eligible':expected,'timezone':'Asia/Kolkata'}

def main():
 with Server(('127.0.0.1',0),SMTPHandler) as server:
  threading.Thread(target=server.serve_forever,daemon=True).start()
  def transport(settings):return smtplib.SMTP('127.0.0.1',server.server_address[1],timeout=3)
  with patch.object(mail,'open_smtp',side_effect=transport),patch.object(mail,'login_smtp'),patch.object(n,'open_smtp',side_effect=transport),patch.object(n,'login_smtp'):
   for i,flags in enumerate(product([False,True],repeat=3)):record(f'RT-COMB-{i:02}',lambda flags=flags,i=i:combination(flags,i))
   idx=200
   for module in ['retirement','payroll']:
    for freq in ['D','W','B','M','MD']:
     idx+=1;record(f'RT-FREQ-{module}-{freq}',lambda module=module,freq=freq,idx=idx:scheduled_frequency(module,freq,AT,idx))
   for freq,at in [('D',AT),('W',AT),('B',AT),('M',datetime(2027,1,1,14,tzinfo=ZONE)),('Q',datetime(2027,4,1,14,tzinfo=ZONE)),('A',datetime(2027,1,1,14,tzinfo=ZONE))]:
    idx+=1;record(f'RT-FREQ-audit-{freq}',lambda freq=freq,at=at,idx=idx:scheduled_frequency('process-validator',freq,at,idx))
   record('RT-BURST-9-JOBS',burst);record('RT-CONCURRENT-CLAIM-RESTART',restart)
   for offset,expected in [(-1,False),(0,True),(299,True),(300,False),(86400,True)]:record(f'RT-WINDOW-{offset}',lambda offset=offset,expected=expected:boundary(offset,expected))
  server.shutdown()
 summaries=[]
 for i,item in enumerate(MESSAGES):
  msg=item['message'];(OUT/f'smtp-message-{i:03}.eml').write_bytes(msg.as_bytes());files=list(msg.iter_attachments());summaries.append({'envelope':item['to'],'to':str(msg['To']),'cc':str(msg['Cc'] or ''),'subject':str(msg['Subject']),'attachments':[x.get_filename() for x in files]})
 check(all(set(x['envelope'])<={'test@yopmail.com','new@yopmail.com'} for x in summaries))
 (OUT/'smtp-simulated.json').write_text(json.dumps(summaries,indent=2));(OUT/'runtime-results.json').write_text(json.dumps(RESULTS,indent=2))
 print(json.dumps({'passed':sum(x['status']=='passed' for x in RESULTS),'failed':sum(x['status']=='failed' for x in RESULTS),'localSmtpMessages':len(MESSAGES),'schedulerStopped':w.runtime is None}),flush=True)
if __name__=='__main__':main()
