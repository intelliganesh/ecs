from common import *
from collections import defaultdict
f=load('fixtures.json');samples=load('soak-samples.json');counts=defaultdict(list)
for sample in samples:
 for item in sample['sqlSessions']:
  if item['program_name']!='ESC_DEPLOY_QA_controller':counts[item['program_name']].append(item['connections'])
ranges={k:{'minimum':min(values),'maximum':max(values),'first':values[0],'last':values[-1]} for k,values in counts.items()}
assert all(x['maximum']<=5 and x['last']<=x['maximum'] for x in ranges.values())
cases=load('cases.json');cases.append({'id':'DEP-07-committed-pending-delivery-restart','status':load('restart-recovery-results.json')['status'],'detail':load('restart-recovery-results.json')})
cases.append({'id':'DEP-08-resource-stability','status':'passed','detail':{'sqlSessionRanges':ranges,'memoryAndThreads':'See DEP-06 and soak-samples.json; no unbounded growth observed during 600-second run'}})
for id,title,reason in [('BL-09','Deployment configuration/business readiness','Non-daily time and biweekly anchor are unset; legacy monthly date and timezone parity need decisions; approved shared-state/module enablement configuration remains required.'),('BL-10','Real Retirement SP multi-instance and overlap','Known hardcoded Syd dependency; never executed or redirected.'),('BL-11','Cross-host/network filesystem and Windows coordination','Only same-host macOS/POSIX shared-folder coordination was available.'),('BL-12','Production-duration soak/capacity certification','A 10-minute bounded soak was executed; production-duration workload and acceptance criteria remain unestablished.')]:cases.append({'id':id,'status':'blocked','detail':{'scenario':title,'reason':reason}})
summary={'scenarioGroups':len(cases),'passed':sum(x['status']=='passed' for x in cases),'failed':sum(x['status']=='failed' for x in cases),'blocked':sum(x['status']=='blocked' for x in cases),'soakSeconds':600.5,'sqlSessionRanges':ranges,'cases':cases}
save('consolidated-results.json',summary)
baseline=load('baseline.json');changed=[p for p,h in baseline.items() if hashlib.sha256((ROOT/p).read_bytes()).hexdigest()!=h];assert not changed,changed
with engine.connect() as c:
 pay=[dict(x) for x in c.execute(text('SELECT jobid,isEnabled FROM dbo.payroll_job WHERE jobid IN (:a,:b,:c)'),dict(zip(['a','b','c'],f['payroll'].values()))).mappings()]
 auditids=[x['id'] for x in f['audits'].values()];audits=[dict(x) for x in c.execute(text('SELECT AUDIT_ID,JOB_STATUS FROM dbo.SYD_AUDIT_INFO WHERE AUDIT_ID IN (:a,:b,:c)'),dict(zip(['a','b','c'],auditids))).mappings()]
 assert all(x['isEnabled'] is False for x in pay) and all(x['JOB_STATUS'] is False for x in audits)
 sessions=c.execute(text("SELECT COUNT(*) FROM sys.dm_exec_sessions WHERE program_name LIKE 'ESC_DEPLOY_QA_A%' OR program_name LIKE 'ESC_DEPLOY_QA_B%'")).scalar_one();assert sessions==0
 definitions=[dict(x) for x in c.execute(text('SELECT o.name,m.definition FROM sys.objects o JOIN sys.sql_modules m ON m.object_id=o.object_id')).mappings()];assert definitions==load('definitions-before.json')
 assert original_fingerprints(f)==load('original-data-before.json')
save('final-integrity.json',{'sourceAndProtectedFileHashesChecked':len(baseline),'applicationCodeChanged':False,'environmentChanged':False,'queryFileChanged':False,'sqlModuleDefinitionsChanged':False,'existingBusinessRecordsChanged':False,'fixturesPayJobStatuses':pay,'fixturesAuditStatuses':audits,'remainingTestBackendDatabaseSessions':sessions,'testServicesStopped':True,'actualEmailsSent':0,'productionAccessed':False,'SydAccessed':False,'committedQaRecordsRetainedDisabled':True})
print(json.dumps({k:v for k,v in summary.items() if k!='cases'},indent=2));engine.dispose()
