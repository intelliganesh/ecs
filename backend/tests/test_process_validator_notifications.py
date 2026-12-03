"""Notification unit tests mock all DB, SMTP and procedure execution."""
from types import SimpleNamespace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch
import smtplib
from fastapi import HTTPException
from pydantic import ValidationError
from app import process_validator_notifications as n
from app.core.config import Settings
from app.routers import process_validator as api

class NotificationTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = patch('app.audit_execution.state_root', return_value=Path(temporary.name))
        root.start(); self.addCleanup(root.stop)
        for name in ['pyodbc.connect','smtplib.SMTP','smtplib.SMTP_SSL']:
            p=patch(name,side_effect=AssertionError('Real IO prohibited'));p.start();self.addCleanup(p.stop)
        self.c=MagicMock()
        self.rows=[{'AUDIT_ID':11,'MASTER_AUDIT_ID':2,'AUDIT_FLAG':'N'}]
        self.c.execute.return_value.mappings.return_value.all.side_effect=lambda: self.rows if 'TABLOCKX' in str(self.c.execute.call_args.args[0]) else [{'NOTIFY_TO_MAIL':'to@example.invalid','NOTIFY_CC_MAIL':''}]
        self.prepared=[{'MASTER_AUDIT_ID':2,'EMAIL_HEADER':'Demo subject','EMAIL_BODY':'Hello\nDemo','NOTIFY_TO_MAIL':'to@example.invalid','NOTIFY_CC_MAIL':'cc@example.invalid'}]
        self.sp=patch.object(n,'prepare_rows',return_value=self.prepared);self.prepare=self.sp.start();self.addCleanup(self.sp.stop)
        self.flagpatch=patch.object(n,'_flags',return_value={11:(2,'N')});self.flags=self.flagpatch.start();self.addCleanup(self.flagpatch.stop)
        self.openpatch=patch.object(n,'open_smtp');self.smtpopen=self.openpatch.start();self.addCleanup(self.openpatch.stop)
        self.smtp=self.smtpopen.return_value.__enter__.return_value;self.smtp.send_message.return_value={}
        self.loginpatch=patch.object(n,'login_smtp');self.login=self.loginpatch.start();self.addCleanup(self.loginpatch.stop)
        self.cfg=SimpleNamespace(mail_enabled=False,process_validator_notification_procedure='dbo.syd_audit_return_data',mail_from_name='Demo',mail_from_address='sender@example.invalid')
        self.mark=MagicMock()
    def test_disabled_preview_rolls_back_and_never_opens_smtp(self):
        result=n.process_notifications(self.c,self.cfg,self.mark)
        self.assertEqual(result['prepared'],1);self.assertFalse(result['mailEnabled'])
        self.c.begin_nested.return_value.rollback.assert_called_once();self.mark.assert_not_called();self.smtpopen.assert_not_called()
        self.prepare.assert_called_once_with(self.c,'dbo.syd_audit_return_data')
    def test_disabled_send_fails_before_db_or_sp(self):
        with self.assertRaises(HTTPException):n.process_notifications(self.c,self.cfg,self.mark,send=True)
        self.c.execute.assert_not_called();self.prepare.assert_not_called();self.smtpopen.assert_not_called()
    def test_preview_even_when_mail_enabled_never_sends(self):
        self.cfg.mail_enabled=True;n.process_notifications(self.c,self.cfg,self.mark)
        self.smtpopen.assert_not_called();self.mark.assert_not_called()
    def test_send_formats_headers_body_and_marks_after_acceptance(self):
        self.cfg.mail_enabled=True;r=n.process_notifications(self.c,self.cfg,self.mark,send=True)
        self.assertEqual(r['accepted'],1);self.assertEqual(r['processedAudits'],[2])
        self.mark.assert_called_once_with(self.c,2)
        msg=self.smtp.send_message.call_args.args[0]
        self.assertEqual(str(msg['Subject']),'Demo subject');self.assertEqual(str(msg['Cc']),'cc@example.invalid')
        self.assertEqual(msg.get_content(),'Hello\nDemo\n')
        self.assertEqual(self.smtp.send_message.call_args.kwargs['to_addrs'],['to@example.invalid','cc@example.invalid'])
    def test_partial_recipient_rejection_does_not_mark_y(self):
        self.cfg.mail_enabled=True;self.smtp.send_message.return_value={'cc@example.invalid':(550,b'no')}
        r=n.process_notifications(self.c,self.cfg,self.mark,send=True)
        self.assertEqual(r['failedAudits'],[2]);self.mark.assert_not_called()
    def test_smtp_failure_keeps_pending(self):
        self.cfg.mail_enabled=True;self.smtp.send_message.side_effect=smtplib.SMTPDataError(554,b'failed')
        r=n.process_notifications(self.c,self.cfg,self.mark,send=True)
        self.assertEqual(r['failedAudits'],[2]);self.mark.assert_not_called()
    def test_login_failure_keeps_pending(self):
        self.cfg.mail_enabled=True;self.login.side_effect=smtplib.SMTPAuthenticationError(535,b'failed')
        r=n.process_notifications(self.c,self.cfg,self.mark,send=True)
        self.assertEqual(r['failedAudits'],[2]);self.mark.assert_not_called()
    def test_multiple_pending_snapshots_preview_same_audit_batch(self):
        self.rows.append({'AUDIT_ID':12,'MASTER_AUDIT_ID':2,'AUDIT_FLAG':'N'})
        self.flags.return_value={11:(2,'N'),12:(2,'N')}
        result=n.process_notifications(self.c,self.cfg,self.mark)
        self.assertEqual(result['prepared'],1)
        self.prepare.assert_called_once();self.smtpopen.assert_not_called()
        self.c.begin_nested.return_value.rollback.assert_called_once()

    def test_multiple_snapshots_mark_once_only_after_all_messages_accepted(self):
        self.cfg.mail_enabled=True
        self.rows.append({'AUDIT_ID':12,'MASTER_AUDIT_ID':2,'AUDIT_FLAG':'N'})
        self.flags.return_value={11:(2,'N'),12:(2,'N')}
        self.prepared.append({**self.prepared[0],'EMAIL_BODY':'Second distinct alert'})
        result=n.process_notifications(self.c,self.cfg,self.mark,send=True)
        self.assertEqual(result['accepted'],2);self.assertEqual(result['processedAudits'],[2])
        self.mark.assert_called_once_with(self.c,2)

    def test_multiple_snapshots_partial_failure_leaves_entire_audit_pending(self):
        self.cfg.mail_enabled=True
        self.rows.append({'AUDIT_ID':12,'MASTER_AUDIT_ID':2,'AUDIT_FLAG':'N'})
        self.flags.return_value={11:(2,'N'),12:(2,'N')}
        self.prepared.append({**self.prepared[0],'EMAIL_BODY':'Second distinct alert'})
        self.smtp.send_message.side_effect=[{},smtplib.SMTPDataError(554,b'failed')]
        result=n.process_notifications(self.c,self.cfg,self.mark,send=True)
        self.assertEqual(result['failedAudits'],[2]);self.mark.assert_not_called()

    def test_multiple_snapshots_no_alert_preserves_procedure_d_flags(self):
        self.rows.append({'AUDIT_ID':12,'MASTER_AUDIT_ID':2,'AUDIT_FLAG':'N'})
        self.flags.return_value={11:(2,'D'),12:(2,'D')};self.prepare.return_value=[]
        result=n.process_notifications(self.c,self.cfg,self.mark)
        self.assertEqual(result['noAlertAudits'],[2]);self.mark.assert_not_called()
        self.c.begin_nested.return_value.rollback.assert_called_once()

    def test_pending_snapshot_without_audit_stops_before_sp(self):
        self.rows[0]['MASTER_AUDIT_ID']=None
        with self.assertRaises(HTTPException):n.process_notifications(self.c,self.cfg,self.mark)
        self.prepare.assert_not_called();self.smtpopen.assert_not_called()
    def test_bad_header_or_recipient_rejected_before_smtp(self):
        self.cfg.mail_enabled=True
        for key,value in [('EMAIL_HEADER','Bad\r\nBcc: attacker'),('NOTIFY_TO_MAIL','invalid')]:
            with self.subTest(key=key):
                old=self.prepared[0][key];self.prepared[0][key]=value
                with self.assertRaises(HTTPException):n.process_notifications(self.c,self.cfg,self.mark,send=True)
                self.prepared[0][key]=old
        self.smtpopen.assert_not_called();self.mark.assert_not_called()
    def test_unexpected_global_sp_changes_rollback(self):
        self.flags.return_value={11:(2,'D')}
        with self.assertRaises(HTTPException):n.process_notifications(self.c,self.cfg,self.mark)
        self.smtpopen.assert_not_called();self.mark.assert_not_called()
    def test_no_alert_preview_rolls_back_d_and_delivery_preserves_it(self):
        self.prepare.return_value=[];self.flags.return_value={11:(2,'D')}
        r=n.process_notifications(self.c,self.cfg,self.mark)
        self.assertEqual(r['noAlertAudits'],[2]);self.c.begin_nested.return_value.rollback.assert_called_once()
        self.cfg.mail_enabled=True;r=n.process_notifications(self.c,self.cfg,self.mark,send=True)
        self.assertEqual(r['noAlertAudits'],[2]);self.smtpopen.assert_not_called();self.mark.assert_not_called()
    def test_all_messages_for_audit_must_succeed(self):
        self.cfg.mail_enabled=True;self.prepared.append(dict(self.prepared[0]))
        self.smtp.send_message.side_effect=[{},smtplib.SMTPDataError(500,b'failed')]
        r=n.process_notifications(self.c,self.cfg,self.mark,send=True)
        self.assertEqual(r['accepted'],1);self.assertEqual(r['failedAudits'],[2]);self.mark.assert_not_called()
    def test_no_pending_skips_sp(self):
        self.rows.clear();r=n.process_notifications(self.c,self.cfg,self.mark)
        self.assertEqual(r['prepared'],0);self.prepare.assert_not_called()
    def test_query_23_is_original_with_only_approved_qualifier_mapping(self):
        statement,params=api._statement(23,{'AUD_ID':2},database='ecs')
        self.assertIn("AUDIT_FLAG='Y'",str(statement));self.assertIn('[ecs]',str(statement));self.assertEqual(params,{'AUD_ID':2})
        with self.assertRaises(HTTPException):api._statement(23,{'AUD_ID':2},database='Syd_Testing')
    def test_procedure_identifier_validation(self):
        cfg=Settings(_env_file=None,process_validator_notification_procedure='syd_audit_return_data')
        self.assertEqual(cfg.process_validator_notification_procedure,'dbo.syd_audit_return_data')
        for bad in ['dbo.name; DROP TABLE t','Syd.dbo.name','[server].db.dbo.name']:
            with self.assertRaises(ValidationError):Settings(_env_file=None,process_validator_notification_procedure=bad)

    def test_raw_procedure_reader_drains_and_restores_timeout(self):
        connection=MagicMock();driver=connection.connection.driver_connection;driver.timeout=8
        cursor=driver.cursor.return_value
        cursor.description=[(name,) for name in ['MASTER_AUDIT_ID','EMAIL_HEADER','EMAIL_BODY','NOTIFY_TO_MAIL','NOTIFY_CC_MAIL']]
        cursor.fetchmany.return_value=[(2,'subject','body','to@example.invalid','')]
        cursor.nextset.return_value=False
        with patch.object(n,'prepare_rows',self.sp.temp_original):
            rows=n.prepare_rows(connection,'dbo.syd_audit_return_data')
        cursor.execute.assert_called_once_with('EXEC dbo.syd_audit_return_data')
        self.assertEqual(rows[0]['MASTER_AUDIT_ID'],2)
        self.assertEqual(driver.timeout,8);cursor.close.assert_called_once()
    def test_procedure_contract_failure_never_sends(self):
        self.prepare.side_effect=HTTPException(422,'Bad procedure result')
        with self.assertRaises(HTTPException):n.process_notifications(self.c,self.cfg,self.mark)
        self.c.begin_nested.return_value.rollback.assert_called_once();self.smtpopen.assert_not_called()
    def test_only_fully_accepted_audits_are_marked(self):
        self.cfg.mail_enabled=True
        self.rows.append({'AUDIT_ID':12,'MASTER_AUDIT_ID':3,'AUDIT_FLAG':'N'})
        self.flags.return_value={11:(2,'N'),12:(3,'N')}
        self.prepared.append({**self.prepared[0],'MASTER_AUDIT_ID':3})
        self.smtp.send_message.side_effect=[{},smtplib.SMTPDataError(500,b'failed')]
        result=n.process_notifications(self.c,self.cfg,self.mark,send=True)
        self.assertEqual(result['processedAudits'],[2]);self.assertEqual(result['failedAudits'],[3])
        self.mark.assert_called_once_with(self.c,2)

    def test_run_route_to_simulated_smtp_and_original_acknowledgement(self):
        from contextlib import contextmanager
        self.cfg.mail_enabled=True
        @contextmanager
        def local(**kwargs):yield self.c
        with patch.object(api,'_connection',local),patch.object(api,'get_settings',return_value=self.cfg),patch.object(api,'_details',return_value={'id':2}),patch.object(api,'run_snapshot',return_value={'runId':42}),patch.object(api,'_execute') as acknowledge:
            result=api.run_audit_case(2)
        self.assertTrue(result['mailSent']);self.assertEqual(result['notificationBatch']['accepted'],1)
        self.smtp.send_message.assert_called_once()
        acknowledge.assert_called_once_with(self.c,23,{'AUD_ID':2})
