"""Opt-in automatic audit execution using existing GET/Run/notification APIs.

Never changes activation, frequencies, saved SQL, stored procedures or DB guards.
"""
from datetime import UTC, datetime, timedelta
import logging
from zoneinfo import ZoneInfo

from app import scheduler_runtime as workers
from app.audit_execution import automatic_notifications, AuditRunRejected, AuditRunFailed
from app.scheduler_calendar import audit_slot, next_audit_slot
from app.scheduler_state import file_lock, read_state, write_state, slot_file, pending_slots, note_scan, claimable_slot

log = logging.getLogger(__name__)


def _run_audit(settings, audit_id, slot, *, now=None):
    if not settings.scheduler_enabled or not settings.process_validator_scheduler_enabled:
        return
    from app.routers import process_validator as api
    now = now or datetime.now(UTC)
    path = slot_file(settings, 'process-validator', audit_id, slot)
    with file_lock(path.with_suffix('.lock')) as acquired:
        if not acquired:
            return
        state = read_state(path)
        if state and state['phase'] in {'complete', 'review_required', 'rejected', 'failed', 'skipped'}:
            return
        if state and state['phase'] == 'generating':
            state.update(phase='review_required', execution_status='uncertain', reason='Interrupted audit: snapshot/delivery outcome needs review.')
            write_state(path, state)
            return
        if state and state.get('next_attempt') and datetime.fromisoformat(state['next_attempt']) > now:
            return
        # Queued work may outlive a disable operation. Never recover automatically
        # without a fresh activation check; preserve its pending journal unchanged.
        row = api.get_audit_case(audit_id)
        if row['status'] is not True:
            return
        if state is None:
            # Recheck activation/frequency immediately before using the existing Run.
            local_now = now.astimezone(ZoneInfo(settings.scheduler_timezone))
            if row['status'] is not True or audit_slot(row['frequency'], local_now, settings) != slot:
                return
            state = {'phase': 'generating', 'execution_status': 'in_progress', 'slot': slot.isoformat(), 'module': 'process-validator', 'job_id': audit_id, 'attempts': 0}
            write_state(path, state)
            try:
                with automatic_notifications():
                    result = api.run_audit_case(audit_id)
            except (AuditRunRejected, AuditRunFailed) as exc:
                state.update(phase='rejected' if isinstance(exc, AuditRunRejected) else 'failed',
                             execution_status=exc.execution_status, delivery='not_attempted',
                             automatic_retry=False, reason=str(exc.detail))
                write_state(path, state)
                log.info('Scheduled audit %s: %s; no automatic replay.', audit_id, exc.execution_status,
                         extra={'job_id': audit_id})
                return
            except Exception:
                state.update(phase='review_required', execution_status='uncertain', reason='Audit outcome uncertain; do not create a replacement snapshot automatically.')
                write_state(path, state)
                raise
            state['runId'] = result['runId']
            state['execution_status'] = 'succeeded'
            batch = result.get('notificationBatch')
            error = result.get('notificationError')
        else:
            # Retry delivery only, never regenerate the saved audit snapshot.
            try:
                with automatic_notifications():
                    batch = api.notification_batch(api.NotificationRequest(send=True))
                error = None
            except Exception:
                batch, error = None, 'Notification retry failed.'
        failed = error or (batch and bool(batch['failedAudits']))
        if failed:
            state['attempts'] += 1
            state.update(phase='generated' if state['attempts'] < settings.scheduler_mail_max_attempts else 'review_required',
                         next_attempt=(now + timedelta(seconds=settings.scheduler_mail_retry_seconds * 2 ** (state['attempts'] - 1))).isoformat(),
                         delivery='pending_or_review_required')
        else:
            state.update(phase='complete', delivery='disabled' if not settings.mail_enabled else 'processed')
        write_state(path, state)
        log.info('Scheduled audit %s: generation=saved delivery=%s', audit_id, state['delivery'], extra={'job_id': audit_id})


def run_due_audits(settings, zone):
    if not settings.scheduler_enabled or not settings.process_validator_scheduler_enabled:
        return
    from app.routers import process_validator as api
    try:
        rows = api.list_audit_cases()  # Uses existing query 15 and existing DB restrictions.
    except Exception:
        if workers.runtime is not None:
            workers.runtime.record('process-validator', 0, state='discovery_failed')
        log.exception('Could not discover Process Validator schedules.')
        return
    if workers.runtime is not None:
        workers.runtime.record('process-validator', 0, state='discovery_ok')
    note_scan(settings, 'process-validator', datetime.now(zone))
    for row in rows:
        if row['status'] is not True:
            continue
        try:
            now = datetime.now(zone)
            slot = audit_slot(row['frequency'], now, settings)
            upcoming = next_audit_slot(row['frequency'], now, settings)
            if workers.runtime is not None:
                workers.runtime.record('process-validator', row['id'], nextExecution=upcoming.isoformat() if upcoming else None)
            recovery = pending_slots(settings, 'process-validator', row['id'])
            target = recovery[0] if recovery else slot
            if claimable_slot(settings, 'process-validator', row['id'], target):
                workers.dispatch('process-validator', row['id'], _run_audit, settings, row['id'], target)
        except Exception:
            if workers.runtime is not None:
                workers.runtime.record('process-validator', row['id'], state='blocked_configuration_or_database')
            log.exception('Audit schedule blocked; check frequency/time/anchor/DB approval.', extra={'job_id': row['id']})
