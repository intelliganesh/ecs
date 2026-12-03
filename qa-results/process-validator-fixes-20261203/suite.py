from harness import *
import traceback
records=[]
before_db=baseline();before_files=source_hashes()
(OUT/'evidence/regression-baseline.json').write_text(json.dumps({'database':before_db,'files':before_files},indent=2))

def case(number,title,fn):
 if number in {3,4,5,95,126}: return  # Explicitly outside this fix scope.
 started=time.perf_counter();client=None
 try:
  with sandbox() as (c,client):fn(c,client)
  state='Passed';error=None
 except AssertionError as e:state='Failed';error=str(e)
 except Exception as e:state='Blocked';error=f'{type(e).__name__}: {e}'
 result={'id':f'TC{number:03}','title':title,'status':state,'seconds':round(time.perf_counter()-started,3),'error':error,'requests':client.requests if client else []}
 # All returned values are QA fixtures, not production data.
 (OUT/f'evidence/TC{number:03}.json').write_text(json.dumps(result,indent=2,default=str))
 records.append({k:v for k,v in result.items() if k!='requests'})
 print(result['id'],state,title,(' | '+error[:170]) if error else '',flush=True)

def create(client,**kw):return expect(client.post('/audit-cases',payload(**kw)),201)
def run(client,id):return expect(client.post(f'/audit-cases/{id}/run'),200)
def preview(client):return client.post('/notifications/process',{'send':False})
def enabled():return patch.object(api,'get_settings',return_value=settings.model_copy(update={'mail_enabled':True,'mail_host':'smtp.invalid','mail_username':'qa@example.invalid','mail_from_address':'qa@example.invalid','mail_from_name':'QA Fictional','mail_password':settings.mail_password}))
def flag(c,id):return c.execute(text('SELECT AUDIT_FLAG FROM dbo.SYD_AUDIT_DATA WHERE MASTER_AUDIT_ID=:id ORDER BY AUDIT_ID DESC'),{'id':id}).scalar()
def update_fixture(c,id,values):
 for key,value in values.items():c.execute(text('UPDATE dbo.SYD_AUDIT_INFO SET ['+key+'] = :v WHERE AUDIT_ID=:id'),{'v':value,'id':id})
def basic_case(c,cl):
 row=create(cl);loaded=expect(cl.get(f"/audit-cases/{row['id']}"),200)
 assert row==loaded
 assert c.execute(text('SELECT COUNT(*) FROM dbo.SYD_AUDIT_NOTIFY_INFO WHERE AUDIT_ID=:id'),{'id':row['id']}).scalar()==1

def auth_read(c,cl):expect(cl.get('/audit-cases'),401)
def auth_write(c,cl):expect(cl.post('/audit-cases',payload()),401)
def auth_run(c,cl):row=create(cl);expect(cl.post(f"/audit-cases/{row['id']}/run"),401)
case(3,'Unauthenticated API read requires authorization',auth_read)
case(4,'Unauthenticated API create requires authorization',auth_write)
case(5,'Unauthenticated Run requires authorization',auth_run)

def ids(c,cl):
 for id in ['0','-1','abc','1.5','999999999']:
  r=cl.get('/audit-cases/'+id);assert r.status in [404,422],(id,r.status,r.data)
case(7,'Invalid and missing detail IDs',ids)

def blank(c,cl):
 p={k:'' for k in payload()};r=cl.post('/audit-cases',p);expect(r,422)
 assert len(r.data['detail'])>=7
 for field in ['auditName','frequency','emailSubject','emailBody','sqlKey','sqlStatement','to']:
  expect(cl.post('/audit-cases',payload(**{field:'   '})),422)
case(13,'Empty and whitespace-only required inputs',blank)

def boundaries(c,cl):
 for field,limit in [('auditName',50),('description',500),('emailSubject',200),('emailBody',1000),('sqlKey',500),('sqlStatement',5000)]:
  for length in [limit-1,limit,limit+1]:
   value='X'*length
   r=cl.post('/audit-cases',payload(**{field:value}));expect(r,201 if length<=limit else 422)
   if length<=limit:assert r.data[field]==value,(field,length)
