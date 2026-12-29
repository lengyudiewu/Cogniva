// Runs the shipped entry points with fixture responses and a disposable headless profile.
import {createServer} from 'node:http'
import {mkdirSync,mkdtempSync,readFileSync,writeFileSync} from 'node:fs'
import {spawn} from 'node:child_process'
import {basename,resolve} from 'node:path'
import {once} from 'node:events'
import {fileURLToPath} from 'node:url'

const shell=process.env.HEADLESS_SHELL
if(!/^chrome-headless-shell(\.exe)?$/i.test(basename(shell||'')))throw Error('Set HEADLESS_SHELL')
const web=fileURLToPath(new URL('../web/',import.meta.url))
const output=resolve(process.env.CX_MEMORY_OUTPUT||fileURLToPath(new URL('../../screens/',import.meta.url)))
const scratch=resolve(output,'profiles')
mkdirSync(scratch,{recursive:true})
const types={css:'text/css',js:'text/javascript',svg:'image/svg+xml',png:'image/png'}
const packs=Object.fromEntries(['zh-CN','en'].map(k=>[k,JSON.parse(readFileSync(resolve(web,'locales',k+'.json')))]))
const server=createServer((req,res)=>{
 const name=req.url.slice(1)
 if(!name)return res.end(readFileSync(resolve(web,'index.html'),'utf8').replace('<head>','<head><script src="/fixture.js"></script>'))
 if(name==='fixture.js')return res.end('('+fixture.toString()+')()')
 if(name==='locales.js')return res.end('const languagePacks='+JSON.stringify(packs))
 if(/^[a-z0-9.-]+$/i.test(name)&&!name.includes('..')){
  try{
   const type=types[name.split('.').pop()]
   if(type)res.setHeader('Content-Type',type)
   return res.end(readFileSync(resolve(web,name)))
  }catch{}
 }
 res.writeHead(404).end()
})
server.listen(0,'127.0.0.1')
await once(server,'listening')
const url='http://127.0.0.1:'+server.address().port
const pause=(ms=50)=>new Promise(r=>setTimeout(r,ms))
async function until(read,label){
 for(let i=0;i<160;i++){const value=await read();if(value)return value;await pause()}
 throw Error(label)
}
try{
 for(const language of ['zh-CN','en'])for(const [width,height] of [[1280,900],[390,844]]){
  const profile=mkdtempSync(resolve(scratch,'cx-'))
  const child=spawn(shell,['--user-data-dir='+profile,'--disable-background-networking','--disable-gpu',
   '--no-first-run','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',
   '--remote-debugging-port=0','about:blank'],{windowsHide:true})
  let stderr=''
  child.stderr.setEncoding('utf8').on('data',data=>stderr+=data)
  let ws
  try{
   const port=await until(()=>stderr.match(/DevTools listening on ws:\/\/127\.0\.0\.1:(\d+)/)?.[1],'headless debugging port')
   const [tab]=await fetch('http://127.0.0.1:'+port+'/json/list').then(r=>r.json())
   ws=new WebSocket(tab.webSocketDebuggerUrl)
   await new Promise((success,fail)=>{ws.onopen=success;ws.onerror=fail})
   let seq=0
   const pending=new Map()
   ws.onmessage=({data})=>{
    const {id,result,error}=JSON.parse(data),entry=pending.get(id)
    if(entry){pending.delete(id);if(error)entry.reject(Error(error.message));else entry.accept(result)}
   }
   const cmd=(method,params={})=>new Promise((accept,reject)=>{
    pending.set(++seq,{accept,reject});ws.send(JSON.stringify({id:seq,method,params}))
   })
   const read=async expression=>(await cmd('Runtime.evaluate',{expression,returnByValue:true})).result.value
   await cmd('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:width<500})
   await cmd('Page.navigate',{url:url+'/#'+language})
   while(true){
    const stage=await until(()=>read('window.cxTestStage'),'fixture stopped')
    if(stage==='PASS')break
    if(stage.startsWith('FAIL'))throw Error(stage)
    await pause(200)
    const {data}=await cmd('Page.captureScreenshot',{format:'png'})
    writeFileSync(resolve(output,`${language}-${width}-${stage}.png`),Buffer.from(data,'base64'))
    await read('window.cxTestStage = ""; window.cxTestContinue(); true')
   }
   console.log(language,width,'PASS')
  }finally{
   ws?.close()
   child.kill()
   await once(child,'close')
  }
 }
}finally{server.close()}

function fixture(){
 localStorage.setItem('cogniva.language',location.hash.slice(1))
 const account={step:'check',desktopHash:'a'.repeat(64),zone:'UTC',zones:['UTC'],members:[],
  assistant:{active:true,profile:{name:'Demo'},model:{id:'mock'},channels:{}}}
 const request={machine:'Demo PC',code:'1234',projects:['demo'],allProjects:true,readOnly:true,online:true,
  memoryAvailable:true,memory:false,historyImport:false,memoryStatus:'off',threads:[],models:['mock']}
 const pc={tasks:[],request,memoryModel:true}
 const writes=[],errors=[],archiveReads=[]
 const sessionUri='viking://user/archive/sessions/import__codex__legacy'
 const savedSession={uri:sessionUri,title:'Keep the indigo proof',kind:'session',role:'archive'}
 const hit={...savedSession,segment:'archive_004',page:3,matchLine:43}
 let failSave=false,failPairStatus=false
 window.addEventListener('error',e=>errors.push(e.message))
 window.addEventListener('unhandledrejection',e=>errors.push(e.reason.message))
 window.fetch=async(url,options={})=>{
  const name=url.slice(5),data=JSON.parse(options.body||'{}')
  const response=(value,status=200)=>new Response(JSON.stringify(value),{status})
  switch(name){
   case 'state':return response(account)
   case 'codex/status':return failPairStatus?response({error:'No device status'},503):response(pc)
   case 'codex/approve':
    writes.push({name,...data})
    pc.device={...pc.request,memory:data.memory==='1',historyImport:data.historyImport==='1',memoryStatus:data.memory==='1'?'setup':'off'}
    delete pc.request
    return response({})
   case 'codex/memory':
    writes.push({name,...data})
    if(failSave)return response({error:'Fixture save failed'},409)
    Object.assign(pc.device,{memory:data.memory==='1',historyImport:data.historyImport==='1',memoryStatus:data.memory==='1'?'setup':'off'})
    return response(pc)
   case 'studio/status':return response({installed:true,online:true,live:{}})
   case 'studio/info':return response({roles:[],catalog:{}})
   case 'studio/chat-list':return response({items:[],folders:[]})
   case 'members/state':return response({phase:'new'})
   case 'portal/activity':return response({items:[],people:[]})
   case 'checks':return response({database:true,web:true,openbao:true,paperclip:true,openviking:true,assistant:true})
   case 'studio/go':account.step=data.step;return response({})
   case 'finish':account.step='home';return response({})
   case 'knowledge/list':return response({items:data.shelf==='sessions'?
    data.query==='indigo'?[hit,{...hit,uri:sessionUri.replace('import__codex__','cx-')}]:data.query?[]:[savedSession]:[],more:false})
   case 'knowledge/read':
    archiveReads.push(data)
    return response({...savedSession,segment:data.segment||'',page:Number(data.page||1),more:false,
     segments:['archive_004'],messages:[{role:'assistant',text:'Keep the indigo proof',line:data.segment?43:1}]})
   case 'knowledge/archive':return response({state:'running',enabled:true,generation:'fixture',sessions:0,messages:0,pending:0,
    device:{available:true,enabled:false,online:true,machine:'Demo PC'}})
   case 'knowledge/settings':return response({model:true})
   default:return response({items:[],folders:[]})
  }
 }
 const delay=(ms=40)=>new Promise(r=>setTimeout(r,ms))
 const get=s=>document.querySelector(s)
 const visible=el=>el?.getClientRects().length>0
 const assert=(condition,label)=>{if(!condition)throw Error(label)}
 const click=async s=>{
  const el=get(s);assert(visible(el)&&!el.disabled,'Unavailable '+s)
  el.click();await delay()
 }
 const snapshot=async(stage,selector)=>{
  get(selector)?.scrollIntoView({block:'center'})
  window.cxTestStage=stage
  await new Promise(r=>window.cxTestContinue=r)
 }
 const pairMemory='#cxBinding [name=memory]',pairHistory='#cxBinding [name=historyImport]'
 const manageMemory='#cxManageMemory [name=memory]',manageHistory='#cxManageMemory [name=historyImport]'
 const recheck='#cxBinding [data-desk=probe-pc]',save='#cxManageMemory [data-desk=memory]'
 const manageState=()=>get('#cxManageMemory [role=status]')?.textContent
 window.addEventListener('load',async()=>{
  try{
   await delay()
   assert(!get(pairMemory).checked&&!visible(get(pairHistory)),'Both consents default off')
   assert(get(pairMemory).offsetWidth<=24&&get(pairMemory).closest('label').offsetHeight<=36,'Checkbox and label fit the row')
   assert(!writes.length,'No approval on load')
   await snapshot('pair-default','.cxMemoryOptions')
   pc.request={...request,allProjects:false}
   await click(recheck)
   await click(pairMemory)
   assert(!get(pairHistory)&&get('#cxBinding').textContent.includes(msg('ui.cx_history_all')),'Scoped history unavailable')
   assert(get('#cxBinding').textContent.includes(msg('ui.cx_source_all')),'Scoped original lookup is explained')
   pc.request={...request}
   await click(recheck)
   assert(!get(pairMemory).checked,'Scoped draft does not carry into all-project approval')
   pc.memoryModel=false
   await click(recheck)
   assert(get(pairMemory).disabled&&!get('[data-desk=approve]').disabled,'No model does not block pairing')
   pc.memoryModel=true
   await click(recheck)
   await click(pairMemory)
   assert(visible(get(pairHistory))&&!get(pairHistory).checked,'History remains opt-in')
   await click(pairHistory)
   failPairStatus=true
   await click(recheck)
   assert(!get(pairMemory)&&!writes.length,'Unavailable status cannot approve')
   failPairStatus=false
   await click(recheck)
   assert(get(pairMemory).checked&&get(pairHistory).checked,'Same approval draft survives a failed status check')
   await click(pairMemory)
   await click(pairMemory)
   assert(!get(pairHistory).checked,'Turning memory off clears the unsubmitted history choice')
   await click(pairHistory)
   pc.memoryModel=false
   await click(recheck)
   pc.memoryModel=true
   await click(recheck)
   assert(!get(pairMemory).checked&&!get(pairHistory).checked,'Changing model availability invalidates the prior consent draft')
   await click(pairMemory)
   await click(pairHistory)
   get('[data-desk=approve]').scrollIntoView({block:'nearest'})
   await snapshot('pair-opt-in')
   await click('[data-desk=approve]')
   assert(writes.length===1&&writes[0].code==='1234'&&writes[0].memory==='1'&&writes[0].historyImport==='1','Pairing form data')
   await click('[data-desk=verify]')
   await click('#finish')
   if(visible(get('button.mobile')))await click('button.mobile')
   await click('nav [data-act=team]')
   await click('[data-desk=manage]')
   assert(get(manageMemory).checked&&get(manageHistory).checked&&get(save).disabled,'Manage reads saved consents')
   assert(manageState()===msg('ui.cx_memory_state_setup'),'Setup from readback')
   const model=get('#cxDefault')
   model.value='mock';model.dispatchEvent(new Event('change'))
   await click('#cxDialog [data-desk=close]')
   await click('.confirmBox [value=yes]')
   await click('[data-desk=manage]')
   assert(!get('#cxDefault').value&&writes.length===1,'Discarded default model draft was not applied')
   pc.device.memoryStatus='trust'
   for(let i=0;i<45&&manageState()===msg('ui.cx_memory_state_setup');i++)await delay(100)
   assert(manageState()===msg('ui.cx_memory_state_trust'),'Trust recovery')
   assert(document.querySelectorAll('#cxDialog [data-desk=refresh]').length===1,'One recovery control')
   const dialog=get('#cxDialog'),close=get('#cxDialog [data-desk=close]')
   dialog.scrollTop=dialog.scrollHeight
   const bounds=close.getBoundingClientRect()
   assert(document.elementFromPoint(bounds.x+bounds.width/2,bounds.y+bounds.height/2)===close,'Close stays clickable while reading the bottom of the dialog')
   await snapshot('manage-trust','#cxManageMemory')
   await click(manageHistory)
   get('#cxDialog').dispatchEvent(new MouseEvent('click',{bubbles:true,clientX:-1,clientY:-1}))
   await delay()
   await click('.confirmBox [value=cancel]')
   assert(!get(manageHistory).checked&&pc.device.historyImport&&writes.length===1,'Keep unsaved history choice after backdrop cancellation')
   pc.device.historyBlocked=2
   await click('#cxManageMemory [data-desk=refresh]')
   assert(get('[data-cx-history-note]').textContent===msg('ui.cx_history_blocked',{count:2}),'Blocked import shown independently')
   assert(!get(manageHistory).checked&&!get(save).disabled,'History feedback preserves pending edits')
   await snapshot('history-blocked','#cxManageMemory')
   pc.device.memoryStatus='ready';pc.device.historyImport=false;pc.device.historyImported=true
   await click('#cxManageMemory [data-desk=refresh]')
   assert(manageState()===msg('ui.cx_memory_state_ready')&&!get(manageHistory),'History upload complete')
   assert(!visible(get('[data-cx-history-note]')),'No blocked note after completion')
   assert(!visible(get('[data-cx-memory-help]')),'No recovery when ready')
   pc.memoryModel=false;pc.device.memoryStatus='error'
   await click('#cxManage [data-desk=refresh]')
   assert(!get(manageMemory).disabled&&get(manageMemory).checked,'Without a model, existing consent can be withdrawn')
   assert(manageState()===msg('ui.cx_memory_state_error'),'Model removal shows service error')
   await click(manageMemory)
   failSave=true
   await click(save)
   assert(visible(get('#cxManageMemory [role=alert]'))&&!get(manageMemory).checked&&pc.device.memory,'Failed submission keeps draft')
   failSave=false
   await click(save)
   assert(manageState()===msg('ui.cx_memory_state_off')&&!get(manageMemory).checked&&get(save).disabled,'Verified memory off')
   assert(writes.length===3&&writes[2].memory==='0'&&writes[2].historyImport==='0','Single explicit retry')
   await snapshot('manage-off','#cxManageMemory')
   await click('#cxDialog [data-desk=close]')
   if(visible(get('button.mobile')))await click('button.mobile')
   await click('nav [data-act=library]')
   await click('[data-lib=import]')
   assert(visible(get('[data-lib=importFiles]'))&&!get('[data-lib=sync]'),'Only the manual import path remains')
   await snapshot('archive-manual','[data-lib=importFiles]')
   get('.aModal[open]').close()
   if(!visible(get('details[data-branch=chatSpaces] summary')))await click('[data-lib=folders]')
   await click('details[data-branch=chatSpaces] summary')
   await click('details[data-branch=archive] summary')
   await click('[data-lib=shelf][data-val="archive:sessions"]')
   if(visible(get('.aMobileArticle [data-lib=back]')))await click('.aMobileArticle [data-lib=back]')
   const input=get('#aSearch input')
   assert(input.getAttribute('aria-label')===msg('lib.searchSessions'),'Session-specific search label')
   input.value='no-such-project'
   input.form.requestSubmit()
   await delay()
   assert(get('.aContent').textContent.includes(msg('lib.noResults')),'A search miss is explicit')
   const retrySearch=get('#aSearch input')
   retrySearch.value='indigo'
   retrySearch.form.requestSubmit()
   await delay()
   const sources=[...document.querySelectorAll('.aRow small')].map(el=>el.textContent)
   assert(sources[0]?.includes(msg('lib.historyCopy'))&&sources[1]?.includes(msg('lib.liveCopy')),'Distinguish imported and captured copies of one session')
   await click('[data-lib=row][data-val="0"]')
   const opened=archiveReads.at(-1)
   assert(opened.segment==='archive_004'&&opened.page==='3'&&opened.uri===sessionUri,'Search opened the correct archive page')
   assert(get('.aMatch')?.textContent.includes('Keep the indigo proof'),'The visible matched message is marked')
   await snapshot('archive-search','.aMatch')
   await Library.locate(hit)
   assert(archiveReads.at(-1).segment==='archive_004'&&!!get('.aMatch'),'Direct search results preserve the location')
   assert(document.documentElement.scrollWidth<=innerWidth,'No horizontal overflow')
   assert(!errors.length,errors.join(' '))
   window.cxTestStage='PASS'
  }catch(e){window.cxTestStage='FAIL '+e.message+' '+e.stack}
 })
}
