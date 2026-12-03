import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import React from 'react'
import { renderToString } from 'react-dom/server'
import { createServer } from 'vite'
import react from '@vitejs/plugin-react'
const cacheDir=await mkdtemp(join(tmpdir(),'pv-fixes-'))
const vite=await createServer({configFile:false,cacheDir,plugins:[react()],server:{middlewareMode:true,hmr:false,ws:false,watch:null},appType:'custom'})
const {auditRequest}=await vite.ssrLoadModule('/src/processValidatorApi.ts')
const {EmailTagsInput}=await vite.ssrLoadModule('/src/App.tsx')
after(async()=>{await vite.close();await rm(cacheDir,{recursive:true,force:true})})
async function response(path,body,options={}) {
 const previous=globalThis.fetch
 globalThis.fetch=async()=>new Response(JSON.stringify(body),{status:200,headers:{'Content-Type':'application/json'}})
 try{return await auditRequest(path,options)}finally{globalThis.fetch=previous}
}
const row={id:1,auditName:'Fixture',emailSubject:'Subject',frequency:'D',frequencyName:'Daily',status:false}
const detail={...row,description:'',emailBody:'Name #3#',sqlKey:'#1#',sqlStatement:'SELECT EE_ID FROM PRISM.EXPORT.EMPLOYEE_PER',to:'qa@example.invalid',cc:''}
test('unexpected list payloads fail safely before rendering',async()=>{
 for(const body of [null,{},detail,'text',[null],[{...row,auditName:null}],[{...row,status:0}]])await assert.rejects(response('/audit-cases',body),/unexpected response/)
 assert.deepEqual(await response('/audit-cases',[]),[])
 assert.deepEqual(await response('/audit-cases',[row]),[row])
})
test('detail, catalog, Run and notification shapes validated',async()=>{
 for(const path of ['/frequencies','/audit-cases/1','/audit-cases/1/run','/notifications/process'])await assert.rejects(response(path,{}),/unexpected response/)
 assert.deepEqual(await response('/audit-cases/1',detail),detail)
 assert.deepEqual(await response('/audit-cases',detail,{method:'POST'}),detail)
 assert.deepEqual(await response('/frequencies',[{value:'D',label:'Daily',sequence:1}]),[{value:'D',label:'Daily',sequence:1}])
})
test('invalid JSON and network failures reject without rendering data',async()=>{
 const previous=globalThis.fetch
 try{
  globalThis.fetch=async()=>new Response('not json',{status:200});await assert.rejects(auditRequest('/audit-cases'),/invalid response/)
  globalThis.fetch=async()=>{throw new Error('Network unavailable')};await assert.rejects(auditRequest('/audit-cases'),/Network unavailable/)
 }finally{globalThis.fetch=previous}
})
test('required To error associated; optional existing callers unchanged',()=>{
 const props={value:'',draft:'',onChange:()=>{},ariaLabel:'To email address',validate:true}
 const html=renderToString(React.createElement(EmailTagsInput,{...props,errorId:'audit-to-error'}))
 assert.match(html,/aria-invalid="true"/);assert.match(html,/aria-describedby="audit-to-error"/)
 const optional=renderToString(React.createElement(EmailTagsInput,props))
 assert.match(optional,/aria-invalid="false"/);assert.doesNotMatch(optional,/aria-describedby=/)
 const invalid=renderToString(React.createElement(EmailTagsInput,{...props,value:'bad',errorId:'audit-to-error'}))
 assert.match(invalid,/aria-describedby="audit-to-error [^"]+"/)
})

test('Run accepts automatic notification results and preview modal has Back only',async()=>{
 const batch={mode:'delivery',mailEnabled:true,scope:'allPendingAudits',prepared:1,accepted:1,processedAudits:[1],failedAudits:[],noAlertAudits:[],notifications:[{auditId:1,to:['qa@example.invalid'],cc:[],subject:'Review',body:'Fictional details'}]}
 const run={auditId:1,auditName:'Fixture',runId:7,ranAt:'2026-12-03T12:00:00Z',rowCount:1,columns:['Employee'],previewRows:[['Fictional']],previewTruncated:false,mailSent:true,notificationBatch:batch,notificationError:null}
 assert.deepEqual(await response('/audit-cases/1/run',run),run)
 await assert.rejects(response('/audit-cases/1/run',{...run,notificationBatch:{}}),/unexpected response/)
 const {NotificationPreview}=await vite.ssrLoadModule('/src/ProcessValidatorScreen.tsx')
 const html=renderToString(React.createElement(NotificationPreview,{batch:{...batch,mode:'preview'},onBack:()=>{}}))
 assert.match(html,/<dialog/);assert.match(html,/Notification Preview/);assert.match(html,/>Back</);assert.doesNotMatch(html,/Send Notification/)
})

test('selected audit template preview works before Run and preserves saved placeholders',async()=>{
 const {NotificationPreview}=await vite.ssrLoadModule('/src/ProcessValidatorScreen.tsx')
 const template={...detail,auditName:'Optout and Medical',emailSubject:'Employee #1# review',emailBody:'The employee #3# #2# (#1#) has ACTIVE Medical and OptOut of $ #8#.\n#11#',to:'qa@example.invalid',cc:'copy@example.invalid'}
 assert.deepEqual(await response('/audit-cases/1',template),template)
 const html=renderToString(React.createElement(NotificationPreview,{template,onBack:()=>{}}))
 assert.match(html,/Email Template Preview/);assert.match(html,/Optout and Medical/);assert.match(html,/#3# #2# \(#1#\)/);assert.match(html,/#8#/);assert.match(html,/#11#/)
 assert.match(html,/qa@example.invalid/);assert.match(html,/copy@example.invalid/);assert.doesNotMatch(html,/No pending notifications|Send Notification/)
})