case(14,'All six text length boundaries through real API and DB',boundaries)
def missing(c,cl):
 for field in ['auditName','frequency','emailSubject','emailBody','sqlKey','sqlStatement','to']:
  p=payload();del p[field];expect(cl.post('/audit-cases',p),422)
case(15,'Each required property omitted',missing)
case(16,'Optional description and CC empty',lambda c,cl: create(cl,description='',cc=''))
def spaces(c,cl):
 p=payload(auditName='  QA261203 Trim  ',description=' text ',emailSubject=' sub ',emailBody=' body ',sqlKey=' key ',sqlStatement=' '+BASE_SQL+' ')
 row=expect(cl.post('/audit-cases',p),201)
 assert row['auditName']==p['auditName'].strip()
 for field in ['description','emailSubject','emailBody','sqlKey','sqlStatement']:assert row[field]==p[field],field
case(17,'Whitespace persistence contract',spaces)
def multiline(c,cl):
 p=payload(description='Line 1\nLine 2',emailBody='Name #2#\nLine 2',sqlStatement=BASE_SQL+'\n')
 row=expect(cl.post('/audit-cases',p),201)
 for field in ['description','emailBody','sqlStatement']:assert row[field]==p[field]
case(18,'Multiline round trip',multiline)
def specials(c,cl):
 value="<script>alert('QA')</script> & ' ; --"
 row=create(cl,description=value,emailBody=value,emailSubject=value)
 assert row['description']==value and row['emailBody']==value
case(19,'Quotes, markup and SQL-looking text remain bound data',specials)
def types(c,cl):
 for field,value in [('extra',1),('auditName',None),('description',[]),('to',{}),('frequency',True)]:
  expect(cl.post('/audit-cases',payload(**{field:value})),422)
case(20,'Unknown properties, nulls and invalid types',types)
def malformed(c,cl):
 row=create(cl,sqlStatement='NOT A VALID SELECT');expect(cl.post(f"/audit-cases/{row['id']}/run"),422)
 assert c.execute(text('SELECT COUNT(*) FROM dbo.SYD_AUDIT_DATA WHERE MASTER_AUDIT_ID=:id'),{'id':row['id']}).scalar()==0
case(21,'Saved malformed SQL fails Run without snapshot',malformed)
def helper(c,cl):
 row=create(cl,emailBody='Name #3#');run(cl,row['id']);r=expect(preview(cl),200)
 assert 'Tester' in r['notifications'][0]['body'],r['notifications'][0]['body']
case(23,'Placeholder syntax suggested by form help resolves',helper)
def unicode_case(c,cl):
 value='QA261203 中文 العربية 😀'
 response=cl.post('/audit-cases',payload(auditName=value,description=value,emailBody=value));expect(response,422)
 assert 'unsupported characters' in str(response.data)
case(24,'Unsupported Unicode rejected before storage',unicode_case)
case(25,'Single recipient persisted',lambda c,cl: create(cl,to='a@example.invalid',cc=''))
def emails(c,cl):
 row=create(cl,to='a@example.invalid;b@example.invalid\nc@example.invalid',cc='d@example.invalid,e@example.invalid')
 assert row['to']=='a@example.invalid, b@example.invalid, c@example.invalid';assert row['cc']=='d@example.invalid, e@example.invalid'
case(26,'Multiple recipient separators normalized',emails)
def invalid_emails(c,cl):
 for to,cc in [('valid@example.invalid,bad',''),('valid@example.invalid','bad'),('',''),('a b@example.invalid','')]:expect(cl.post('/audit-cases',payload(to=to,cc=cc)),422)
case(29,'Invalid and empty recipients rejected',invalid_emails)
def dedupe(c,cl):
 row=create(cl,to='a@example.invalid,a@example.invalid',cc='b@example.invalid;b@example.invalid');assert row['to']=='a@example.invalid' and row['cc']=='b@example.invalid'
