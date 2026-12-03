from common import *
import subprocess,socket,socketserver,threading,time,concurrent.futures,resource,csv
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from email.parser import BytesParser
from email import policy
MESSAGES=[];LOCK=threading.Lock();CASES=[];PROCESSES=[];DURATION=int(os.environ.get('QA_SOAK_SECONDS','600'))
f=load('fixtures.json')
class Handler(socketserver.StreamRequestHandler):
 def handle(self):
  self.wfile.write(b'220 isolated QA sink\r\n');recipients=[]
  while True:
   line=self.rfile.readline()
   if not line:return
   command=line.decode(errors='replace').strip();verb=command.split(' ',1)[0].upper()
   if verb in ['EHLO','HELO']:self.wfile.write(b'250 localhost\r\n')
   elif verb=='MAIL':recipients=[];self.wfile.write(b'250 OK\r\n')
   elif verb=='RCPT':
    address=command.split(':',1)[1].strip().strip('<>')
    if address not in {'test@yopmail.com','new@yopmail.com'}:self.wfile.write(b'550 Not permitted\r\n')
    else:recipients.append(address);self.wfile.write(b'250 OK\r\n')
   elif verb=='DATA':
    self.wfile.write(b'354 end with dot\r\n');data=[]
    while True:
     line=self.rfile.readline()
     if not line or line==b'.\r\n':break
     data.append(line[1:] if line.startswith(b'..') else line)
    msg=BytesParser(policy=policy.default).parsebytes(b''.join(data));attachments=list(msg.iter_attachments())
    contents=[x.get_payload(decode=True).decode() for x in attachments] if attachments else [msg.get_content()]
    if not recipients or not all('D00901' in x or 'Fictional' in x for x in contents):self.wfile.write(b'550 Not verified fictional\r\n');continue
    with LOCK:
     MESSAGES.append({'subject':str(msg['Subject']),'envelope':list(recipients),'attachments':[x.get_filename() for x in attachments],'at':time.time()})
     save('simulated-mail.json',MESSAGES)
    self.wfile.write(b'250 simulated acceptance\r\n')
   elif verb=='QUIT':self.wfile.write(b'221 bye\r\n');return
   elif verb in ['RSET','NOOP']:self.wfile.write(b'250 OK\r\n')
   else:self.wfile.write(b'502 unsupported\r\n')
class Sink(socketserver.ThreadingTCPServer):allow_reuse_address=True;daemon_threads=True

def request(port,path,method='GET',key=None,timeout=30):
 headers={'Idempotency-Key':key} if key else {}
 try:
  with urlopen(Request(f'http://127.0.0.1:{port}'+path,method=method,headers=headers),timeout=timeout) as response:return response.status,json.load(response)
 except HTTPError as response:
  body=response.read()
  try:value=json.loads(body)
  except Exception:value=body.decode()[:500]
  return response.code,value

def wait(fn,seconds=30):
 until=time.monotonic()+seconds
 while time.monotonic()<until:
  if fn():return
  time.sleep(.1)
 raise AssertionError('Condition timed out')
def check(value,message='assertion failed'):
 if not value:raise AssertionError(message)
def case(id,fn):
 start=time.monotonic()
 try:detail=fn();status='passed'
 except Exception as exc:detail=repr(exc);status='failed'
 CASES.append({'id':id,'status':status,'detail':detail,'seconds':round(time.monotonic()-start,3)});save('cases.json',CASES);print(id,status,flush=True)
def events():
 if not (OUT/'events.jsonl').exists():return []
 return [json.loads(x) for x in (OUT/'events.jsonl').read_text().splitlines() if x.strip()]
def state(module,id):
 from app.scheduler_state import slot_file,read_state
 from app.core.config import Settings
 settings=Settings(_env_file=None,db_host='127.0.0.1',db_name='ecs',scheduler_state_dir=OUT/'shared-state',report_output_dir=OUT/'shared-reports',scheduler_coordination_key=f['run'])
 return read_state(slot_file(settings,module,id,datetime.fromisoformat(f['at'])))
