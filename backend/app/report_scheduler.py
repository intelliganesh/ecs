from calendar import monthrange
from contextlib import ExitStack
from datetime import UTC, datetime, time, timedelta
import logging
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_MISSED, EVENT_JOB_MAX_INSTANCES, EVENT_JOB_EXECUTED
from sqlalchemy.exc import SQLAlchemyError
from pyodbc import Error as OdbcError

from app.core.config import Settings
from app.db import engine
from app.report_files import report_directory
from app.report_mail import send_subscribed_reports
from app.retirement_results import REPORT_EXTENSIONS, InvalidRun, ReportDateRange
from app import scheduler_runtime as workers
from app.scheduler_runtime import database_timeout
from app.scheduler_state import execute_report_slot, pending_slots, GenerationNotStarted, note_scan, claimable_slot
from app.scheduler_calendar import next_builder_slot
from app.routers.retirement_builder import (
    LOCK_RUN_JOB, READ_ENABLED_SCHEDULES, READ_SCHEDULE, READ_JOB,
    _attempt_report_run, _read_full_job, _read_report_source,
)


logger = logging.getLogger(__name__)
RUN_WINDOW = timedelta(minutes=5)


def _scheduled_slot(schedule: Mapping[str, Any], now: datetime) -> datetime | None:
    from app.scheduler_calendar import builder_slot
    return builder_slot(schedule, now)


def _run_scheduled_job(settings: Settings, job_id: int, slot: datetime, now: datetime) -> None:
    if not settings.scheduler_enabled or not settings.retirement_scheduler_enabled:
        return
    run_dir = report_directory(settings.report_output_dir) / "scheduled" / str(job_id) / slot.strftime("%Y%m%dT%H%M%SZ")
    def generate():
        started = False
        try:
            with ExitStack() as resources, engine.begin() as connection, database_timeout(connection, settings.scheduler_db_timeout_seconds):
                if connection.execute(LOCK_RUN_JOB, {"jobid": job_id}).scalar_one_or_none() is None:
                    return None
                saved_schedule = connection.execute(READ_SCHEDULE, {"jobid": job_id}).mappings().first()
                actual = datetime.now(ZoneInfo(settings.scheduler_timezone))
                if saved_schedule is None or _scheduled_slot(saved_schedule, actual) != slot:
                    return None
                job = _read_full_job(connection, job_id)
                if job is None or not job.general.enable:
                    return None
                date_range = ReportDateRange()
                started = True
                result = _attempt_report_run(
                    connection, job, lambda run_job: _read_report_source(
                        connection, run_job, settings.report_input_dir, date_range, scheduled=True),
                    run_dir, resources, scheduled=True,
                    from_payroll_procedure=job.general.reportSource == "companyPayroll", date_range=date_range)
            if isinstance(result, Exception):
                raise result
            return job, result[1]
        except (SQLAlchemyError, OdbcError, OSError) as exc:
            if not started:
                raise GenerationNotStarted() from exc
            raise
    def eligible():
        with engine.connect() as connection, database_timeout(connection, settings.scheduler_db_timeout_seconds):
            row = connection.execute(READ_JOB, {'jobid': job_id}).mappings().first()
            return row is not None and bool(row['isEnabled'])
    execute_report_slot(settings, 'retirement', job_id, slot, run_dir, generate, eligible)


def run_due_reports(settings: Settings, zone: ZoneInfo) -> None:
    if not settings.scheduler_enabled or not settings.retirement_scheduler_enabled:
        return
    now = datetime.now(zone)
    try:
        with engine.connect() as connection, database_timeout(connection, settings.scheduler_db_timeout_seconds):
            schedules = connection.execute(READ_ENABLED_SCHEDULES).mappings().all()
    except (SQLAlchemyError, OdbcError, OSError):
        if workers.runtime is not None:
            workers.runtime.record('retirement', 0, state='discovery_failed')
        logger.exception("Could not read retirement schedules.")
        return

    if workers.runtime is not None:
        workers.runtime.record('retirement', 0, state='discovery_ok')
    note_scan(settings, 'retirement', datetime.now(zone))

    for schedule in schedules:
        job_id = schedule["jobid"]
        try:
            current = datetime.now(zone)
            slot = _scheduled_slot(schedule, current)
            upcoming = next_builder_slot(schedule, current)
            if workers.runtime is not None:
                workers.runtime.record('retirement', job_id, nextExecution=upcoming.isoformat() if upcoming else None)
            recovery = pending_slots(settings, 'retirement', job_id)
            target = recovery[0] if recovery else slot
            if claimable_slot(settings, 'retirement', job_id, target):
                workers.dispatch('retirement', job_id, _run_scheduled_job, settings, job_id, target, current)
        except InvalidRun:
            logger.exception("Scheduled retirement job %s could not run.", job_id, extra={"job_id": job_id})
        except (OSError, SQLAlchemyError, ValueError):
            logger.exception("Scheduled retirement job %s failed.", job_id, extra={"job_id": job_id})
        except Exception:
            logger.exception('Unexpected retirement schedule error; remaining jobs continue.', extra={'job_id': job_id})


class ManagedScheduler(BackgroundScheduler):
    def shutdown(self, wait=True):
        super().shutdown(wait=wait)
        if workers.runtime is not None:
            workers.runtime.shutdown()
            workers.runtime = None


def start_scheduler(settings: Settings) -> BackgroundScheduler:
    if not settings.scheduler_enabled:
        return None
    zone = ZoneInfo(settings.scheduler_timezone)
    workers.runtime = workers.SchedulerRuntime(settings.scheduler_workers_per_module)
    scheduler = ManagedScheduler(timezone=zone, job_defaults={"misfire_grace_time": 30})
    workers.runtime.scheduler = scheduler
    modules = []
    if settings.retirement_scheduler_enabled:
        modules.append(('retirement-reports', run_due_reports))
    if settings.payroll_scheduler_enabled:
        from app.payroll_scheduler import run_due_payroll_reports
        modules.append(('payroll-reports', run_due_payroll_reports))
    if settings.process_validator_scheduler_enabled:
        from app.process_validator_scheduler import run_due_audits
        modules.append(('process-validator', run_due_audits))
    for name, callback in modules:
        scheduler.add_job(callback, "interval", seconds=30, args=(settings, zone),
                          next_run_time=datetime.now(UTC), id=name, max_instances=1, coalesce=True)
    def scheduling_event(event):
        if event.code == EVENT_JOB_EXECUTED:
            if workers.runtime is not None:
                workers.runtime.record('scheduler', event.job_id, state='callback_ok')
            return
        if workers.runtime is not None:
            workers.runtime.record('scheduler', event.job_id, state='missed_or_failed', eventCode=event.code)
        logger.warning('Scheduler callback %s missed/failed/skipped (event %s).', event.job_id, event.code)
    scheduler.add_listener(scheduling_event, EVENT_JOB_ERROR | EVENT_JOB_MISSED | EVENT_JOB_MAX_INSTANCES | EVENT_JOB_EXECUTED)
    try:
        scheduler.start()
    except Exception:
        workers.runtime.shutdown()
        workers.runtime = None
        raise
    return scheduler
