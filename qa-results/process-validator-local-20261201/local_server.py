"""Isolated local-only configuration QA server; never imports the app lifespan."""
from pathlib import Path
import os
import re
import sys
import smtplib

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
from dotenv import dotenv_values
local = dotenv_values(ROOT / 'backend/local_demo/.env')
for key in ('DB_DIALECT', 'DB_HOST', 'DB_PORT', 'DB_NAME', 'DB_USER', 'DB_PASSWORD', 'MSSQL_DRIVER', 'MSSQL_TRUST_SERVER_CERTIFICATE'):
    if local.get(key) is not None:
        os.environ[key] = local[key]
os.environ.update(DB_HOST='127.0.0.1', DB_NAME='ecs', MAIL_ENABLED='false', SCHEDULER_ENABLED='false', PAYROLL_SCHEDULER_ENABLED='false')
import pyodbc
original_connect = pyodbc.connect

def local_connect(connection_string, *args, **kwargs):
    assert re.search(r'Server=127\.0\.0\.1,1433(?:;|$)', connection_string, re.I), 'Nonlocal connection blocked'
    assert re.search(r'Database=ecs(?:;|$)', connection_string, re.I), 'Non-ecs database blocked'
    return original_connect(connection_string, *args, **kwargs)

pyodbc.connect = local_connect

def prohibited(*args, **kwargs):
    raise AssertionError('SMTP is prohibited in local configuration QA')

smtplib.SMTP = prohibited
smtplib.SMTP_SSL = prohibited
from fastapi import FastAPI
from sqlalchemy import event
from app.core.config import get_settings
from app.db import engine
from app.routers.process_validator import router
settings = get_settings()
assert settings.db_host == '127.0.0.1' and settings.db_name == 'ecs'
assert not settings.mail_enabled and not settings.scheduler_enabled and not settings.payroll_scheduler_enabled

@event.listens_for(engine, 'before_cursor_execute')
def guard_sql(connection, cursor, statement, parameters, context, executemany):
    assert not re.search(r'\bSyd(?:_Testing)?\s*\.|\[Syd(?:_Testing)?\]', statement, re.I), 'Protected database reference blocked'
    assert not re.search(r'^\s*(?:EXEC(?:UTE)?|CALL)\b', statement, re.I), 'Procedure execution blocked'

app = FastAPI(title='ESC local Audit Case configuration QA')
app.include_router(router, prefix='/api/v1')
if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host='127.0.0.1', port=8001)
