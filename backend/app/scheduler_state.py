"""Private application journals and OS locks. No database schema or SQL changes.

All scheduler instances for one database MUST share this directory on storage
with working cross-process advisory locks. Separate host volumes are unsupported.
Uncertain generation/delivery is held for review, never blindly replayed.
"""
from contextlib import contextmanager
from datetime import UTC, datetime
import hashlib
import json
import logging
import os
from pathlib import Path
import tempfile

from app.report_files import report_directory

log = logging.getLogger(__name__)


class GenerationNotStarted(Exception):
    """The adapter proves no report/SP execution has begun; bounded retry is safe."""


def state_root(settings):
    host = settings.db_host.lower()
    host = 'loopback' if host in {'localhost', '127.0.0.1', '::1'} else host
    identity = settings.scheduler_coordination_key or f'{host}:{settings.db_port}/{settings.db_name}'
    namespace = hashlib.sha256(identity.lower().encode()).hexdigest()[:16]
    return report_directory(settings.scheduler_state_dir or settings.report_output_dir / 'scheduler-state') / namespace


@contextmanager
def file_lock(path: Path, *, blocking=False):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    locked = False
    try:
        if os.name == 'nt':
            import msvcrt
            if os.fstat(fd).st_size == 0:
                os.write(fd, b'0')
            os.lseek(fd, 0, os.SEEK_SET)
            try:
                msvcrt.locking(fd, msvcrt.LK_LOCK if blocking else msvcrt.LK_NBLCK, 1)
                locked = True
            except OSError:
                pass
        else:
            import fcntl
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
                locked = True
            except BlockingIOError:
                pass
        yield locked
    finally:
        if locked:
            if os.name == 'nt':
                import msvcrt
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def read_state(path):
    if not path.exists():
        return None
    with path.open(encoding='utf-8') as source:
        value = json.load(source)
    if not isinstance(value, dict):
        raise ValueError('Invalid scheduler journal; operator review required.')
    return value


def write_state(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as target:
            temporary = Path(target.name)
            json.dump(value, target, ensure_ascii=True)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary, path)
        if os.name != 'nt':
            fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        if path.suffix == '.json' and all(key in value for key in ('phase', 'module', 'job_id', 'slot')):
            delivery = value.get('delivery')
            status = delivery.get('status') if isinstance(delivery, dict) else delivery
            metadata = {'generation': value['phase'], 'delivery': status, 'slot': value['slot'],
                        'phase': value['phase'], 'module': value['module'], 'job_id': value['job_id'],
                        'executionStatus': value.get('execution_status'),
                        'reason': value.get('reason'), 'updatedAt': datetime.now(UTC).isoformat()}
            write_state(path.with_suffix('.meta'), metadata)
            write_state(path.parent / 'latest.status', metadata)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def slot_file(settings, module, job_id, slot):
    return state_root(settings) / module / str(job_id) / (slot.astimezone(UTC).strftime('%Y%m%dT%H%M%SZ') + '.json')


def claimable_slot(settings, module, job_id, slot):
    if slot is None:
        return False
    state = read_state(slot_file(settings, module, job_id, slot))
    return state is None or state.get('phase') not in {'complete', 'review_required', 'failed', 'skipped', 'rejected'}


def output_manifest(output):
    from app.retirement_results import REPORT_EXTENSIONS
    return [{'name': p.name, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()}
            for p in sorted(output.iterdir()) if p.is_file() and (p.suffix.lower() in REPORT_EXTENSIONS or p.name == '.complete')]


def valid_manifest(output, manifest):
    return bool(manifest) and all(Path(item['name']).name == item['name'] and
        (output / item['name']).is_file() and
        hashlib.sha256((output / item['name']).read_bytes()).hexdigest() == item['sha256'] for item in manifest)


