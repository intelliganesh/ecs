from common import *
import socket,subprocess,time,concurrent.futures,uuid
from urllib.request import Request,urlopen
from urllib.error import HTTPError
processes=[]
def request(port,path,method='GET',key=None):
 try:
  with urlopen(Request(f'http://127.0.0.1:{port}'+path,method=method,headers={'Idempotency-Key':key} if key else {}),timeout=20) as response:return response.status,json.load(response)
 except HTTPError as error:return error.code,json.load(error)
def wait(fn):
 end=time.monotonic()+20
 while time.monotonic()<end:
  if fn():return
  time.sleep(.05)
 raise AssertionError('Runtime wait timed out')
def events():return [json.loads(x) for x in (OUT/'events.jsonl').read_text().splitlines()] if (OUT/'events.jsonl').exists() else []
def start(name):
 sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1];sock.close();log=(OUT/f'instance-{name}.log').open('w');env=os.environ.copy();env['QA_ACTOR']=name
 p=subprocess.Popen([sys.executable,'-B',str(OUT/'instance.py'),str(port)],stdout=log,stderr=subprocess.STDOUT,env=env);processes.append((p,port,log))
 def ready():
  if p.poll() is not None:raise RuntimeError('Instance exited')
  try:return request(port,'/health')[0]==200
  except Exception:return False
 wait(ready);return port
def rows(id):
 with engine.connect() as c:return [dict(x) for x in c.execute(text('SELECT AUDIT_ID,AUDIT_FLAG FROM dbo.SYD_AUDIT_DATA WHERE MASTER_AUDIT_ID=:id ORDER BY AUDIT_ID'),{'id':id}).mappings()]
if __name__=='__main__':
 assert not (OUT/'fixtures.json').exists()
 with engine.connect() as c:
  assert c.execute(text("SELECT COUNT(*) FROM dbo.SYD_AUDIT_DATA WHERE AUDIT_FLAG='N'")).scalar_one()==0
  assert c.execute(text("SELECT COUNT(*) FROM PRISM.EXPORT.EMPLOYEE_PER WHERE EE_ID NOT IN ('D00901','D00902','D00903') OR EE_ID IS NULL")).scalar_one()==0
  definitions=[dict(x) for x in c.execute(text('SELECT o.name,m.definition FROM sys.objects o JOIN sys.sql_modules m ON m.object_id=o.object_id')).mappings()]
 before=original_fingerprints();save('data-before.json',before);save('definitions-before.json',definitions)
 run='OverlapFixQA-'+uuid.uuid4().hex[:8];payload=json.loads((ROOT/'qa-results/process-validator-local-20261201/fixture.json').read_text());payload.update(auditName=run,emailSubject='Fictional '+run+' #1#',sqlKey=run+'#1#-#5#-#7#')
 with engine.begin() as c:
  statement,values=api._statement(17,params(payload,True));id=api._execute_identity_query(c,str(statement),values)
  api._execute(c,20,{'AUD_ID':id,'NOTIFY_NAME':'Fictional overlap QA','NOTIFY_TO_MAIL':'test@yopmail.com','NOTIFY_CC_MAIL':'new@yopmail.com'})
 f={'run':run,'payroll':{},'audits':{'overlap':{'id':id,'payload':payload}},'at':AT.isoformat()};save('fixtures.json',f)
 try:
  a=start('overlap-A');b=start('overlap-B');path=f'/api/v1/process-validator/audit-cases/{id}/run'
  with concurrent.futures.ThreadPoolExecutor(1) as pool:
   manual=pool.submit(request,a,path,'POST','manual-1');wait(lambda:len([x for x in events() if x['event']=='snapshot'])==1)
   code,rejected=request(b,'/qa/scheduled','POST');assert code==200 and rejected['phase']=='rejected' and rejected['execution_status']=='already_in_progress' and rejected['automatic_retry'] is False and 'runId' not in rejected
   assert manual.result()[0]==200
  first=rows(id);assert len(first)==1 and first[0]['AUDIT_FLAG']=='Y'
  for port in [a,b]:assert request(port,'/qa/discover','POST')[0]==200
  assert request(b,'/qa/scheduled','POST')[1]['phase']=='rejected'
  assert rows(id)==first;assert len([x for x in events() if x['event']=='simulated_smtp'])==1
  code,later=request(a,path,'POST','manual-2');assert code==200 and later['runId']!=first[0]['AUDIT_ID'];assert len(rows(id))==2
  save('overlap-runtime-results.json',{'status':'passed','instances':2,'actualLocalDatabase':True,'manualRunId':first[0]['AUDIT_ID'],'rejectedScheduledState':rejected,'snapshotsAfterOverlap':1,'snapshotsAfterDiscoveryAndRepeatedWorker':1,'simulatedMessagesAfterOverlap':1,'subsequentDeliberateManualRunId':later['runId'],'noAutomaticRetry':True,'noDuplicateSnapshotOrMail':True,'actualEmailsSent':0})
 finally:
  for p,port,log in processes:
   if p.poll() is None:
    try:request(port,'/qa/shutdown')
    except Exception:pass
    try:p.wait(20)
    except subprocess.TimeoutExpired:p.terminate();p.wait(5)
   log.close()
  disable_fixtures();assert original_fingerprints(f)==before
  with engine.connect() as c:assert [dict(x) for x in c.execute(text('SELECT o.name,m.definition FROM sys.objects o JOIN sys.sql_modules m ON m.object_id=o.object_id')).mappings()]==definitions
  save('shutdown.json',{'servicesStopped':True,'fixtureDisabled':True,'originalBusinessRowsUnchanged':True,'sqlModuleDefinitionsUnchanged':True,'actualEmailsSent':0});engine.dispose()
 print(json.dumps(load('overlap-runtime-results.json'),indent=2))
