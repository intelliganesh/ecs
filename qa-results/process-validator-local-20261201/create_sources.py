"""Create missing local PRISM.EXPORT sources from supplied column metadata only."""
from pathlib import Path
import json
import hashlib
import re
from datetime import date
from decimal import Decimal
import pyodbc
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
v = dotenv_values(ROOT / 'backend/local_demo/.env')
assert v['DB_HOST'] == '127.0.0.1' and v['DB_NAME'] == 'ecs'
assert v.get('DB_PORT', '1433') == '1433'
connection_string = ('DRIVER={' + v['MSSQL_DRIVER'] + '};SERVER=127.0.0.1,1433;DATABASE=ecs;UID='
                     + v['DB_USER'] + ';PWD={' + v['DB_PASSWORD'].replace('}', '}}') + '};TrustServerCertificate=yes')

def columns(spec):
    result = []
    for token in spec.split():
        name, datatype = token.split(':')
        nullable = not datatype.endswith('!')
        datatype = datatype.rstrip('!')
        if datatype.isdigit(): datatype = 'varchar(' + datatype + ')'
        if datatype == 'max': datatype = 'varchar(max)'
        if datatype == 'money2': datatype = 'numeric(19,2)'
        result.append((name, datatype, nullable))
    return result

specs = {
'EMPLOYEE_BENEFIT_ENROLLMENTS': columns('''
u2_id:255! AUTO_ENROLL_DATE:date Ben_Cov_End_Date:date Ben_Cov_Start_Date:date
Ben_Plan_ID:255 Ben_Status_Code:20 CHANGE_DATE:date CHANGE_TIME:5 COBRA_START_DATE:date
Carrier_Emp_ID:255 Client_ID:15 DENT_PLAN_NO:10 DOCTOR_NAME:30 Dedn_Start_Date:date
Dedn_Stop_Date:date Doctor_ID:28 Doctor_Seen_By_YN:20 EE_BEN_ENROLLMENTS_pk:41 EE_ID:255
ELIG_REPORTED:date ENROLL_PKG_SENT:date GTL_OVER_START_DATE:date Network_Alt_Calc_ID:20
Network_ID:20 OVRD_COVER_END:date PREPAY_REFUNDED:1 PROCESS_TERM_FLG:1 PROVIDER_ID:12
Plan_No:20 REFUND_CLIENT_BILL:money2 REFUND_COV_DATE:date REFUND_COV_PERIOD:6
REFUND_EE_CONTRIB:money2 REFUND_INS_COST:money2 Reported_To_Carrier_YN:20 Section_125_YN:20
WAIVE_REASON_CODE:1 Waive_Reason_Desc:max time_stamp:datetime u2_checksum:25
'''),
'OTHER_EARN': columns('''u2_id:255! BATCH_NO:10 CLIENT_ID:20 EMPLOYEE_ID:20 time_stamp:datetime u2_checksum:25'''),
'OTHER_EARN_OEEARN': columns('''
OTHER_EARN_OEEARN_ID:255! u2_id:255! ACCT_CODE:17 ADD_TO_FOURK:1 AMOUNT:money2
CHECK_STUB_DESC:29 DED_PERIOD:5 FSA_LOGNO:5 FSA_PEND_AMT:money2 FSA_TYPE:6 FSA_YEAR:4
MOVE_TO_TS:7 PAY_CODE:20 START_DATE:date STATUS:1 STOP_DATE:date SUPPRESS_ALLOCATION:1 time_stamp:datetime
'''),
}
source = Path('/Users/apple/.codex/attachments/381e9a96-9a0f-4022-81a9-31a79c20a5b6/Pasted text.txt')
plan_columns = []
for line in source.read_text().splitlines():
    parts = line.split()
    if not parts: continue
    assert len(parts) == 6, parts
    name, dtype, length, precision, scale, nullable = parts
    if dtype == 'varchar': dtype += '(' + ('max' if length == '-1' else length) + ')'
    elif dtype in ('numeric', 'decimal'): dtype += '(' + precision + ',' + scale + ')'
    else: assert dtype in ('date', 'datetime'), dtype
    plan_columns.append((name, dtype, nullable == 'YES'))
specs['BENEFIT_PLANS'] = plan_columns
for name, cols in specs.items():
    assert len({x[0].lower() for x in cols}) == len(cols)
    for col, dtype, nullable in cols:
        assert re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*', col)
        assert re.fullmatch(r'(varchar\((?:max|[0-9]+)\)|numeric\([0-9]+,[0-9]+\)|date|datetime)', dtype)

def ddl(name, cols):
    return 'CREATE TABLE PRISM.EXPORT.[' + name + '] (\n' + ',\n'.join(
        '  [' + col + '] ' + dtype + (' NULL' if nullable else ' NOT NULL')
        for col, dtype, nullable in cols) + '\n)'