def start(name,smtp):
 sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1];sock.close();log=(OUT/f'instance-{name}-{time.time_ns()}.log').open('w')
 env=os.environ.copy();env['QA_ACTOR']=name
 process=subprocess.Popen([sys.executable,'-B',str(OUT/'instance.py'),str(port),str(smtp)],stdout=log,stderr=subprocess.STDOUT,env=env);PROCESSES.append((process,port,log));wait(lambda:ready(process,port),20);return process,port,log

def ready(process,port):
 if process.poll() is not None:raise AssertionError('Instance exited; inspect instance log')
 try:return request(port,'/health',timeout=1)[0]==200
 except Exception:return False

def stop(item):
 process,port,log=item
 if process.poll() is None:
  try:request(port,'/qa/shutdown',timeout=2)
  except Exception:pass
  try:process.wait(20)
  except subprocess.TimeoutExpired:process.terminate();process.wait(5)
 log.close()
def main_counts():
 with engine.connect() as c:
  audit=c.execute(text('SELECT COUNT(*) FROM dbo.SYD_AUDIT_DATA WHERE MASTER_AUDIT_ID=:id'),{'id':f['audits']['main']['id']}).scalar_one()
  flags=[x for x, in c.execute(text('SELECT AUDIT_FLAG FROM dbo.SYD_AUDIT_DATA WHERE MASTER_AUDIT_ID=:id'),{'id':f['audits']['main']['id']})]
  history=[dict(x) for x in c.execute(text('SELECT Job_Last_Status,Job_Last_Message FROM dbo.payroll_history WHERE Job_Id=:id'),{'id':f['payroll']['main']}).mappings()]
  return {'auditRows':audit,'auditFlags':flags,'payrollHistory':history}

def initial(a,b):
 wait(lambda:(state('payroll',f['payroll']['main']) or {}).get('phase')=='complete' and (state('process-validator',f['audits']['main']['id']) or {}).get('phase')=='complete')
 counts=main_counts();check(counts['auditRows']==1 and counts['auditFlags']==['Y'])
 starts=[x for x in events() if x['event']=='payroll_sp_start' and x['jobId']==f['payroll']['main']];check(len(starts)==1,'Duplicate real scheduled payroll execution')
 check(len([x for x in events() if x['event']=='snapshot' and x['auditId']==f['audits']['main']['id']])==1)
 health=[request(x[1],'/health')[1] for x in [a,b]];check(len({x['pid'] for x in health})==2)
 return {'counts':counts,'instancePids':[x['pid'] for x in health],'payrollSpExecutions':len(starts),'realDatabase':True}

def retirement(a,b):
 with concurrent.futures.ThreadPoolExecutor(2) as pool:responses=[x.result() for x in [pool.submit(request,a[1],'/qa/retirement','POST'),pool.submit(request,b[1],'/qa/retirement','POST')]]
 check(all(x[0]==200 for x in responses));check(len([x for x in events() if x['event']=='retirement_synthetic_generation'])==1)
 return {'syntheticGenerations':1,'instances':2,'actualRetirementSP':'blocked, never invoked'}

def persistence(a,b,smtp):
 path=f'/api/v1/process-validator/audit-cases/{f["audits"]["load"]["id"]}/run';code,response=request(a[1],path,'POST','persistent-request');check(code==200);id=response['runId'];before=len(MESSAGES);counts=main_counts()
 stop(a);stop(b);a=start('A-restarted',smtp);b=start('B-restarted',smtp)
 wait(lambda:request(a[1],'/health')[1]['scheduler']['discoveryReady'] and request(b[1],'/health')[1]['scheduler']['discoveryReady'])
 check(main_counts()==counts,'Restart duplicated committed scheduled results')
 code,replayed=request(b[1],path,'POST','persistent-request');check(code==200 and replayed['runId']==id);check(len(MESSAGES)==before,'Restart replay duplicated mail')
 return a,b,{'sameCommittedRunId':id,'cachedAcrossProcessRestart':True,'noNewScheduledRows':True,'noNewMail':True,'counts':counts}

