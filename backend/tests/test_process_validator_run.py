"""No real DB, SMTP, scheduler or application lifespan."""
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch
import xml.etree.ElementTree as ET
from fastapi import HTTPException
from sqlalchemy.engine import URL
from app import process_validator_run as runner
from app.routers import process_validator as api
SQL = 'SELECT EE_ID, EE_First_Name FROM PRISM.EXPORT.EMPLOYEE_PER'

class ManualAuditTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = patch('app.audit_execution.state_root', return_value=Path(temporary.name))
        root.start(); self.addCleanup(root.stop)
        for target in ('pyodbc.connect','smtplib.SMTP','smtplib.SMTP_SSL'):
            p=patch(target,side_effect=AssertionError('External side effects prohibited'))
            p.start();self.addCleanup(p.stop)
    def audit(self):return {'id':2,'auditName':'Fixture','sqlStatement':SQL,'sqlKey':'#1#'}
    def connection(self,rows=None,columns=('EE_ID','EE_First_Name')):
        c=MagicMock();d=c.connection.driver_connection;d.timeout=7;cur=d.cursor.return_value
        cur.description=[(col,) for col in columns];cur.fetchmany.return_value=rows if rows is not None else [('E1','Demo')];cur.nextset.return_value=False
        c.execute.return_value.scalar.return_value=1;c.execute.return_value.scalar_one.return_value=42
        return c,d,cur
    def test_supported_select(self):
        self.assertEqual(runner.validate_rule(SQL),{'employee_per'})
        runner.validate_rule("SELECT 'Syd DELETE INTO' AS Label FROM PRISM.EXPORT.EMPLOYEE_PER")
    def test_unsafe_sql_never_executes(self):
        for sql in ['DELETE FROM PRISM.EXPORT.EMPLOYEE_PER',SQL+'; DELETE FROM PRISM.EXPORT.EMPLOYEE_PER','SELECT * INTO ecs.dbo.Stolen FROM PRISM.EXPORT.EMPLOYEE_PER','SELECT * FROM Syd.dbo.SYD_AUDIT_INFO','SELECT * FROM Syd_Testing.dbo.SYD_AUDIT_INFO','SELECT * FROM [remote].PRISM.EXPORT.EMPLOYEE_PER',"SELECT * FROM OPENQUERY(x, 'SELECT 1')",'SELECT dbo.custom_function(EE_ID) FROM PRISM.EXPORT.EMPLOYEE_PER','EXEC dbo.syd_audit_create_job','SELECT * FROM PRISM.EXPORT.UNKNOWN','SELECT * FROM PRISM.EXPORT.EMPLOYEE_PER WITH (UPDLOCK)']:
            with self.subTest(sql=sql):
                c,_,cur=self.connection()
                with self.assertRaises(HTTPException):runner.run_snapshot(c,{**self.audit(),'sqlStatement':sql})
                c.execute.assert_not_called();cur.execute.assert_not_called()
    def test_success_original_sql_and_single_snapshot(self):
        c,d,cur=self.connection();r=runner.run_snapshot(c,self.audit())
        cur.execute.assert_called_once_with(SQL);cur.fetchmany.assert_called_once_with(10001)
        self.assertEqual(d.timeout,7);cur.close.assert_called_once()
        self.assertEqual((r['rowCount'],r['runId'],r['mailSent']),(1,42,False))
        statement,values=c.execute.call_args.args
        self.assertIn('INSERT INTO dbo.SYD_AUDIT_DATA',str(statement));self.assertIn("'N'",str(statement))
        self.assertEqual(values['audit_id'],2);self.assertEqual(values['sql_key'],'#1#')
        self.assertEqual(ET.fromstring(values['xml']).find('EE_ID').text,'E1')
    def test_empty_snapshot(self):
        c,_,_=self.connection(rows=[]);r=runner.run_snapshot(c,self.audit())
        self.assertEqual(r['rowCount'],0);self.assertEqual(c.execute.call_args.args[1]['xml'],'')
    def test_row_limit_no_partial_insert(self):
        c,d,_=self.connection(rows=[('E','Demo')]*10001)
        with self.assertRaises(HTTPException):runner.run_snapshot(c,self.audit())
        self.assertEqual(c.execute.call_count,1);self.assertEqual(d.timeout,7)
    def test_duplicate_columns_or_multiple_results(self):
        for duplicate in (True,False):
            c,_,cur=self.connection(columns=('Name','name') if duplicate else ('ID','Name'));cur.nextset.return_value=not duplicate
            with self.assertRaises(HTTPException):runner.run_snapshot(c,self.audit())
            self.assertEqual(c.execute.call_count,1)
    def test_missing_table_no_execution(self):
        c,_,cur=self.connection();c.execute.return_value.scalar.return_value=0
        with self.assertRaises(HTTPException):runner.run_snapshot(c,self.audit())
        cur.execute.assert_not_called()
    def test_timeout_restored_on_driver_failure(self):
        c,d,cur=self.connection();cur.execute.side_effect=RuntimeError('driver failure')
        with self.assertRaises(RuntimeError):runner.run_snapshot(c,self.audit())
        self.assertEqual(d.timeout,7);cur.close.assert_called_once();self.assertEqual(c.execute.call_count,1)
    def test_xml_nulls_escaping_dates_decimal(self):
        xml=runner.snapshot_xml(['Code','When','Amount','Empty','A B','_x0041_'],[('<&>',date(2026,1,1),Decimal('125.00'),None,'demo','literal')]);row=ET.fromstring(xml)
        self.assertEqual(row.find('Code').text,'<&>');self.assertEqual(row.find('Amount').text,'125.00')
        self.assertEqual(row.find('Empty').get('{http://www.w3.org/2001/XMLSchema-instance}nil'),'true')
        self.assertIsNotNone(row.find('A_x0020_B'));self.assertIsNotNone(row.find('_x005F_x0041_'))
        with self.assertRaises(HTTPException):runner.snapshot_xml(['Code'],[('bad\x00',)])
    def test_preview_and_xml_size_limits(self):
        c,_,_=self.connection(rows=[('E','Demo')]*101);r=runner.run_snapshot(c,self.audit())
        self.assertEqual(r['rowCount'],101);self.assertEqual(len(r['previewRows']),100);self.assertTrue(r['previewTruncated'])
        with patch.object(runner,'MAX_XML_BYTES',4),self.assertRaises(HTTPException):runner.snapshot_xml(['Code'],[('too long',)])
    def test_remote_run_blocked_before_connect(self):
        for name in ['Syd_Testing','Syd']:
            e=MagicMock();e.url=URL.create('mssql',host='192.168.10.54',database=name,port=1433)
            cfg=SimpleNamespace(db_host='192.168.10.54',db_name=name,db_port=1433,mail_enabled=False)
            with patch.object(api,'engine',e),patch.object(api,'get_settings',return_value=cfg):
                with self.assertRaises(HTTPException):api.run_audit_case(2)
            e.begin.assert_not_called();e.connect.assert_not_called()
    def test_route_mail_disabled_saves_without_notifications(self):
        c=MagicMock()
        @contextmanager
        def local(**kwargs):
            self.assertTrue(kwargs['write'])
            yield c
        with patch.object(api,'_connection',local),patch.object(api,'_details',return_value={**self.audit(),'status':False}),patch.object(api,'run_snapshot',return_value={'runId':42}),patch.object(api,'process_notifications') as notify,patch.object(api,'get_settings',return_value=SimpleNamespace(mail_enabled=False)):
            result=api.run_audit_case(2)
            self.assertEqual(result['runId'],42);self.assertFalse(result['mailSent'])
            self.assertIsNone(result['notificationBatch']);notify.assert_not_called()

    def test_route_mail_enabled_automatically_delivers_after_run_commit(self):
        order=[];c=MagicMock()
        @contextmanager
        def local(**kwargs):
            order.append('begin');yield c;order.append('commit')
        def snapshot(*args):order.append('run');return {'runId':42}
        batch={'accepted':1,'processedAudits':[2],'failedAudits':[]}
        def delivery(*args,**kwargs):
            self.assertEqual(order[:3],['begin','run','commit'])
            self.assertTrue(kwargs['send']);return batch
        with patch.object(api,'_connection',local),patch.object(api,'_details',return_value=self.audit()),patch.object(api,'run_snapshot',side_effect=snapshot),patch.object(api,'process_notifications',side_effect=delivery),patch.object(api,'get_settings',return_value=SimpleNamespace(mail_enabled=True)):
            result=api.run_audit_case(2)
            self.assertTrue(result['mailSent']);self.assertEqual(result['notificationBatch'],batch)

    def test_route_notification_failure_preserves_completed_run(self):
        c=MagicMock()
        @contextmanager
        def local(**kwargs):yield c
        with patch.object(api,'_connection',local),patch.object(api,'_details',return_value=self.audit()),patch.object(api,'run_snapshot',return_value={'runId':42}),patch.object(api,'process_notifications',side_effect=HTTPException(422,'Invalid recipients')),patch.object(api,'get_settings',return_value=SimpleNamespace(mail_enabled=True)):
            result=api.run_audit_case(2)
            self.assertEqual(result['runId'],42);self.assertFalse(result['mailSent'])
            self.assertEqual(result['notificationError'],'Invalid recipients')

    def test_route_partial_or_empty_delivery_does_not_claim_success(self):
        c=MagicMock()
        @contextmanager
        def local(**kwargs):yield c
        with patch.object(api,'_connection',local),patch.object(api,'_details',return_value=self.audit()),patch.object(api,'run_snapshot',return_value={'runId':42}),patch.object(api,'process_notifications',return_value={'accepted':0,'failedAudits':[2]}) as notify,patch.object(api,'get_settings',return_value=SimpleNamespace(mail_enabled=True)):
            result=api.run_audit_case(2)
            self.assertFalse(result['mailSent']);self.assertEqual(result['notificationBatch']['failedAudits'],[2])
