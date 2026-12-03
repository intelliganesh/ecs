from pathlib import Path
import json,csv,statistics,math
from collections import Counter
OUT=Path(__file__).resolve().parent
rows={f'TC{i:03}':{'id':f'TC{i:03}','status':'Not Executed','layer':'','reason':'Not reached in this execution session; no pass claimed.','evidence':''} for i in range(1,145)}
for name in ['api-results.json','business-results.json','error-results.json']:
 for item in json.loads((OUT/name).read_text()):
  rows[item['id']].update(item,layer='ASGI + actual local SQL Server (fault doubles where stated)',evidence=f"evidence/{item['id']}.json",reason=item.get('error') or 'Assertions passed for the executed variants in the evidence.')
# Two probes asserted proposed safeguards, not an agreed legacy requirement.
for id,reason in [('TC126','Stale overwrite reproduced (HTTP 200). Conflict detection/legacy parity requirement is unconfirmed; provisional 409 oracle is not accepted as a confirmed migration defect.'),('TC105','Changed recipient was used on Send after Preview. Preview binding is not an agreed requirement; evidence retained for business decision.')]:
 rows[id].update(status='Blocked',reason=reason,executedProbe=True)
browser_pass={
46:'200 synthetic frequency options plus clear option; search selected long label and stayed within viewport',53:'Punctuation, leading whitespace and case-varied filters exercised',60:'Replacing response datasets across reload reset counts/selection without stale row actions',70:'Delayed Save double-click produced one create and one saved QA case; separate duplicate retry behaviour tested',118:'Partial SMTP UI showed retry count and disabled Send; completed fresh Preview re-enabled Send',127:'Response failure injected after Save; retry hit unique-name error and list reconciliation showed one case; raw TCP loss not tested',137:'Table body scrolled 222px while header remained at y=391; form and message sections scrolled during interaction',139:'Script/image markup rendered as text; no injected img/script nodes or dialog',138:'Loading, disabled/busy, empty, error, success and partial delivery feedback inspected',
1:'Menu navigation to Process Validator',2:'Add, Cancel, Edit and reopen saved case',8:'Unsaved Cancel discarded values and did not save',9:'Refresh and Back/Forward discard draft without saving',10:'Reload removes response-only preview',11:'Two tabs retained independent filters/selections',
27:'Uncommitted To draft persisted once on Save and reopened as chip',28:'Paste replaced selected old draft with two committed addresses',32:'Remove button and empty-input Backspace removed chips; last To omission showed error',
39:'QUARTER search found quarterly option; all labels selected',40:'No matching search showed No matches and recovered',41:'ArrowDown/Enter/Escape worked; Tab restored to Description',
49:'0,1,9,10,11,20,21 API response fixtures rendered expected pages/counts',50:'Previous/Next clicked, boundaries disabled, selection cleared',51:'Eight sort actions verified; mixed status ascending also checked',52:'All sixteen filter-presence combinations checked',54:'No-match state and clear inputs restored results',55:'A→B single selection and deselection checked',56:'Filtering selected row away cleared selection and disabled Edit',57:'Enabled, Disabled and Not set displayed from synthetic API responses',
121:'Delayed Run double-click produced exactly one POST and one QA snapshot',122:'Preview and Send double-clicks produced one request per action, not duplicate messages',
135:'390px Add form and dashboard, 768px dashboard, 1280px dashboard and normal desktop checked; other viewport combinations not certified'}
for n,reason in browser_pass.items():
 id=f'TC{n:03}';rows[id].update(title=rows[id].get('title') or reason,status='Passed',layer='Chrome real UI; real SQL or explicitly described API response fixture',reason=reason,evidence='evidence/browser-observations.json; evidence/browser-api.ndjson')
