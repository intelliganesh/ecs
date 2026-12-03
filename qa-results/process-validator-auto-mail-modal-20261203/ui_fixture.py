from fastapi import FastAPI
import uvicorn
app=FastAPI()
row={'id':90001,'auditName':'Fictional Modal Audit','emailSubject':'Fictional employee review','frequency':'D','frequencyName':'Daily','status':False}
@app.get('/api/v1/process-validator/audit-cases')
def cases():return [row]
@app.post('/api/v1/process-validator/notifications/process')
def preview(body:dict):
 assert body=={'send':False},'UI preview must never send'
 return {'mode':'preview','mailEnabled':True,'scope':'allPendingAudits','prepared':2,'accepted':0,'processedAudits':[],'failedAudits':[],'noAlertAudits':[], 'notifications':[{'auditId':90001,'to':['to@example.invalid'],'cc':['cc@example.invalid'],'subject':'Fictional employee review','body':('Readable fictional notification details.\n'*25)} for i in range(2)]}
@app.post('/api/v1/process-validator/audit-cases/90001/run')
def run():return {'auditId':90001,'auditName':row['auditName'],'runId':7,'ranAt':'2026-12-03T12:00:00Z','rowCount':1,'columns':['Employee'],'previewRows':[['Fictional Employee']],'previewTruncated':False,'mailSent':True,'notificationError':None,'notificationBatch':{'mode':'delivery','mailEnabled':True,'scope':'allPendingAudits','prepared':1,'accepted':1,'processedAudits':[90001],'failedAudits':[],'noAlertAudits':[],'notifications':[]}}
uvicorn.run(app,host='127.0.0.1',port=8002,log_level='warning')
