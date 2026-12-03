from runtime_probe import *
from fastapi import FastAPI,Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import uvicorn
app=FastAPI();settings=cfg('browser-manual',mail_enabled=False);evidence={'snapshots':0,'requests':[]}
@app.get('/api/v1/process-validator/audit-cases')
def cases():return [{'id':99121,'auditName':'Fictional Browser Scheduler QA','emailSubject':'Fictional QA','frequency':'D','frequencyName':'Daily - Every Day at 2:00pm','status':True}]
@app.middleware('http')
async def trace(request:Request,call_next):
 if request.method=='POST':evidence['requests'].append({'path':request.url.path,'key':request.headers.get('Idempotency-Key')})
 return await call_next(request)
@app.get('/qa-evidence')
def results():return evidence
@contextmanager
def connection(*a,**k):yield NS()
def snapshot(*a):
 evidence['snapshots']+=1;time.sleep(.8)
 return {'auditId':99121,'auditName':'Fictional Browser Scheduler QA','runId':evidence['snapshots'],'ranAt':datetime.now(UTC).isoformat(),'rowCount':1,'columns':['Employee'],'previewRows':[['Fictional QA']],'previewTruncated':False}
app.include_router(api.router,prefix='/api/v1');app.mount('/assets',StaticFiles(directory=ROOT/'frontend/dist/assets'))
@app.get('/{path:path}')
def spa(path):return FileResponse(ROOT/'frontend/dist/index.html')
if __name__=='__main__':
 with patch.object(api,'_connection',side_effect=connection),patch.object(api,'_details',return_value={}),patch.object(api,'run_snapshot',side_effect=snapshot),patch.object(api,'get_settings',return_value=settings):
  uvicorn.run(app,host='127.0.0.1',port=5186,access_log=False,log_config=None)
