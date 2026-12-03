"""Batch legacy audit notification processing. Caller owns transaction/local guard."""
from collections import Counter
from email.headerregistry import Address
from email.message import EmailMessage
import re
import smtplib
from time import monotonic

from fastapi import HTTPException
from sqlalchemy import text
from app.scheduler_runtime import database_cursor

from app.report_mail import EMAIL_PATTERN, open_smtp, login_smtp


def addresses(value, required=False):
    items = list(dict.fromkeys(part.strip() for part in re.split(r'[,;\r\n]', value or '') if part.strip()))
    if (required and not items) or any(len(item) > 254 or not EMAIL_PATTERN.fullmatch(item) for item in items):
        raise HTTPException(422, 'A prepared notification has invalid or missing recipient addresses.')
    return items


def prepare_rows(connection, procedure):
    # Name is validated centrally and schema-qualified; no caller-supplied SQL.
    with database_cursor(connection, 30, driver_cursor=True) as cursor:
        cursor.execute('EXEC ' + procedure)
        output = None
        while True:
            if cursor.description:
                names = [item[0].upper() for item in cursor.description]
                required = {'MASTER_AUDIT_ID','EMAIL_HEADER','EMAIL_BODY','NOTIFY_TO_MAIL','NOTIFY_CC_MAIL'}
                if output is not None or not required.issubset(names):
                    raise HTTPException(422, 'Unexpected notification procedure result contract.')
                fetched = cursor.fetchmany(10001)
                if len(fetched) > 10000:
                    raise HTTPException(422, 'Notification batch exceeds 10,000 messages; nothing was sent.')
                output = [dict(zip(names, row)) for row in fetched]
            if not cursor.nextset():
                break
        if output is None:
            raise HTTPException(422, 'Notification procedure did not return the required result columns.')
        return output


def _flags(connection):
    return {int(row['AUDIT_ID']): (int(row['MASTER_AUDIT_ID']) if row['MASTER_AUDIT_ID'] is not None else None, row['AUDIT_FLAG'])
            for row in connection.execute(text('SELECT AUDIT_ID, MASTER_AUDIT_ID, AUDIT_FLAG FROM dbo.SYD_AUDIT_DATA')).mappings()}


def process_notifications(connection, settings, mark_processed, *, send=False):
    if send and not settings.mail_enabled:
        raise HTTPException(409, 'MAIL_ENABLED=false. Email delivery is disabled; use Preview Notifications.')
    if send and getattr(settings, 'audit_delivery_journal_enabled', False):
        from app.scheduler_state import file_lock, state_root
        with file_lock(state_root(settings) / 'audit-delivery.lock') as acquired:
            if not acquired:
                raise HTTPException(409, 'Notification delivery is already running. No additional mail was sent.')
            return _process_notifications(connection, settings, mark_processed, send=send)
    return _process_notifications(connection, settings, mark_processed, send=send)


