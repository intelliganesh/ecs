from runtime_probe import *
from app import scheduler_state as state,scheduled_mail as delivery
from app.scheduler_runtime import database_timeout
from fastapi import HTTPException
import socket


def recovery(kind,module,id):
 settings=cfg(f'extra-{kind}-{module}');output=OUT/f'fixtures-extra/{kind}-{module}';slot=AT.astimezone(UTC);path=slot_file(settings,module,id,slot)
 if kind=='rejected':
  class Reject(smtplib.SMTP):
   def send_message(self,*a,**kw):raise smtplib.SMTPDataError(554,b'controlled rejection')
  with patch.object(mail,'open_smtp',side_effect=lambda s:Reject('127.0.0.1',PORT,timeout=2)):
   execute_report_slot(settings,module,id,slot,output,lambda:gen(module,id,output))
  saved=read_state(path);check(saved['phase']=='generated');check(saved['delivery']['status']=='pending')
  for recipient in saved['delivery']['recipients']:recipient['next_attempt']=datetime(2020,1,1,tzinfo=UTC).isoformat()
  write_state(path,saved)
  execute_report_slot(settings,module,id,slot,output,lambda:(_ for _ in()).throw(AssertionError('regenerated')))
  check(read_state(path)['phase']=='complete');check(COUNTS[(module,id)]==1)
 elif kind=='uncertain':
  class Disconnect(smtplib.SMTP):
   def send_message(self,*a,**kw):super().send_message(*a,**kw);raise smtplib.SMTPServerDisconnected('controlled loss after acceptance')
  with patch.object(mail,'open_smtp',side_effect=lambda s:Disconnect('127.0.0.1',PORT,timeout=2)):
   execute_report_slot(settings,module,id,slot,output,lambda:gen(module,id,output))
  before=len(MESSAGES);execute_report_slot(settings,module,id,slot,output,lambda:gen(module,id,output));check(len(MESSAGES)==before);check(read_state(path)['phase']=='review_required')
 elif kind=='incomplete':
  def broken():output.mkdir(parents=True,exist_ok=True);(output/'partial.csv').write_text('Fictional partial');raise OSError('controlled writer interruption')
  execute_report_slot(settings,module,id,slot,output,broken);check(read_state(path)['phase']=='review_required')
  execute_report_slot(settings,module,id,slot,output,lambda:(_ for _ in()).throw(AssertionError('replayed partial')))
 elif kind=='timeout':
  def timeout():raise state.GenerationNotStarted('controlled pre-execution DB timeout')
  execute_report_slot(settings,module,id,slot,output,timeout);saved=read_state(path);check(saved['phase']=='retry_generation');saved['next_attempt']=datetime(2020,1,1,tzinfo=UTC).isoformat();write_state(path,saved)
  execute_report_slot(settings,module,id,slot,output,lambda:gen(module,id,output));check(read_state(path)['phase']=='complete')
 return {'fault':kind,'module':module,'state':read_state(path)['phase'],'externalDatabase':False}

def backpressure():
 settings=cfg('extra-burst-rescan',scheduler_workers_per_module=1);rows=[{'jobid':i,'startDateTime':AT.replace(tzinfo=None),'ScheduleType':'D'} for i in range(701,704)]
 with environment(settings,rows=rows):
  scheduler=r.start_scheduler(settings)
  try:
   def done():return all((read_state(slot_file(settings,m,i,AT)) or {}).get('phase')=='complete' for m in ['retirement','payroll','process-validator'] for i in range(701,704))
   for _ in range(12):
    if done():break
    time.sleep(.15)
    for j in scheduler.get_jobs():scheduler.modify_job(j.id,next_run_time=datetime.now(UTC))
   wait(done)
   return {'jobs':9,'workersPerModule':1,'discovery':'actual APScheduler callbacks advanced repeatedly','allComplete':True}
  finally:scheduler.shutdown()

def manual_clicks():
 # Real route is invoked, DB-dependent snapshot creation replaced by controlled in-memory service.
 settings=cfg('extra-manual',mail_enabled=False);entered=threading.Event();release=threading.Event();calls=[]
 @contextmanager
 def connection(*a,**kw):yield NS()
 def snapshot(*a):calls.append(1);entered.set();release.wait(1);return {'runId':len(calls),'rowCount':1}
 with patch.object(api,'_connection',side_effect=connection),patch.object(api,'_details',return_value={}),patch.object(api,'run_snapshot',side_effect=snapshot),patch.object(api,'get_settings',return_value=settings):
  ts=[threading.Thread(target=api.run_audit_case,args=(901,)) for _ in range(5)]
  for t in ts:t.start()
  entered.wait(1);release.set()
  for t in ts:t.join()
 check(len(calls)==1,f'{len(calls)} snapshots from five overlapping requests; no application request deduplication')
 return len(calls)

def worker_health():
 settings=cfg('extra-health');runtime=w.SchedulerRuntime(1);w.runtime=runtime
 try:
  runtime.submit('retirement',1,lambda:(_ for _ in()).throw(RuntimeError('controlled DB outage')))
  event=threading.Event();runtime.submit('payroll',2,event.set);check(event.wait(2));wait(lambda:not runtime.snapshot()['activeJobs']);result=scheduler_health(settings)
  check(result['status']=='degraded');check(runtime.snapshot()['jobs']['retirement:1']['state']=='failed');return {'healthyModuleContinued':True,'health':'degraded'}
 finally:runtime.shutdown();w.runtime=None

def timeout_restore():
 conn=NS(connection=NS(driver_connection=NS(timeout=9)))
 try:
  with database_timeout(conn,1):check(conn.connection.driver_connection.timeout==1);raise TimeoutError('controlled')
 except TimeoutError:pass
 check(conn.connection.driver_connection.timeout==9);return 'driver timeout restored after exception; no real driver cancellation tested'

if __name__=='__main__':
 with Server(('127.0.0.1',0),SMTPHandler) as server:
  PORT=server.server_address[1];threading.Thread(target=server.serve_forever,daemon=True).start()
  transport=lambda s:smtplib.SMTP('127.0.0.1',PORT,timeout=3)
  with patch.object(mail,'open_smtp',side_effect=transport),patch.object(mail,'login_smtp'),patch.object(n,'open_smtp',side_effect=transport),patch.object(n,'login_smtp'):
   record('RT-BURST-RESCAN',backpressure)
   id=800
   for module in ['retirement','payroll']:
    for kind in ['rejected','uncertain','incomplete','timeout']:
     id+=1;record(f'RT-FAULT-{module}-{kind}',lambda module=module,kind=kind,id=id:recovery(kind,module,id))
   record('RT-MANUAL-PV-RAPID-REQUESTS',manual_clicks);record('RT-HEALTH-FAILURE-ISOLATION',worker_health);record('RT-DRIVER-TIMEOUT-RESTORE',timeout_restore)
  server.shutdown()
 (OUT/'runtime-extra-results.json').write_text(json.dumps(RESULTS,indent=2));print(json.dumps({'passed':sum(x['status']=='passed' for x in RESULTS),'failed':sum(x['status']=='failed' for x in RESULTS)}))