def execute_report_slot(settings, module, job_id, slot, output, generate, eligible=None):
    """generate() returns only after its SQL transaction commits successfully."""
    from app.scheduled_mail import prepare_delivery, deliver
    path = slot_file(settings, module, job_id, slot)
    with file_lock(path.with_suffix('.lock')) as acquired:
        if not acquired:
            return
        state = read_state(path)
        if state is not None:
            state.setdefault('module', module)
            state.setdefault('job_id', job_id)
            state.setdefault('slot', slot.isoformat())
        recovering = state is not None
        if state and state['phase'] in {'complete', 'review_required', 'failed', 'skipped', 'rejected'}:
            return
        attempts = state.get('generationAttempts', 0) if state else 0
        if state and state['phase'] == 'retry_generation':
            if datetime.fromisoformat(state['next_attempt']) > datetime.now(UTC):
                return
            state = None
        if state and state['phase'] == 'generating':
            state.update(phase='review_required', reason='Interrupted generation: database outcome uncertain.')
            write_state(path, state)
            log.error('Interrupted scheduled generation requires review.', extra={'job_id': job_id})
            return
        if state is None:
            if output.exists() and any(output.iterdir()):
                write_state(path, {'phase': 'review_required', 'reason': 'Existing output has no committed manifest.',
                                   'module': module, 'job_id': job_id, 'slot': slot.isoformat()})
                log.error('Legacy/incomplete scheduled output requires review.', extra={'job_id': job_id})
                return
            state = {'phase': 'generating', 'slot': slot.isoformat(), 'module': module, 'job_id': job_id,
                     'generationAttempts': attempts + 1}
            write_state(path, state)
            try:
                result = generate()
                if result is None:  # Disabled/deleted/changed schedule, before execution.
                    state.update(phase='skipped', reason='No longer enabled, eligible or inside the recovery window.')
                    write_state(path, state)
                    return
                job, reports = result
                state.update(phase='generated', manifest=output_manifest(output),
                             delivery=prepare_delivery(settings, job, reports))
                if not valid_manifest(output, state['manifest']):
                    raise ValueError('Output manifest is incomplete.')
                write_state(path, state)
            except GenerationNotStarted:
                from datetime import timedelta
                state.update(phase='retry_generation' if state['generationAttempts'] < 3 else 'review_required',
                             next_attempt=(datetime.now(UTC) + timedelta(seconds=30)).isoformat(),
                             reason='Database unavailable before report execution; bounded retry.')
                write_state(path, state)
                log.exception('Scheduled generation could not start.', extra={'job_id': job_id})
                return
            except Exception:
                # An exception alone cannot prove the stored procedure did not commit.
                state.update(phase='review_required', reason='Generation failed; verify DB/file outcome before replay.')
                write_state(path, state)
                log.exception('Scheduled generation failed; held for review.', extra={'job_id': job_id})
                return
        if not valid_manifest(output, state['manifest']):
            state.update(phase='review_required', reason='Generated output missing or checksum mismatch.')
            write_state(path, state)
            return
        if recovering and eligible is not None and not eligible():
            return  # A disabled/deleted job must not deliver a previously generated file.
        deliver(settings, state, lambda: write_state(path, state))
        if state['delivery']['status'] in {'accepted', 'disabled', 'not_required'}:
            state['phase'] = 'complete'
        elif state['delivery']['status'] == 'review_required':
            state['phase'] = 'review_required'
        write_state(path, state)
        log.info('Scheduled %s job %s: generation=%s delivery=%s', module, job_id,
                    state['phase'], state['delivery']['status'], extra={'job_id': job_id})


def pending_slots(settings, module, job_id):
    directory = state_root(settings) / module / str(job_id)
    if not directory.exists():
        return []
    slots = []
    for path in directory.glob('*.json'):
        try:
            # Avoid loading report payloads for every completed historical slot.
            metadata = path.with_suffix('.meta')
            state = read_state(metadata if metadata.exists() else path)
            if state['phase'] == 'generated' and not settings.mail_enabled:
                continue  # Paused delivery must not block generation of later reports.
            if state['phase'] in {'generating', 'generated', 'retry_generation'} and 'slot' in state:
                slots.append(datetime.fromisoformat(state['slot']))
        except (OSError, ValueError, KeyError):
            log.exception('Unreadable scheduler journal; not replayed.')
    return sorted(slots)


def latest_job_status(settings, module, job_id):
    path = state_root(settings) / module / str(job_id) / 'latest.status'
    try:
        value = read_state(path)
        return value
    except (OSError, ValueError):
        return {'generation': 'review_required', 'delivery': 'review_required'}


def note_scan(settings, module, now):
    """Expose downtime beyond policy; never manufacture an unapproved backfill."""
    path = state_root(settings) / f'{module}-discovery.json'
    with file_lock(path.with_suffix('.lock')) as acquired:
        if not acquired:
            return
        previous = read_state(path)
        if previous:
            gap = (now.astimezone(UTC) - datetime.fromisoformat(previous['observedAt'])).total_seconds()
            if gap >= 300:
                log.warning('Scheduler %s discovery gap exceeded five minutes; expired slots require review.', module)
        write_state(path, {'observedAt': now.astimezone(UTC).isoformat()})
