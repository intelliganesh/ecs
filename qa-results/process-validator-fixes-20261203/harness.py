"""Independent QA harness. No changes to application sources, SQL or schema.
All business data writes are fictional and enclosed in an outer rollback.
"""
from pathlib import Path
import os,sys,json,asyncio,time,hashlib,smtplib,socket,threading
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
OUT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'backend'))
from dotenv import dotenv_values
values=dotenv_values(ROOT/'backend/local_demo/.env')
assert values['DB_HOST']=='127.0.0.1' and values['DB_NAME']=='ecs'
for key in ('DB_DIALECT','DB_HOST','DB_PORT','DB_NAME','DB_USER','DB_PASSWORD','MSSQL_DRIVER','MSSQL_TRUST_SERVER_CERTIFICATE'):
 if values.get(key) is not None:os.environ[key]=values[key]
os.environ.update(MAIL_ENABLED='false',SCHEDULER_ENABLED='false',PAYROLL_SCHEDULER_ENABLED='false')
import pyodbc
original_connect=pyodbc.connect
import re
def local_connect(s,*args,**kwargs):
 assert re.search(r'Server=127\.0\.0\.1,1433(?:;|$)',s,re.I) and re.search(r'Database=ecs(?:;|$)',s,re.I),'Protected DB blocked'
 return original_connect(s,*args,**kwargs)
pyodbc.connect=local_connect
original_socket=socket.create_connection
def local_socket(address,*args,**kwargs):
 if str(address[0]) not in ('127.0.0.1','localhost','::1'):raise AssertionError('External network blocked by QA')
 return original_socket(address,*args,**kwargs)
socket.create_connection=local_socket

class FakeSMTP:
 messages=[];mode='ok';opens=0;login_count=0
 def __init__(self,*args,**kwargs):
  type(self).opens+=1
  if self.mode=='connect':raise OSError('Simulated connect failure')
 def __enter__(self):return self
 def __exit__(self,*args):
  if self.mode=='quit':raise smtplib.SMTPServerDisconnected('Simulated QUIT loss')
 def starttls(self,*args,**kwargs):pass
 def close(self):pass
 def login(self,*args):
  type(self).login_count+=1
  if self.mode=='login':raise smtplib.SMTPAuthenticationError(535,b'QA rejection')
 def send_message(self,msg,**kwargs):
  if self.mode=='data':raise smtplib.SMTPDataError(554,b'QA rejection')
  if self.mode=='timeout':raise TimeoutError('QA SMTP timeout')
  if self.mode=='second' and len(self.messages)==1:raise smtplib.SMTPDataError(554,b'QA later-message failure')
  type(self).messages.append({'subject':str(msg['Subject']),'to':str(msg['To']),'cc':str(msg.get('Cc','')),'body':msg.get_content(),'envelope':kwargs.get('to_addrs',[])})
  return {kwargs['to_addrs'][-1]:(550,b'QA partial refusal')} if self.mode=='partial' else {}
 @classmethod
 def reset(cls):cls.messages=[];cls.mode='ok';cls.opens=0;cls.login_count=0
smtplib.SMTP=smtplib.SMTP_SSL=FakeSMTP
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from app.routers import process_validator as api
from app import process_validator_notifications as notify
from app.core.config import get_settings
from app.db import engine
settings=get_settings()
assert settings.db_host=='127.0.0.1' and settings.db_name=='ecs' and not settings.mail_enabled
assert not settings.scheduler_enabled and not settings.payroll_scheduler_enabled

TABLES=['SYD_AUDIT_INFO','SYD_AUDIT_FREQ_DEF','SYD_AUDIT_NOTIFY_INFO','SYD_AUDIT_DATA','SYD_AUDIT_COL_SEQ']
SOURCES=['EMPLOYEE_BENEFIT_ENROLLMENTS','BENEFIT_PLANS','OTHER_EARN','OTHER_EARN_OEEARN','EMPLOYEE_PER','EMPLOYEE_COM','CLIENT_DETAILS']
def digest(rows):return hashlib.sha256(json.dumps(sorted([list(r) for r in rows],key=str),default=str,sort_keys=True).encode()).hexdigest()
def baseline():
 with engine.connect() as c:
  assert c.execute(text("SELECT COUNT(*) FROM dbo.SYD_AUDIT_DATA WHERE AUDIT_FLAG='N'")).scalar()==0,'Unrelated pending notifications: real SP tests blocked'
  data={}
  for table in TABLES:data['ecs.dbo.'+table]=digest(c.execute(text('SELECT * FROM dbo.['+table+']')))
  for table in SOURCES:data['PRISM.EXPORT.'+table]=digest(c.execute(text('SELECT * FROM PRISM.EXPORT.['+table+']')))
  data['modules']=digest(c.execute(text('SELECT object_id,definition FROM sys.sql_modules')))
  data['prism_modules']=digest(c.execute(text('SELECT object_id,definition FROM PRISM.sys.sql_modules')))
  for db in ['ecs','PRISM']:
   data[db+'_columns']=digest(c.execute(text(f'SELECT object_id,column_id,name,user_type_id,max_length,precision,scale,is_nullable,is_identity,is_computed,default_object_id FROM {db}.sys.columns')))
   data[db+'_indexes']=digest(c.execute(text(f'SELECT object_id,index_id,name,is_unique,is_primary_key,is_unique_constraint FROM {db}.sys.indexes')))
 return data

