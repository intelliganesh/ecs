"""Controlled clocks/files/processes/SMTP only; no real SQL or SMTP allowed."""
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from itertools import product
import json
import multiprocessing
from pathlib import Path
import smtplib
from tempfile import TemporaryDirectory
from threading import Event, Thread
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

from app.core.config import Settings
from app import report_scheduler as retirement, payroll_scheduler as payroll, scheduler_runtime as workers
from app import process_validator_scheduler as audits
from app import scheduled_mail, report_mail
from app.scheduler_calendar import builder_slot, next_builder_slot, audit_slot, next_audit_slot
from app.scheduler_state import file_lock, read_state, write_state, state_root, slot_file, execute_report_slot, pending_slots
from app.scheduler_runtime import SchedulerRuntime, database_timeout
from app.scheduler_health import scheduler_health
from app.retirement_results import ReportFile
from app.routers import process_validator as api
from app.audit_delivery_state import AuditDelivery

SLOT = datetime(2026,12,7,8,30,tzinfo=UTC)
ZONE = ZoneInfo('Asia/Kolkata')

def config(root, **extra):
    values=dict(report_output_dir=Path(root)/'reports',scheduler_state_dir=Path(root)/'state',
                scheduler_enabled=True,process_validator_scheduler_enabled=True,scheduler_timezone='Asia/Kolkata',mail_enabled=False,db_host='127.0.0.1',db_name='ecs',
                process_validator_biweekly_anchor='2026-12-07',process_validator_schedule_time='14:00')
    values.update(extra)
    return Settings(_env_file=None,**values)

def test_job():
    return SimpleNamespace(id=1,subscriptions=SimpleNamespace(rows=[SimpleNamespace(companyId=None,client='1',email='one@example.invalid')],mergeFiles=False))

def report(name='client.csv'):
    return ReportFile(name,[],'Name\r\nFictional\r\n',frozenset({'1'}))

def subprocess_slot(root, ready, release):
    # Spawned process uses only filesystem coordination and fictional report data.
    cfg=config(root)
    output=Path(root)/'output'
    ready.put(True)
    release.wait(3)
    def generate():
        import time
        output.mkdir(exist_ok=True)
        with (Path(root)/'generations').open('a') as f:f.write('generated\n')
        time.sleep(.1)
        (output/'client.csv').write_text('fictional')
        return test_job(),[report()]
    execute_report_slot(cfg,'retirement',1,SLOT,output,generate)

def subprocess_interrupted(root, started):
    import time
    cfg=config(root);output=Path(root)/'interrupted-output'
    def generate():
        output.mkdir(exist_ok=True);(output/'partial.csv').write_text('Fictional partial report')
        started.set();time.sleep(20)
        return test_job(),[report()]
    execute_report_slot(cfg,'retirement',77,SLOT,output,generate)