(OUT / 'source_tables.sql').write_text('-- Local 127.0.0.1 only. Run via guarded create_sources.py; existing tables are never replaced.\n\n' + '\n\n'.join(ddl(n, cs) + ';' for n, cs in specs.items()) + '\n')
catalog_hash = hashlib.sha256((ROOT / 'backend/query.brl').read_bytes()).hexdigest()
with pyodbc.connect(connection_string, autocommit=False) as c:
    cur = c.cursor()
    assert cur.execute('SELECT DB_NAME()').fetchone()[0] == 'ecs'
    assert cur.execute("SELECT COUNT(*) FROM sys.databases WHERE name='PRISM' AND state_desc='ONLINE'").fetchone()[0] == 1
    assert cur.execute("SELECT COUNT(*) FROM PRISM.sys.schemas WHERE name='EXPORT'").fetchone()[0] == 1
    preserved = {n:cur.execute('SELECT COUNT(*) FROM PRISM.EXPORT.['+n+']').fetchone()[0] for n in ['EMPLOYEE_PER','EMPLOYEE_COM','CLIENT_DETAILS']}
    modules = [tuple(r) for r in cur.execute('SELECT object_id,definition FROM sys.sql_modules ORDER BY object_id')]
    # Reuse one existing demo employee/client relationship without changing it.
    link = cur.execute('''SELECT TOP (1) EP.EE_ID, EC.Client_ID
        FROM PRISM.EXPORT.EMPLOYEE_PER EP
        INNER JOIN PRISM.EXPORT.EMPLOYEE_COM EC ON EC.EE_ID=EP.EE_ID
        INNER JOIN PRISM.EXPORT.CLIENT_DETAILS CD ON CD.Client_ID=EC.Client_ID
        WHERE EP.EE_ID IS NOT NULL AND EC.Client_ID IS NOT NULL
        ORDER BY EP.EE_ID, EC.Client_ID''').fetchone()
    assert link, 'No existing local employee/client relationship; no source objects have been created.'
    employee, client = link
    assert len(employee)<=20 and len(client)<=15
    created=[]
    for name, cols in specs.items():
        existing = cur.execute("SELECT COLUMN_NAME,DATA_TYPE,CHARACTER_MAXIMUM_LENGTH,NUMERIC_PRECISION,NUMERIC_SCALE,IS_NULLABLE FROM PRISM.INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA='EXPORT' AND TABLE_NAME=? ORDER BY ORDINAL_POSITION", name).fetchall()
        if existing:
            normalized=[]
            for col,dtype,length,precision,scale,nullable in existing:
                if dtype=='varchar':dtype+='('+('max' if length==-1 else str(length))+')'
                elif dtype in ('numeric','decimal'):dtype+='('+str(precision)+','+str(scale)+')'
                normalized.append((col.lower(),dtype,nullable=='YES'))
            assert normalized==[(col.lower(),dtype,nullable) for col,dtype,nullable in cols], 'Existing schema mismatch: '+name
        else:
            cur.execute(ddl(name,cols));created.append(name)
    prefix='PV_DEMO_OM_20261201'
    plan=prefix+'_MED'
    assert len(plan)<=27
    fixtures={
      'BENEFIT_PLANS': {'u2_id':plan,'BEN_PLAN_ID_pk':plan,'Ben_Plan_Desc':'Demo Medical Plan','Bill_Code':'MED'},
      'EMPLOYEE_BENEFIT_ENROLLMENTS':{'u2_id':prefix+'_BEN','EE_BEN_ENROLLMENTS_pk':prefix+'_BEN','EE_ID':employee,'Client_ID':client,'Ben_Plan_ID':plan,'Ben_Status_Code':'A','Dedn_Start_Date':date(2026,1,1),'Ben_Cov_Start_Date':date(2026,1,1)},
      'OTHER_EARN':{'u2_id':prefix+'_OE','CLIENT_ID':client,'EMPLOYEE_ID':employee,'BATCH_NO':'PVDEMO'},
      'OTHER_EARN_OEEARN':{'OTHER_EARN_OEEARN_ID':prefix+'_OEE','u2_id':prefix+'_OE','PAY_CODE':'OPTOUT','STATUS':'A','AMOUNT':Decimal('125.00'),'START_DATE':date(2026,1,1)},
    }
    seeded=[]
    for name, row in fixtures.items():
        key='OTHER_EARN_OEEARN_ID' if name=='OTHER_EARN_OEEARN' else 'u2_id'
        exists=cur.execute('SELECT COUNT(*) FROM PRISM.EXPORT.['+name+'] WHERE ['+key+']=?',row[key]).fetchone()[0]
        assert exists in (0,1), 'Ambiguous existing demo key'
        if not exists:
            cur.execute('INSERT INTO PRISM.EXPORT.['+name+'] ('+','.join('['+x+']' for x in row)+') VALUES ('+','.join('?' for _ in row)+')',*row.values())
            seeded.append(name)
    # Verify metadata, not by executing the saved rule or any procedure.
    for name, cols in specs.items():
        assert cur.execute("SELECT COUNT(*) FROM PRISM.INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA='EXPORT' AND TABLE_NAME=?",name).fetchone()[0]==len(cols)
    assert preserved=={n:cur.execute('SELECT COUNT(*) FROM PRISM.EXPORT.['+n+']').fetchone()[0] for n in preserved}
    assert modules==[tuple(r) for r in cur.execute('SELECT object_id,definition FROM sys.sql_modules ORDER BY object_id')]
    assert catalog_hash==hashlib.sha256((ROOT/'backend/query.brl').read_bytes()).hexdigest()
    c.commit()
    result={'server':'127.0.0.1:1433','sourceDatabase':'prism','schema':'EXPORT','createdTables':created,'columnCounts':{n:len(cols) for n,cols in specs.items()},'demoRowsAdded':seeded,'preservedExistingTableCounts':preserved,'savedRuleExecuted':False,'proceduresExecuted':False,'mailSent':False,'queryCatalogUnchanged':True,'ecsModuleDefinitionsUnchanged':True,'limitations':'Column names/types/lengths/nullability copied from supplied metadata; unspecified keys/indexes/defaults/collations not inferred. Existing source tables preserved.'}
    (OUT/'source_setup_result.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))
