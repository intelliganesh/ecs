from common import *
from contextlib import asynccontextmanager,ExitStack
from unittest.mock import patch
from app import process_validator_scheduler as scheduler,process_validator_notifications as notices
from app.scheduler_state import file_lock,slot_file,read_state
from fastapi import FastAPI,Request
import uvicorn,threading,time,signal
f=load('fixtures.json');id=f['audits']['overlap']['id'];AT=datetime.fromisoformat(f['at']);NAME=os.environ['QA_ACTOR']
cfg=Settings(_env_file=None,**{k.lower():x for k,x in v.items() if k in {'DB_HOST','DB_NAME','DB_USER','DB_PASSWORD','DB_PORT','MSSQL_DRIVER','MSSQL_TRUST_SERVER_CERTIFICATE'}},scheduler_enabled=True,retirement_scheduler_enabled=False,process_validator_scheduler_enabled=True,payroll_scheduler_enabled=False,scheduler_timezone='Asia/Kolkata',process_validator_schedule_time='14:00',scheduler_state_dir=OUT/'state',scheduler_coordination_key=f['run'],report_output_dir=OUT/'reports',mail_enabled=True,mail_host='127.0.0.1',mail_username='fictional',mail_password='fictional',mail_from_address='qa@example.invalid')
def trace(event,**data):
 with file_lock(OUT/'events.lock',blocking=True):
  with (OUT/'events.jsonl').open('a') as out:out.write(json.dumps({'event':event,'actor':NAME,**data})+'\n')
real_snapshot=api.run_snapshot;real_list=api.list_audit_cases

def snapshot(c,audit):
 result=real_snapshot(c,audit);trace('snapshot',runId=result['runId']);time.sleep(1.5);return result
class SMTP:
 def __enter__(self):return self
 def __exit__(self,*a):pass
 def login(self,*a):pass
 def send_message(self,message,from_addr=None,to_addrs=None):
  assert set(to_addrs)<={'test@yopmail.com','new@yopmail.com'};assert 'D00901' in message.get_content() and 'Demo' in message.get_content()
  trace('simulated_smtp',recipients=to_addrs);return {}
@asynccontextmanager
async def lifespan(app):
 with ExitStack() as stack:
  stack.enter_context(patch.object(api,'get_settings',return_value=cfg));stack.enter_context(patch.object(api,'run_snapshot',side_effect=snapshot));stack.enter_context(patch.object(api,'list_audit_cases',side_effect=lambda:[x for x in real_list() if x['id']==id]));stack.enter_context(patch.object(notices,'open_smtp',return_value=SMTP()))
  clock=stack.enter_context(patch.object(scheduler,'datetime',wraps=datetime));clock.now.return_value=AT
  try:yield
  finally:engine.dispose()
app=FastAPI(lifespan=lifespan)
@app.middleware('http')
async def guard(request:Request,next_call):
 if request.method!='GET' and not request.url.path.startswith('/qa/') and request.url.path!=f'/api/v1/process-validator/audit-cases/{id}/run':
  return __import__('starlette.responses',fromlist=['JSONResponse']).JSONResponse({'detail':'Fixture Runs only'},403)
 return await next_call(request)
@app.get('/health')
def health():return {'pid':os.getpid()}
@app.post('/qa/scheduled')
def scheduled():scheduler._run_audit(cfg,id,AT.astimezone(UTC),now=AT);return read_state(slot_file(cfg,'process-validator',id,AT))
@app.post('/qa/discover')
def discovery():scheduler.run_due_audits(cfg,ZONE);return {'discovered':True}
@app.get('/qa/shutdown')
def stop():threading.Timer(.1,lambda:os.kill(os.getpid(),signal.SIGTERM)).start();return {'stopping':True}
app.include_router(api.router,prefix='/api/v1')
if __name__=='__main__':uvicorn.run(app,host='127.0.0.1',port=int(sys.argv[1]),access_log=False)