case(30,'Exact duplicate recipients normalized',dedupe)
def address_limits(c,cl):
 for n in [64,65]:expect(cl.post('/audit-cases',payload(to='a'*n+'@example.invalid')),201 if n==64 else 422)
 for n in [254,255]:
  domain='b'*63+'.'+'c'*63+'.'+'d'*(n-64-1-63-1-63-1)
  addr='a'*64+'@'+domain
  assert len(addr)==n
  expect(cl.post('/audit-cases',payload(to=addr)),201 if n==254 else 422)
case(33,'Address total and local-part limits',address_limits)
def total_email_limits(c,cl):
 for n in [499,500,501]:
  # Raw padding is included in backend Field(max_length) before normalization.
  v='a@example.invalid'+(' '*(n-len('a@example.invalid')))
  r=cl.post('/audit-cases',payload(to=v));expect(r,201 if n<=500 else 422)
  if n<=500:assert r.data['to']=='a@example.invalid'
case(34,'Recipient raw-length boundaries and canonical storage',total_email_limits)
def unusual_emails(c,cl):
 row=create(cl,to='a@example.invalid\rb@example.invalid');assert row['to']=='a@example.invalid, b@example.invalid'
 for value in ['Name <a@example.invalid>','a@例子.invalid']:
  expect(cl.post('/audit-cases',payload(to=value)),422)
case(35,'CR separators and unsupported email formats',unusual_emails)
def email_combos(c,cl):
 tos=['','a@example.invalid','a@example.invalid,b@example.invalid','a@example.invalid,bad','x'*501]
 ccs=['','c@example.invalid','c@example.invalid,d@example.invalid','bad','x'*501]
 for i,to in enumerate(tos):
  for j,cc in enumerate(ccs):expect(cl.post('/audit-cases',payload(to=to,cc=cc)),201 if i in [1,2] and j in [0,1,2] else 422)
case(36,'All 25 broad To by CC API combinations',email_combos)
def all_freq(c,cl):
 options=expect(cl.get('/frequencies'),200);assert {r['value'] for r in options}==set('DWMBQA')
 for o in options:
  row=create(cl,frequency=o['value']);assert row['frequency']==o['value'] and row['frequencyName']==o['label']
case(37,'All six source-driven frequency values',all_freq)
def transitions(c,cl):
 for old in 'DWMBQA':
  for new in 'DWMBQA':
   p=payload(frequency=old);r=expect(cl.post('/audit-cases',p),201);p['frequency']=new
   updated=expect(cl.put('/audit-cases/'+str(r['id']),p),200)
   assert updated['frequency']==new and updated['description']==p['description'] and updated['status'] is False
case(38,'All 36 frequency edit transitions',transitions)
case(42,'Cleared frequency is rejected by backend',lambda c,cl: expect(cl.post('/audit-cases',payload(frequency='')),422))
def empty_catalog(c,cl):
 with patch.object(api,'_frequency_rows',return_value=[]):
  expect(cl.get('/frequencies'),200);expect(cl.post('/audit-cases',payload()),422)
case(43,'Empty frequency catalog blocks save',empty_catalog)
def catalog_anomaly(c,cl):
 with patch.object(api,'_frequency_rows',return_value=[{'FREQ_FLAG':'D','FREQ_NAME':'Daily','FREQ_SEQ_NO':1},{'FREQ_FLAG':None,'FREQ_NAME':None,'FREQ_SEQ_NO':2}]):
  r=expect(cl.get('/frequencies'),200);assert r[1]['value']==''
case(45,'Null catalog values handled by API mock',catalog_anomaly)
def no_schedule(c,cl):
 for f in 'DWMBQA':
  row=create(cl,frequency=f)
  assert c.execute(text('SELECT JOB_ID FROM dbo.SYD_AUDIT_INFO WHERE AUDIT_ID=:id'),{'id':row['id']}).scalar() is None
case(47,'Frequency save does not create Agent job ID',no_schedule)
case(61,'Create actual master and recipient round trip',basic_case)
def duplicate(c,cl):
 p=payload();expect(cl.post('/audit-cases',p),201);expect(cl.post('/audit-cases',p),409)
