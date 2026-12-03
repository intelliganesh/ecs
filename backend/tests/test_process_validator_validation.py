"""Validation/error mapping tests; no DB, SMTP or application lifespan."""
from unittest import TestCase
from unittest.mock import MagicMock, patch
from fastapi import HTTPException
from pydantic import ValidationError
from pyodbc import IntegrityError as OdbcIntegrityError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.engine import URL
from types import SimpleNamespace
from app.routers import process_validator as api

class ValidationTests(TestCase):
    def payload(self):
        return dict(auditName='Fictional',frequency='D',description='',emailSubject='Employee #1#',emailBody='Name #3#',sqlKey='#1#',sqlStatement='SELECT EE_ID FROM PRISM.EXPORT.EMPLOYEE_PER',to='qa@example.invalid',cc='')
    def test_all_fields_reject_unrepresentable_text(self):
        for field in self.payload():
            for value in ['😀','中','ع','\u0301','\ud800']:
                with self.subTest(field=field,value=ascii(value)):
                    with self.assertRaises(ValidationError) as caught:
                        api.AuditCaseInput(**{**self.payload(),field:value})
                    self.assertIn('unsupported characters',str(caught.exception))
    def test_western_text_and_boundaries(self):
        for field,limit in [('auditName',50),('description',500),('emailSubject',200),('emailBody',1000),('sqlKey',500),('sqlStatement',5000)]:
            for value in ['Café € “review” — déjà vu','é'*limit]:
                self.assertEqual(getattr(api.AuditCaseInput(**{**self.payload(),field:value}),field),value)
            with self.assertRaises(ValidationError):api.AuditCaseInput(**{**self.payload(),field:'é'*(limit+1)})
    def test_duplicate_driver_and_wrapped_errors(self):
        for native in [2601,2627]:
            raw=OdbcIntegrityError('23000',f'Duplicate key ({native})')
            for error in [raw,IntegrityError('existing query',{},raw)]:self.connection_error(error,409,'Audit Name already exists')
        self.connection_error(OdbcIntegrityError('23000','Foreign key (547)'),409,'The Audit Case conflicts with existing data.')
    def connection_error(self,error,status,message):
        engine=MagicMock();engine.url=URL.create('mssql',host='127.0.0.1',port=1433,database='ecs')
        settings=SimpleNamespace(db_host='127.0.0.1',db_port=1433,db_name='ecs')
        with patch.object(api,'engine',engine),patch.object(api,'get_settings',return_value=settings):
            with self.assertRaises(HTTPException) as caught:
                with api._connection(write=True):raise error
        self.assertEqual((caught.exception.status_code,caught.exception.detail),(status,message))
