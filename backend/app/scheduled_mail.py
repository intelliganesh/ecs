"""Bounded per-recipient recovery without regenerating committed reports.

Explicit rejection/pre-submission failures may retry; interrupted or uncertain
SMTP submission is held for review. The private journal is sensitive report data.
"""
from datetime import UTC, datetime, timedelta
from email.headerregistry import Address
from email.message import EmailMessage
import logging
import smtplib
from time import monotonic

from app import report_mail as mail
from app.retirement_results import merge_report_files, report_mime_subtype

log = logging.getLogger(__name__)


def prepare_delivery(settings, job, reports):
    if not settings.mail_enabled:
        return {'status': 'disabled', 'recipients': []}
    if not reports or not job.subscriptions.rows:
        return {'status': 'not_required', 'recipients': []}
    attachments = mail._subscription_attachments(job.subscriptions, reports)
    recipients = []
    for recipient, files in attachments.items():
        if job.subscriptions.mergeFiles and len(files) > 1:
            files = [merge_report_files(job, files)]
        recipients.append({'address': recipient, 'status': 'pending', 'attempts': 0,
                           'files': [{'name': item.file_name, 'csv': item.csv,
                                      'subtype': 'plain' if item.excel_rows is not None else report_mime_subtype(item.file_name)} for item in files]})
    return {'status': 'pending' if recipients else 'review_required', 'recipients': recipients}


def deliver(settings, state, save, *, now=None):
    now = now or datetime.now(UTC)
    delivery = state['delivery']
    if delivery['status'] in {'disabled', 'not_required', 'accepted'}:
        return
    if not settings.mail_enabled:
        return  # Pause previously enabled outbox; do not silently acknowledge it.
    recipients = delivery['recipients']
    deadline = monotonic() + settings.scheduler_notification_batch_seconds
    def retry(item):
        item['status'] = 'rejected' if item['attempts'] < settings.scheduler_mail_max_attempts else 'exhausted'
        item['next_attempt'] = (now + timedelta(seconds=settings.scheduler_mail_retry_seconds * 2 ** (item['attempts'] - 1))).isoformat()
        save()
    for item in recipients:
        if monotonic() >= deadline:
            break
        if item['status'] == 'sending':
            item['status'] = 'uncertain'
            save()
        if item['status'] not in {'pending', 'rejected'}:
            continue
        if item.get('next_attempt') and datetime.fromisoformat(item['next_attempt']) > now:
            continue
        if item['attempts'] >= settings.scheduler_mail_max_attempts:
            item['status'] = 'exhausted'
            save()
            continue
        item['attempts'] += 1
        save()
        submitted = False
        try:
            with mail.open_smtp(settings) as smtp:
                mail.login_smtp(smtp, settings)
                message = EmailMessage()
                message['From'] = Address(display_name=settings.mail_from_name, addr_spec=settings.mail_from_address)
                message['To'] = item['address']
                label = 'Payroll Builder' if state['module'] == 'payroll' else 'Retirement Builder'
                message['Subject'] = f'Your {label} report is ready'
                message.set_content(f'Hello,\n\nYour {label} report is attached.\n\nThank you.\n')
                for attachment in item['files']:
                    message.add_attachment(attachment['csv'].encode('utf-8'), maintype='text',
                        subtype=attachment['subtype'], params={'charset': 'utf-8'}, filename=attachment['name'])
                item['status'] = 'sending'
                save()  # Persist intent BEFORE handing data to SMTP.
                submitted = True
                refused = smtp.send_message(message, from_addr=settings.mail_from_address, to_addrs=[item['address']])
                if refused:
                    retry(item)
                else:
                    item['status'] = 'accepted'
                    save()  # QUIT failure after acknowledgement must not trigger resend.
        except (smtplib.SMTPRecipientsRefused, smtplib.SMTPDataError):
            retry(item)  # Explicit negative acknowledgement, not uncertain acceptance.
        except (OSError, smtplib.SMTPException, ValueError):
            if item['status'] == 'accepted':
                pass
            elif submitted:
                item['status'] = 'uncertain'
                save()
            else:
                retry(item)
            log.exception('Scheduled SMTP attempt failed.', extra={'job_id': state['job_id']})
    statuses = {item['status'] for item in recipients}
    delivery['status'] = ('accepted' if statuses == {'accepted'} else
                          'pending' if statuses & {'pending', 'rejected'} else 'review_required')
    save()
