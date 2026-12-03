from harness import *
from fastapi import HTTPException
from datetime import date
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
 print(result['id'],status,title,(' | '+error[:200]) if error else '',flush=True)
def create(cl,**v):return expect(cl.post('/audit-cases',payload(**v)),201)
def run(cl,id):return expect(cl.post('/audit-cases/'+str(id)+'/run'),200)
def preview(cl):return expect(cl.post('/notifications/process',{'send':False}),200)
def medical(c):
 for table,row in [
 ('CLIENT_DETAILS',{'u2_id':'QA261203CL','Client_ID':'QA261203CL','Client_Legal_Name':'Fictional QA Company'}),
 ('EMPLOYEE_COM',{'u2_id':'QA261203COM','EE_ID':'QA261203A','Client_ID':'QA261203CL','EE_Status_Code':'A'}),
 ('BENEFIT_PLANS',{'u2_id':'QA261203MED','BEN_PLAN_ID_pk':'QA261203MED','Ben_Plan_Desc':'Fictional Medical','Bill_Code':'MED'}),
 ('EMPLOYEE_BENEFIT_ENROLLMENTS',{'u2_id':'QA261203BEN','EE_ID':'QA261203A','Client_ID':'QA261203CL','Ben_Plan_ID':'QA261203MED','Ben_Status_Code':'A','Dedn_Start_Date':date(2026,1,1)}),
 ('OTHER_EARN',{'u2_id':'QA261203OE','CLIENT_ID':'QA261203CL','EMPLOYEE_ID':'QA261203A'}),
 ('OTHER_EARN_OEEARN',{'OTHER_EARN_OEEARN_ID':'QA261203OEE','u2_id':'QA261203OE','PAY_CODE':'OPTOUT','STATUS':'A','AMOUNT':125,'START_DATE':date(2026,1,1)})]:
  c.execute(text('INSERT INTO PRISM.EXPORT.['+table+'] ('+','.join('['+k+']' for k in row)+') VALUES ('+','.join(':'+k for k in row)+')'),row)
 sql=json.loads((ROOT/'qa-results/process-validator-local-20261201/fixture.json').read_text())['sqlStatement']
 return sql+" AND BE.EE_ID='QA261203A'"
def business(c,cl):
 sql=medical(c);r=create(cl,sqlStatement=sql,sqlKey='QA#1#-#5#-#7#');id=r['id']
 result=run(cl,id);assert result['rowCount']==1
 assert result['previewRows'][0][0]=='QA261203A' and result['previewRows'][0][7]=='125.00'
 for table,column,bad in [('OTHER_EARN_OEEARN','PAY_CODE','OTHER'),('OTHER_EARN_OEEARN','STATUS','I'),('EMPLOYEE_BENEFIT_ENROLLMENTS','Ben_Status_Code','I'),('BENEFIT_PLANS','Bill_Code','OTHER')]:
  tx=c.begin_nested()
  try:
   c.execute(text('UPDATE PRISM.EXPORT.['+table+'] SET ['+column+']=:bad WHERE u2_id LIKE :prefix'),{'bad':bad,'prefix':'QA261203%'})
   assert run(cl,id)['rowCount']==0,(table,column)
  finally:tx.rollback()
case(85,'Original medical/optout SQL with fictional positive and four exclusion fixtures',business)
def inactive(c,cl):
 sql=medical(c);c.execute(text("UPDATE PRISM.EXPORT.EMPLOYEE_COM SET EE_Status_Code='T' WHERE u2_id='QA261203COM'"))
 row=create(cl,sqlStatement=sql);r=run(cl,row['id'])
 assert r['rowCount']==0,{'expected':'Inactive employee excluded by rule description','actual':r['previewRows']}
case(92,'Inactive employee excluded from active-employee medical audit',inactive)
def date_client(c,cl):
 sql=medical(c)
 c.execute(text("UPDATE PRISM.EXPORT.OTHER_EARN_OEEARN SET STOP_DATE='2020-01-01' WHERE OTHER_EARN_OEEARN_ID='QA261203OEE'"))
 c.execute(text("UPDATE PRISM.EXPORT.EMPLOYEE_BENEFIT_ENROLLMENTS SET Client_ID='QAOTHER' WHERE u2_id='QA261203BEN'"))
 row=create(cl,sqlStatement=sql);r=run(cl,row['id'])
 # Verify actual existing SQL semantics, not invent a new date/client rule.
 assert r['rowCount']==1