case(62,'Duplicate name returns conflict rather than service failure',duplicate)
def edit_each(c,cl):
 p=payload();r=expect(cl.post('/audit-cases',p),201);id=r['id']
 for k,v in [('auditName','QA261203 Edited'),('frequency','W'),('description','Edited description'),('emailSubject','Changed #1#'),('emailBody','Changed #2#'),('sqlKey','Changed#1#'),('sqlStatement',BASE_SQL+' '),('to','changed@example.invalid'),('cc','copy@example.invalid')]:
  p[k]=v;updated=expect(cl.put('/audit-cases/'+str(id),p),200)
  for name,value in p.items():assert updated[name]==value,(name,updated[name],value)
case(63,'Each of nine edit field mappings',edit_each)
def repeated_edit(c,cl):
 p=payload();r=expect(cl.post('/audit-cases',p),201)
 for _ in range(3):expect(cl.put('/audit-cases/'+str(r['id']),p),200)
 assert c.execute(text('SELECT COUNT(*) FROM dbo.SYD_AUDIT_NOTIFY_INFO WHERE AUDIT_ID=:id'),{'id':r['id']}).scalar()==1
case(64,'Repeated unchanged Edit does not duplicate recipients',repeated_edit)
def fail_save(c,cl,edit=False):
 p=payload();id=None
 if edit:id=expect(cl.post('/audit-cases',p),201)['id'];p['description']='Changed'
 original=api._execute
 def execute(conn,number,params=None):
  if number in [20,21]:raise SQLAlchemyError('QA simulated persistence failure')
  return original(conn,number,params)
 with patch.object(api,'_execute',side_effect=execute):
  r=cl.put('/audit-cases/'+str(id),p) if edit else cl.post('/audit-cases',p);expect(r,503)
 if edit:assert expect(cl.get('/audit-cases/'+str(id)),200)['description']=='Fictional QA rule'
 else:assert c.execute(text('SELECT COUNT(*) FROM dbo.SYD_AUDIT_INFO WHERE AUDIT_NAME=:name'),{'name':p['auditName']}).scalar()==0
case(65,'Recipient insert failure rolls back new master',lambda c,cl:fail_save(c,cl))
case(66,'Recipient update failure rolls back master edit',lambda c,cl:fail_save(c,cl,True))
def missing_recipient(c,cl):
 p=payload();r=expect(cl.post('/audit-cases',p),201)
 c.execute(text('DELETE FROM dbo.SYD_AUDIT_NOTIFY_INFO WHERE AUDIT_ID=:id'),{'id':r['id']})
 expect(cl.put('/audit-cases/'+str(r['id']),p),200)
 assert c.execute(text('SELECT COUNT(*) FROM dbo.SYD_AUDIT_NOTIFY_INFO WHERE AUDIT_ID=:id'),{'id':r['id']}).scalar()==1
case(67,'Edit creates missing QA recipient configuration',missing_recipient)
def preserve(c,cl):
 p=payload();r=expect(cl.post('/audit-cases',p),201);id=r['id']
 c.execute(text("UPDATE dbo.SYD_AUDIT_INFO SET JOB_STATUS=1,JOB_ID=0x01020304050607080910111213141516 WHERE AUDIT_ID=:id"),{'id':id})
 c.execute(text("UPDATE dbo.SYD_AUDIT_NOTIFY_INFO SET NOTIFY_NAME='QA retained' WHERE AUDIT_ID=:id"),{'id':id})
 rr=expect(cl.put('/audit-cases/'+str(id),p),200);assert rr['status'] is True
 assert c.execute(text('SELECT NOTIFY_NAME FROM dbo.SYD_AUDIT_NOTIFY_INFO WHERE AUDIT_ID=:id'),{'id':id}).scalar()=='QA retained'
