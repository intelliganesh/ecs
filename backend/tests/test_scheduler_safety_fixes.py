"""Isolated application coordination, disabled recovery and health contracts."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime,UTC,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from threading import Event
from unittest import TestCase
from unittest.mock import patch,MagicMock
from fastapi import HTTPException
from app.core.config import Settings
from app.audit_execution import coordinated_run,automatic_notifications
from app.scheduler_state import slot_file,write_state,read_state
from app.scheduler_health import scheduler_health
from app import scheduler_runtime as workers,process_validator_scheduler as scheduler,process_validator_notifications as notifications
from app.routers import process_validator as api

class SafetyFixTests(TestCase):
 def setUp(self):
  temp=TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
  self.cfg=Settings(_env_file=None,db_host='127.0.0.1',db_name='ecs',scheduler_state_dir=self.root,report_output_dir=self.root/'reports',scheduler_enabled=True,process_validator_scheduler_enabled=True,mail_enabled=False,process_validator_schedule_time='14:00')
  self.at=datetime(2026,12,7,8,30,tzinfo=UTC)
  for name in ['pyodbc.connect','smtplib.SMTP','smtplib.SMTP_SSL']:
   p=patch(name,side_effect=AssertionError('External IO prohibited'));p.start();self.addCleanup(p.stop)
 def test_concurrent_same_audit_conflicts_and_subsequent_run_allowed(self):
  entered=Event();release=Event();calls=[]
  def run():calls.append(1);entered.set();release.wait(2);return {'runId':len(calls)}
  with ThreadPoolExecutor(2) as pool:
   first=pool.submit(coordinated_run,self.cfg,1,None,run);self.assertTrue(entered.wait(1))
   try:
    with self.assertRaises(HTTPException) as conflict:coordinated_run(self.cfg,1,None,run)
    self.assertEqual(conflict.exception.status_code,409)
   finally:release.set()
   first.result()
  coordinated_run(self.cfg,1,None,run);self.assertEqual(len(calls),2)
 def test_same_key_replays_result_new_key_runs_again(self):
  calls=[]
  def run():calls.append(1);return {'runId':len(calls)}
  self.assertEqual(coordinated_run(self.cfg,1,'key',run),coordinated_run(self.cfg,1,'key',run))
  self.assertEqual(coordinated_run(self.cfg,1,'new-key',run)['runId'],2)
 def test_key_scoped_to_audit(self):
  self.assertEqual(coordinated_run(self.cfg,2,'key',lambda:2),2)
  self.assertEqual(coordinated_run(self.cfg,3,'key',lambda:3),3)
 def test_uncertain_request_not_replayed(self):
  def crash():raise OSError('uncertain commit')
  with self.assertRaises(OSError):coordinated_run(self.cfg,1,'crash',crash)
  with self.assertRaises(HTTPException):coordinated_run(self.cfg,1,'crash',lambda:self.fail('replayed'))
 def test_invalid_key_rejected(self):
  for key in ['', 'x'*129,'x\n','é']:
   with self.subTest(key=repr(key)),self.assertRaises(HTTPException):coordinated_run(self.cfg,1,key,lambda:self.fail('executed'))
 def test_disabled_recovery_preserves_pending_without_delivery(self):
  path=slot_file(self.cfg,'process-validator',4,self.at)
  state={'module':'process-validator','job_id':4,'slot':self.at.isoformat(),'phase':'generated','delivery':'pending_or_review_required'};write_state(path,state)
  with patch.object(api,'get_audit_case',return_value={'id':4,'status':False}),patch.object(api,'notification_batch') as batch:
   scheduler._run_audit(self.cfg,4,self.at,now=self.at+timedelta(minutes=2));batch.assert_not_called()
  self.assertEqual(read_state(path),state)
 def test_enabled_recovery_still_delivers_without_generation(self):
  path=slot_file(self.cfg,'process-validator',4,self.at);write_state(path,{'module':'process-validator','job_id':4,'slot':self.at.isoformat(),'phase':'generated'})
  with patch.object(api,'get_audit_case',return_value={'status':True}),patch.object(api,'notification_batch',return_value={'failedAudits':[]}) as batch,patch.object(api,'run_audit_case') as run:
   scheduler._run_audit(self.cfg,4,self.at,now=self.at);batch.assert_called_once();run.assert_not_called()
 def test_automatic_global_batch_blocks_disabled_audit_before_sp(self):
  self.cfg.mail_enabled=True;c=MagicMock();c.execute.return_value.mappings.return_value.all.return_value=[{'AUDIT_ID':1,'MASTER_AUDIT_ID':4,'AUDIT_FLAG':'N'}]
  with automatic_notifications(),patch.object(api,'list_audit_cases',return_value=[{'id':4,'status':False}]),patch.object(notifications,'prepare_rows') as prepare:
   with self.assertRaises(HTTPException):notifications.process_notifications(c,self.cfg,lambda *a:None,send=True)
   prepare.assert_not_called()
 def test_automatic_context_does_not_leak_to_manual_work(self):
  from app.audit_execution import automatic_delivery
  self.assertFalse(automatic_delivery.get())
  with automatic_notifications():self.assertTrue(automatic_delivery.get())
  self.assertFalse(automatic_delivery.get())
 def runtime(self):
  runtime=workers.SchedulerRuntime(1);p=patch.object(workers,'runtime',runtime);p.start();self.addCleanup(p.stop);self.addCleanup(runtime.shutdown)
  runtime.scheduler=SimpleNamespace(running=True,state=1)
  for module in ['retirement','process-validator']:runtime.record(module,0,state='discovery_ok')
  return runtime
 def test_active_process_with_incomplete_metadata_is_not_ready(self):
  self.runtime();path=slot_file(self.cfg,'retirement',5,self.at).with_suffix('.meta');path.parent.mkdir(parents=True);path.write_text('{}')
  result=scheduler_health(self.cfg);self.assertTrue(result['processRunning']);self.assertFalse(result['executionReady']);self.assertEqual(result['status'],'degraded')
 def test_valid_process_and_discovery_ready(self):
  self.runtime();result=scheduler_health(self.cfg);self.assertTrue(result['processRunning']);self.assertTrue(result['executionReady'])
 def test_failed_discovery_not_ready(self):
  runtime=self.runtime();runtime.record('retirement',0,state='discovery_failed');self.assertFalse(scheduler_health(self.cfg)['executionReady'])
 def test_missing_discovery_waits(self):
  runtime=self.runtime();runtime.status.clear();result=scheduler_health(self.cfg);self.assertEqual(result['status'],'starting');self.assertFalse(result['executionReady'])
 def test_stopped_runtime_not_ready(self):
  with patch.object(workers,'runtime',None):self.assertFalse(scheduler_health(self.cfg)['executionReady'])
 def test_master_disabled_is_not_execution_ready(self):
  self.runtime();self.cfg.scheduler_enabled=False;self.assertFalse(scheduler_health(self.cfg)['executionReady'])
 def test_paused_process_not_execution_ready(self):
  runtime=self.runtime();runtime.scheduler.state=2;result=scheduler_health(self.cfg)
  self.assertTrue(result['processRunning']);self.assertFalse(result['executionReady']);self.assertEqual(result['executionReadiness'],'paused')
