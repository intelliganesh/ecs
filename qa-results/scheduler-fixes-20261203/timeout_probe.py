"""Local read-only diagnostic; preserve a newly found cleanup defect as evidence."""
exec(open(__file__.replace('timeout_probe.py','inspect_local.py')).read().split('with engine.connect() as c:')[0])
import time
from app.scheduler_runtime import database_timeout
result={};connection=engine.connect();start=time.monotonic()
try:
 assert connection.execute(text('SELECT DB_NAME()')).scalar_one()=='ecs';connection.rollback()
 try:
  with database_timeout(connection,1):connection.execute(text("WAITFOR DELAY '00:00:03'; SELECT 1"))
  result['timedOut']=False
 except Exception as exc:
  chain=[];e=exc
  while e is not None and len(chain)<5:chain.append({'type':type(e).__name__,'message':str(e)[:350]});e=e.__context__
  result={'timedOut':any('HYT00' in x['message'] for x in chain),'cleanupMaskedOriginalError':'closed connection' in str(exc).lower(),'elapsedSeconds':round(time.monotonic()-start,3),'exceptionChain':chain}
finally:
 connection.invalidate();connection.close()
with engine.connect() as healthy:result['newConnectionSelectSucceeded']=healthy.execute(text('SELECT 1')).scalar_one()==1
(OUT/'actual-timeout.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))
