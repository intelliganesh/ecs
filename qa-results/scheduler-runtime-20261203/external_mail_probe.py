"""Authorized fictional transport test. No DB; no environment-file changes."""
from runtime_probe import *
from dotenv import dotenv_values
from apscheduler.schedulers.background import BackgroundScheduler
from email.utils import getaddresses
from threading import Event
import uuid
RUN='ESC-QA-'+datetime.now(UTC).strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex[:5]
VAL=dotenv_values(ROOT/'backend/.env')
settings=cfg('external-'+RUN,mail_host=VAL['MAIL_HOST'],mail_port=int(VAL['MAIL_PORT']),mail_username=VAL['MAIL_USERNAME'],mail_password=VAL['MAIL_PASSWORD'],mail_encryption=VAL['MAIL_ENCRYPTION'],mail_from_address=VAL['MAIL_FROM_ADDRESS'],mail_from_name='ESC Fictional Scheduler QA')
ALLOW={'test@yopmail.com','new@yopmail.com'};EVENTS={m:Event() for m in ['retirement','payroll','process-validator']};EVIDENCE=[];RESULT={};REAL_SSL=smtplib.SMTP_SSL;REAL_SMTP=smtplib.SMTP
class GuardedSSL(REAL_SSL):
 def send_message(self,message,from_addr=None,to_addrs=None,**kw):
  recipients=to_addrs or [a for _,a in getaddresses(message.get_all('To',[])+message.get_all('Cc',[]))]
  assert recipients and set(x.lower() for x in recipients)<=ALLOW,'Outbound recipient not approved'
  assert RUN in str(message['Subject']),'Missing unique QA subject'
  text=message.as_string();assert 'Fictional' in text,'Fictional content marker missing'
  entry={'module':getattr(threading.current_thread(),'qa_module','unknown'),'envelope':recipients,'to':str(message['To']),'cc':str(message['Cc'] or ''),'subject':str(message['Subject']),'attempted':True,'accepted':False}
  with lock:index=len(EVIDENCE);EVIDENCE.append(entry);(OUT/f'external-{RUN}-{index}.eml').write_bytes(message.as_bytes())
  try:
   refused=super().send_message(message,from_addr=from_addr,to_addrs=recipients,**kw);entry['accepted']=not refused;entry['refusedCount']=len(refused);return refused
  except Exception as e:entry['errorType']=type(e).__name__;raise

def builder(module):
 threading.current_thread().qa_module=module
 try:
  label='Retirement Builder' if module=='retirement' else 'Payroll Builder';content=f'Employee,Amount,Run\r\nFictional QA Employee,125.00,{RUN}\r\n';report=ReportFile(f'{module}-{RUN}.csv',[],content,frozenset({'1'}))
  accepted=mail.send_report_email(settings,{address:[report] for address in ['test@yopmail.com','new@yopmail.com']},99001,builder_name=f'{label} Fictional {RUN}')
  RESULT[module]={'acceptedMessages':accepted,'expectedMessages':2,'scope':'existing report-mail function scheduled by isolated APScheduler; configurable builder_name includes QA identifier; not DB/SP end-to-end','attachmentsExpected':True}
 except Exception as exc:logging.exception('External builder transport failed');RESULT[module]={'errorType':type(exc).__name__,'expectedMessages':2}
 finally:EVENTS[module].set()
def audit():
 threading.current_thread().qa_module='process-validator'
 try:
  id=99003;notice={'MASTER_AUDIT_ID':id,'EMAIL_HEADER':f'Fictional Process Validator {RUN}','EMAIL_BODY':f'Fictional employee QA001 has Active Medical and Optout $125.00. Client=Fictional QA. Run={RUN}','NOTIFY_TO_MAIL':'test@yopmail.com','NOTIFY_CC_MAIL':'new@yopmail.com'}
  class Rows(list):
   def all(self):return self
  flag={'AUDIT_ID':id,'MASTER_AUDIT_ID':id,'AUDIT_FLAG':'N'};connection=MagicMock()
  def execute(sql,params=None):return NS(mappings=lambda:Rows([flag] if 'SYD_AUDIT_DATA' in str(sql) else [{'NOTIFY_TO_MAIL':'test@yopmail.com','NOTIFY_CC_MAIL':'new@yopmail.com'}]))
  connection.execute.side_effect=execute;cursor=connection.connection.driver_connection.cursor.return_value;cursor.description=[(k,) for k in notice];cursor.fetchmany.return_value=[tuple(notice.values())];cursor.nextset.return_value=False
  def mark(c,id):flag['AUDIT_FLAG']='Y'
  batch=n.process_notifications(connection,settings,mark,send=True)
  RESULT['process-validator']={'acceptedMessages':batch['accepted'],'expectedMessages':1,'simulatedProcessedFlag':flag['AUDIT_FLAG'],'scope':'real notification renderer/SMTP; in-memory DB/SP adapter, no real processed flag update','attachmentsExpected':False}
 except Exception as exc:logging.exception('External audit transport failed');RESULT['process-validator']={'errorType':type(exc).__name__,'expectedMessages':1}
 finally:EVENTS['process-validator'].set()
if __name__=='__main__':
 started=datetime.now(UTC);when=started+timedelta(seconds=2);scheduler=BackgroundScheduler(timezone=ZONE)
 assert settings.mail_host=='smtp.gmail.com' and settings.mail_encryption=='ssl'
 with patch('smtplib.SMTP_SSL',GuardedSSL):
  for module in ['retirement','payroll']:scheduler.add_job(builder,'date',run_date=when,args=[module],id=module)
  scheduler.add_job(audit,'date',run_date=when,id='process-validator');scheduler.start()
  try:
   for event in EVENTS.values():event.wait(35)
  finally:scheduler.shutdown(wait=True)
 result={'runIdentifier':RUN,'scheduledAtKolkata':when.astimezone(ZONE).isoformat(),'modules':RESULT,'messages':EVIDENCE,'schedulerStopped':not scheduler.running,'realDatabaseConnections':0,'allowlist':sorted(ALLOW),'inboxReceipt':'not yet verified','normalBackendStarted':False}
 (OUT/'external-mail-results.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))
