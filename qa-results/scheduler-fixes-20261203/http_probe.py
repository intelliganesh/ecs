from runtime_probe import *
from fastapi import FastAPI
from sqlalchemy.exc import SQLAlchemyError
import uvicorn,concurrent.futures,socket
from urllib.request import Request,urlopen
from urllib.error import HTTPError
def http_post(url,timeout):
 try:
  with urlopen(Request(url,method="POST"),timeout=timeout) as response:
   body=response.read();return NS(status_code=response.status,json=lambda:json.loads(body))
 except HTTPError as response:
  body=response.read();return NS(status_code=response.code,json=lambda:json.loads(body))

app=FastAPI();app.include_router(api.router,prefix='/api/v1')
settings=cfg('http-manual',mail_enabled=False);SNAPSHOTS=[];first=threading.Event();release=threading.Event()
@contextmanager
def connection(*a,**kw):yield NS()
def snapshot(*a):
 with lock:SNAPSHOTS.append(len(SNAPSHOTS)+1);id=SNAPSHOTS[-1]
 first.set();release.wait(2);return {'runId':id,'rowCount':1}

def rapid(url):
 with concurrent.futures.ThreadPoolExecutor(5) as pool:
  futures=[pool.submit(http_post,url+'/api/v1/process-validator/audit-cases/99101/run',timeout=5) for _ in range(5)]
  first.wait(2);time.sleep(.1);release.set();responses=[f.result() for f in futures]
 evidence={'statuses':[x.status_code for x in responses],'snapshots':len(SNAPSHOTS),'runIds':[x.json().get('runId') for x in responses if x.status_code==200]}
 (OUT/'http-rapid-evidence.json').write_text(json.dumps(evidence,indent=2));check(len(SNAPSHOTS)==1,f'Five concurrent HTTP requests created {len(SNAPSHOTS)} snapshots');return evidence

def notification_db_error():
 settings.mail_enabled=True;calls=[]
 @contextmanager
 def fail_delivery(*a,**kw):
  calls.append(1)
  if len(calls)==2:raise SQLAlchemyError('controlled DB failure opening notification transaction')
  yield NS()
 with patch.object(api,'_connection',side_effect=fail_delivery):
  result=api.run_audit_case(99102)
 check(result.get('notificationError'),'Expected saved-run response with notification error');return result

if __name__=='__main__':
 sock=socket.socket();sock.bind(('127.0.0.1',0));sock.listen(64);port=sock.getsockname()[1];server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=port,log_config=None,access_log=False))
 with patch.object(api,'_connection',side_effect=connection),patch.object(api,'_details',return_value={}),patch.object(api,'run_snapshot',side_effect=snapshot),patch.object(api,'get_settings',return_value=settings):
  thread=threading.Thread(target=server.run,kwargs={'sockets':[sock]});thread.start()
  try:wait(lambda:server.started);record('RT-HTTP-PV-RAPID-REQUESTS',lambda:rapid(f'http://127.0.0.1:{port}'))
  finally:server.should_exit=True;thread.join(5);sock.close()
 (OUT/'http-results.json').write_text(json.dumps(RESULTS,indent=2));print(json.dumps(RESULTS,indent=2))
