from runtime_probe import *
from sqlalchemy.exc import SQLAlchemyError

def test():
 settings=cfg('db-boundary');calls=[]
 @contextmanager
 def begin():
  calls.append(1)
  if len(calls)==2:raise SQLAlchemyError('controlled database outage on notification connection')
  yield MagicMock()
 engine=NS(url=NS(host='127.0.0.1',database='ecs',port=1433),begin=begin)
 with patch.object(api,'engine',engine),patch.object(api,'get_settings',return_value=settings),patch.object(api,'_details',return_value={}),patch.object(api,'run_snapshot',return_value={'runId':1601,'rowCount':1}):result=api.run_audit_case(1601)
 check(result['runId']==1601 and result['notificationError'] and result['mailSent'] is False)
 return {'savedRunReturned':True,'notificationFailureReported':True,'result':result,'realApplicationConnectionBoundaryUsed':True,'realDatabaseConnections':0}
record('RT-PV-POSTSAVE-NOTIFICATION-DB-FAILURE',test)
(OUT/'db-boundary-results.json').write_text(json.dumps(RESULTS,indent=2));print(json.dumps(RESULTS,indent=2))
