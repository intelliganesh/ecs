from runtime_probe import *

def recovery():
 settings=cfg('pv-network-recovery');id=1701;slot=AT.astimezone(UTC);marks=[];runs=[];pending={'AUDIT_ID':id,'MASTER_AUDIT_ID':id,'AUDIT_FLAG':'N'}
 notice={'MASTER_AUDIT_ID':id,'EMAIL_HEADER':'Fictional recovery QA','EMAIL_BODY':'Fictional employee QA recovery $125.00','NOTIFY_TO_MAIL':'test@yopmail.com','NOTIFY_CC_MAIL':'new@yopmail.com'}
 class Rows(list):
  def all(self):return self
 connection=MagicMock()
 connection.execute.side_effect=lambda sql,params=None:NS(mappings=lambda:Rows([pending] if 'SYD_AUDIT_DATA' in str(sql) else [{'NOTIFY_TO_MAIL':'test@yopmail.com','NOTIFY_CC_MAIL':'new@yopmail.com'}]))
 cursor=connection.connection.driver_connection.cursor.return_value;cursor.description=[(k,) for k in notice];cursor.fetchmany.return_value=[tuple(notice.values())];cursor.nextset.return_value=False
 def batch(*args):return n.process_notifications(connection,settings,lambda c,a:marks.append(a),send=True)
 def run(*args):runs.append(1);return {'runId':id,'notificationBatch':batch(),'notificationError':None}
 class Reject(smtplib.SMTP):
  def send_message(self,*a,**kw):raise smtplib.SMTPDataError(554,b'controlled SMTP rejection')
 with patch.object(api,'get_audit_case',return_value={'id':id,'status':True,'frequency':'D'}),patch.object(api,'run_audit_case',side_effect=run),patch.object(api,'notification_batch',side_effect=batch),patch.object(n,'login_smtp'):
  with patch.object(n,'open_smtp',side_effect=lambda s:Reject('127.0.0.1',PORT,timeout=2)):v._run_audit(settings,id,slot,now=AT)
  check(not marks);check(read_state(slot_file(settings,'process-validator',id,slot))['phase']=='generated')
  with patch.object(n,'open_smtp',side_effect=lambda s:smtplib.SMTP('127.0.0.1',PORT,timeout=2)):v._run_audit(settings,id,slot,now=AT+timedelta(minutes=2));v._run_audit(settings,id,slot,now=AT+timedelta(minutes=3))
 check(len(runs)==1 and marks==[id] and len(MESSAGES)==1)
 return {'generations':len(runs),'simulatedProcessedAcknowledgements':marks,'localSmtpAccepted':len(MESSAGES),'duplicateRecoveryEmails':0,'state':read_state(slot_file(settings,'process-validator',id,slot))['phase']}

def corrupt_health():
 settings=cfg('health-corrupt');path=slot_file(settings,'retirement',1801,AT).with_suffix('.meta');path.parent.mkdir(parents=True,exist_ok=True);path.write_text('{}')
 result=scheduler_health(settings);check(result['status']=='degraded');return result['status']
if __name__=='__main__':
 with Server(('127.0.0.1',0),SMTPHandler) as server:
  PORT=server.server_address[1];threading.Thread(target=server.serve_forever,daemon=True).start();record('RT-PV-SMTP-RECOVERY',recovery);server.shutdown()
 record('RT-HEALTH-INCOMPLETE-METADATA',corrupt_health)
 (OUT/'audit-recovery-results.json').write_text(json.dumps(RESULTS,indent=2));print(json.dumps(RESULTS,indent=2))
