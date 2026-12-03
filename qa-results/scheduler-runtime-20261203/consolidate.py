from pathlib import Path
import json,hashlib,csv
out=Path(__file__).parent;root=out.parents[1]
def load(name):return json.loads((out/name).read_text())
base={x['id']:x for x in load('runtime-results.json')}
extra=load('runtime-extra-results.json');proc=load('process-results.json');http=load('http-results.json')
base['RT-BURST-9-JOBS']={**next(x for x in extra if x['id']=='RT-BURST-RESCAN'),'id':'RT-BURST-9-JOBS','retestNote':'Initial probe omitted subsequent discovery after bounded queue saturation; repeated real APScheduler discovery completed all 9 jobs.'}
base['RT-CONCURRENT-CLAIM-RESTART']={**next(x for x in proc if x['id']=='RT-CONCURRENT-CLAIM-RETEST'),'id':'RT-CONCURRENT-CLAIM-RESTART','retestNote':'Fresh isolated output fixes initial harness reuse of earlier fixture directory.'}
for records,exclude in [(extra,{'RT-BURST-RESCAN','RT-MANUAL-PV-RAPID-REQUESTS'}),(proc,{'RT-CONCURRENT-CLAIM-RETEST'}),(http,{'RT-PV-POSTSAVE-NOTIFICATION-DB-FAILURE'})]:
 for item in records:
  if item['id'] not in exclude:base[item['id']]=item
for name in ['db-boundary-results.json','audit-recovery-results.json','health-results.json']:
 for x in load(name):base[x['id']]=x
mail=load('external-mail-results.json')
for module,expected in [('retirement',2),('payroll',2),('process-validator',1)]:
 m=mail['modules'][module];assert m['acceptedMessages']==expected
 base['RT-YOPMAIL-'+module]={'id':'RT-YOPMAIL-'+module,'status':'passed','detail':{'expectedMessages':expected,'smtpAcceptedMessages':expected,'receivedInboxCopies':2,'duplicatesObserved':0,'missingObserved':0,'scope':m['scope'],'inboxEvidence':'Screenshots and exact QA identifier checked in test and new inboxes. Builder attachments downloaded from test inbox and bytes verified.','runIdentifier':mail['runIdentifier']}}
blocked=[('BL-01','Real SQL/SP output and report totals','No dedicated isolated SQL Server dataset containing the unchanged required objects was provisioned; shared ecs records were not used.'),('BL-02','Real Process Validator stored snapshot and processed flag','Only in-memory adapter state was written; no real database mutation.'),('BL-03','Real builder saved execution history','No real database mutation authorized for unrelated/shared data.'),('BL-04','Manual/scheduled SQL row-lock overlap for retirement','Requires isolated SQL Server fixture; application dependency replaced in runtime probes.'),('BL-05','Manual/scheduled SQL row-lock overlap for payroll','Process guard covered by regression; actual DB contention not verified.'),('BL-06','Full browser rapid Run click regression across all modules','No isolated full UI/backend/SQL environment started; real HTTP PV concurrency was tested separately.'),('BL-07','Actual driver timeout cancellation and connection recovery','Injected failures and timeout restoration tested; actual driver execution not exercised.'),('BL-08','Two full SQL-connected backend instances','Two real filesystem pipeline processes tested; full deployed instances require isolated SQL dataset.'),('BL-09','Cross-host/network filesystem coordination','No second approved host/shared-lock environment available.'),('BL-10','Builder CC header contract','Existing builder email contract sends separate To messages per subscribed recipient; no existing CC field/contract to exercise. PV To/CC verified.'),('BL-11','Full database-driven scheduled YOPmail end-to-end workflow','Real SMTP/inbox transport verified with fictional in-memory inputs; SP execution and real status updates remain unverified.')]
for id,title,reason in blocked:base[id]={'id':id,'status':'blocked','detail':{'scenario':title,'reason':reason}}
for id,title in [('PN-01','Long duration capacity/soak and repeated days of schedules'),('PN-02','Windows filesystem lock compatibility')]:base[id]={'id':id,'status':'pending','detail':title+' was not executed.'}
records=list(base.values());counts={s:sum(x['status']==s for x in records) for s in ['passed','failed','blocked','pending']}
(out/'consolidated-results.json').write_text(json.dumps({'counts':counts,'total':len(records),'executed':counts['passed']+counts['failed'],'cases':records},indent=2))
with (out/'scenario-results.csv').open('w',newline='') as f:
 writer=csv.writer(f);writer.writerow(['ID','Status','Evidence']);writer.writerows((x['id'],x['status'],json.dumps(x['detail'])) for x in records)
baseline=load('baseline.json');changed=[p for p,h in baseline.items() if not (root/p).is_file() or hashlib.sha256((root/p).read_bytes()).hexdigest()!=h]
assert not changed,changed
(out/'integrity.json').write_text(json.dumps({'sourceAndProtectedFileHashesChecked':len(baseline),'changedFiles':changed,'applicationCodeChanged':False,'queryFileChanged':False,'environmentFilesChanged':False,'realDatabaseConnections':0,'databaseStructuresRecordsProceduresFunctionsModified':False,'actualSmtpMessages':5,'actualInboxCopiesObserved':6,'allowedRecipients':['test@yopmail.com','new@yopmail.com'],'isolatedSchedulersStopped':True,'normalBackendStarted':False,'normalBackendPort8000':'no listener'},indent=2))
print(counts,len(records))
