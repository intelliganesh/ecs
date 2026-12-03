"""Timeout ownership and cleanup tests; all external IO prohibited."""
from contextlib import ExitStack
from datetime import datetime,UTC
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock,patch
from threading import Event
import pyodbc
from app.scheduler_runtime import database_timeout,database_cursor,is_database_timeout,SchedulerRuntime
from app import scheduler_runtime,report_scheduler,payroll_scheduler,process_validator_scheduler
from app.scheduler_state import file_lock,slot_file,read_state,execute_report_slot
from app.audit_execution import coordinated_run
from app.routers import retirement_builder as r,payroll_builder as p,process_validator as api
from app.core.config import Settings

class TimeoutCleanupTests(TestCase):
 def setUp(self):
  temp=TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
  self.cfg=Settings(_env_file=None,db_host='127.0.0.1',db_name='ecs',report_output_dir=self.root/'output',scheduler_state_dir=self.root/'state',scheduler_enabled=True,payroll_scheduler_enabled=True,process_validator_scheduler_enabled=True)
  self.slot=datetime(2026,12,7,8,30,tzinfo=UTC)
  for name in ['pyodbc.connect','smtplib.SMTP','smtplib.SMTP_SSL']:
   item=patch(name,side_effect=AssertionError('No real IO'));item.start();self.addCleanup(item.stop)
 def connection(self):
  connection=MagicMock();connection.invalidated=False;driver=connection.connection.driver_connection;driver.timeout=7
  def invalidate(*a):connection.invalidated=True
  connection.invalidate.side_effect=invalidate
  return connection,driver
 def timeout(self):return pyodbc.OperationalError('HYT00','controlled query timeout')
 def test_success_restores_timeout_without_discard(self):
  c,d=self.connection()
  with database_timeout(c,1):self.assertEqual(d.timeout,1)
  self.assertEqual(d.timeout,7);c.invalidate.assert_not_called()
 def test_driver_timeout_invalidates_and_preserves_same_exception(self):
  c,d=self.connection();exc=self.timeout()
  with self.assertRaises(pyodbc.OperationalError) as caught:
   with database_timeout(c,1):raise exc
  self.assertIs(caught.exception,exc);c.invalidate.assert_called_once_with(exc)
  self.assertEqual(d.timeout,1) # Never touch discarded session to restore it.
 def test_already_invalidated_connection_not_restored(self):
  c,d=self.connection();exc=self.timeout()
  with self.assertRaises(pyodbc.OperationalError):
   with database_timeout(c,1):c.invalidated=True;raise exc
  c.invalidate.assert_not_called();self.assertEqual(d.timeout,1)
 def test_cursor_close_failure_does_not_mask_timeout(self):
  c,d=self.connection();cursor=c.connection.cursor.return_value;exc=self.timeout();cursor.close.side_effect=pyodbc.ProgrammingError('closed connection')
  with self.assertLogs('app.scheduler_runtime',level='WARNING'),self.assertRaises(pyodbc.OperationalError) as caught:
   with database_cursor(c,1):raise exc
  self.assertIs(caught.exception,exc);cursor.close.assert_called_once();self.assertTrue(c.invalidated)
 def test_cleanup_failure_without_primary_is_not_silently_ignored(self):
  c,d=self.connection();c.connection.cursor.return_value.close.side_effect=pyodbc.ProgrammingError('close failed')
  with self.assertRaises(pyodbc.ProgrammingError):
   with database_cursor(c,1):pass
  self.assertTrue(c.invalidated)
 def test_cursor_creation_failure_restores_timeout(self):
  c,d=self.connection();c.connection.cursor.side_effect=RuntimeError('creation failure')
  with self.assertRaises(RuntimeError):
   with database_cursor(c,1):pass
  self.assertEqual(d.timeout,7)
 def test_wrapped_timeout_is_detected_and_cycle_is_safe(self):
  exc=ValueError('report failure');exc.__cause__=self.timeout();self.assertTrue(is_database_timeout(exc));exc.__context__=exc
  self.assertTrue(is_database_timeout(exc));self.assertFalse(is_database_timeout(ValueError('invalid input')))
 def test_nested_scopes_discard_once(self):
  c,d=self.connection()
  with self.assertRaises(pyodbc.OperationalError):
   with database_timeout(c,30):
    with database_cursor(c,1,driver_cursor=True):raise self.timeout()
  c.invalidate.assert_called_once();d.cursor.return_value.close.assert_called_once()
 def test_payroll_failure_does_not_write_history_on_invalidated_session(self):
  c,d=self.connection();job=SimpleNamespace(id=123)
  with ExitStack() as resources,patch.object(p,'_validate_dataset_settings'),patch.object(p,'_execute_run',side_effect=self.timeout()),patch.object(p,'_record_status') as history:
   with self.assertRaises(pyodbc.OperationalError):p._attempt_run(c,job,None,self.cfg,resources,scheduled=True)
   history.assert_not_called()
 def test_retirement_failure_releases_active_state_without_history(self):
  c,d=self.connection();job=SimpleNamespace(id=123);c.invalidated=True
  with ExitStack() as resources,patch.object(r,'_execute_report_run',side_effect=self.timeout()),patch.object(r,'_record_run') as history:
   # This adapter's public contract wraps raw driver errors in InvalidRun.
   error=r.InvalidRun('report failed');error.__cause__=self.timeout()
   with patch.object(r,'_execute_report_run',side_effect=error):
    with self.assertRaises(r.InvalidRun):r._attempt_report_run(c,job,lambda:None,self.root/'report',resources)
   history.assert_not_called()
  self.assertNotIn(123,r._active_runs)
 def test_timed_out_slot_not_replayed_or_emailed_and_file_lock_released(self):
  calls=[];output=self.root/'partial'
  def generate():calls.append(1);raise self.timeout()
  with patch('app.report_mail.open_smtp') as smtp:
   execute_report_slot(self.cfg,'payroll',1,self.slot,output,generate)
   execute_report_slot(self.cfg,'payroll',1,self.slot,output,generate);smtp.assert_not_called()
  self.assertEqual(len(calls),1);path=slot_file(self.cfg,'payroll',1,self.slot)
  self.assertEqual(read_state(path)['phase'],'review_required')
  with file_lock(path.with_suffix('.lock')) as acquired:self.assertTrue(acquired)
 def test_audit_request_timeout_releases_lock_but_same_key_is_not_replayed(self):
  def fail():raise self.timeout()
  with self.assertRaises(pyodbc.OperationalError):coordinated_run(self.cfg,1,'request-key',fail)
  with self.assertRaises(Exception):coordinated_run(self.cfg,1,'request-key',lambda:self.fail('duplicate'))
  self.assertEqual(coordinated_run(self.cfg,1,'new-request',lambda:{'runId':2}),{'runId':2})
 def test_worker_timeout_releases_capacity_and_other_modules_continue(self):
  runtime=SchedulerRuntime(1);self.addCleanup(runtime.shutdown);done=Event();other=Event()
  def fail():raise self.timeout()
  runtime.submit('retirement',1,fail)
  # shutdown waits for work and the worker's finally releases state/capacity.
  import time
  deadline=time.monotonic()+2
  while runtime.snapshot()['activeJobs'] and time.monotonic()<deadline:time.sleep(.005)
  self.assertTrue(runtime.submit('retirement',2,done.set));self.assertTrue(runtime.submit('payroll',1,other.set));self.assertTrue(done.wait(1));self.assertTrue(other.wait(1))
 def test_payroll_scheduler_timeout_releases_running_set(self):
  with patch.object(p,'engine') as engine,patch.object(payroll_scheduler,'execute_report_slot',side_effect=self.timeout()):
   with self.assertRaises(pyodbc.OperationalError):payroll_scheduler._run_scheduled_job(self.cfg,123,self.slot,self.slot)
  self.assertNotIn(123,p._running)
 def test_identity_fetch_timeout_not_swallowed_as_missing_identity(self):
  c,d=self.connection();cursor=c.connection.cursor.return_value;cursor.fetchone.side_effect=self.timeout();c.dialect=r.engine.dialect
  with self.assertRaises(pyodbc.OperationalError):r._execute_identity_query(c,'SELECT 1',{})
  cursor.close.assert_called_once();self.assertTrue(c.invalidated)
 def test_process_validator_snapshot_timeout_does_not_insert_result(self):
  from app.process_validator_run import run_snapshot
  c,d=self.connection();c.execute.return_value.scalar.return_value=1;d.cursor.return_value.execute.side_effect=self.timeout()
  with self.assertRaises(pyodbc.OperationalError):run_snapshot(c,{'id':1,'auditName':'Fictional','sqlStatement':'SELECT EE_ID FROM PRISM.EXPORT.EMPLOYEE_PER','sqlKey':'#1#'})
  self.assertEqual(c.execute.call_count,1);d.cursor.return_value.close.assert_called_once();self.assertTrue(c.invalidated)
 def test_notification_preparation_timeout_closes_cursor_and_invalidates(self):
  from app.process_validator_notifications import prepare_rows
  c,d=self.connection();d.cursor.return_value.execute.side_effect=self.timeout()
  with self.assertRaises(pyodbc.OperationalError):prepare_rows(c,'dbo.syd_audit_return_data')
  d.cursor.return_value.close.assert_called_once();self.assertTrue(c.invalidated)
 def test_payroll_source_timeout_preserves_original_and_closes_cursor(self):
  c,d=self.connection();c.connection.cursor.return_value.execute.side_effect=self.timeout()
  with patch.object(p,'get_settings',return_value=self.cfg),self.assertRaises(pyodbc.OperationalError):p._load_source(c,SimpleNamespace(id=1),r.ReportDateRange(),scheduled=True)
  c.connection.cursor.return_value.close.assert_called_once();self.assertTrue(c.invalidated)
 def test_retirement_procedure_reader_wraps_timeout_without_cleanup_mask(self):
  from app import payroll_source as source
  c,d=self.connection();error=self.timeout();c.connection.cursor.return_value.execute.side_effect=error
  with patch.object(source,'multiple_datasets',return_value=False),patch.object(source,'uses_retirement_queries',return_value=True),patch.object(source,'payroll_report_query',return_value='fixture'),patch.object(source,'get_settings',return_value=self.cfg):
   with self.assertRaises(r.InvalidRun) as caught:source.load_payroll_source(c,SimpleNamespace(id=1))
  self.assertIs(caught.exception.__cause__,error);self.assertTrue(c.invalidated);c.connection.cursor.return_value.close.assert_called_once()