def payroll_overlap(a,b):
 id=f['payroll']['overlap'];manual=f'/api/v1/payroll-builder/jobs/{id}/run?start_date=2026-11-01&end_date=2026-11-30'
 with concurrent.futures.ThreadPoolExecutor(2) as pool:
  with engine.begin() as c:
   c.execute(payroll.LOCK_JOB,{'jobid':id}).scalar_one()
   first=pool.submit(request,a[1],manual,'POST');second=pool.submit(request,b[1],'/qa/payroll-overlap','POST');time.sleep(1)
   check(not first.done() and not second.done(),'Both should wait on the real SQL job lock')
  responses=[first.result(),second.result()]
 check(all(x[0]==200 for x in responses),str(responses))
 records=[x for x in events() if x.get('jobId')==id and x['event'] in {'payroll_sp_start','payroll_sp_end'}]
 active=0
 for row in sorted(records,key=lambda x:x['at']):active+=1 if row['event']=='payroll_sp_start' else -1;check(active<=1,'Concurrent procedure execution for same job')
 check(len(records)==4 and active==0)
 return {'manualAndScheduledResponses':[x[0] for x in responses],'serializedRealSqlCalls':2,'events':records}

def audit_overlap(a,b):
 item=f['audits']['overlap'];id=item['id'];audit_status(id,item['payload'],True)
 try:
  with concurrent.futures.ThreadPoolExecutor(2) as pool:
   first=pool.submit(request,a[1],f'/api/v1/process-validator/audit-cases/{id}/run','POST','overlap-request')
   wait(lambda:any(x['event']=='snapshot' and x['auditId']==id for x in events()))
   second=request(b[1],'/qa/audit-overlap','POST');manual=first.result()
  with engine.connect() as c:count=c.execute(text('SELECT COUNT(*) FROM dbo.SYD_AUDIT_DATA WHERE MASTER_AUDIT_ID=:id'),{'id':id}).scalar_one()
  saved=state('process-validator',id);save('audit-overlap-evidence.json',{'manual':manual,'scheduled':second,'snapshotCount':count,'state':saved})
  check(manual[0]==200 and count==1,'Overlap duplicated snapshots')
  check(saved['phase']!='review_required','Known not-started 409 was marked outcome-uncertain/review_required')
  return {'snapshots':count,'scheduledResponse':second[0]}
 finally:audit_status(id,item['payload'],False)

def sample(a,b,elapsed):
 entries=[]
 for process,port,_ in [a,b]:
  rss=int(subprocess.check_output(['ps','-p',str(process.pid),'-o','rss='],text=True).strip());threadrows=subprocess.check_output(['ps','-M','-p',str(process.pid)],text=True).splitlines();entries.append({'pid':process.pid,'rssKiB':rss,'threadRows':max(0,len(threadrows)-1),'health':request(port,'/health')[1]['scheduler']['status']})
 with engine.connect() as c:
  sessions=[dict(x) for x in c.execute(text("SELECT program_name,COUNT(*) connections FROM sys.dm_exec_sessions WHERE program_name LIKE 'ESC_DEPLOY_QA_%' GROUP BY program_name")).mappings()]
 return {'elapsedSeconds':round(elapsed,1),'instances':entries,'sqlSessions':sessions,'smtpMessages':len(MESSAGES)}

