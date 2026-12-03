from pathlib import Path
import sys,os,json,hashlib
from dotenv import dotenv_values
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).parent
v=dotenv_values(ROOT/'backend/local_demo/.env');assert v['DB_HOST']=='127.0.0.1' and v['DB_NAME']=='ecs'
os.environ.update({k:val for k,val in v.items() if val is not None});os.environ.update(MAIL_ENABLED='false',SCHEDULER_ENABLED='false',PAYROLL_SCHEDULER_ENABLED='false',PROCESS_VALIDATOR_SCHEDULER_ENABLED='false');sys.path.insert(0,str(ROOT/'backend'))
from app.db import engine
from sqlalchemy import text
with engine.connect() as c:
 check=c.execute(text("SELECT DB_NAME() db,CONVERT(varchar,SERVERPROPERTY('ServerName')) server")).mappings().one();assert check['db']=='ecs'
 modules=c.execute(text('SELECT s.name schema_name,o.name,o.type,m.definition FROM sys.objects o INNER JOIN sys.schemas s ON s.schema_id=o.schema_id INNER JOIN sys.sql_modules m ON m.object_id=o.object_id')).mappings().all()
 columns=c.execute(text('SELECT s.name schema_name,t.name table_name,c.name column_name,ty.name data_type,c.max_length,c.precision,c.scale,c.is_nullable FROM sys.tables t JOIN sys.schemas s ON s.schema_id=t.schema_id JOIN sys.columns c ON c.object_id=t.object_id JOIN sys.types ty ON c.user_type_id=ty.user_type_id ORDER BY s.name,t.name,c.column_id')).mappings().all()
 (OUT/'local-definitions-after.json').write_text(json.dumps([dict(x) for x in modules],indent=2))
 (OUT/'local-metadata-after.json').write_text(json.dumps({'connection':dict(check),'columns':[dict(x) for x in columns],'moduleHashes':{x['schema_name']+'.'+x['name']:hashlib.sha256(x['definition'].encode()).hexdigest() for x in modules}},indent=2))
 print({'database':check['db'],'moduleNames':[x['name'] for x in modules],'tables':sorted(set(x['table_name'] for x in columns))})