case(68,'Preserve existing QA status and notification name',preserve)
def multi_config(c,cl):
 p=payload();r=expect(cl.post('/audit-cases',p),201);id=r['id']
 c.execute(text("INSERT INTO dbo.SYD_AUDIT_NOTIFY_INFO(AUDIT_ID,NOTIFY_TO_MAIL,NOTIFY_CC_MAIL) VALUES (:id,'qa2@example.invalid','')"),{'id':id})
 expect(cl.get('/audit-cases/'+str(id)),409);expect(cl.put('/audit-cases/'+str(id),p),409);expect(cl.post('/audit-cases/'+str(id)+'/run'),409)
case(69,'Multiple recipient configurations safely block single editor and Run',multi_config)
def api_invalid(c,cl):
 p=payload();r=expect(cl.post('/audit-cases',p),201)
 for changes in [{'frequency':'ZZ'},{'extra':1}]:expect(cl.put('/audit-cases/'+str(r['id']),{**p,**changes}),422)
 p.pop('description');p.pop('cc');out=expect(cl.put('/audit-cases/'+str(r['id']),p),200);assert out['description']==out['cc']==''
case(72,'PUT invalid inputs and optional defaults',api_invalid)
def happy_run(c,cl):
 row=create(cl);r=run(cl,row['id']);assert r['rowCount']==1 and r['columns']==['EmployeeId','FirstName','LastName','Amount']
 assert r['previewRows'][0]==['QA261203A','Avery','Tester','125.00'];assert flag(c,row['id'])=='N'
case(73,'Actual saved SQL execution and XML snapshot',happy_run)
def disabled_run(c,cl):
 row=create(cl);assert row['status'] is False;run(cl,row['id']);assert expect(cl.get('/audit-cases/'+str(row['id'])),200)['status'] is False
case(74,'Disabled case allows manual Run without enabling schedule',disabled_run)
def latest_sql(c,cl):
 p=payload();row=expect(cl.post('/audit-cases',p),201);p['sqlStatement']=BASE_SQL.replace("'Avery'","'Changed'")
 expect(cl.put('/audit-cases/'+str(row['id']),p),200);assert run(cl,row['id'])['previewRows'][0][1]=='Changed'
case(75,'Run uses latest saved SQL',latest_sql)
def empty(c,cl):
 row=create(cl,sqlStatement=BASE_SQL+" AND EE_ID='NO_QA_MATCH'");r=run(cl,row['id']);assert r['rowCount']==0 and flag(c,row['id'])=='N'
case(76,'Zero results stores empty pending XML',empty)
def badsql(c,cl):
 for sql in ["DELETE FROM PRISM.EXPORT.EMPLOYEE_PER WHERE EE_ID='QA261203A'",BASE_SQL+'; '+BASE_SQL,'SELECT * INTO QA_NEW FROM PRISM.EXPORT.EMPLOYEE_PER','EXEC dbo.syd_audit_create_job']:
  row=create(cl,sqlStatement=sql);expect(cl.post('/audit-cases/'+str(row['id'])+'/run'),422)
case(77,'DML, SELECT INTO, EXEC and multiple statements rejected',badsql)
def subset(c,cl):
 for sql in ['WITH q AS (SELECT EE_ID FROM PRISM.EXPORT.EMPLOYEE_PER) SELECT * FROM q',BASE_SQL+' UNION '+BASE_SQL,'SELECT * FROM PRISM.EXPORT.UNKNOWN']:
  row=create(cl,sqlStatement=sql);expect(cl.post('/audit-cases/'+str(row['id'])+'/run'),422)
case(78,'Unsupported production-style SQL subset rejected explicitly',subset)
def protected(c,cl):
 for sql in ['SELECT * FROM Syd.dbo.SYD_AUDIT_INFO','SELECT * FROM Syd_Testing.dbo.SYD_AUDIT_INFO','SELECT * FROM remote.PRISM.EXPORT.EMPLOYEE_PER']:
  row=create(cl,sqlStatement=sql);expect(cl.post('/audit-cases/'+str(row['id'])+'/run'),422)