class HardeningTests(TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.cfg=config(self.root)
        for target in ['pyodbc.connect','smtplib.SMTP','smtplib.SMTP_SSL']:
            item=patch(target,side_effect=AssertionError('Real external IO prohibited'))
            item.start();self.addCleanup(item.stop)
        self.addCleanup(self.stop_runtime)
    def stop_runtime(self):
        if workers.runtime is not None:workers.runtime.shutdown();workers.runtime=None
    def enabled_mail(self):
        return config(self.root,mail_enabled=True,mail_username='sender@example.invalid',mail_password='fictional',mail_from_address='sender@example.invalid')
    def generator(self,output,counter):
        def generate():
            counter.append(1);output.mkdir(parents=True,exist_ok=True)
            (output/'client.csv').write_text('Name\r\nFictional\r\n')
            return test_job(),[report()]
        return generate

    def test_all_eight_module_combinations_real_apscheduler_isolated_callbacks(self):
        for flags in product([False,True],repeat=3):
            with self.subTest(flags=flags):
                cfg=config(self.root,retirement_scheduler_enabled=flags[0],payroll_scheduler_enabled=flags[1],process_validator_scheduler_enabled=flags[2])
                events={name:Event() for name in ['retirement','payroll','audit']}
                with patch.object(retirement,'run_due_reports',side_effect=lambda *a:events['retirement'].set()),patch.object(payroll,'run_due_payroll_reports',side_effect=lambda *a:events['payroll'].set()),patch.object(audits,'run_due_audits',side_effect=lambda *a:events['audit'].set()):
                    scheduler=retirement.start_scheduler(cfg)
                    try:
                        self.assertEqual(len(scheduler.get_jobs()),sum(flags))
                        for flag,name in zip(flags,events):
                            if flag:self.assertTrue(events[name].wait(2))
                            else:self.assertFalse(events[name].is_set())
                    finally:scheduler.shutdown()
        self.cfg.scheduler_enabled=False
        self.assertIsNone(retirement.start_scheduler(self.cfg))

    def test_all_builder_frequencies_and_correct_next_execution(self):
        now=SLOT.astimezone(ZONE)
        schedule={'startDateTime':datetime(2026,12,7,14),'ScheduleWeek':1,'MonthlyDate':'','schedule_hr':'2','schedule_min':'00','schedules_session':'PM'}
        for freq in ['D','W','B','M','MD']:
            with self.subTest(freq=freq):
                row={**schedule,'ScheduleType':freq}
                self.assertEqual(builder_slot(row,now),SLOT)
                self.assertGreater(next_builder_slot(row,now),SLOT)
        row={**schedule,'ScheduleType':'M','MonthlyDate':'31'}
        self.assertEqual(next_builder_slot(row,datetime(2027,2,1,tzinfo=ZONE)).astimezone(ZONE).day,28)
        row['startDateTime']=datetime(2030,1,1)
        self.assertEqual(next_builder_slot(row,now).year,2030)

    def test_all_six_audit_frequencies_times_anchor_and_next(self):
        for flag,day in [('D',datetime(2026,12,7,14,tzinfo=ZONE)),('W',datetime(2026,12,7,14,tzinfo=ZONE)),('B',datetime(2026,12,7,14,tzinfo=ZONE)),('M',datetime(2027,1,1,14,tzinfo=ZONE)),('Q',datetime(2027,4,1,14,tzinfo=ZONE)),('A',datetime(2027,1,1,14,tzinfo=ZONE))]:
            with self.subTest(flag=flag):
                self.assertEqual(audit_slot(flag,day,self.cfg),day.astimezone(UTC))
                self.assertGreater(next_audit_slot(flag,day,self.cfg),day)
        self.assertIsNone(audit_slot('B',datetime(2026,12,14,14,tzinfo=ZONE),self.cfg))
        self.cfg.process_validator_biweekly_anchor=None
        with self.assertRaises(ValueError):audit_slot('B',SLOT,self.cfg)
        self.cfg.process_validator_schedule_time=None
        with self.assertRaises(ValueError):audit_slot('W',SLOT,self.cfg)
        self.assertIsNotNone(audit_slot('D',SLOT.astimezone(ZONE),self.cfg))
        self.cfg.process_validator_schedule_time='invalid'
        with self.assertRaises(ValueError):audit_slot('D',SLOT,self.cfg)

    def test_existing_five_minute_recovery_window_preserved(self):
        now=SLOT.astimezone(ZONE)
        row={'startDateTime':datetime(2026,12,7,14),'ScheduleType':'D'}
        self.assertIsNotNone(builder_slot(row,now+timedelta(minutes=4,seconds=59)))
        self.assertIsNone(builder_slot(row,now+timedelta(minutes=5)))
        self.assertIsNone(builder_slot(row,now-timedelta(seconds=1)))
        row['startDateTime']=None;self.assertIsNone(builder_slot(row,now))

    def test_timezone_dst_gap_skipped(self):
        zone=ZoneInfo('America/New_York')
        row={'startDateTime':datetime(2026,1,1,2,30),'ScheduleType':'D'}
        self.assertIsNone(builder_slot(row,datetime(2026,3,8,3,31,tzinfo=zone)))

    def test_slow_job_does_not_block_other_jobs_or_modules_and_queue_bounded(self):
        runtime=SchedulerRuntime(workers=2);self.addCleanup(runtime.shutdown)
        release=Event();started=Event();others=[Event() for _ in range(3)]
        def slow():started.set();release.wait(3)
        self.assertTrue(runtime.submit('retirement',1,slow));self.assertTrue(started.wait(1))
        self.assertFalse(runtime.submit('retirement',1,slow))
        for module,event in zip(['retirement','payroll','process-validator'],others):
            self.assertTrue(runtime.submit(module,2,event.set))
        for event in others:self.assertTrue(event.wait(1))
        release.set()
        runtime.shutdown()
        self.assertFalse(runtime.submit('retirement',3,lambda:None))

    def test_backpressure_rejects_unbounded_queued_work(self):
        runtime=SchedulerRuntime(workers=1);release=Event();self.addCleanup(release.set);self.addCleanup(runtime.shutdown)
        self.assertTrue(runtime.submit('retirement',1,lambda:release.wait(2)))
        self.assertTrue(runtime.submit('retirement',2,lambda:release.wait(2)))
        self.assertFalse(runtime.submit('retirement',3,lambda:None));release.set()

    def test_worker_error_does_not_stop_other_modules(self):
        runtime=SchedulerRuntime(1);self.addCleanup(runtime.shutdown);done=Event()
        def fail():raise RuntimeError('simulated DB failure')
        with self.assertLogs('app.scheduler_runtime',level='ERROR'):
            runtime.submit('retirement',1,fail)
            runtime.submit('payroll',1,done.set)
            self.assertTrue(done.wait(1));runtime.shutdown()
        self.assertEqual(runtime.snapshot()['jobs']['retirement:1']['state'],'failed')

    def test_duplicate_slot_across_two_real_processes(self):
        ctx=multiprocessing.get_context('spawn');ready=ctx.Queue();release=ctx.Event()
        processes=[ctx.Process(target=subprocess_slot,args=(str(self.root),ready,release)) for _ in range(2)]
        for process in processes:process.start()
        for _ in processes:self.assertTrue(ready.get(timeout=5))
        release.set()
        for process in processes:
            process.join(6)
            if process.is_alive():process.terminate();process.join()
            self.assertEqual(process.exitcode,0)
        self.assertEqual((self.root/'generations').read_text().splitlines(),['generated'])

    def test_cross_process_advisory_lock_blocks_duplicate_owner(self):
        path=self.root/'owner.lock'
        with file_lock(path) as first:
            self.assertTrue(first)
            with file_lock(path) as second:self.assertFalse(second)
        with file_lock(path) as third:self.assertTrue(third)

    def test_restart_reuses_generated_payload_without_regeneration(self):
        cfg=self.enabled_mail();output=self.root/'output';counter=[]
        with patch.object(report_mail,'open_smtp') as smtp:
            smtp.side_effect=OSError('connect unavailable')
            execute_report_slot(cfg,'retirement',1,SLOT,output,self.generator(output,counter))
        path=slot_file(cfg,'retirement',1,SLOT);state=read_state(path)
        self.assertEqual(state['phase'],'generated');self.assertEqual(counter,[1])
        for item in state['delivery']['recipients']:item['next_attempt']=(datetime.now(UTC)-timedelta(seconds=1)).isoformat()
        write_state(path,state)
        with patch.object(report_mail,'open_smtp') as smtp:
            smtp.return_value.__enter__.return_value.send_message.return_value={}
            execute_report_slot(cfg,'retirement',1,SLOT,output,lambda:self.fail('Must not regenerate'))
            self.assertEqual(smtp.return_value.__enter__.return_value.send_message.call_count,1)
        self.assertEqual(read_state(path)['phase'],'complete')
        execute_report_slot(cfg,'retirement',1,SLOT,output,lambda:self.fail('Duplicate generation'))

    def test_all_acknowledged_recipients_are_not_resent(self):
        cfg=self.enabled_mail();state={'module':'payroll','job_id':1,'delivery':scheduled_mail.prepare_delivery(cfg,test_job(),[report()])}
        save=MagicMock()
        with patch.object(report_mail,'open_smtp') as smtp:
            smtp.return_value.__enter__.return_value.send_message.return_value={}
            scheduled_mail.deliver(cfg,state,save)
            scheduled_mail.deliver(cfg,state,save)
            smtp.return_value.__enter__.return_value.send_message.assert_called_once()
        self.assertEqual(state['delivery']['status'],'accepted')

    def test_partial_recipients_retry_only_rejected_and_max_attempts(self):
        cfg=self.enabled_mail();state={'module':'payroll','job_id':1,'delivery':scheduled_mail.prepare_delivery(cfg,test_job(),[report()])}
        state['delivery']['recipients'].append({**state['delivery']['recipients'][0],'address':'two@example.invalid','files':[]})
        clock=SLOT
        with patch.object(report_mail,'open_smtp') as smtp:
            client=smtp.return_value.__enter__.return_value
            client.send_message.side_effect=[{},smtplib.SMTPDataError(554,b'rejected')]
            scheduled_mail.deliver(cfg,state,lambda:None,now=clock)
            self.assertEqual(state['delivery']['recipients'][0]['status'],'accepted')
            self.assertEqual(state['delivery']['status'],'pending')
            client.send_message.side_effect=smtplib.SMTPDataError(554,b'rejected')
            for minutes in [2,6,20]:scheduled_mail.deliver(cfg,state,lambda:None,now=clock+timedelta(minutes=minutes))
            self.assertEqual(client.send_message.call_count,4) # first recipient once, other max three
            self.assertEqual(state['delivery']['status'],'review_required')

    def test_timeout_and_restart_sending_state_require_review(self):
        cfg=self.enabled_mail();state={'module':'retirement','job_id':1,'delivery':scheduled_mail.prepare_delivery(cfg,test_job(),[report()])}
        with patch.object(report_mail,'open_smtp') as smtp:
            smtp.return_value.__enter__.return_value.send_message.side_effect=TimeoutError('uncertain acceptance')
            scheduled_mail.deliver(cfg,state,lambda:None)
            scheduled_mail.deliver(cfg,state,lambda:None)
            smtp.return_value.__enter__.return_value.send_message.assert_called_once()
        self.assertEqual(state['delivery']['status'],'review_required')
        state['delivery']['recipients'][0]['status']='sending';state['delivery']['status']='pending'
        with patch.object(report_mail,'open_smtp') as smtp:
            scheduled_mail.deliver(cfg,state,lambda:None);smtp.assert_not_called()

    def test_disabled_mail_never_opens_smtp(self):
        state={'module':'payroll','job_id':1,'delivery':scheduled_mail.prepare_delivery(self.cfg,test_job(),[report()])}
        with patch.object(report_mail,'open_smtp') as smtp:
            scheduled_mail.deliver(self.cfg,state,lambda:None);smtp.assert_not_called()
        self.assertEqual(state['delivery']['status'],'disabled')

    def test_interrupted_generation_and_legacy_partial_files_never_complete(self):
        path=slot_file(self.cfg,'retirement',1,SLOT)
        write_state(path,{'phase':'generating','slot':SLOT.isoformat()})
        execute_report_slot(self.cfg,'retirement',1,SLOT,self.root/'output',lambda:self.fail('uncertain generation replayed'))
        self.assertEqual(read_state(path)['phase'],'review_required')
        output=self.root/'legacy';output.mkdir();(output/'one.csv').write_text('partial')
        execute_report_slot(self.cfg,'retirement',2,SLOT,output,lambda:self.fail('legacy output overwritten'))
        self.assertEqual(read_state(slot_file(self.cfg,'retirement',2,SLOT))['phase'],'review_required')

    def test_corrupt_output_prevents_delivery_and_reports_degraded_health(self):
        cfg=self.enabled_mail();output=self.root/'output'
        with patch.object(report_mail,'open_smtp',side_effect=OSError('offline')):
            execute_report_slot(cfg,'payroll',1,SLOT,output,self.generator(output,[]))
        (output/'client.csv').write_text('corrupt')
        with patch.object(report_mail,'open_smtp') as smtp:
            execute_report_slot(cfg,'payroll',1,SLOT,output,lambda:self.fail('regeneration'))
            smtp.assert_not_called()
        self.assertEqual(scheduler_health(cfg)['status'],'degraded')

    def test_database_timeout_and_restore_on_error(self):
        connection=MagicMock();driver=connection.connection.driver_connection;driver.timeout=7
        with self.assertRaises(TimeoutError):
            with database_timeout(connection,30):
                self.assertEqual(driver.timeout,30);raise TimeoutError('DB timeout')
        self.assertEqual(driver.timeout,7)

    def test_audit_enabled_disabled_and_no_reexecution_after_restart(self):
        self.cfg.process_validator_scheduler_enabled=True
        row={'id':9,'status':True,'frequency':'D'}
        result={'runId':123,'notificationBatch':None,'notificationError':None}
        with patch.object(api,'get_audit_case',return_value=row),patch.object(api,'run_audit_case',return_value=result) as run:
            audits._run_audit(self.cfg,9,SLOT,now=SLOT)
            audits._run_audit(self.cfg,9,SLOT,now=SLOT)
            run.assert_called_once()
        path=slot_file(self.cfg,'process-validator',10,SLOT)
        row['status']=False
        with patch.object(api,'get_audit_case',return_value=row),patch.object(api,'run_audit_case') as run:
            audits._run_audit(self.cfg,10,SLOT,now=SLOT);run.assert_not_called()
        self.assertFalse(path.exists())

    def test_audit_retry_notification_without_new_snapshot(self):
        cfg=self.enabled_mail();row={'id':9,'status':True,'frequency':'D'}
        result={'runId':123,'notificationError':'SMTP login failed','notificationBatch':None}
        with patch.object(api,'get_audit_case',return_value=row),patch.object(api,'run_audit_case',return_value=result) as run:
            audits._run_audit(cfg,9,SLOT,now=SLOT)
            with patch.object(api,'notification_batch',return_value={'failedAudits':[]}) as retry:
                audits._run_audit(cfg,9,SLOT,now=SLOT+timedelta(minutes=2))
                retry.assert_called_once();run.assert_called_once()
        self.assertEqual(read_state(slot_file(cfg,'process-validator',9,SLOT))['phase'],'complete')

    def test_audit_journal_order_independent_and_new_pending_groups_blocked(self):
        cfg=self.enabled_mail();before={1:(9,'N')}
        notices=[{'auditId':9,'to':['to@example.invalid'],'cc':[],'subject':str(i),'body':'Fictional'} for i in range(2)]
        journal=AuditDelivery(cfg,before,notices);journal.set(0,'sending');journal.set(0,'accepted')
        recovered=AuditDelivery(cfg,before,list(reversed(notices)))
        self.assertEqual(recovered.status(1),'accepted');self.assertEqual(recovered.status(0),'pending')
        recovered.set(0,'sending')
        interrupted=AuditDelivery(cfg,before,list(reversed(notices)))
        self.assertEqual(interrupted.status(0),'uncertain')
        changed=AuditDelivery(cfg,{1:(9,'N'),2:(9,'N')},notices)
        self.assertEqual(changed.status(0),'uncertain')
        processed=AuditDelivery(cfg,{1:(9,'Y'),2:(9,'N')},notices)
        self.assertEqual(processed.status(0),'pending')

    def test_existing_process_validator_database_restrictions_preserved(self):
        cfg=config(self.root,db_host='remote.example.invalid',db_name='Syd_Testing')
        engine=MagicMock();engine.url=SimpleNamespace(host=cfg.db_host,database=cfg.db_name,port=cfg.db_port)
        with patch.object(api,'engine',engine),patch.object(api,'get_settings',return_value=cfg):
            from fastapi import HTTPException
            with self.assertRaises(HTTPException) as caught:
                with api._connection(write=True):pass
            self.assertEqual(caught.exception.status_code,403);engine.begin.assert_not_called()

    def test_both_builder_adapters_execute_scheduled_contract_and_manifest(self):
        cfg=config(self.root,payroll_scheduler_enabled=True)
        job=test_job();job.general=SimpleNamespace(enable=True,reportSource='csv')
        saved={'startDateTime':datetime(2026,12,7,14),'ScheduleType':'D'}
        for module,adapter,owner,reader,attempt in [
            ('retirement',retirement,retirement,'_read_full_job','_attempt_report_run'),
            ('payroll',payroll,payroll.payroll,'_read_job','_attempt_run')]:
            with self.subTest(module=module):
                with patch.object(owner,'engine') as engine,patch.object(owner,reader,return_value=job),patch.object(owner,attempt) as generate,patch.object(adapter,'datetime',wraps=datetime) as clock:
                    clock.now.return_value=SLOT.astimezone(ZONE)
                    connection=engine.begin.return_value.__enter__.return_value
                    locked=MagicMock();locked.scalar_one_or_none.return_value=1
                    schedule=MagicMock();schedule.mappings.return_value.first.return_value=saved
                    connection.execute.side_effect=[locked,schedule]
                    def generate_output(*args,**kwargs):
                        self.assertTrue(kwargs['scheduled'])
                        output=kwargs['output'] if 'output' in kwargs else args[3]
                        output.mkdir(parents=True,exist_ok=True);(output/'client.csv').write_text('Fictional')
                        return SimpleNamespace(rowCount=1),[report()]
                    generate.side_effect=generate_output
                    adapter._run_scheduled_job(cfg,1,SLOT,SLOT)
                    adapter._run_scheduled_job(cfg,1,SLOT,SLOT)
                    generate.assert_called_once()
                self.assertEqual(read_state(slot_file(cfg,module,1,SLOT))['phase'],'complete')

    def test_combined_three_module_workers_generate_real_local_fixtures(self):
        runtime=SchedulerRuntime(2);self.addCleanup(runtime.shutdown)
        done=[Event() for _ in range(3)]
        row={'id':9,'status':True,'frequency':'D'}
        with patch.object(api,'get_audit_case',return_value=row),patch.object(api,'run_audit_case',return_value={'runId':3,'notificationBatch':None,'notificationError':None}):
            def build(module,index):
                output=self.root/module
                execute_report_slot(self.cfg,module,index,SLOT,output,self.generator(output,[]));done[index-1].set()
            def audit():
                audits._run_audit(self.cfg,9,SLOT,now=SLOT);done[2].set()
            runtime.submit('retirement',1,build,'retirement',1)
            runtime.submit('payroll',2,build,'payroll',2)
            runtime.submit('process-validator',9,audit)
            for event in done:self.assertTrue(event.wait(2))
        for module,id in [('retirement',1),('payroll',2),('process-validator',9)]:
            self.assertEqual(read_state(slot_file(self.cfg,module,id,SLOT))['phase'],'complete')

    def test_payroll_manual_overlap_does_not_start_scheduled_work(self):
        cfg=config(self.root,payroll_scheduler_enabled=True)
        payroll.payroll._running.add(98765)
        try:
            with patch.object(payroll.payroll,'engine') as engine:
                payroll._run_scheduled_job(cfg,98765,SLOT,SLOT)
                engine.begin.assert_not_called()
        finally:payroll.payroll._running.discard(98765)

    def test_disabled_job_blocks_recovery_delivery(self):
        cfg=self.enabled_mail();output=self.root/'output'
        with patch.object(report_mail,'open_smtp',side_effect=OSError('offline')):
            execute_report_slot(cfg,'payroll',1,SLOT,output,self.generator(output,[]))
        with patch.object(report_mail,'open_smtp') as smtp:
            execute_report_slot(cfg,'payroll',1,SLOT,output,lambda:self.fail('regeneration'),eligible=lambda:False)
            smtp.assert_not_called()

    def test_before_execution_db_failure_can_retry_but_ambiguous_failure_cannot(self):
        from app.scheduler_state import GenerationNotStarted
        output=self.root/'output';path=slot_file(self.cfg,'retirement',1,SLOT)
        def offline():raise GenerationNotStarted('Connection failed before SP')
        with self.assertLogs('app.scheduler_state',level='ERROR'):
            execute_report_slot(self.cfg,'retirement',1,SLOT,output,offline)
        state=read_state(path);self.assertEqual(state['phase'],'retry_generation')
        state['next_attempt']=(datetime.now(UTC)-timedelta(seconds=1)).isoformat();write_state(path,state)
        execute_report_slot(self.cfg,'retirement',1,SLOT,output,self.generator(output,[]))
        self.assertEqual(read_state(path)['phase'],'complete')
        def uncertain():raise RuntimeError('DB commit connection lost')
        execute_report_slot(self.cfg,'payroll',2,SLOT,self.root/'uncertain',uncertain)
        self.assertEqual(read_state(slot_file(self.cfg,'payroll',2,SLOT))['phase'],'review_required')

    def test_real_audit_batch_retry_skips_accepted_messages_and_acknowledges(self):
        from app import process_validator_notifications as n
        cfg=self.enabled_mail();connection=MagicMock();mark=MagicMock()
        before=[{'AUDIT_ID':1,'MASTER_AUDIT_ID':9,'AUDIT_FLAG':'N'}]
        def rows():
            return before if 'TABLOCKX' in str(connection.execute.call_args.args[0]) else [{'NOTIFY_TO_MAIL':'to@example.invalid','NOTIFY_CC_MAIL':''}]
        connection.execute.return_value.mappings.return_value.all.side_effect=rows
        notices=[{'MASTER_AUDIT_ID':9,'EMAIL_HEADER':str(i),'EMAIL_BODY':'Fictional','NOTIFY_TO_MAIL':'to@example.invalid','NOTIFY_CC_MAIL':''} for i in range(2)]
        with patch.object(n,'prepare_rows',return_value=notices),patch.object(n,'_flags',return_value={1:(9,'N')}),patch.object(n,'open_smtp') as smtp,patch.object(n,'login_smtp'):
            client=smtp.return_value.__enter__.return_value
            client.send_message.side_effect=[{},smtplib.SMTPDataError(554,b'rejected')]
            first=n.process_notifications(connection,cfg,mark,send=True)
            self.assertEqual(first['failedAudits'],[9]);mark.assert_not_called()
            client.send_message.side_effect=[{}]
            second=n.process_notifications(connection,cfg,mark,send=True)
            self.assertEqual(second['accepted'],1);self.assertEqual(second['processedAudits'],[9])
            self.assertEqual(client.send_message.call_count,3)
            mark.assert_called_once_with(connection,9)
            mark.reset_mock();smtp.reset_mock();smtp.side_effect=OSError('Must not open SMTP for accepted messages')
            # Simulate SQL acknowledgement lost after SMTP acceptance: all N still present.
            recovered=n.process_notifications(connection,cfg,mark,send=True)
            self.assertEqual(recovered['processedAudits'],[9]);smtp.assert_not_called()

    def test_missing_anchor_blocks_only_that_audit_and_keeps_next_execution_visible(self):
        cfg=config(self.root,process_validator_scheduler_enabled=True,process_validator_biweekly_anchor=None)
        workers.runtime=SchedulerRuntime(1)
        rows=[{'id':1,'status':True,'frequency':'B'},{'id':2,'status':True,'frequency':'D'},{'id':3,'status':False,'frequency':'D'}]
        with patch.object(api,'list_audit_cases',return_value=rows),patch.object(audits,'datetime',wraps=datetime) as clock,patch.object(workers,'dispatch') as dispatch:
            clock.now.return_value=SLOT.astimezone(ZONE)
            audits.run_due_audits(cfg,ZONE)
            self.assertEqual(dispatch.call_count,1)
        status=workers.runtime.snapshot()['jobs']
        self.assertEqual(status['process-validator:1']['state'],'blocked_configuration_or_database')
        self.assertIsNotNone(status['process-validator:2']['nextExecution'])

    def test_audit_notification_corrupt_journal_keeps_manual_run_result(self):
        from contextlib import contextmanager
        cfg=self.enabled_mail();connection=MagicMock()
        @contextmanager
        def local(**kwargs):yield connection
        with patch.object(api,'_connection',local),patch.object(api,'get_settings',return_value=cfg),patch.object(api,'_details',return_value={'id':9}),patch.object(api,'run_snapshot',return_value={'runId':91}),patch.object(api,'process_notifications',side_effect=ValueError('Corrupt private journal')):
            result=api.run_audit_case(9)
        self.assertEqual(result['runId'],91)
        self.assertIn('operator review',result['notificationError']);self.assertFalse(result['mailSent'])

    def test_discovery_gap_is_logged_without_unapproved_backfill(self):
        from app.scheduler_state import note_scan
        note_scan(self.cfg,'retirement',SLOT)
        with self.assertLogs('app.scheduler_state',level='WARNING') as logs:
            note_scan(self.cfg,'retirement',SLOT+timedelta(minutes=10))
        self.assertIn('expired slots require review',logs.output[0])

    def test_scheduler_configuration_validation_and_disabled_worker_flags(self):
        from pydantic import ValidationError
        for key,value in [('scheduler_timezone','Invalid/Zone'),('process_validator_schedule_time','25:99'),('process_validator_biweekly_anchor','2026-12-08')]:
            with self.subTest(key=key),self.assertRaises(ValidationError):config(self.root,**{key:value})
        cfg=config(self.root,process_validator_biweekly_anchor='')
        self.assertIsNone(cfg.process_validator_biweekly_anchor)
        cfg.scheduler_enabled=False
        with patch.object(api,'get_audit_case') as read:
            audits._run_audit(cfg,9,SLOT,now=SLOT);read.assert_not_called()
        with patch.object(retirement,'engine') as engine:
            retirement._run_scheduled_job(cfg,1,SLOT,SLOT);engine.begin.assert_not_called()

    def test_committed_slot_does_not_consume_dispatch_queue_again(self):
        from app.scheduler_state import claimable_slot
        write_state(slot_file(self.cfg,'retirement',1,SLOT),{'phase':'complete'})
        self.assertFalse(claimable_slot(self.cfg,'retirement',1,SLOT))
        self.assertTrue(claimable_slot(self.cfg,'retirement',2,SLOT))

    def test_audit_uncertain_message_is_not_sent_again_on_retry(self):
        from app import process_validator_notifications as n
        cfg=self.enabled_mail();connection=MagicMock();mark=MagicMock()
        def rows():
            return [{'AUDIT_ID':1,'MASTER_AUDIT_ID':9,'AUDIT_FLAG':'N'}] if 'TABLOCKX' in str(connection.execute.call_args.args[0]) else [{'NOTIFY_TO_MAIL':'to@example.invalid','NOTIFY_CC_MAIL':''}]
        connection.execute.return_value.mappings.return_value.all.side_effect=rows
        notice={'MASTER_AUDIT_ID':9,'EMAIL_HEADER':'Fictional','EMAIL_BODY':'Demo','NOTIFY_TO_MAIL':'to@example.invalid','NOTIFY_CC_MAIL':''}
        with patch.object(n,'prepare_rows',return_value=[notice]),patch.object(n,'_flags',return_value={1:(9,'N')}),patch.object(n,'open_smtp') as smtp,patch.object(n,'login_smtp'):
            smtp.return_value.__enter__.return_value.send_message.side_effect=TimeoutError('Uncertain SMTP')
            self.assertEqual(n.process_notifications(connection,cfg,mark,send=True)['failedAudits'],[9])
            smtp.reset_mock()
            self.assertEqual(n.process_notifications(connection,cfg,mark,send=True)['failedAudits'],[9])
            smtp.assert_not_called();mark.assert_not_called()

    def test_connection_aliases_share_coordination_namespace(self):
        self.assertEqual(state_root(config(self.root,db_host='localhost')),state_root(config(self.root,db_host='127.0.0.1')))
        self.assertEqual(state_root(config(self.root,db_host='::1')),state_root(config(self.root,db_host='127.0.0.1')))
        a=config(self.root,db_host='server-name',scheduler_coordination_key='approved-database')
        b=config(self.root,db_host='192.0.2.1',scheduler_coordination_key='approved-database')
        self.assertEqual(state_root(a),state_root(b))

    def test_lightweight_status_exposes_generation_and_delivery_separately(self):
        from app.scheduler_state import latest_job_status
        path=slot_file(self.cfg,'retirement',1,SLOT)
        write_state(path,{'module':'retirement','job_id':1,'slot':SLOT.isoformat(),'phase':'generated','delivery':{'status':'pending','recipients':[]}})
        metadata=latest_job_status(self.cfg,'retirement',1)
        self.assertEqual(metadata['generation'],'generated');self.assertEqual(metadata['delivery'],'pending')
        self.assertNotIn('recipients',metadata)
        with patch.object(retirement,'_read_full_job'):
            from app.routers import retirement_builder as rb
            with patch.object(rb,'get_settings',return_value=self.cfg):
                result=rb._api_job_from_row({'jobid':1,'isEnabled':True,'Job_Last_Status':'Success'})
            self.assertEqual(result['scheduledStatus']['delivery'],'pending')

    def test_paused_mail_outbox_does_not_block_future_generation(self):
        cfg=self.enabled_mail();output=self.root/'output'
        with patch.object(report_mail,'open_smtp',side_effect=OSError('offline')):
            execute_report_slot(cfg,'retirement',1,SLOT,output,self.generator(output,[]))
        self.assertEqual(pending_slots(cfg,'retirement',1),[SLOT])
        cfg.mail_enabled=False
        self.assertEqual(pending_slots(cfg,'retirement',1),[])


    def test_real_process_interruption_is_held_for_review_after_restart(self):
        ctx=multiprocessing.get_context('spawn');started=ctx.Event()
        process=ctx.Process(target=subprocess_interrupted,args=(str(self.root),started))
        process.start()
        try:
            self.assertTrue(started.wait(5))
        finally:
            process.terminate();process.join(5)
        self.assertFalse(process.is_alive())
        output=self.root/'interrupted-output'
        execute_report_slot(self.cfg,'retirement',77,SLOT,output,lambda:self.fail('Unknown DB outcome replayed'))
        self.assertEqual(read_state(slot_file(self.cfg,'retirement',77,SLOT))['phase'],'review_required')
        self.assertEqual((output/'partial.csv').read_text(),'Fictional partial report')

    def test_all_three_real_discovery_paths_dispatch_into_isolated_workers(self):
        cfg=config(self.root,retirement_scheduler_enabled=True,payroll_scheduler_enabled=True,process_validator_scheduler_enabled=True)
        workers.runtime=SchedulerRuntime(2)
        schedule={'jobid':1,'startDateTime':datetime(2026,12,7,14),'ScheduleType':'D'}
        job=test_job();job.general=SimpleNamespace(enable=True,reportSource='csv')
        with patch.object(retirement,'engine') as retirement_db,patch.object(payroll.payroll,'engine') as payroll_db,patch.object(retirement,'_read_full_job',return_value=job),patch.object(payroll.payroll,'_read_job',return_value=job),patch.object(retirement,'_attempt_report_run') as retire_generate,patch.object(payroll.payroll,'_attempt_run') as payroll_generate,patch.object(retirement,'datetime',wraps=datetime) as retire_clock,patch.object(payroll,'datetime',wraps=datetime) as payroll_clock,patch.object(audits,'datetime',wraps=datetime) as audit_clock,patch.object(api,'list_audit_cases',return_value=[{'id':9,'status':True,'frequency':'D'}]),patch.object(api,'get_audit_case',return_value={'id':9,'status':True,'frequency':'D'}),patch.object(api,'run_audit_case',return_value={'runId':99,'notificationBatch':None,'notificationError':None}):
            for clock in [retire_clock,payroll_clock,audit_clock]:clock.now.return_value=SLOT.astimezone(ZONE)
            for db in [retirement_db,payroll_db]:
                discovery=db.connect.return_value.__enter__.return_value
                discovery.execute.return_value.mappings.return_value.all.return_value=[schedule]
                execution=db.begin.return_value.__enter__.return_value
                locked=MagicMock();locked.scalar_one_or_none.return_value=1
                loaded=MagicMock();loaded.mappings.return_value.first.return_value=schedule
                execution.execute.side_effect=[locked,loaded]
            def generate(*args,**kwargs):
                output=kwargs['output'] if 'output' in kwargs else args[3]
                output.mkdir(parents=True,exist_ok=True);(output/'client.csv').write_text('Fictional')
                return SimpleNamespace(rowCount=1),[report()]
            retire_generate.side_effect=generate;payroll_generate.side_effect=generate
            try:
                retirement.run_due_reports(cfg,ZONE)
                payroll.run_due_payroll_reports(cfg,ZONE)
                audits.run_due_audits(cfg,ZONE)
            finally:workers.runtime.shutdown()
        for module,id in [('retirement',1),('payroll',1),('process-validator',9)]:
            self.assertEqual(read_state(slot_file(cfg,module,id,SLOT))['phase'],'complete')


    def test_changed_templates_after_partial_acceptance_require_review(self):
        cfg=self.enabled_mail();before={1:(9,'N')}
        notice={'auditId':9,'to':['to@example.invalid'],'cc':[],'subject':'Original','body':'Fictional'}
        journal=AuditDelivery(cfg,before,[notice]);journal.set(0,'sending');journal.set(0,'accepted')
        changed=AuditDelivery(cfg,before,[{**notice,'subject':'Changed after SMTP acceptance'}])
        self.assertEqual(changed.status(0),'uncertain')

    def test_each_audit_frequency_executes_once_with_controlled_clock(self):
        dates=[('D',datetime(2026,12,7,14,tzinfo=ZONE)),('W',datetime(2026,12,7,14,tzinfo=ZONE)),('B',datetime(2026,12,7,14,tzinfo=ZONE)),('M',datetime(2027,1,1,14,tzinfo=ZONE)),('Q',datetime(2027,4,1,14,tzinfo=ZONE)),('A',datetime(2027,1,1,14,tzinfo=ZONE))]
        for index,(frequency,at) in enumerate(dates):
            with self.subTest(frequency=frequency):
                id=1000+index;slot=at.astimezone(UTC)
                with patch.object(api,'get_audit_case',return_value={'id':id,'status':True,'frequency':frequency}),patch.object(api,'run_audit_case',return_value={'runId':id,'notificationBatch':None,'notificationError':None}) as run:
                    audits._run_audit(self.cfg,id,slot,now=at)
                    audits._run_audit(self.cfg,id,slot,now=at)
                    run.assert_called_once()
                self.assertEqual(read_state(slot_file(self.cfg,'process-validator',id,slot))['phase'],'complete')
