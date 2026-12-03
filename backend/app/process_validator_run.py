"""Local manual audit snapshots; no Agent operations or notification delivery."""
from datetime import date, datetime, timezone
from decimal import Decimal
import re
import xml.etree.ElementTree as ET

from fastapi import HTTPException
from sqlalchemy import text
from app.scheduler_runtime import database_cursor
from app.audit_execution import mark_audit_stage
from sqlglot import parse, exp
from sqlglot.errors import SqlglotError

MAX_ROWS = 10000
PREVIEW_ROWS = 100
MAX_XML_BYTES = 10 * 1024 * 1024
SOURCES = frozenset({'employee_benefit_enrollments', 'benefit_plans', 'other_earn',
                     'other_earn_oeearn', 'employee_per', 'employee_com', 'client_details'})
# Fail closed: only this explicitly supported SELECT expression subset may run.
# Unknown functions, commands, SELECT INTO, external sources and hints are rejected.
NODES = frozenset('''select from table identifier tablealias column alias join where
    literal null boolean and or not eq neq gt gte lt lte is in between like ilike
    paren add sub mul div mod neg distinct order ordered group having limit offset
    star cast datatype datatypeparam coalesce count sum avg min max case if'''.split())


def validate_rule(sql):
    try:
        statements = parse(sql, read='tsql')
    except (SqlglotError, RecursionError) as exc:
        raise HTTPException(422, 'The saved SQL is not a supported SELECT statement.') from exc
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        raise HTTPException(422, 'Manual Run supports one SELECT statement only.')
    tree = statements[0]
    if any(node.key not in NODES for node in tree.walk()):
        raise HTTPException(422, 'The saved SELECT contains an unsupported operation. It was not executed.')
    tables = list(tree.find_all(exp.Table))
    if not tables or any(not isinstance(t.this, exp.Identifier) or t.catalog.lower() != 'prism'
                         or t.db.lower() != 'export' or t.name.lower() not in SOURCES for t in tables):
        raise HTTPException(422, 'Manual Run supports the seven local PRISM.EXPORT source tables only.')
    return {table.name.lower() for table in tables}


def display_value(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    raise HTTPException(422, 'The SELECT returned an unsupported value type.')


def xml_name(name):
    # SQL Server FOR XML-style escaping, including literal escape-like names.
    result = ''
    for index, char in enumerate(name):
        valid = char.isascii() and (char.isalpha() or char == '_' or (index > 0 and (char.isdigit() or char in '.-')))
        if char == '_' and re.match(r'_x[0-9A-Fa-f]{4,8}_', name[index:]):
            valid = False
        result += char if valid else f'_x{ord(char):04X}_'
    return result


def snapshot_xml(columns, rows):
    fragments = []
    total = 0
    for values in rows:
        row = ET.Element('row')
        for name, value in zip(columns, values):
            child = ET.SubElement(row, xml_name(name))
            if value is None:
                child.set('xmlns:xsi', 'http://www.w3.org/2001/XMLSchema-instance')
                child.set('xsi:nil', 'true')
            else:
                rendered = str(display_value(value))
                if any(ord(c) < 32 and c not in '\t\r\n' for c in rendered):
                    raise HTTPException(422, 'A result contains characters unsupported by XML snapshots.')
                child.text = rendered
        fragment = ET.tostring(row, encoding='unicode')
        total += len(fragment.encode('utf-8'))
        if total > MAX_XML_BYTES:
            raise HTTPException(422, 'Result exceeds the 10 MB manual-run limit; no snapshot was saved.')
        fragments.append(fragment)
    return ''.join(fragments)


def run_snapshot(connection, audit):
    sources = validate_rule(audit['sqlStatement'])
    for name in sources:
        exists = connection.execute(text('''SELECT COUNT(*) FROM PRISM.sys.tables t
            INNER JOIN PRISM.sys.schemas s ON s.schema_id=t.schema_id
            WHERE s.name='EXPORT' AND t.name=:name'''), {'name': name}).scalar()
        if exists != 1:
            raise HTTPException(422, 'A required local PRISM.EXPORT source table is unavailable.')
    with database_cursor(connection, 30, driver_cursor=True) as cursor:
        mark_audit_stage('processing')
        cursor.execute(audit['sqlStatement'])
        if not cursor.description:
            raise HTTPException(422, 'The rule did not return a tabular result.')
        columns = [col[0] for col in cursor.description]
        if any(not name for name in columns) or len({name.lower() for name in columns}) != len(columns):
            raise HTTPException(422, 'Result columns must have unique, nonempty names; no snapshot was saved.')
        rows = cursor.fetchmany(MAX_ROWS + 1)
        if len(rows) > MAX_ROWS:
            raise HTTPException(422, 'Result exceeds 10,000 rows; no snapshot was saved.')
        if cursor.nextset():
            raise HTTPException(422, 'Only one result set is supported; no snapshot was saved.')
    xml = snapshot_xml(columns, rows)
    ran_at = datetime.now(timezone.utc)
    mark_audit_stage('snapshot_write')
    result = connection.execute(text('''INSERT INTO dbo.SYD_AUDIT_DATA
        (MASTER_AUDIT_ID, AUDIT_INFO, AUDIT_RUN_DATE, SQL_KEY, AUDIT_FLAG)
        OUTPUT INSERTED.AUDIT_ID
        VALUES (:audit_id, CAST(:xml AS XML), :ran_at, :sql_key, 'N')'''), {
            'audit_id': audit['id'], 'xml': xml, 'ran_at': ran_at.replace(tzinfo=None), 'sql_key': audit['sqlKey']})
    return {'auditId': audit['id'], 'auditName': audit['auditName'], 'runId': int(result.scalar_one()),
            'ranAt': ran_at.isoformat(), 'rowCount': len(rows), 'columns': columns,
            'previewRows': [[display_value(value) for value in row] for row in rows[:PREVIEW_ROWS]],
            'previewTruncated': len(rows) > PREVIEW_ROWS, 'mailSent': False}