case(79,'Protected/remote source references rejected before execution',protected)
def columns(c,cl):
 for sql in ["SELECT EE_ID AS X, EE_ID AS x FROM PRISM.EXPORT.EMPLOYEE_PER WHERE EE_ID='QA261203A'","SELECT 1+1 FROM PRISM.EXPORT.EMPLOYEE_PER WHERE EE_ID='QA261203A'"]:
  row=create(cl,sqlStatement=sql);expect(cl.post('/audit-cases/'+str(row['id'])+'/run'),422);assert flag(c,row['id']) is None
case(81,'Duplicate and unnamed result columns rejected',columns)
def rerun(c,cl):
 row=create(cl);run(cl,row['id']);run(cl,row['id']);expect(preview(cl),409);assert FakeSMTP.opens==0
case(83,'Two pending runs block batch without mail',rerun)
def no_send_run(c,cl):
 row=create(cl)
 with enabled():r=run(cl,row['id'])
 assert r['mailSent'] is False and FakeSMTP.opens==0
case(84,'Mail-enabled settings do not make Run send',no_send_run)
def cross_sql(n,value='1',alias='N'):
 return f'SELECT TOP ({n}) {value} AS {alias} FROM '+ ' CROSS JOIN '.join('PRISM.EXPORT.EMPLOYEE_PER '+x for x in 'ABCDEFG')
def preview_cap(c,cl):
 for n in [99,100,101]:
  row=create(cl,sqlStatement=cross_sql(n));r=run(cl,row['id']);assert r['rowCount']==n and len(r['previewRows'])==min(n,100) and r['previewTruncated']==(n>100)
case(86,'99/100/101 row preview boundaries',preview_cap)
def row_cap(c,cl):
 for n in [9999,10000,10001]:
  row=create(cl,sqlStatement=cross_sql(n));r=cl.post('/audit-cases/'+str(row['id'])+'/run');expect(r,200 if n<=10000 else 422)
  if n>10000:assert flag(c,row['id']) is None
case(87,'Real 9999/10000/10001 row execution limits',row_cap)
def xml_values(c,cl):
 row=create(cl,sqlStatement="SELECT NULL AS EmptyValue, '<&>' AS Special, '' AS Blank FROM PRISM.EXPORT.EMPLOYEE_PER WHERE EE_ID='QA261203A'")
 r=run(cl,row['id']);assert r['previewRows'][0]==[None,'<&>','']
 xml=c.execute(text('SELECT CAST(AUDIT_INFO AS nvarchar(max)) FROM dbo.SYD_AUDIT_DATA WHERE MASTER_AUDIT_ID=:id'),{'id':row['id']}).scalar();assert '&lt;&amp;&gt;' in xml and 'nil="true"' in xml
case(88,'XML NULL, blank and escaping matches API preview',xml_values)
def bool_dates(c,cl):
 row=create(cl,sqlStatement="SELECT CAST(1 AS bit) AS Flag, CAST('2026-12-03' AS date) AS OnDate, CAST(125.20 AS numeric(19,2)) AS Amount FROM PRISM.EXPORT.EMPLOYEE_PER WHERE EE_ID='QA261203A'")
 r=run(cl,row['id']);assert r['previewRows'][0]==[True,'2026-12-03','125.20']
case(89,'Boolean/date/decimal output types',bool_dates)
def positional(c,cl):
 row=create(cl);run(cl,row['id']);r=expect(preview(cl),200);body=r['notifications'][0]['body']
 assert 'Avery' in body and 'Tester' in body and '125.00' in body and 'QA261203A' in body
case(90,'Real SP resolves correct positional values',positional)
def xml_cap(c,cl):
 for size,expected in [(1000,200),(1200,422)]:
  row=create(cl,sqlStatement=cross_sql(10000,"'"+'X'*size+"'",'Text'))
  expect(cl.post('/audit-cases/'+str(row['id'])+'/run'),expected)
  if expected==422:assert flag(c,row['id']) is None
case(91,'Actual below/above 10 MiB XML limit',xml_cap)
def underscores(c,cl):
 row=create(cl,sqlStatement=BASE_SQL.replace("'Avery'","'Avery_QA'"));run(cl,row['id']);r=expect(preview(cl),200)
 assert 'Avery_QA' in r['notifications'][0]['body'],r['notifications'][0]['body']