def soak(a,b):
 starttime=time.monotonic();samples=[];iterations=0;failures=[];path=f'/api/v1/process-validator/audit-cases/{f["audits"]["load"]["id"]}/run'
 try:
  with concurrent.futures.ThreadPoolExecutor(2) as pool:
   while time.monotonic()-starttime<DURATION:
    cycle=time.monotonic();key=f'soak-{iterations}';responses=[x.result() for x in [pool.submit(request,a[1],path,'POST',key),pool.submit(request,b[1],path,'POST',key)]]
    if not all(x[0] in {200,409} for x in responses) or not any(x[0]==200 for x in responses):failures.append({'iteration':iterations,'responses':responses})
    if iterations%4==0:
     code,response=request((a if iterations%8==0 else b)[1],f'/api/v1/payroll-builder/jobs/{f["payroll"]["load"]}/run?start_date=2026-11-01&end_date=2026-11-30','POST')
     if code!=200:failures.append({'payrollIteration':iterations,'response':response})
    if iterations%2==0:samples.append(sample(a,b,time.monotonic()-starttime));save('soak-samples.json',samples)
    iterations+=1;save('soak-progress.json',{'elapsedSeconds':round(time.monotonic()-starttime,1),'iterations':iterations,'failures':len(failures),'durationTargetSeconds':DURATION})
    time.sleep(max(0,5-(time.monotonic()-cycle)))
 finally:save('soak-errors.json',failures)
 samples.append(sample(a,b,time.monotonic()-starttime));save('soak-samples.json',samples)
 with engine.connect() as c:count=c.execute(text('SELECT COUNT(*) FROM dbo.SYD_AUDIT_DATA WHERE MASTER_AUDIT_ID=:id'),{'id':f['audits']['load']['id']}).scalar_one()
 check(not failures,str(failures[:2]));check(count==iterations+1,f'Expected {iterations+1} committed snapshots, got {count}')
 warm=samples[len(samples)//3:];memory=[x['rssKiB'] for row in warm for x in row['instances']];threads=[x['threadRows'] for row in warm for x in row['instances']]
 check(max(memory)-min(memory)<64*1024,'RSS growth exceeds bounded QA threshold 64MiB');check(max(threads)-min(threads)<12,'Thread growth exceeds bounded QA threshold')
 return {'seconds':round(time.monotonic()-starttime,1),'iterations':iterations,'httpRunRequests':iterations*2,'committedSnapshotRows':count,'rssRangeKiBAfterWarmup':[min(memory),max(memory)],'threadRangeAfterWarmup':[min(threads),max(threads)],'failures':len(failures),'thresholds':'64MiB RSS range and <12 thread rows after first third; bounded QA criteria, not production SLA'}

if __name__=='__main__':
 with Sink(('127.0.0.1',0),Handler) as sink:
  smtp=sink.server_address[1];threading.Thread(target=sink.serve_forever,daemon=True).start();a=b=None
  try:
   a=start('A',smtp);b=start('B',smtp);case('DEP-01-two-real-backends-deduplicate',lambda:initial(a,b));case('DEP-02-retirement-synthetic-shared-state',lambda:retirement(a,b))
   a,b,detail=persistence(a,b,smtp);CASES.append({'id':'DEP-03-committed-restart-replay','status':'passed','detail':detail});save('cases.json',CASES)
   case('DEP-04-payroll-real-manual-scheduled-overlap',lambda:payroll_overlap(a,b));case('DEP-05-audit-real-manual-scheduled-overlap',lambda:audit_overlap(a,b));case('DEP-06-ten-minute-load-soak',lambda:soak(a,b))
  finally:
   for item in PROCESSES:
    if item[0].poll() is None:stop(item)
   sink.shutdown();disable_fixtures();check(original_fingerprints(f)==load('original-data-before.json'),'Existing business records changed')
   with engine.connect() as c:
    definitions=[dict(x) for x in c.execute(text('SELECT o.name,m.definition FROM sys.objects o JOIN sys.sql_modules m ON m.object_id=o.object_id')).mappings()]
   check(definitions==load('definitions-before.json'),'Database module definitions changed');save('shutdown.json',{'allInstancesStopped':all(x[0].poll() is not None for x in PROCESSES),'fixturesDisabled':True,'existingBusinessRowsUnchanged':True,'moduleDefinitionsUnchanged':True,'actualEmailsSent':0})
   save('cases.json',CASES);engine.dispose()
 print(json.dumps(CASES,indent=2))
