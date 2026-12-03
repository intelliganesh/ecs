from runtime_probe import *

def test():
 settings=cfg('health-running-incomplete');runtime=w.SchedulerRuntime(1);w.runtime=runtime
 try:
  for module in ['retirement','payroll','process-validator']:runtime.record(module,0,state='discovery_ok')
  path=slot_file(settings,'retirement',1802,AT).with_suffix('.meta');path.parent.mkdir(parents=True,exist_ok=True);path.write_text('{}')
  result=scheduler_health(settings);(OUT/'health-invalid-metadata-evidence.json').write_text(json.dumps(result,indent=2))
  check(result['status']=='degraded',f"status={result['status']}; incomplete execution metadata was not flagged")
  return result
 finally:runtime.shutdown();w.runtime=None
record('RT-HEALTH-INCOMPLETE-METADATA',test)
(OUT/'health-results.json').write_text(json.dumps(RESULTS,indent=2));print(json.dumps(RESULTS,indent=2))