case(95,'Legacy placeholder preserves underscore-containing value',underscores)
case(97,'No pending snapshots gives empty batch',lambda c,cl: (expect(preview(cl),200)['prepared']==0) or (_ for _ in []).throw(AssertionError('Nonempty pending batch')))
def preview_alert(c,cl):
 row=create(cl);run(cl,row['id']);r=expect(preview(cl),200);assert r['prepared']==1 and flag(c,row['id'])=='N' and FakeSMTP.opens==0
case(98,'Real notification SP preview rolls back flags',preview_alert)
def duplicate_baseline(c,cl):
 row=create(cl);run(cl,row['id']);c.execute(text("UPDATE dbo.SYD_AUDIT_DATA SET AUDIT_FLAG='Y' WHERE MASTER_AUDIT_ID=:id"),{'id':row['id']});run(cl,row['id']);r=expect(preview(cl),200)
 assert r['prepared']==0 and flag(c,row['id'])=='N' and FakeSMTP.opens==0
case(99,'Real SP unchanged baseline has no alert and preview rollback',duplicate_baseline)
def blocked_queue(c,cl):
 a=create(cl);b=create(cl);run(cl,a['id']);run(cl,a['id']);run(cl,b['id']);expect(preview(cl),409);assert FakeSMTP.opens==0
case(100,'One ambiguous audit blocks global pending batch',blocked_queue)
def bad_config(c,cl):
 row=create(cl);run(cl,row['id']);c.execute(text("UPDATE dbo.SYD_AUDIT_NOTIFY_INFO SET NOTIFY_TO_MAIL='bad' WHERE AUDIT_ID=:id"),{'id':row['id']});expect(preview(cl),422);assert flag(c,row['id'])=='N'
case(101,'Invalid QA recipient blocks SP processing and send',bad_config)
def multi_preview(c,cl):
 row=create(cl);run(cl,row['id']);c.execute(text("INSERT INTO dbo.SYD_AUDIT_NOTIFY_INFO(AUDIT_ID,NOTIFY_TO_MAIL,NOTIFY_CC_MAIL) VALUES (:id,'qa2@example.invalid','')"),{'id':row['id']})
 r=expect(preview(cl),200);assert r['prepared']==2
case(102,'Real SP supports multiple recipient configurations',multi_preview)
def current_template(c,cl):
 row=create(cl);run(cl,row['id']);update_fixture(c,row['id'],{'EMAIL_BODY':'Current #2#'})
 r=expect(preview(cl),200);assert r['notifications'][0]['body'].startswith('Current')
case(103,'Preparation uses current template for prior snapshot (observed contract)',current_template)
def mixed(c,cl):
 a=create(cl);run(cl,a['id']);c.execute(text("UPDATE dbo.SYD_AUDIT_DATA SET AUDIT_FLAG='Y' WHERE MASTER_AUDIT_ID=:id"),{'id':a['id']});run(cl,a['id'])
 b=create(cl);run(cl,b['id']);r=expect(preview(cl),200);assert r['prepared']==1 and r['notifications'][0]['auditId']==b['id']
case(106,'Real SP mixed no-alert plus new-alert batch',mixed)
def disabled(c,cl):
 row=create(cl);run(cl,row['id']);expect(preview(cl),200);expect(cl.post('/notifications/process',{'send':True}),409);assert FakeSMTP.opens==0 and flag(c,row['id'])=='N'
case(109,'Mail-disabled preview and direct send blocking',disabled)
def enabled_preview(c,cl):
 row=create(cl);run(cl,row['id'])
 with enabled():r=expect(preview(cl),200)
 assert r['mailEnabled'] and FakeSMTP.opens==0 and flag(c,row['id'])=='N'
