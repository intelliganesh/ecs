from harness import *
records=[]
def test(name,fn):
 with sandbox() as (c,cl):
  fn(c,cl)
  records.append({'name':name,'status':'Passed','requests':cl.requests})
 print('Passed',name,flush=True)
def duplicate(c,cl):
 p=payload();first=expect(cl.post('/audit-cases',p),201)
 r=cl.post('/audit-cases',p);expect(r,409);assert r.data['detail']=='Audit Name already exists'
 other=expect(cl.post('/audit-cases',payload()),201)
 r=cl.put('/audit-cases/'+str(other['id']),p);expect(r,409);assert r.data['detail']=='Audit Name already exists'
 assert expect(cl.get('/audit-cases/'+str(other['id'])),200)['auditName']!=p['auditName']
 expect(cl.put('/audit-cases/'+str(first['id']),p),200)
def charset(c,cl):
 p=payload();saved=expect(cl.post('/audit-cases',p),201)
 for field in p:
  for bad in ['😀','中文','العربية','e\u0301']:
   value={**payload(),field:bad}
   before=c.execute(text('SELECT COUNT(*) FROM dbo.SYD_AUDIT_INFO')).scalar()
   r=cl.post('/audit-cases',value);expect(r,422);assert 'unsupported characters' in str(r.data)
   assert c.execute(text('SELECT COUNT(*) FROM dbo.SYD_AUDIT_INFO')).scalar()==before
   expect(cl.put('/audit-cases/'+str(saved['id']),{**p,field:bad}),422)
 assert expect(cl.get('/audit-cases/'+str(saved['id'])),200)==saved
 for field,limit in [('auditName',50),('description',500),('emailSubject',200),('emailBody',1000),('sqlKey',500),('sqlStatement',5000)]:
  for value in ['Café € “QA” — résumé','é'*limit]:
   row=expect(cl.post('/audit-cases',payload(**{field:value})),201)
   assert row[field]==value
  expect(cl.post('/audit-cases',payload(**{field:'é'*(limit+1)})),422)
def storage(c,cl):
 rows=c.execute(text("SELECT c.name,c.collation_name,CAST(COLLATIONPROPERTY(c.collation_name,'CodePage') AS int) AS code_page FROM sys.columns c WHERE c.object_id IN (OBJECT_ID('dbo.SYD_AUDIT_INFO'),OBJECT_ID('dbo.SYD_AUDIT_NOTIFY_INFO')) AND c.system_type_id=167")).mappings().all()
 assert rows and all(r['code_page']==1252 for r in rows)
 (OUT/'evidence/storage-codepage.json').write_text(json.dumps([dict(r) for r in rows],indent=2))
before=baseline()
test('PV-APP-02 create/edit duplicate exact message and unchanged self-save',duplicate)
test('PV-APP-06 all nine fields reject unsupported POST/PUT; supported Western/boundary round trip',charset)
test('Existing audit varchar storage is Windows-1252',storage)
assert before==baseline()
(OUT/'fix-retests.json').write_text(json.dumps(records,indent=2))