def _process_notifications(connection, settings, mark_processed, *, send=False):
    if send and not settings.mail_enabled:
        raise HTTPException(409, 'MAIL_ENABLED=false. Email delivery is disabled; use Preview Notifications.')
    # Serialize manual runs and this batch across processes. Query 23 updates all N
    # records per audit, so no new snapshot may enter while mail is being sent.
    locked = connection.execute(text('''SELECT AUDIT_ID, MASTER_AUDIT_ID, AUDIT_FLAG
        FROM dbo.SYD_AUDIT_DATA WITH (TABLOCKX, HOLDLOCK)''')).mappings().all()
    before = {int(row['AUDIT_ID']): (int(row['MASTER_AUDIT_ID']) if row['MASTER_AUDIT_ID'] is not None else None, row['AUDIT_FLAG']) for row in locked}
    pending = {key: audit for key, (audit, flag) in before.items() if flag == 'N'}
    counts = Counter(pending.values())
    # The legacy SP compares all N snapshots for each audit as one batch and
    # UNIONs its alert rows. Query 23 acknowledges that same audit-level batch.
    # Keep every pending snapshot; do not discard, merge or manually repair data.
    if None in counts:
        raise HTTPException(409, 'A pending snapshot has no audit reference; no mail was sent.')
    response = {'mode': 'delivery' if send else 'preview', 'mailEnabled': settings.mail_enabled,
                'scope': 'allPendingAudits', 'prepared': 0, 'accepted': 0, 'processedAudits': [],
                'failedAudits': [], 'noAlertAudits': [], 'notifications': []}
    if not pending:
        return response
    if send:
        from app.audit_execution import automatic_delivery
        if automatic_delivery.get():
            from app.routers.process_validator import list_audit_cases
            enabled = {row['id'] for row in list_audit_cases() if row['status'] is True}
            if not set(counts).issubset(enabled):
                raise HTTPException(409, 'Automatic notifications paused: the legacy pending batch includes a disabled or missing Audit Case. No email was sent.')
    # Missing recipients must not be mistaken for a duplicate/no-alert snapshot.
    for audit_id in counts:
        configs = connection.execute(text('''SELECT NOTIFY_TO_MAIL, NOTIFY_CC_MAIL
            FROM dbo.SYD_AUDIT_NOTIFY_INFO WHERE AUDIT_ID=:audit_id'''), {'audit_id': audit_id}).mappings().all()
        if not configs:
            raise HTTPException(422, 'A pending audit has no notification recipients. No mail was sent.')
        for config in configs:
            addresses(config['NOTIFY_TO_MAIL'], required=True)
            addresses(config['NOTIFY_CC_MAIL'])
    savepoint = connection.begin_nested()
    try:
        prepared = prepare_rows(connection, settings.process_validator_notification_procedure)
        notices = []
        for row in prepared:
            audit_id = int(row['MASTER_AUDIT_ID'])
            if audit_id not in counts:
                raise HTTPException(422, 'Notification procedure returned an audit outside the pending batch.')
            subject = row['EMAIL_HEADER'] or ''
            body = row['EMAIL_BODY'] or ''
            if not subject.strip() or '\r' in subject or '\n' in subject:
                raise HTTPException(422, 'A prepared email subject is missing or invalid. Nothing was sent.')
            notices.append({'auditId': audit_id, 'to': addresses(row['NOTIFY_TO_MAIL'], required=True),
                            'cc': addresses(row['NOTIFY_CC_MAIL']), 'subject': subject, 'body': body})
        after = _flags(connection)
        returned = {item['auditId'] for item in notices}
        if before.keys() != after.keys() or any(
            after[key][0] != audit or
            (after[key][1] != flag if flag != 'N' else after[key][1] not in {'N','D'})
            for key, (audit, flag) in before.items()):
            raise HTTPException(409, 'Procedure changed unexpected snapshot state; transaction rolled back, no mail sent.')
        if any(after[key][1] != ('N' if audit in returned else 'D') for key, audit in pending.items()):
            raise HTTPException(409, 'Procedure flags do not match its notification output; no mail was sent.')
        response.update(prepared=len(notices), notifications=notices,
                        noAlertAudits=sorted(set(counts)-returned))
        if not send:
            savepoint.rollback()  # Includes all D changes made by the SP.
            return response
        savepoint.commit()
    except BaseException:
        if savepoint.is_active:
            savepoint.rollback()
        raise
    # Everything is validated before SMTP starts. Only fully accepted audit groups
    # are marked Y with the original catalog query 23. Failures remain N for retry.
    journal = None
    if getattr(settings, 'audit_delivery_journal_enabled', False):
        from app.audit_delivery_state import AuditDelivery
        journal = AuditDelivery(settings, before, response['notifications'])
    failed = set()
    accepted_by_audit = Counter()
    required_by_audit = Counter(item['auditId'] for item in response['notifications'])
    if journal:
        for index, notice in enumerate(response['notifications']):
            status = journal.status(index)
            if status == 'accepted':
                accepted_by_audit[notice['auditId']] += 1
            elif status in {'uncertain', 'exhausted'}:
                failed.add(notice['auditId'])
    to_send = any(item['auditId'] not in failed and (not journal or journal.status(index) != 'accepted')
                  for index, item in enumerate(response['notifications']))
    deadline = monotonic() + getattr(settings, 'scheduler_notification_batch_seconds', 60)
    if to_send:
        try:
            with open_smtp(settings) as smtp:
                login_smtp(smtp, settings)
                for index, notice in enumerate(response['notifications']):
                    audit_id = notice['auditId']
                    if journal and journal.status(index) == 'accepted':
                        continue
                    if journal and journal.status(index) in {'uncertain', 'exhausted'}:
                        failed.add(audit_id)
                        continue
                    if monotonic() >= deadline:
                        failed.add(audit_id)
                    if audit_id in failed:
                        continue
                    message = EmailMessage()
                    message['From'] = Address(display_name=settings.mail_from_name, addr_spec=settings.mail_from_address)
                    message['To'] = ', '.join(notice['to'])
                    if notice['cc']:
                        message['Cc'] = ', '.join(notice['cc'])
                    message['Subject'] = notice['subject']
                    message.set_content(notice['body'])
                    try:
                        if journal:
                            journal.set(index, 'sending')
                        refused = smtp.send_message(message, from_addr=settings.mail_from_address,
                                                    to_addrs=list(dict.fromkeys(notice['to']+notice['cc'])))
                        if refused:
                            if journal:
                                # Some To/CC recipients may already have accepted it.
                                journal.set(index, 'uncertain')
                            failed.add(audit_id)
                        else:
                            if journal:
                                journal.set(index, 'accepted')
                            accepted_by_audit[audit_id] += 1
                            response['accepted'] += 1
                    except (smtplib.SMTPRecipientsRefused, smtplib.SMTPDataError):
                        if journal:
                            journal.set(index, 'pending')
                        failed.add(audit_id)
                    except (OSError, smtplib.SMTPException, ValueError):
                        if journal:
                            journal.set(index, 'uncertain')
                        failed.add(audit_id)
        except (OSError, smtplib.SMTPException, ValueError):
            failed.update(audit for audit, needed in required_by_audit.items() if accepted_by_audit[audit] != needed)
    for audit_id, needed in required_by_audit.items():
        if audit_id not in failed and accepted_by_audit[audit_id] == needed:
            mark_processed(connection, audit_id)
            response['processedAudits'].append(audit_id)
        else:
            failed.add(audit_id)
    response['processedAudits'].sort()
    response['failedAudits'] = sorted(failed)
    return response