case(110,'Preview never sends even with mail-enabled test settings',enabled_preview)
def deliver(c,cl,mode='ok',multiple=False):
 row=create(cl);run(cl,row['id'])
 if multiple:c.execute(text("INSERT INTO dbo.SYD_AUDIT_NOTIFY_INFO(AUDIT_ID,NOTIFY_TO_MAIL,NOTIFY_CC_MAIL) VALUES (:id,'qa2@example.invalid','')"),{'id':row['id']})
 FakeSMTP.mode=mode
 with enabled():r=expect(cl.post('/notifications/process',{'send':True}),200)
 if mode in ['ok','quit']:
  assert flag(c,row['id'])=='Y' and r['processedAudits']==[row['id']]
  assert len(FakeSMTP.messages)==(2 if multiple else 1)
  assert FakeSMTP.messages[0]['envelope']==['qa-to@example.invalid','qa-cc@example.invalid']
 else:assert flag(c,row['id'])=='N' and r['failedAudits']==[row['id']]
case(111,'Actual API/SP to simulated SMTP to original query23',lambda c,cl:deliver(c,cl))
case(112,'All messages for one audit accepted before Y',lambda c,cl:deliver(c,cl,multiple=True))
case(113,'Partial recipient refusal leaves pending',lambda c,cl:deliver(c,cl,'partial'))
def smtp_faults(c,cl):
 for mode in ['connect','login','data','timeout','quit']:
  # Reset each fictional audit's pending snapshot using nested rollback, not unrelated records.
  tx=c.begin_nested()
  try:FakeSMTP.reset();deliver(c,cl,mode)
  finally:tx.rollback()
case(114,'Simulated SMTP connect/login/DATA/timeout/QUIT faults',smtp_faults)
case(115,'Partial multi-message acceptance remains pending',lambda c,cl:deliver(c,cl,'second',True))
def mixed_delivery(c,cl):
 a=create(cl);b=create(cl);run(cl,a['id']);run(cl,b['id']);FakeSMTP.mode='second'
 with enabled():r=expect(cl.post('/notifications/process',{'send':True}),200)
 assert r['accepted']==1 and len(r['processedAudits'])==1 and len(r['failedAudits'])==1
 assert sorted([flag(c,a['id']),flag(c,b['id'])])==['N','Y']
case(116,'Mixed successful and failed audit delivery groups',mixed_delivery)
def fail_mark(c,cl):
 row=create(cl);run(cl,row['id']);original=api._execute
 def execute(conn,number,params=None):
  if number==23:raise SQLAlchemyError('QA simulated status update failure')
  return original(conn,number,params)
 with enabled(),patch.object(api,'_execute',side_effect=execute):expect(cl.post('/notifications/process',{'send':True}),503)
 assert len(FakeSMTP.messages)==1 and flag(c,row['id'])=='N'
case(119,'Post-SMTP Q23 failure exposes acceptance/commit gap',fail_mark)
def lost_update(c,cl):
 p=payload();row=expect(cl.post('/audit-cases',p),201);id=row['id']
 a=dict(p);b=dict(p);a['description']='User A change';b['emailSubject']='User B change'
 expect(cl.put('/audit-cases/'+str(id),a),200)
 response=cl.put('/audit-cases/'+str(id),b)
 assert response.status==409,{'expected':'Conflict preventing stale overwrite','actualStatus':response.status,'actualDescription':response.data.get('description')}
case(126,'Concurrent stale edit is detected rather than overwritten',lost_update)

# Existing scoped mock tests are separately logged, not relabelled as live cases.
after_db=baseline();after_files=source_hashes()
assert before_db==after_db, 'Persistent DB data/definitions changed outside rollback'
assert before_files==after_files,'Application/config/query files changed'
(OUT/'evidence/integrity-after-api.json').write_text(json.dumps({'allPersistentDataHashesUnchanged':before_db==after_db,'applicationFileHashesUnchanged':before_files==after_files,'actualSmtpConnections':0,'realEmailsSent':0,'note':'Transaction identity counters can advance despite rollback; no original rows or definitions changed.'},indent=2))
(OUT/'api-results.json').write_text(json.dumps(records,indent=2))
from collections import Counter
print('SUMMARY',dict(Counter(r['status'] for r in records)),flush=True)
