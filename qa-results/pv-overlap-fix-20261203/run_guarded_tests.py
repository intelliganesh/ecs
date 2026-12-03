"""No server startup, real DB connection or real SMTP delivery is permitted."""
from pathlib import Path
import os,sys,unittest,json,time
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
os.environ.update(MAIL_ENABLED='false',SCHEDULER_ENABLED='false',PAYROLL_SCHEDULER_ENABLED='false',PROCESS_VALIDATOR_SCHEDULER_ENABLED='false',DB_HOST='127.0.0.1',DB_NAME='ecs')
sys.path.insert(0,str(ROOT/'backend'))
def main():
 patterns=['test_audit_execution_outcomes.py','test_database_timeout_cleanup.py','test_scheduler_safety_fixes.py','test_scheduler_hardening.py','test_report_scheduler.py','test_retirement*.py','test_payroll_builder.py','test_process_validator*.py','test_error_logging.py','test_report_extensions.py']
 results=[]
 with patch('pyodbc.connect',side_effect=AssertionError('Real DB connection prohibited during QA')) as db_guard,patch('smtplib.SMTP',side_effect=AssertionError('Real SMTP prohibited')) as smtp_guard,patch('smtplib.SMTP_SSL',side_effect=AssertionError('Real SMTP prohibited')) as ssl_guard:
  for pattern in patterns:
   suite=unittest.defaultTestLoader.discover(str(ROOT/'backend/tests'),pattern=pattern)
   start=time.perf_counter()
   with (Path(__file__).parent/(pattern.replace('*','all')+'.log')).open('w') as log:
    result=unittest.TextTestRunner(stream=log,verbosity=2).run(suite)
   item={'group':pattern,'executed':result.testsRun,'failed':len(result.failures),'errors':len(result.errors),'skipped':len(result.skipped),'elapsedSeconds':round(time.perf_counter()-start,3)}
   results.append(item);print(item,flush=True)
  safety={'blockedDbAttempts':db_guard.call_count,'blockedSmtpAttempts':smtp_guard.call_count+ssl_guard.call_count,'realConnectionsAllowed':False,'liveSchedulerStarted':False,'isolatedSchedulerCallbacksTested':True}
  (Path(__file__).parent/'test-safety.json').write_text(json.dumps(safety,indent=2))
 (Path(__file__).parent/'guarded-test-results.json').write_text(json.dumps(results,indent=2))
 assert not any(r['failed'] or r['errors'] for r in results)

if __name__ == '__main__':main()