rows['TC058'].update(title='List error recovery including malformed response',status='Failed',layer='Chrome + injected API responses',reason='HTTP 503 Retry recovered; HTTP 200 with object instead of array caused blank screen and TypeError: rows.filter is not a function.',evidence='evidence/browser-observations.json')
blocked={
6:'No defined user/role/ownership policy or legacy role fixture; authentication gap is separately reproduced.',
12:'Unknown subroute rendered Add. Intended unknown-route contract/legacy parity is unspecified; classified as UX clarification, not a new-feature bug.',
22:'A complete expected key-validity/uniqueness policy is missing; key-based behaviour is tested in TC094/104.',
31:'Mailbox case and cross-To/CC deduplication policy not agreed; exact duplicate handling tested.',
48:'Scheduling is unintegrated and enabling SQL Agent work is prohibited by this exercise.',
80:'Source-schema/permission removal was not performed against shared local objects; a mocked helper test covers missing-source rejection only.',
96:'Historical template/key versioning policy is not agreed. Current-template behaviour is measured in TC103.',
120:'Actual external delivery explicitly prohibited; SMTP simulated only.',
123:'True simultaneous DB execution not certified: fixtures are uncommitted rollback transactions and browser QA serializes its connection.',
124:'Cross-process notification locking needs dedicated independent SQL test instance; no such instance was provisioned under fixed-object constraints.',
125:'Cross-connection lock/wait test could interfere with shared local objects; not executed.',
128:'Refresh during delayed Run was tested; close-tab during Send and full outcome reconciliation were not completed.',
129:'Live cross-connection contention/load could affect unrelated local users; not executed.',
130:'Simultaneous edit-during-SMTP not executed; sequential preview/send recipient change reproduced in TC105.',
131:'Killing DB/backend during commit/SMTP risks unrelated work; not performed.',
132:'Persistent history feature does not exist; no new history feature is counted as a bug.',
133:'Dropdown keyboard and focus were tested, but complete keyboard traversal of every screen/state was not completed.',
134:'No screen-reader session was available; required-To DOM association was independently tested as PVX001.',
136:'Actual browser 200–400% zoom matrix was not executed; viewport resizing is not counted as zoom.',
138:'Normal loading/error/empty/success states were tested; complete visual partial-delivery/fault-state matrix remains incomplete.',
141:'Only bounded backend timings were measured; no agreed SLA or large-configuration load test.',
142:'Dropdown and basic rendering exercised; no large-catalog performance/SLA test.',
143:'10,001-row and >10 MiB boundaries exercised; heap/resource soak profiling not performed.',
144:'Shared-local database lock/load stress not safely isolated; not executed.'}
for n,reason in blocked.items():
 id=f'TC{n:03}'
 if rows[id]['status']=='Not Executed':rows[id].update(status='Blocked',reason=reason)
rows['PVX001']={'id':'PVX001','title':'Empty required To input does not expose its error programmatically','status':'Failed','layer':'Chrome DOM after empty Save','reason':'aria-invalid=false; aria-describedby=null while visible error says This field is required.','evidence':'evidence/browser-observations.json'}
rows['PVX002']={'id':'PVX002','title':'Legacy application UI parity comparison','status':'Blocked','layer':'Discovery','reason':'No runnable legacy clone URL, source UI or reference automation was supplied/found; existing SQL/SP contracts were tested instead.','evidence':''}
summary=Counter(row['status'] for row in rows.values())
metrics=[]
for file in (OUT/'evidence').glob('TC*.json'):
 for req in json.loads(file.read_text()).get('requests',[]):metrics.append(req)
latencies=sorted(r['ms'] for r in metrics)
stats={'requestCount':len(metrics),'medianMs':statistics.median(latencies),'p95Ms':latencies[math.ceil(len(latencies)*.95)-1],'maxMs':max(latencies),'definition':'ASGI request duration including actual local DB work and fault simulations; not browser/network SLA, not a load test.'}
(OUT/'case-status.json').write_text(json.dumps(list(rows.values()),indent=2,default=str))
with (OUT/'test-results.csv').open('w',newline='') as f:
 w=csv.DictWriter(f,fieldnames=['id','title','status','layer','reason','evidence'],extrasaction='ignore');w.writeheader();w.writerows(rows.values())
(OUT/'summary.json').write_text(json.dumps({'catalogCases':len(rows),'executedToVerdict':summary['Passed']+summary['Failed'],'counts':dict(summary),'supportingChecks':{'backendMockedPassed':30,'frontendSSRPVPASSED':2,'unrelatedFrontendSkipped':9},'timings':stats},indent=2))
print(json.dumps({'counts':dict(summary),'catalogCases':len(rows),'executedToVerdict':summary['Passed']+summary['Failed'],'timings':stats},indent=2))
