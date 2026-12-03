from pathlib import Path
import sys,time,subprocess
out=Path(__file__).parent;end=time.monotonic()+900
while not (out/'shutdown.json').exists():
 if time.monotonic()>end:raise RuntimeError('Initial run did not finish safely; inspect controller log')
 time.sleep(1)
with (out/'recovery-controller.log').open('w') as log:
 result=subprocess.run([sys.executable,'-B',str(out/'recovery_probe.py')],stdout=log,stderr=subprocess.STDOUT)
raise SystemExit(result.returncode)
