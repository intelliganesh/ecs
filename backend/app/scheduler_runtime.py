"""Bounded independent worker pools; application status and SQL timeouts."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
import logging
from threading import BoundedSemaphore, Lock

log = logging.getLogger(__name__)


def is_database_timeout(error):
    """Recognize driver timeouts even when wrapped by a report/API exception."""
    pending, seen = [error], set()
    while pending:
        item = pending.pop()
        if item is None or id(item) in seen:
            continue
        seen.add(id(item))
        if any(str(arg).startswith(('HYT00', 'HYT01', '[HYT00]', '[HYT01]'))
               for arg in getattr(item, 'args', ())):
            return True
        pending.extend((getattr(item, 'orig', None), item.__cause__, item.__context__))
    return False


def _discard_connection(connection, error):
    # Invalidation closes the physical session (rolling back uncommitted SQL)
    # and evicts it from the pool. The owning transaction context then unwinds
    # SQLAlchemy's transaction/savepoint state without reusing that session.
    if connection.invalidated is True:
        return
    try:
        connection.invalidate(error)
    except Exception:
        log.exception('Could not invalidate failed database connection.')


@contextmanager
def database_timeout(connection, seconds):
    driver = connection.connection.driver_connection
    previous = driver.timeout
    primary = None
    try:
        driver.timeout = previous if seconds is None else seconds
        yield
    except BaseException as exc:
        primary = exc
        if is_database_timeout(exc):
            _discard_connection(connection, exc)
        raise
    finally:
        if connection.invalidated is not True:
            try:
                driver.timeout = previous
            except Exception as cleanup_error:
                _discard_connection(connection, cleanup_error)
                if primary is None:
                    raise
                log.warning('Timeout cleanup failed; original database error preserved.', exc_info=True)


@contextmanager
def database_cursor(connection, seconds=None, *, driver_cursor=False):
    """Close cursors, preserve primary failures and invalidate raw timeout paths."""
    with database_timeout(connection, seconds):
        cursor, primary = None, None
        try:
            cursor = (connection.connection.driver_connection.cursor() if driver_cursor
                      else connection.connection.cursor())
            yield cursor
        except BaseException as exc:
            primary = exc
            raise
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Exception:
                    _discard_connection(connection, primary)
                    if primary is None:
                        raise
                    log.warning('Cursor cleanup failed; original database error preserved.', exc_info=True)


class SchedulerRuntime:
    def __init__(self, workers=2):
        self.lock = Lock()
        self.active = set()
        self.pools = {name: ThreadPoolExecutor(workers, thread_name_prefix=f'esc-{name}')
                      for name in ('retirement', 'payroll', 'process-validator')}
        self.capacity = {name: BoundedSemaphore(workers * 2) for name in self.pools}
        self.status = {}
        self.stopped = False
        self.scheduler = None

    def submit(self, module, job_id, function, *args):
        key = (module, job_id)
        with self.lock:
            if self.stopped or key in self.active or not self.capacity[module].acquire(False):
                return False
            self.active.add(key)
        def work():
            try:
                function(*args)
                self.record(module, job_id, state='idle')
            except Exception:
                self.record(module, job_id, state='failed')
                log.exception('Scheduled worker failed.', extra={'job_id': job_id})
            finally:
                with self.lock:
                    self.active.discard(key)
                self.capacity[module].release()
        try:
            self.pools[module].submit(work)
        except RuntimeError:
            with self.lock:
                self.active.discard(key)
            self.capacity[module].release()
            return False
        return True

    def record(self, module, job_id, **values):
        with self.lock:
            key = f'{module}:{job_id}'
            previous = dict(self.status.get(key, {}))
            if 'nextExecution' in values and previous.get('state') == 'blocked_configuration_or_database':
                previous['state'] = 'waiting'
            self.status[key] = {**previous, **values, 'observedAt': datetime.now(UTC).isoformat()}

    def snapshot(self):
        with self.lock:
            return {'running': not self.stopped, 'activeJobs': [f'{a}:{b}' for a, b in sorted(self.active)],
                    'jobs': dict(self.status)}

    def shutdown(self):
        with self.lock:
            self.stopped = True
        for pool in self.pools.values():
            pool.shutdown(wait=True, cancel_futures=True)


runtime = None


def dispatch(module, job_id, function, *args):
    if runtime is None:
        function(*args)  # Direct entry points remain synchronously testable.
        return True
    return runtime.submit(module, job_id, function, *args)
