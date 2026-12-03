from fastapi import FastAPI
import uvicorn
app=FastAPI()
@app.get('/api/v1/process-validator/audit-cases')
def cases():return []
@app.post('/api/v1/process-validator/notifications/process')
def preview(body:dict):
 assert body=={'send':False}
 return {'mode':'preview','mailEnabled':True,'scope':'allPendingAudits','prepared':0,'accepted':0,'processedAudits':[],'failedAudits':[],'noAlertAudits':[],'notifications':[]}
uvicorn.run(app,host='127.0.0.1',port=8002,log_level='warning')
