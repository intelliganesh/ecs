from harness import *
from fastapi import Request
import uvicorn
from contextlib import asynccontextmanager
before_db=baseline();before_files=source_hashes()
c=engine.connect();outer=c.begin();seed(c)
api.engine=BoundEngine(c)
control={'mail':False,'failList':0,'failFrequency':0,'failDetail':0,'delayRun':0,'delaySave':0,'malformedList':False,'listCount':None,'emptyFreq':False,'frequencyCount':None,'longGrid':False,'loseSaveResponse':False}
def current_settings():
 return settings.model_copy(update={'mail_enabled':control['mail'],'mail_host':'smtp.invalid','mail_from_address':'qa@example.invalid','mail_username':'qa@example.invalid','mail_from_name':'QA Fictional'})
api.get_settings=current_settings
client=Client()
ids=[]
for i in range(1,11):
 row=expect(client.post('/audit-cases',payload(auditName=f'QA261203 UI {i:02}',emailSubject=f'QA subject {i:02} #1#',frequency='DWMBQA'[(i-1)%6])),201)
 ids.append(row['id'])
app=FastAPI(title='Isolated Process Validator browser QA')
app.include_router(api.router,prefix='/api/v1')
lock=asyncio.Lock()
@app.middleware('http')
async def isolation(request,call_next):
 async with lock:
  p=request.url.path
  if request.method=='GET' and p.endswith('/frequencies') and control['emptyFreq']:return JSONResponse([])
  if request.method=='GET' and p.endswith('/frequencies') and control['frequencyCount'] is not None:
   alphabet='0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'
   return JSONResponse([{'value':alphabet[i//36]+alphabet[i%36],'label':f'QA frequency {i:03} '+('Long label '*35),'sequence':i+1} for i in range(control['frequencyCount'])])
  if request.method=='GET' and p.endswith('/audit-cases'):
   if control['listCount'] is not None:
    catalog=[('D','Daily - Every Day at 2:00pm'),('W','Weekly - Every Monday'),('M','Monthly - First day of each month'),('B','Biweekly - Every other Monday'),('Q','Quarterly - First day of each calendar quarter'),('A','Yearly - First day of each year')]
    return JSONResponse([{'id':90000+i,'auditName':('QA'+('L'*46)+str(i%10)) if control['longGrid'] else f'QA Synthetic {i+1:02}','emailSubject':('S'*200) if control['longGrid'] else f'QA Mail {i+1:02}','frequency':catalog[i%6][0],'frequencyName':catalog[i%6][1],'status':[True,False,None][i%3]} for i in range(control['listCount'])])

   if control['failList']>0:
    control['failList']-=1;return JSONResponse({'detail':'QA simulated list failure'},status_code=503)
   if control['malformedList']:return JSONResponse({'unexpected':'not an array'})
  for key,suffix in [('failFrequency','/frequencies'),('failDetail','/audit-cases/'+str(ids[0]))]:
   if request.method=='GET' and p.endswith(suffix) and control[key]>0:
    control[key]-=1;return JSONResponse({'detail':'QA simulated dependency failure'},status_code=503)
  if request.method=='POST' and p.endswith('/run') and control['delayRun']:await asyncio.sleep(control['delayRun'])
  if request.method=='POST' and p.endswith('/audit-cases') and control['delaySave']:await asyncio.sleep(control['delaySave'])
  started=time.perf_counter()
  result=await call_next(request)
  if request.method=='POST' and p.endswith('/audit-cases') and control['loseSaveResponse']:
   control['loseSaveResponse']=False
   return JSONResponse({'detail':'QA simulated response lost after Save'},status_code=503)
  with (OUT/'evidence/browser-api.ndjson').open('a') as f:f.write(json.dumps({'method':request.method,'path':p,'status':result.status_code,'ms':round((time.perf_counter()-started)*1000,2)})+'\n')
  return result
@app.post('/_qa/control')
def set_control(value:dict):
 for key,v in value.items():
  if key in control:control[key]=v
 if 'smtp' in value:FakeSMTP.mode=value['smtp']
 return {'control':control,'smtpIsSimulated':True}
@app.get('/_qa/state')
def state():
 return {'fixtureIds':ids,'smtpIsSimulated':True,'smtpOpens':FakeSMTP.opens,'messages':FakeSMTP.messages,
 'qaCases':[dict(r) for r in c.execute(text("SELECT AUDIT_ID,AUDIT_NAME FROM dbo.SYD_AUDIT_INFO WHERE AUDIT_NAME LIKE 'QA261203%'")).mappings()],
 'qaSnapshots':[dict(r) for r in c.execute(text("SELECT D.AUDIT_ID,D.MASTER_AUDIT_ID,D.AUDIT_FLAG FROM dbo.SYD_AUDIT_DATA D JOIN dbo.SYD_AUDIT_INFO I ON I.AUDIT_ID=D.MASTER_AUDIT_ID WHERE I.AUDIT_NAME LIKE 'QA261203%'")).mappings()]}
if __name__=='__main__':
 try:uvicorn.run(app,host='127.0.0.1',port=8002,log_level='warning')
 finally:
  outer.rollback();c.close()
  after_db=baseline();after_files=source_hashes()
  result={'persistentDatabaseUnchanged':before_db==after_db,'applicationFilesUnchanged':before_files==after_files,'smtpIsSimulated':True,'actualEmailsSent':0}
  (OUT/'evidence/integrity-after-browser.json').write_text(json.dumps(result,indent=2))
  print(json.dumps(result),flush=True)
