from runtime_probe import *
import subprocess

def child(kind,root):
 settings=cfg('process-'+root,mail_enabled=False);output=OUT/'process-output'/root
 def generate():
  output.mkdir(parents=True,exist_ok=True)
  with (output/'count.log').open('a') as f:f.write('generation\n')
  (output/'fictional.csv').write_text('Fictional\n125.00\n')
  if kind=='interrupt':(output/'started').write_text('yes');time.sleep(30)
  else:time.sleep(.3)
  return job(1001),[ReportFile('fictional.csv',[],'Fictional\n125.00\n',frozenset({'1'}))]
 execute_report_slot(settings,'retirement',1001,AT,output,generate)

def processes():
 root='two-process';cmd=[sys.executable,'-B',__file__,'child','normal',root]
 ps=[subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE) for _ in range(2)]
 for process in ps:check(process.wait(8)==0,process.stderr.read().decode())
 output=OUT/'process-output'/root;check((output/'count.log').read_text().count('generation')==1)
 return {'separateProcesses':2,'generations':1,'scope':'shared-filesystem slot pipeline; not full SQL-connected backend instances'}

def killed():
 root='killed';output=OUT/'process-output'/root;process=subprocess.Popen([sys.executable,'-B',__file__,'child','interrupt',root])
 try:wait(lambda:(output/'started').exists(),5)
 finally:process.terminate();process.wait(5)
 settings=cfg('process-'+root,mail_enabled=False);execute_report_slot(settings,'retirement',1001,AT,output,lambda:(_ for _ in()).throw(AssertionError('uncertain generation replayed')))
 check(read_state(slot_file(settings,'retirement',1001,AT))['phase']=='review_required')
 return {'terminatedProcess':True,'recovery':'review_required','automaticReplay':False}

def disabled_audit_recovery():
 settings=cfg('disabled-audit');id=1201;slot=AT.astimezone(UTC)
 with patch.object(api,'get_audit_case',return_value={'id':id,'status':True,'frequency':'D'}),patch.object(api,'run_audit_case',return_value={'runId':id,'notificationError':'controlled failure','notificationBatch':None}):v._run_audit(settings,id,slot,now=AT)
 calls=[]
 with patch.object(api,'get_audit_case',return_value={'id':id,'status':False,'frequency':'D'}),patch.object(api,'notification_batch',side_effect=lambda *a:calls.append(1) or {'failedAudits':[]}):v._run_audit(settings,id,slot,now=AT+timedelta(minutes=2))
 check(not calls,'Disabled audit still invokes automatic notification recovery')
 return 'disabled audit did not retry'

def duplicate_retest():
 settings=cfg('concurrent-new',mail_enabled=False);output=settings.report_output_dir/'concurrent'
 threads=[threading.Thread(target=execute_report_slot,args=(settings,'retirement',1401,AT,output,lambda:gen('retirement',1401,output,.1))) for _ in range(20)]
 for t in threads:t.start()
 for t in threads:t.join()
 check(COUNTS[('retirement',1401)]==1)
 execute_report_slot(settings,'retirement',1401,AT,output,lambda:(_ for _ in()).throw(AssertionError('restart replay')))
 return {'requests':20,'generations':1,'restartDuplicate':False}
if __name__=='__main__':
 if len(sys.argv)>1:child(sys.argv[2],sys.argv[3])
 else:
  record('RT-TWO-PROCESSES',processes);record('RT-KILLED-PROCESS',killed);record('RT-DISABLED-AUDIT-RECOVERY',disabled_audit_recovery);record('RT-CONCURRENT-CLAIM-RETEST',duplicate_retest)
  (OUT/'process-results.json').write_text(json.dumps(RESULTS,indent=2));print(json.dumps(RESULTS,indent=2))
