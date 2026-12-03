from harness import *
records=[];before=baseline()
def case(id,title,fn):
 cl=None;start=time.perf_counter()
 try:
  with sandbox() as (c,cl):fn(c,cl)
  status='Passed';error=None
 except AssertionError as e:status='Failed';error=str(e)
 except Exception as e:status='Blocked';error=f'{type(e).__name__}: {e}'
 result={'id':f'TC{id:03}','title':title,'status':status,'seconds':round(time.perf_counter()-start,3),'error':error,'requests':cl.requests if cl else []}
 (OUT/f'evidence/TC{id:03}.json').write_text(json.dumps(result,indent=2,default=str));records.append({k:v for k,v in result.items() if k!='requests'})
 print(result['id'],status,title,error or '',flush=True)
def missing_frequency(c,cl):
 row=expect(cl.post('/audit-cases',payload()),201);id=row['id']
 c.execute(text("UPDATE dbo.SYD_AUDIT_INFO SET FREQUENCY='ZZ' WHERE AUDIT_ID=:id"),{'id':id})
 listed=expect(cl.get('/audit-cases'),200)
 assert not any(r['id']==id for r in listed)
 expect(cl.get('/audit-cases/'+str(id)),404)
 assert c.execute(text('SELECT COUNT(*) FROM dbo.SYD_AUDIT_INFO WHERE AUDIT_ID=:id'),{'id':id}).scalar()==1
case(44,'Unmatched QA frequency hides case in unchanged inner-join queries',missing_frequency)
def orphan(c,cl):
 c.execute(text("INSERT INTO dbo.SYD_AUDIT_NOTIFY_INFO(AUDIT_ID,NOTIFY_TO_MAIL) VALUES (2147483000,'qa-orphan@example.invalid')"))
 expect(cl.get('/audit-cases/2147483000'),404)
 assert c.execute(text('SELECT COUNT(*) FROM dbo.SYD_AUDIT_INFO WHERE AUDIT_ID=2147483000')).scalar()==0
case(71,'Fictional orphan recipient does not fabricate master configuration',orphan)
def run_error(c,cl):
 row=expect(cl.post('/audit-cases',payload(sqlStatement="SELECT QAColumnDoesNotExist FROM PRISM.EXPORT.EMPLOYEE_PER WHERE EE_ID='QA261203A'")),201)
 expect(cl.post('/audit-cases/'+str(row['id'])+'/run'),503)
 assert c.execute(text('SELECT COUNT(*) FROM dbo.SYD_AUDIT_DATA WHERE MASTER_AUDIT_ID=:id'),{'id':row['id']}).scalar()==0
 assert expect(cl.get('/audit-cases/'+str(row['id'])),200)['id']==row['id']
case(82,'Actual SQL driver column error rolls back snapshot and preserves case',run_error)
assert baseline()==before
(OUT/'error-results.json').write_text(json.dumps(records,indent=2))
