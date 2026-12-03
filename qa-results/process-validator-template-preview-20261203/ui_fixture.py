from fastapi import FastAPI
import uvicorn
app=FastAPI()
row={'id':90001,'auditName':'Fictional Optout and Medical','emailSubject':'Employee #1# has Medical and Optout','frequency':'D','frequencyName':'Daily','status':False}
@app.get('/api/v1/process-validator/audit-cases')
def cases():return [row]
@app.get('/api/v1/process-validator/audit-cases/90001')
def details():return {**row,'description':'Fictional template','emailBody':'The employee #3# #2# (#1#) has ACTIVE benefit enrollment in #6# and an ACTIVE OptOut of $ #8#.\n\nPlease review the scheduled payment or benefit enrollment.\n\n#11#','sqlKey':'OM#1#','sqlStatement':'SELECT EE_ID FROM PRISM.EXPORT.EMPLOYEE_PER','to':'to@example.invalid','cc':'copy@example.invalid'}
uvicorn.run(app,host='127.0.0.1',port=8002,log_level='info')
