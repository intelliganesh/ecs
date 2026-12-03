"""Audit Case configuration and local manual Run APIs. No Agent jobs; notification delivery is explicitly gated.

Catalog query text is preserved on disk. Only the database qualifier is mapped
to the approved configured target at runtime. Syd_Testing permits reads only;
configuration writes remain restricted to local ecs. Syd is never accessed.
"""
from contextlib import contextmanager
from typing import Annotated
from pathlib import Path
import logging
import re
import xml.etree.ElementTree as ET

from fastapi import APIRouter, HTTPException, Header
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from pyodbc import Error as OdbcError, IntegrityError as OdbcIntegrityError

from app.process_validator_notifications import process_notifications
from app.process_validator_run import run_snapshot
from app.core.config import get_settings
from app.db import engine
from app.report_mail import EMAIL_PATTERN
from app.scheduler_runtime import database_timeout
from app.routers.retirement_builder import _execute_identity_query

router = APIRouter(prefix="/process-validator", tags=["process-validator"])
logger = logging.getLogger(__name__)
_catalog = ET.parse(Path(__file__).resolve().parents[2] / "query.brl").getroot()
# Query 23 is used only after fully accepted notification delivery, never by CRUD.
QUERIES = {
    int(node.attrib["sqlid"]): (node.text or "").strip()
    for node in _catalog.findall("sql")
    if node.attrib.get("sqlid") in {str(i) for i in range(15, 24)}
}


def _statement(number, params=None, *, database=None):
    database = database or get_settings().db_name
    if database.lower() not in {"ecs", "syd_testing"}:
        raise HTTPException(503, "Process Validator supports local ecs or read-only Syd_Testing only.")
    if database.lower() == "syd_testing" and number not in {15, 16, 19, 22}:
        raise HTTPException(403, "Syd_Testing is read-only. Configuration writes are allowed only in local ecs.")
    query = re.sub(r"\[Syd\](?=\s*\.)", f"[{database}]", QUERIES[number], flags=re.I)
    values = params or {}
    for name in sorted(values, key=len, reverse=True):
        query = query.replace(f"'@{name}'", f":{name}")
        query = re.sub(rf"@{re.escape(name)}\b", f":{name}", query)
    return text(query), values


def _execute(connection, number, params=None):
    statement, values = _statement(number, params, database=connection.engine.url.database)
    return connection.execute(statement, values)


@contextmanager
def _connection(*, write=False):
    settings = get_settings()
    # Detect stale startup settings before opening any database connection.
    allowed_hosts = {"127.0.0.1", "localhost", "::1"}
    host = (engine.url.host or "").lower()
    database = (engine.url.database or "").lower()
    if (host != settings.db_host.lower() or database != settings.db_name.lower()
            or (engine.url.port or 1433) != settings.db_port):
        raise HTTPException(503, "Database settings changed. Restart the backend before using Process Validator.")
    local = host in allowed_hosts and database == "ecs"
    if not local and database != "syd_testing":
        raise HTTPException(503, "Process Validator supports local ecs or read-only Syd_Testing only. Syd is blocked.")
    if write and not local:
        raise HTTPException(403, "Syd_Testing is read-only. Configuration writes are allowed only in local ecs.")
    try:
        with (engine.begin() if write else engine.connect()) as connection:
            with database_timeout(connection, getattr(settings, 'scheduler_db_timeout_seconds', 30)):
                yield connection
    except (IntegrityError, OdbcIntegrityError) as exc:
        original = exc.orig if isinstance(exc, IntegrityError) else exc
        # SQL Server duplicate-key errors can come from the raw identity cursor
        # or SQLAlchemy. Other integrity errors must not be called duplicates.
        if re.search(r"\b(?:2601|2627)\b", str(original)):
            raise HTTPException(409, "Audit Name already exists") from exc
        raise HTTPException(409, "The Audit Case conflicts with existing data.") from exc
    except (SQLAlchemyError, OdbcError) as exc:
        raise HTTPException(503, "Unable to access Audit Case configuration.") from exc


class AuditCaseInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    auditName: str = Field(min_length=1, max_length=50)
    frequency: str = Field(min_length=1, max_length=2)
    description: str = Field(default="", max_length=500)
    emailSubject: str = Field(min_length=1, max_length=200)
    emailBody: str = Field(min_length=1, max_length=1000)
    sqlKey: str = Field(min_length=1, max_length=500)
    sqlStatement: str = Field(min_length=1, max_length=5000)
    to: str = Field(min_length=1, max_length=500)
    cc: str = Field(default="", max_length=500)

    @field_validator("*", mode="before")
    @classmethod
    def storage_characters(cls, value):
        # Existing audit varchar columns use SQL_Latin1_General_CP1_CI_AS
        # (Windows-1252). Reject lossy conversion rather than replacing text.
        if isinstance(value, str):
            try:
                value.encode("cp1252", errors="strict")
            except UnicodeEncodeError as exc:
                raise ValueError("Contains unsupported characters. Use characters supported by the database's Windows-1252 text storage; emoji and most non-Western scripts cannot be saved.") from exc
        return value

    @field_validator("auditName", "frequency", "emailSubject", "emailBody", "sqlKey", "sqlStatement")
    @classmethod
    def required_text(cls, value):
        if not value.strip():
            raise ValueError("This field is required.")
        # Keep SQL and template whitespace/multiline content intact.
        return value

    @field_validator("to", "cc")
    @classmethod
    def addresses(cls, value, info):
        addresses = list(dict.fromkeys(part.strip() for part in re.split(r"[,;\r\n]", value) if part.strip()))
        if info.field_name == "to" and not addresses:
            raise ValueError("Enter at least one To email address.")
        if any(len(address) > 254 or len(address.partition("@")[0]) > 64
               or not EMAIL_PATTERN.fullmatch(address) for address in addresses):
            raise ValueError("Enter valid email addresses.")
        result = ", ".join(addresses)
        if len(result) > 500:
            raise ValueError("Email addresses must fit within 500 characters.")
        return result


def _frequency_rows(connection):
    return sorted(_execute(connection, 16).mappings().all(), key=lambda row: row["FREQ_SEQ_NO"])


def _details(connection, audit_id):
    rows = _execute(connection, 22, {"AUD_ID": audit_id}).mappings().all()
    if not rows:
        raise HTTPException(404, "Audit Case not found or its frequency is unavailable.")
    recipients = _execute(connection, 19, {"AUD_ID": audit_id}).mappings().all()
    # Query 21 updates by AUDIT_ID, not NOTIFYTO_ID. Never overwrite several rows.
    if len(recipients) > 1:
        raise HTTPException(409, "This Audit Case has multiple notification configurations; the current single-form editor cannot safely update it.")
    row = rows[0]
    recipient = recipients[0] if recipients else {}
    return {
        "id": int(row["AUDIT_ID"]), "auditName": row["AUDIT_NAME"] or "",
        "frequency": (row["FREQUENCY"] or "").strip(), "frequencyName": row["FREQ_NAME"] or "",
        "description": row["AUDIT_DESC"] or "", "emailSubject": row["EMAIL_HEADER"] or "",
        "emailBody": row["EMAIL_BODY"] or "", "sqlKey": row["SQL_KEY"] or "",
        "sqlStatement": row["SQL_TEXT"] or "", "status": row["JOB_STATUS"],
        "to": recipient.get("NOTIFY_TO_MAIL") or "", "cc": recipient.get("NOTIFY_CC_MAIL") or "",
    }


@router.get("/frequencies")
def frequencies():
    with _connection() as connection:
        return [{"value": (row["FREQ_FLAG"] or "").strip(), "label": row["FREQ_NAME"] or "",
                 "sequence": row["FREQ_SEQ_NO"]} for row in _frequency_rows(connection)]


@router.get("/audit-cases")
def list_audit_cases():
    with _connection() as connection:
        return [{"id": int(row["AUDIT_ID"]), "auditName": row["AUDIT_NAME"] or "",
                 "emailSubject": row["EMAIL_HEADER"] or "", "frequency": (row["FREQUENCY"] or "").strip(),
                 "frequencyName": row["FREQ_NAME"] or "", "status": row["JOB_STATUS"]}
                for row in _execute(connection, 15).mappings().all()]


