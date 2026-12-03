"""Application-only manual request coordination and automatic-delivery context."""
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib

from fastapi import HTTPException
from app.scheduler_state import file_lock, state_root, read_state, write_state

automatic_delivery = ContextVar('automatic_audit_delivery', default=False)
_execution_stage = ContextVar('audit_execution_stage', default=None)


class AuditRunRejected(HTTPException):
    execution_status = 'rejected_before_start'


class AuditRunInProgress(AuditRunRejected):
    execution_status = 'already_in_progress'


class AuditRunFailed(HTTPException):
    execution_status = 'failed'


class AuditRunOutcomeUncertain(HTTPException):
    execution_status = 'uncertain'


def mark_audit_stage(stage):
    progress = _execution_stage.get()
    if progress is not None:
        progress['stage'] = stage


@contextmanager
def automatic_notifications():
    token = automatic_delivery.set(True)
    try:
        yield
    finally:
        automatic_delivery.reset(token)


def coordinated_run(settings, audit_id, key, execute):
    if key is not None and (not isinstance(key, str) or not 1 <= len(key) <= 128 or not key.isascii() or not key.isprintable()):
        raise AuditRunRejected(422, 'Invalid Idempotency-Key. Use 1–128 printable ASCII characters.')
    directory = state_root(settings) / 'audit-requests' / str(audit_id)
    with file_lock(directory / 'execution.lock') as acquired:
        if not acquired:
            raise AuditRunInProgress(409, 'This Audit Case is already running. Wait for it to finish before running it again.')
        path = directory / (hashlib.sha256(key.encode()).hexdigest() + '.json') if key else None
        previous = read_state(path) if path else None
        if previous:
            if previous.get('status') == 'complete':
                return previous['result']
            if previous.get('status') in {'rejected', 'failed'}:
                error = AuditRunRejected if previous['status'] == 'rejected' else AuditRunFailed
                raise error(previous['status_code'], previous['detail'])
            raise AuditRunOutcomeUncertain(409, 'This Run request has an uncertain outcome. Review its saved results before starting another Run.')
        if path:
            write_state(path, {'status': 'started'})
        progress = {'stage': None}
        token = _execution_stage.set(progress)
        try:
            result = execute()
        except BaseException as exc:
            # Only the real snapshot path reports these stages. Opaque callbacks,
            # writes and commit/acknowledgement failures remain uncertain.
            if isinstance(exc, Exception) and progress['stage'] in {'preparing', 'processing'}:
                rejected = progress['stage'] == 'preparing'
                status_code = exc.status_code if isinstance(exc, HTTPException) else 500
                detail = exc.detail if isinstance(exc, HTTPException) else 'The Audit Case failed before its snapshot was saved.'
                if path:
                    write_state(path, {'status': 'rejected' if rejected else 'failed',
                                       'status_code': status_code, 'detail': detail})
                error = AuditRunRejected if rejected else AuditRunFailed
                raise error(status_code, detail) from exc
            # Never automatically replay a request whose DB commit is uncertain.
            if path:
                write_state(path, {'status': 'review_required'})
            raise
        finally:
            _execution_stage.reset(token)
        if path:
            write_state(path, {'status': 'complete', 'result': result})
        return result
