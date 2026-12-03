exec(open(__file__.replace('local_plan.py','inspect_local.py')).read().split('with engine.connect() as c:')[0])
with engine.connect() as c:
 for table,cols in [('payroll_job','jobid,jobfilename'),('SYD_AUDIT_INFO','AUDIT_ID,AUDIT_NAME,JOB_STATUS'),('SYD_AUDIT_DATA','AUDIT_ID,MASTER_AUDIT_ID,AUDIT_FLAG')]:
  print(table,[dict(x) for x in c.execute(text('SELECT '+cols+' FROM dbo.'+table)).mappings()])
 print('Nonfictional employee counts',c.execute(text("SELECT COUNT(*) FROM PRISM.EXPORT.EMPLOYEE_PER WHERE EE_ID NOT IN ('D00901','D00902','D00903') OR EE_ID IS NULL")).scalar_one())
