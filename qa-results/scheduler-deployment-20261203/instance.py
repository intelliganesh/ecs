from common import *
import threading,time,smtplib,logging,signal
from contextlib import asynccontextmanager,contextmanager,ExitStack
from types import SimpleNamespace as NS
from unittest.mock import patch
from fastapi import FastAPI,Request,HTTPException
from app import report_scheduler as r,payroll_scheduler as p,process_validator_scheduler as pv,report_mail,process_validator_notifications as notices
from app.scheduler_state import file_lock,execute_report_slot,slot_file,read_state
from app.retirement_results import ReportFile
from app.scheduler_health import scheduler_health
import uvicorn
f=load('fixtures.json');NAME=os.environ['QA_ACTOR'];SMTP_PORT=int(sys.argv[2]);PORT=int(sys.argv[1]);AT=datetime.fromisoformat(f['at'])
settings=Settings(_env_file=None,**{k.lower():x for k,x in v.items() if k in {'DB_HOST','DB_NAME','DB_USER','DB_PASSWORD','DB_PORT','MSSQL_DRIVER','MSSQL_TRUST_SERVER_CERTIFICATE'}},scheduler_enabled=True,retirement_scheduler_enabled=False,payroll_scheduler_enabled=True,process_validator_scheduler_enabled=True,scheduler_timezone='Asia/Kolkata',process_validator_schedule_time='14:00',report_output_dir=OUT/'shared-reports',scheduler_state_dir=OUT/'shared-state',scheduler_coordination_key=f['run'],scheduler_db_timeout_seconds=15,mail_enabled=True,mail_host='127.0.0.1',mail_port=SMTP_PORT,mail_username='fictional',mail_password='fictional',mail_from_address='qa@example.invalid',mail_from_name='Fictional QA')
logging.basicConfig(level=logging.INFO,format='%(asctime)s %(name)s %(levelname)s %(message)s')

def trace(kind,**data):
 with file_lock(OUT/'events.lock',blocking=True):
  with (OUT/'events.jsonl').open('a') as output:output.write(json.dumps({'event':kind,'actor':NAME,'pid':os.getpid(),'at':time.time(),**data})+'\n')
class Result:
 def __init__(self,rows):self.rows=rows
 def mappings(self):return self
 def all(self):return self.rows
class Connection:
 def __init__(self,c):self.c=c
 def __getattr__(self,name):return getattr(self.c,name)
 def execute(self,statement,*a,**kw):
  result=self.c.execute(statement,*a,**kw)
  if str(statement)==str(p.READ_ENABLED_SCHEDULES):return Result([x for x in result.mappings().all() if x['jobid']==f['payroll']['main']])
  return result
class Engine:
 url=engine.url
 @contextmanager
 def begin(self):
  with engine.begin() as c:yield Connection(c)
 @contextmanager
 def connect(self):
  with engine.connect() as c:yield Connection(c)
real_list=api.list_audit_cases
real_snapshot=api.run_snapshot
real_source=payroll._load_source

def snapshot(c,audit):
 result=real_snapshot(c,audit);trace('snapshot',auditId=audit['id'],runId=result['runId'])
 if audit['id']==f['audits']['overlap']['id']:time.sleep(2)
 return result

def source(c,job,*a,**kw):
 trace('payroll_sp_start',jobId=job.id)
 try:return real_source(c,job,*a,**kw)
 finally:trace('payroll_sp_end',jobId=job.id)

@asynccontextmanager
async def lifespan(app):
 with ExitStack() as stack:
  for owner in [payroll,api]:stack.enter_context(patch.object(owner,'get_settings',return_value=settings))
  stack.enter_context(patch.object(payroll,'engine',Engine()))
  stack.enter_context(patch.object(api,'list_audit_cases',side_effect=lambda:[x for x in real_list() if x['id']==f['audits']['main']['id']]))
  stack.enter_context(patch.object(api,'run_snapshot',side_effect=snapshot));stack.enter_context(patch.object(payroll,'_load_source',side_effect=source))
  for owner in [report_mail,notices]:
   stack.enter_context(patch.object(owner,'open_smtp',side_effect=lambda s:smtplib.SMTP('127.0.0.1',SMTP_PORT,timeout=5)))
   stack.enter_context(patch.object(owner,'login_smtp'))
  for owner in [p,pv]:
   clock=stack.enter_context(patch.object(owner,'datetime',wraps=datetime));clock.now.return_value=AT
  scheduler=r.start_scheduler(settings);trace('started')
  try:yield
  finally:scheduler.shutdown();engine.dispose();trace('stopped')
app=FastAPI(lifespan=lifespan)
@app.middleware('http')
async def scope(request:Request,next_call):
 if request.method!='GET' and not request.url.path.startswith('/qa/'):
  allowed={f'/api/v1/process-validator/audit-cases/{x["id"]}/run' for x in f['audits'].values()}|{f'/api/v1/payroll-builder/jobs/{x}/run' for x in f['payroll'].values()}
  if request.method!='POST' or request.url.path not in allowed:return __import__('starlette.responses',fromlist=['JSONResponse']).JSONResponse({'detail':'Only dedicated QA Runs are permitted'},403)
 return await next_call(request)
@app.get('/health')
def health():return {'actor':NAME,'pid':os.getpid(),'scheduler':scheduler_health(settings)}
@app.post('/qa/payroll-overlap')
def scheduled_payroll():p._run_scheduled_job(settings,f['payroll']['overlap'],AT.astimezone(UTC),AT);return read_state(slot_file(settings,'payroll',f['payroll']['overlap'],AT))
@app.post('/qa/audit-overlap')
def scheduled_audit():pv._run_audit(settings,f['audits']['overlap']['id'],AT.astimezone(UTC),now=AT);return read_state(slot_file(settings,'process-validator',f['audits']['overlap']['id'],AT))
@app.post('/qa/retirement')
def retirement_fixture():
 id=900001;output=settings.report_output_dir/'synthetic-retirement'
 def generate():
  trace('retirement_synthetic_generation',jobId=id);time.sleep(.1);output.mkdir(parents=True,exist_ok=True);content='Employee,Amount\r\nFictional QA,125.00\r\n';(output/'fictional.csv').write_text(content)
  return NS(id=id,subscriptions=NS(rows=[NS(companyId=None,client='1',email='test@yopmail.com;new@yopmail.com')],mergeFiles=False)),[ReportFile('fictional.csv',[],content,frozenset({'1'}))]
 execute_report_slot(settings,'retirement',id,AT,output,generate);return read_state(slot_file(settings,'retirement',id,AT))
@app.get('/qa/shutdown')
def shutdown():threading.Timer(.1,lambda:os.kill(os.getpid(),signal.SIGTERM)).start();return {'stopping':True}
app.include_router(api.router,prefix='/api/v1');app.include_router(payroll.router,prefix='/api/v1')
if __name__=='__main__':uvicorn.run(app,host='127.0.0.1',port=PORT,access_log=False,log_config=None)