def source_hashes():
 paths=list((ROOT/'backend/app').rglob('*.py'))+list((ROOT/'frontend/src').rglob('*'))+[ROOT/'backend/query.brl',ROOT/'backend/.env',ROOT/'backend/.env.example',ROOT/'backend/requirements.txt']
 return {str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths if p.is_file()}

class BoundEngine:
 def __init__(self,c):self.c=c;self.url=engine.url
 @contextmanager
 def begin(self):
  with self.c.begin_nested():yield self.c
 @contextmanager
 def connect(self):yield self.c

app=FastAPI(title='Isolated Process Validator QA')
app.include_router(api.router,prefix='/api/v1')
class Client:
 def __init__(self):self.requests=[]
 def request(self,method,path,data=None):
  sent=[];received=False;body=b'' if data is None else json.dumps(data).encode()
  async def receive():
   nonlocal received
   if not received:received=True;return {'type':'http.request','body':body,'more_body':False}
   return {'type':'http.disconnect'}
  async def send(message):sent.append(message)
  scope={'type':'http','http_version':'1.1','method':method,'path':'/api/v1/process-validator'+path,'raw_path':path.encode(),'query_string':b'','headers':[(b'content-type',b'application/json')],'scheme':'http','server':('local-qa',8002),'client':('local-qa',1),'root_path':''}
  start=time.perf_counter()
  try:asyncio.run(app(scope,receive,send))
  except Exception as e:
   if not sent:raise
  raw=b''.join(m.get('body',b'') for m in sent)
  try:result=json.loads(raw)
  except Exception:result=raw.decode(errors='replace')
  status=next(m['status'] for m in sent if m['type']=='http.response.start')
  self.requests.append({'method':method,'path':path,'status':status,'ms':round((time.perf_counter()-start)*1000,2),'request':data,'response':result})
  return SimpleNamespace(status=status,data=result)
 def get(self,path):return self.request('GET',path)
 def post(self,path,data=None):return self.request('POST',path,data)
 def put(self,path,data):return self.request('PUT',path,data)

BASE_SQL="SELECT EE_ID AS EmployeeId, 'Avery' AS FirstName, 'Tester' AS LastName, CAST(125.00 AS numeric(19,2)) AS Amount FROM PRISM.EXPORT.EMPLOYEE_PER WHERE EE_ID='QA261203A'"
sequence=0
def payload(**changes):
 global sequence
 sequence+=1
 return {'auditName':f'QA261203 Case {sequence}','frequency':'D','description':'Fictional QA rule','emailSubject':'Employee #1# review','emailBody':'Employee #2# #3# (#1#) amount #4#.','sqlKey':'QA#1#','sqlStatement':BASE_SQL,'to':'qa-to@example.invalid','cc':'qa-cc@example.invalid',**changes}
def seed(c):
 # Only fictional data, always rolled back with the enclosing transaction.
 c.execute(text("INSERT INTO PRISM.EXPORT.EMPLOYEE_PER (u2_id,EE_ID,EE_First_Name,EE_Last_Name) VALUES ('QA261203A','QA261203A','Avery','Tester')"))

def expect(response,status):
 assert response.status==status, f'Expected HTTP {status}; actual {response.status}: {str(response.data)[:1500]}'
 return response.data

@contextmanager
def sandbox():
 FakeSMTP.reset()
 c=engine.connect();outer=c.begin()
 try:
  seed(c)
  with patch.object(api,'engine',BoundEngine(c)),patch.object(api,'get_settings',return_value=settings):
   yield c,Client()
 finally:
  outer.rollback();c.close()

if __name__=='__main__':print('QA harness module; use suite.py or browser_server.py')