case(93,'Existing SQL date and enrollment-client omissions observed with fictional fixture',date_client)
def unchanged_key(c,cl):
 row=create(cl);id=row['id'];run(cl,id)
 c.execute(text("UPDATE dbo.SYD_AUDIT_DATA SET AUDIT_FLAG='Y' WHERE MASTER_AUDIT_ID=:id"),{'id':id})
 c.execute(text("UPDATE dbo.SYD_AUDIT_INFO SET SQL_TEXT=:sql WHERE AUDIT_ID=:id"),{'sql':BASE_SQL.replace('125.00','225.00'),'id':id})
 assert run(cl,id)['previewRows'][0][3]=='225.00'
 assert preview(cl)['prepared']==0
case(94,'Changed non-key amount is suppressed under existing key-based comparison',unchanged_key)
def stale_preview(c,cl):
 row=create(cl);id=row['id'];run(cl,id);p=preview(cl);assert p['notifications'][0]['to']==['qa-to@example.invalid']
 c.execute(text("UPDATE dbo.SYD_AUDIT_NOTIFY_INFO SET NOTIFY_TO_MAIL='qa-changed@example.invalid' WHERE AUDIT_ID=:id"),{'id':id})
 cfg=settings.model_copy(update={'mail_enabled':True,'mail_host':'smtp.invalid','mail_from_address':'qa@example.invalid','mail_username':'qa@example.invalid'})
 with patch.object(api,'get_settings',return_value=cfg):r=expect(cl.post('/notifications/process',{'send':True}),200)
 assert r['accepted']==1
 assert FakeSMTP.messages[0]['envelope'][0]=='qa-to@example.invalid',{'expected':'previewed recipient','actualEnvelope':FakeSMTP.messages[0]['envelope']}
case(105,'Send stays bound to recipient displayed in preview',stale_preview)
def contract(c,cl):
 row=create(cl);run(cl,row['id'])
 with patch.object(notify,'prepare_rows',side_effect=HTTPException(422,'QA incompatible procedure contract')):
  expect(cl.post('/notifications/process',{'send':False}),422)
 assert FakeSMTP.opens==0
 assert c.execute(text('SELECT AUDIT_FLAG FROM dbo.SYD_AUDIT_DATA WHERE MASTER_AUDIT_ID=:id'),{'id':row['id']}).scalar()=='N'
case(107,'Procedure contract failure propagated without SMTP or committed flag change',contract)
def timeout(c,cl):
 row=create(cl);run(cl,row['id'])
 def fail(conn,procedure):
  conn.execute(text("UPDATE dbo.SYD_AUDIT_DATA SET AUDIT_FLAG='D' WHERE MASTER_AUDIT_ID=:id"),{'id':row['id']})
  raise pyodbc.Error('HYT00','QA procedure timeout')
 with patch.object(notify,'prepare_rows',side_effect=fail):expect(cl.post('/notifications/process',{'send':False}),503)
 assert FakeSMTP.opens==0
 assert c.execute(text('SELECT AUDIT_FLAG FROM dbo.SYD_AUDIT_DATA WHERE MASTER_AUDIT_ID=:id'),{'id':row['id']}).scalar()=='N'
case(108,'Procedure timeout after QA flag update rolls back atomically',timeout)
def pending_existing(c,cl):
 row=create(cl);run(cl,row['id']);r=preview(cl);assert r['prepared']==1
 cfg=settings.model_copy(update={'mail_enabled':True,'mail_host':'smtp.invalid','mail_from_address':'qa@example.invalid','mail_username':'qa@example.invalid'})
 with patch.object(api,'get_settings',return_value=cfg):expect(cl.post('/notifications/process',{'send':True}),200)
 FakeSMTP.reset();assert preview(cl)['prepared']==0 and FakeSMTP.opens==0
case(104,'Previously processed result is not sent again without new pending snapshot',pending_existing)
assert baseline()==before,'Business fixtures not restored'
(OUT/'business-results.json').write_text(json.dumps(records,indent=2))
print('Business suite preserved original data and definitions.',flush=True)
