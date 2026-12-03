"""Committed pending-notification recovery across two backend restarts, simulated SMTP."""
from common import *
import socketserver,threading,time
from email.parser import BytesParser
from email import policy
import controller as ctl
RECORDS=[];items=[]
class Handler(socketserver.StreamRequestHandler):
 def handle(self):
  self.wfile.write(b'220 QA restart sink\r\n');recipients=[]
  while True:
   line=self.rfile.readline()
   if not line:return
   command=line.decode(errors='replace').strip();verb=command.split(' ',1)[0].upper()
   if verb in ['EHLO','HELO']:self.wfile.write(b'250 localhost\r\n')
   elif verb=='MAIL':recipients=[];self.wfile.write(b'250 OK\r\n')
   elif verb=='RCPT':
    address=command.split(':',1)[1].strip().strip('<>')
    if address not in {'test@yopmail.com','new@yopmail.com'}:self.wfile.write(b'550 disallowed\r\n')
    else:recipients.append(address);self.wfile.write(b'250 OK\r\n')
   elif verb=='DATA':
    self.wfile.write(b'354 dot\r\n');parts=[]
    while True:
     line=self.rfile.readline()
     if not line or line==b'.\r\n':break
     parts.append(line)
    message=BytesParser(policy=policy.default).parsebytes(b''.join(parts));assert 'Demo' in message.get_content() and 'D00901' in message.get_content()
    with self.server.lock:
     reject=self.server.rejects>0
     if reject:self.server.rejects-=1
     RECORDS.append({'accepted':not reject,'recipients':recipients,'subject':str(message['Subject'])});save('restart-recovery-mail.json',RECORDS)
    self.wfile.write(b'554 controlled temporary rejection\r\n' if reject else b'250 simulated acceptance\r\n')
   elif verb=='QUIT':self.wfile.write(b'221 bye\r\n');return
   else:self.wfile.write(b'250 OK\r\n')
class Server(socketserver.ThreadingTCPServer):allow_reuse_address=True;daemon_threads=True

def rows(id):
 with engine.connect() as c:return [dict(x) for x in c.execute(text('SELECT AUDIT_ID,AUDIT_FLAG FROM dbo.SYD_AUDIT_DATA WHERE MASTER_AUDIT_ID=:id ORDER BY AUDIT_ID'),{'id':id}).mappings()]
if __name__=='__main__':
 assert (OUT/'shutdown.json').exists(),'Complete and stop initial soak first'
 f=load('fixtures.json');id=f['audits']['main']['id'];base=rows(id)
 with engine.connect() as c:assert c.execute(text("SELECT COUNT(*) FROM dbo.SYD_AUDIT_DATA WHERE AUDIT_FLAG='N'")).scalar_one()==0
 f['at']=(datetime.fromisoformat(f['at'])+timedelta(days=1)).isoformat();f['audits']['main']['payload']['sqlKey']+='RECOVERY';f['audits']['main']['payload']['emailSubject']='Fictional '+f['run']+' restart recovery #1#';save('fixtures.json',f);audit_status(id,f['audits']['main']['payload'],True);ctl.f=f
 with Server(('127.0.0.1',0),Handler) as server:
  server.lock=threading.Lock();server.rejects=1;smtp=server.server_address[1];threading.Thread(target=server.serve_forever,daemon=True).start()
  try:
   a=ctl.start('A-pending',smtp);b=ctl.start('B-pending',smtp);items.extend([a,b])
   ctl.wait(lambda:(ctl.state('process-validator',id) or {}).get('phase')=='generated');pending=rows(id);ctl.check(len(pending)==len(base)+1 and pending[-1]['AUDIT_FLAG']=='N');runid=pending[-1]['AUDIT_ID']
   ctl.stop(a);ctl.stop(b)
   from app.scheduler_state import slot_file,read_state
   statecfg=Settings(_env_file=None,db_host='127.0.0.1',db_name='ecs',scheduler_state_dir=OUT/'shared-state',scheduler_coordination_key=f['run'])
   pending_path=slot_file(statecfg,'process-validator',id,datetime.fromisoformat(f['at']))
   f['at']=(datetime.fromisoformat(f['at'])+timedelta(minutes=2)).isoformat();save('fixtures.json',f);ctl.f=f
   a=ctl.start('A-recovery',smtp);b=ctl.start('B-recovery',smtp);items.extend([a,b])
   ctl.wait(lambda:(read_state(pending_path) or {}).get('phase')=='complete');after=rows(id)
   ctl.check(len(after)==len(pending) and after[-1]=={'AUDIT_ID':runid,'AUDIT_FLAG':'Y'},'Recovery regenerated or failed acknowledgement');ctl.check(sum(x['accepted'] for x in RECORDS)==1 and len(RECORDS)==2,'Unexpected duplicate recovery SMTP')
   save('restart-recovery-results.json',{'status':'passed','committedPendingRunId':runid,'snapshotCountBefore':len(base),'snapshotCountPending':len(pending),'snapshotCountAfter':len(after),'smtpAttempts':len(RECORDS),'smtpAccepted':1,'newSnapshotsDuringRecovery':0,'processedFlag':'Y','realDatabase':True,'instancesPerPhase':2})
  finally:
   for item in items:
    if item[0].poll() is None:ctl.stop(item)
   server.shutdown();disable_fixtures();ctl.check(original_fingerprints(f)==load('original-data-before.json'));save('recovery-shutdown.json',{'allInstancesStopped':all(x[0].poll() is not None for x in items),'fixturesDisabled':True,'existingBusinessRowsUnchanged':True,'actualEmailsSent':0});engine.dispose()
 print(json.dumps(load('restart-recovery-results.json'),indent=2))
