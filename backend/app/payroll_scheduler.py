"""Opt-in payroll scheduling using the existing procedure's scheduled contract."""

from contextlib import ExitStack
from datetime import datetime
import logging
from zoneinfo import ZoneInfo

from pyodbc import Error as OdbcError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings
from app.report_files import report_directory
from app.report_mail import send_subscribed_reports
from app.report_scheduler import _scheduled_slot
from app import scheduler_runtime as workers
from app.scheduler_runtime import database_timeout
from app.scheduler_state import execute_report_slot, pending_slots, GenerationNotStarted, note_scan, claimable_slot
from app.scheduler_calendar import next_builder_slot
from app.retirement_results import REPORT_EXTENSIONS, InvalidRun, ReportDateRange
from app.routers import payroll_builder as payroll


logger = logging.getLogger(__name__)
READ_ENABLED_SCHEDULES = text(str(payroll.shared.READ_ENABLED_SCHEDULES)
    .replace("dbo.rjob AS", "dbo.payroll_job AS")
    .replace("dbo.rjob_schedule_info", "dbo.payroll_schedule_info"))


def _run_scheduled_job(settings: Settings, job_id: int, slot: datetime, now: datetime) -> None:
    if not settings.scheduler_enabled or not settings.payroll_scheduler_enabled:
        return
    with payroll._run_lock:
        if job_id in payroll._running:
            return
        payroll._running.add(job_id)
    try:
        output = (report_directory(settings.report_output_dir) / "payroll" / "scheduled"
                  / str(job_id) / slot.strftime("%Y%m%dT%H%M%SZ"))
        def generate():
            started = False
            try:
                with ExitStack() as resources, payroll.engine.begin() as connection, database_timeout(connection, settings.scheduler_db_timeout_seconds):
                    if connection.execute(payroll.LOCK_JOB, {"jobid": job_id}).scalar_one_or_none() is None:
                        return None
                    schedule = connection.execute(payroll.READS["READ_SCHEDULE"], {"jobid": job_id}).mappings().first()
                    if schedule is None or _scheduled_slot(schedule, datetime.now(ZoneInfo(settings.scheduler_timezone))) != slot:
                        return None
                    job = payroll._read_job(connection, job_id)
                    if job is None or not job.general.enable:
                        return None
                    started = True
                    result = payroll._attempt_run(connection, job, ReportDateRange(), settings, resources,
                                                  scheduled=True, output=output)
                if isinstance(result, Exception):
                    raise result
                return job, result[1]
            except (SQLAlchemyError, OdbcError, OSError) as exc:
                if not started:
                    raise GenerationNotStarted() from exc
                raise
        def eligible():
            with payroll.engine.connect() as connection, database_timeout(connection, settings.scheduler_db_timeout_seconds):
                row = connection.execute(payroll.READS['READ_JOB'], {'jobid': job_id}).mappings().first()
                return row is not None and bool(row['isEnabled'])
        execute_report_slot(settings, 'payroll', job_id, slot, output, generate, eligible)
    finally:
        with payroll._run_lock:
            payroll._running.discard(job_id)


def run_due_payroll_reports(settings: Settings, zone: ZoneInfo) -> None:
    if not settings.scheduler_enabled or not settings.payroll_scheduler_enabled:
        return
    now = datetime.now(zone)
    try:
        with payroll.engine.connect() as connection, database_timeout(connection, settings.scheduler_db_timeout_seconds):
            schedules = connection.execute(READ_ENABLED_SCHEDULES).mappings().all()
    except (SQLAlchemyError, OdbcError):
        if workers.runtime is not None:
            workers.runtime.record('payroll', 0, state='discovery_failed')
        logger.exception("Could not read payroll schedules.")
        return
    if workers.runtime is not None:
        workers.runtime.record('payroll', 0, state='discovery_ok')
    note_scan(settings, 'payroll', datetime.now(zone))
    for schedule in schedules:
        job_id = schedule["jobid"]
        try:
            current = datetime.now(zone)
            slot = _scheduled_slot(schedule, current)
            upcoming = next_builder_slot(schedule, current)
            if workers.runtime is not None:
                workers.runtime.record('payroll', job_id, nextExecution=upcoming.isoformat() if upcoming else None)
            recovery = pending_slots(settings, 'payroll', job_id)
            target = recovery[0] if recovery else slot
            if claimable_slot(settings, 'payroll', job_id, target):
                workers.dispatch('payroll', job_id, _run_scheduled_job, settings, job_id, target, current)
        except (InvalidRun, OSError, SQLAlchemyError, OdbcError, ValueError):
            logger.exception("Scheduled payroll job %s failed.", job_id, extra={"job_id": job_id})
        except Exception:
            logger.exception('Unexpected payroll schedule error; remaining jobs continue.', extra={'job_id': job_id})
