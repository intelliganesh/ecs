"""Explicit audit outcomes; SQL/SMTP are isolated in all tests."""
from datetime import datetime,UTC
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from fastapi import HTTPException
from app.audit_execution import (coordinated_run,mark_audit_stage,AuditRunRejected,
 AuditRunInProgress,AuditRunFailed,AuditRunOutcomeUncertain)
from app.scheduler_state import slot_file,read_state,write_state,claimable_slot,pending_slots,file_lock
from app import process_validator_scheduler as scheduler,scheduler_runtime as workers
from app.scheduler_health import scheduler_health
from app.core.config import Settings
from app.routers import process_validator as api

class AuditOutcomeTests(TestCase):
 def setUp(self):
  tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
  self.cfg=Settings(_env_file=None,db_host='127.0.0.1',db_name='ecs',scheduler_state_dir=self.root,report_output_dir=self.root/'reports',scheduler_enabled=True,scheduler_timezone='Asia/Kolkata',retirement_scheduler_enabled=False,process_validator_scheduler_enabled=True,mail_enabled=False,process_validator_schedule_time='14:00')
  self.slot=datetime(2070,1,6,8,30,tzinfo=UTC)
  self.row={'id':1,'status':True,'frequency':'D'}
  for target in ['pyodbc.connect','smtplib.SMTP','smtplib.SMTP_SSL']:
   p=patch(target,side_effect=AssertionError('External IO prohibited'));p.start();self.addCleanup(p.stop)
 def invoke(self,error=None,result=None):
  with patch.object(api,'get_audit_case',return_value=self.row),patch.object(api,'run_audit_case',side_effect=error,return_value=result) as run:
   scheduler._run_audit(self.cfg,1,self.slot,now=self.slot)
  return read_state(slot_file(self.cfg,'process-validator',1,self.slot)),run
 def test_overlap_is_rejected_not_complete_or_uncertain(self):
  state,_=self.invoke(AuditRunInProgress(409,'already running'))
  self.assertEqual((state['phase'],state['execution_status'],state['delivery']),('rejected','already_in_progress','not_attempted'))
  self.assertFalse(state['automatic_retry']);self.assertNotIn('runId',state)
 def test_other_prestart_rejection_distinct(self):
  state,_=self.invoke(AuditRunRejected(422,'invalid rule before processing'))
  self.assertEqual(state['phase'],'rejected');self.assertEqual(state['execution_status'],'rejected_before_start')
 def test_failed_execution_distinct(self):
  state,_=self.invoke(AuditRunFailed(503,'SELECT failed before INSERT'))
  self.assertEqual((state['phase'],state['execution_status']),('failed','failed'))
 def test_unknown_http409_not_treated_as_lock_conflict(self):
  with self.assertRaises(HTTPException):self.invoke(HTTPException(409,'unknown origin'))
  state=read_state(slot_file(self.cfg,'process-validator',1,self.slot));self.assertEqual(state['execution_status'],'uncertain')
 def test_uncertain_prior_request_remains_review(self):
  with self.assertRaises(AuditRunOutcomeUncertain):self.invoke(AuditRunOutcomeUncertain(409,'prior request uncertain'))
  self.assertEqual(read_state(slot_file(self.cfg,'process-validator',1,self.slot))['phase'],'review_required')
 def test_success_requires_real_result(self):
  state,_=self.invoke(result={'runId':7,'notificationBatch':None,'notificationError':None})
  self.assertEqual((state['phase'],state['execution_status'],state['runId']),('complete','succeeded',7))
 def test_rejected_and_failed_slots_never_replay(self):
  for phase in ['rejected','failed']:
   path=slot_file(self.cfg,'process-validator',1,self.slot);write_state(path,{'phase':phase,'module':'process-validator','job_id':1,'slot':self.slot.isoformat(),'execution_status':'already_in_progress' if phase=='rejected' else 'failed'})
   self.assertFalse(claimable_slot(self.cfg,'process-validator',1,self.slot));self.assertEqual(pending_slots(self.cfg,'process-validator',1),[])
   with patch.object(api,'run_audit_case') as run,patch.object(api,'notification_batch') as mail:
    scheduler._run_audit(self.cfg,1,self.slot,now=self.slot);run.assert_not_called();mail.assert_not_called()
 def test_generating_journal_reports_in_progress_then_interruption_uncertain(self):
  path=slot_file(self.cfg,'process-validator',1,self.slot)
  write_state(path,{'phase':'generating','execution_status':'in_progress','module':'process-validator','job_id':1,'slot':self.slot.isoformat()})
  self.assertEqual(read_state(path.with_suffix('.meta'))['executionStatus'],'in_progress')
  scheduler._run_audit(self.cfg,1,self.slot,now=self.slot)
  self.assertEqual(read_state(path)['execution_status'],'uncertain')
 def test_snapshot_stage_controls_known_failure_and_request_replay(self):
  for stage,expected in [('preparing',AuditRunRejected),('processing',AuditRunFailed)]:
   key=stage;calls=[]
   def execute():calls.append(1);mark_audit_stage(stage);raise HTTPException(422,'controlled failure')
   with self.assertRaises(expected):coordinated_run(self.cfg,1,key,execute)
   with self.assertRaises(expected):coordinated_run(self.cfg,1,key,execute)
   self.assertEqual(len(calls),1)
 def test_write_or_commit_failure_remains_uncertain_not_retried(self):
  for stage in ['snapshot_write','saved']:
   def execute():mark_audit_stage(stage);raise OSError('unknown acknowledgement')
   with self.assertRaises(OSError):coordinated_run(self.cfg,1,stage,execute)
   with self.assertRaises(AuditRunOutcomeUncertain):coordinated_run(self.cfg,1,stage,lambda:self.fail('replayed'))
 def test_later_deliberate_manual_run_preserved(self):
  def rejected():mark_audit_stage('preparing');raise HTTPException(422,'invalid input')
  with self.assertRaises(AuditRunRejected):coordinated_run(self.cfg,1,'old',rejected)
  self.assertEqual(coordinated_run(self.cfg,1,'new',lambda:{'runId':8}),{'runId':8})
 def test_rejected_metadata_is_visible_without_false_review_health(self):
  self.invoke(AuditRunInProgress(409,'already running'))
  runtime=workers.SchedulerRuntime(1);runtime.scheduler=SimpleNamespace(running=True,state=1);runtime.record('process-validator',0,state='discovery_ok')
  try:
   with patch.object(workers,'runtime',runtime):health=scheduler_health(self.cfg)
   self.assertTrue(health['executionReady']);self.assertEqual(health['executions'][0]['executionStatus'],'already_in_progress')
  finally:runtime.shutdown()