@router.get("/audit-cases/{audit_id}")
def get_audit_case(audit_id: int):
    with _connection() as connection:
        return _details(connection, audit_id)


def _save(connection, payload, audit_id=None):
    flags = {(row["FREQ_FLAG"] or "").strip() for row in _frequency_rows(connection)}
    if payload.frequency not in flags:
        raise HTTPException(422, "Choose a configured frequency. The local frequency catalog must be populated before saving.")
    original = _details(connection, audit_id) if audit_id is not None else None
    params = {
        "AUD_NAME": payload.auditName.strip(), "AUD_MAIL_SUB": payload.emailSubject,
        "AUD_MAIL_BODY": payload.emailBody, "SQL_STMT": payload.sqlStatement,
        "FREQ_FLAG": payload.frequency, "USERID": "ESC", "JSTATUS": original["status"] if original else False,
        "SQL_KEY": payload.sqlKey, "AUD_DESC": payload.description,
    }
    # USERID is a service marker, not an assertion of authenticated user identity.
    # Status is preserved on edit; new cases are inactive. No Agent jobs are created.
    if audit_id is None:
        statement, values = _statement(17, params)
        audit_id = _execute_identity_query(connection, str(statement), values)
        if audit_id <= 0:
            raise HTTPException(500, "Audit Case identity was not returned.")
        notifications = []
    else:
        _execute(connection, 18, {**params, "AUD_ID": audit_id})
        notifications = _execute(connection, 19, {"AUD_ID": audit_id}).mappings().all()
        if len(notifications) > 1:
            raise HTTPException(409, "Multiple notification configurations cannot be safely edited with query 21.")
    _execute(connection, 21 if notifications else 20, {
        "AUD_ID": audit_id, "NOTIFY_NAME": (notifications[0]["NOTIFY_NAME"] if notifications else ""), "NOTIFY_TO_MAIL": payload.to, "NOTIFY_CC_MAIL": payload.cc,
    })
    return _details(connection, audit_id)


@router.post("/audit-cases", status_code=201)
def create_audit_case(payload: AuditCaseInput):
    with _connection(write=True) as connection:
        return _save(connection, payload)


@router.put("/audit-cases/{audit_id}")
def update_audit_case(audit_id: int, payload: AuditCaseInput):
    with _connection(write=True) as connection:
        return _save(connection, payload, audit_id)


@router.post("/audit-cases/{audit_id}/run")
def run_audit_case(audit_id: int, idempotency_key: Annotated[str | None, Header(alias='Idempotency-Key')] = None):
    from app.audit_execution import coordinated_run
    return coordinated_run(get_settings(), audit_id, idempotency_key, lambda: _run_audit_case(audit_id))


def _run_audit_case(audit_id: int):
    from app.audit_execution import mark_audit_stage
    mark_audit_stage('preparing')
    # A manual run never enables scheduling and is permitted for inactive cases.
    with _connection(write=True) as connection:
        result = run_snapshot(connection, _details(connection, audit_id))
    mark_audit_stage('saved')
    # Commit results before delivery: a notification failure must not lose the run.
    settings = get_settings()
    result.update(mailSent=False, notificationBatch=None, notificationError=None)
    if settings.mail_enabled:
        try:
            with _connection(write=True) as connection:
                batch = process_notifications(connection, settings,
                    lambda conn, item: _execute(conn, 23, {"AUD_ID": item}), send=True)
            result.update(mailSent=batch['accepted'] > 0, notificationBatch=batch)
        except HTTPException as exc:
            result['notificationError'] = str(exc.detail)
        except (OSError, ValueError, KeyError):
            logger.exception('Audit notification recovery state requires review.', extra={'job_id': audit_id})
            result['notificationError'] = 'Results were saved, but notification recovery state requires operator review.'
    return result


class NotificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    send: bool = False


@router.post("/notifications/process")
def notification_batch(payload: NotificationRequest):
    with _connection(write=True) as connection:
        return process_notifications(connection, get_settings(),
                                     lambda conn, audit_id: _execute(conn, 23, {"AUD_ID": audit_id}),
                                     send=payload.send)
