"""Read-only scheduler status, without querying a DB or starting any workers."""
from itertools import islice
from datetime import datetime
from apscheduler.schedulers.base import STATE_RUNNING

from app import scheduler_runtime as workers
from app.scheduler_state import state_root, read_state


def scheduler_health(settings):
    modules = {'retirement': settings.retirement_scheduler_enabled,
               'payroll': settings.payroll_scheduler_enabled,
               'process-validator': settings.process_validator_scheduler_enabled}
    snapshot = workers.runtime.snapshot() if workers.runtime is not None else {'running': False, 'activeJobs': [], 'jobs': {}}
    scheduler_running = bool(workers.runtime is not None and
                             getattr(workers.runtime.scheduler, 'running', False))
    scheduler_active = bool(scheduler_running and workers.runtime.scheduler.state == STATE_RUNNING)
    records = []
    root = state_root(settings)
    truncated = False
    if root.exists():
        paths = list(islice(root.glob('*/*/*.meta'), 1001))
        truncated = len(paths) > 1000
        for path in paths[:1000]:
            try:
                state = read_state(path)
                if (not state or state.get('phase') not in {
                        'generating', 'generated', 'complete', 'retry_generation',
                        'review_required', 'skipped', 'failed', 'rejected'} or
                        state.get('module') != path.parent.parent.name or
                        str(state.get('job_id')) != path.parent.name or
                        not isinstance(state.get('slot'), str)):
                    raise ValueError('Incomplete execution metadata')
                if datetime.fromisoformat(state['slot']).utcoffset() is None:
                    raise ValueError('Execution slot lacks timezone')
                if state['phase'] == 'complete' and state.get('delivery') not in {
                        'accepted', 'disabled', 'not_required', 'processed'}:
                    raise ValueError('Completed execution lacks delivery outcome')
                if state['phase'] == 'rejected' and state.get('executionStatus') not in {
                        'rejected_before_start', 'already_in_progress'}:
                    raise ValueError('Rejected execution lacks a known pre-start outcome')
                records.append({'module': path.parent.parent.name, 'jobId': path.parent.name,
                                'slot': state.get('slot'), 'generation': state.get('phase'),
                                'delivery': state.get('delivery'),
                                'executionStatus': state.get('executionStatus'),
                                'reason': state.get('reason')})
            except (OSError, ValueError, TypeError):
                records.append({'generation': 'unreadable_journal', 'module': path.parent.parent.name, 'jobId': path.parent.name})
    needs_review = truncated or any(r['generation'] in {'review_required', 'unreadable_journal', 'failed'} for r in records)
    needs_review = needs_review or any(r.get('state') in {'failed', 'discovery_failed', 'blocked_configuration_or_database', 'missed_or_failed'}
                                       for r in snapshot['jobs'].values())
    active_modules = [module for module, enabled in modules.items() if enabled]
    ready = all(snapshot['jobs'].get(f'{module}:0', {}).get('state') == 'discovery_ok' for module in active_modules)
    enabled = settings.scheduler_enabled and bool(active_modules)
    execution_ready = bool(enabled and scheduler_active and snapshot['running'] and ready and not needs_review)
    return {'status': 'disabled' if not enabled else
            'degraded' if not scheduler_active or not snapshot['running'] or needs_review else 'starting' if not ready else 'running',
            'processRunning': scheduler_running, 'workerRuntimeRunning': snapshot['running'], 'executionReady': execution_ready,
            'executionReadiness': 'disabled' if not enabled else 'stopped' if not scheduler_running else 'paused' if not scheduler_active else 'ready' if execution_ready else 'blocked' if needs_review else 'waiting_for_discovery',
            'discoveryReady': ready,
            'masterEnabled': settings.scheduler_enabled, 'enabledModules': modules, 'timezone': settings.scheduler_timezone,
            'sharedStateStorageRequired': True, 'journalScanLimit': 1000, 'journalScanTruncated': truncated,
            **snapshot, 'executions': records}
