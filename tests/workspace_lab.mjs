// Offline onboarding UI. Only a disposable Chrome for Testing headless shell, never a user profile.
import {createServer} from 'node:http'
import {readFileSync, mkdtempSync} from 'node:fs'
import {spawn} from 'node:child_process'
import {resolve,basename} from 'node:path'
import {tmpdir} from 'node:os'
import {once} from 'node:events'
import {fileURLToPath} from 'node:url'
const shell=process.env.HEADLESS_SHELL
if(!shell||!/^chrome-headless-shell(.exe)?$/i.test(basename(shell)))throw Error('Set HEADLESS_SHELL to chrome-headless-shell')
const web=fileURLToPath(new URL('../web/',import.meta.url))
const read=name=>readFileSync(resolve(web,name))
const packs=Object.fromEntries(['zh-CN','en'].map(k=>[k,JSON.parse(read('locales/'+k+'.json'))]))
// Optional patch dictionary for an isolated language checkout.
if(process.env.WORKSPACE_STRINGS)for(const [key,[zh,en]] of Object.entries(JSON.parse(readFileSync(process.env.WORKSPACE_STRINGS)))){
 packs['zh-CN'].messages[key]=zh;packs.en.messages[key]=en
}
const scene=process.env.WORKSPACE_SCENE||''
if(scene&&!['home','manage','cloud','pending','limited'].includes(scene))throw Error('Unknown scene')
const server=createServer((req,res)=>{
 const name=req.url.slice(1)
 if(!name)return res.end(read('index.html').toString().replace('<head>','<head><script src="/fixture.js"></script>'))
 if(name==='fixture.js')return res.end('('+fixture.toString()+')('+JSON.stringify(scene)+')')
 if(name==='locales.js')return res.end('const languagePacks='+JSON.stringify(packs))
 if(/^[a-z0-9.-]+$/i.test(name)&&!name.includes('..')){
  try{
   const file=read(name)
   if(name.endsWith('.svg'))res.setHeader('Content-Type','image/svg+xml')
   if(name.endsWith('.css'))res.setHeader('Content-Type','text/css')
   return res.end(file)
  }catch{}
 }
 res.writeHead(404).end()
})
server.listen(0,'127.0.0.1')
await once(server,'listening')
try{
 const screens=[['zh-CN',390],['en',1280]]
 if(process.env.WORKSPACE_MATRIX)screens.push(['zh-CN',1280],['en',390])
 for(const [language,width] of screens){
  const profile=mkdtempSync(resolve(tmpdir(),'workspace-'))
  const child=spawn(shell,['--user-data-dir='+profile,'--disable-background-networking','--disable-gpu','--no-first-run','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1','--window-size='+width+',844',...(scene?['--screenshot='+resolve(tmpdir(),scene+'-'+width+'.png')]:[]),'--dump-dom','--virtual-time-budget=50000','http://127.0.0.1:'+server.address().port+'/#'+language],{windowsHide:true,timeout:20000})
  let html='',err=''
  child.stdout.setEncoding('utf8').on('data',s=>html+=s)
  child.stderr.on('data',s=>err+=s)
  await once(child,'close')
  const result=html.match(/<pre id="outcome"[^>]*>([^<]+)/)?.[1]
  if(result!=='PASS')throw Error(result||err.slice(-500)+html.slice(-500))
  console.log(language,width,result)
 }
}finally{server.close()}

function fixture(scene){
 localStorage.setItem('cogniva.language',location.hash.slice(1))
 const account={step:'home',zone:'UTC',zones:['UTC'],members:[],assistant:{active:false,channels:{}}}
 const days=Array.from({length:7},(_,i)=>'2026-11-0'+(i+1))
 const metrics={trend:days.map(()=>0),running:4,joint:0,attention:days.slice(0,4).map(id=>({id,status:'todo',title:id})),approvals:[{id:'app',type:'Join'}]}
 const home={metrics,days,people:[],activity:[],missing:[],layout:{cards:['health','trend','team','usage','results','attention'],counts:{},sizes:{},seats:[],paused:false}}
 const bill={days,rows:[],rates:{exchange:7,plans:[]},missing:['Hermes'],sources:{personal:{state:'error'}}}
 const device={machine:'Old PC',code:'old',projects:['Demo'],threads:[],online:false,reconnect:true,models:['A','B'],defaultModel:'B'}
 const pc={device,tasks:[]},calls=[],issues=[],fail=new Set()
 const writes=[]
 let holdSend=false,releaseSend,releaseCorrection,wrongId=false
 let known=false,remote={phase:'new'},approved=false,releaseUsage,paginate=false
 let waitSearch=false,releaseSearch
 let remoteRows=[],remoteBots=null,holdList=false,holdRead='',releaseList,releaseRead,listError=false
 window.onerror=m=>issues.push(m)
 window.onunhandledrejection=e=>issues.push(e.reason.message)
 window.fetch=async(url,options={})=>{
  const name=url.slice(5),data=JSON.parse(options.body||'{}')
  calls.push({name,data})
  const ok=(data,status=200)=>new Response(JSON.stringify(data),{status})
  if(fail.has(name))return ok({error:'offline'},503)
  if(name==='members/send'||name==='codex/send'){
   if(data.checkOnly!=='1')writes.push({name,id:data.id,requestId:data.requestId})
   else if(!known)return ok({error:'Missing receipt',code:'api.member_unconfirmed'},503)
  }
  switch(name){
   case 'state':return ok(account)
   case 'studio/info':return ok({roles:['workbench'],catalog:{}})
   case 'checks':return ok({database:true,web:true,openbao:true,paperclip:true,openviking:true})
   case 'codex/status':return ok(pc)
   case 'codex/history':return ok({id:'history'})
   case 'codex/history-result':return ok({state:'done',answer:JSON.stringify([{question:'Earlier',answer:'Loaded history'}])})
   case 'codex/send':
    if(holdSend)await new Promise(r=>releaseSend=r)
    return ok({id:'job'})
   case 'codex/forget':return ok({})
   case 'members/approval':approved=true;return ok({id:data.id,status:'approved'})
   case 'members/send':return ok({id:'work'})
   case 'members/read':
    if(data.id===holdRead)await new Promise(r=>releaseRead=r)
    return ok({id:data.id,archived:remoteRows.find(r=>r.id===data.id)?.archived,title:data.id==='work'?'Work':data.id,status:'todo',
     messages:remoteRows.length?[{mine:false,text:'body-'+data.id}]:[]})
   case 'codex/default-model':device.defaultModel=data.model;return ok({defaultModel:data.model})
   case 'members/state':return ok(remoteBots?.get(data.bot)||remote)
   case 'members/chat-archive': {
    const row=remoteRows.find(r=>r.id===data.id)
    if(row)row.archived=data.enabled==='1'?1:0
    return ok({})
   }
   case 'members/invite':return ok({...remote,code:'new-code',expires:Date.now()+60000,endpoint:'https://example.invalid/mcp'})
   case 'members/list':
    if(holdList)await new Promise(r=>releaseList=r)
    return listError?ok({error:'List unavailable'},503):ok({items:remoteRows})
   case 'portal/home':return ok(home)
   case 'portal/search':
    if(waitSearch)await new Promise(resolve=>releaseSearch=resolve)
    return ok({missing:[],chats:[{id:'personal-match',title:'Project notes',persona:'personal'},
     {id:'workbench-match',title:'Project notes',persona:'workbench'}],
     archives:['cx-example','import__codex__example','cx-unrelated'].map(id=>({
      title:'Project notes',uri:'viking://user/archive/sessions/'+id,kind:'session',role:'archive'}))})
   case 'portal/task':return ok({id:wrongId?'other':data.id,title:'Expected task',messages:[],children:[],status:'todo'})
   case 'portal/perspectives':return ok({items:[{uri:'profile/1',topic:'Preferences',kind:'preference',role:'owner',body:'Fixture'}],missing:[]})
   case 'portal/correct':return new Promise(r=>releaseCorrection=success=>r(success?ok({}):ok({error:'Correction failed'},400)))
   case 'portal/activity':return ok({items:[],people:[]})
   case 'portal/layout':home.layout=JSON.parse(data.value);return ok(home.layout)
   case 'portal/pending':
    if(paginate){
     const end=data.cursor==='1000',more=!end&&data.page==='1'
     return ok({items:[{id:end?'end':more?'start':'tail',kind:'approval',type:'Join'}],total:end?1:11,more,missing:[],cursor:!more&&!end?1000:null,partial:!end})
    }
    return ok({items:[{...metrics.approvals[0],kind:'approval'}],total:1,more:false,missing:[]})
   case 'portal/approval':return ok({kind:'Join',id:data.id,updatedAt:'rev',summary:'Member 123',items:[],itemsMissing:data.id==='app',status:approved?'approved':'pending'})
   case 'portal/usage':
    if(data.days==='30'){
     await new Promise(resolve=>releaseUsage=resolve)
     return ok({...bill,rows:[{agent:'workbench',model:'StaleModel',input:7}]})
    }
    return ok(bill)
   default:return ok({})
  }
 }
 window.addEventListener('load',async()=>{
  const pause=(ms=30)=>new Promise(r=>setTimeout(r,ms))
  const assert=(condition,label)=>{if(!condition)throw Error(label)}
  const get=q=>{const el=document.querySelector(q);assert(el,q);return el}
  const click=async q=>{
   const el=get(q),dialog=el.closest('.confirmBox')
   assert(el.getClientRects().length&&!el.disabled,'inaccessible '+q)
   el.click();await pause()
   // Virtual time may suspend the animation frame that dispatches the native close event.
   if(dialog?.isConnected&&!dialog.open){dialog.dispatchEvent(new Event('close'));await pause()}
  }
  const capture=key=>{if(scene===key){const out=document.createElement('pre');out.id='outcome';out.hidden=true;out.textContent='PASS';document.body.append(out);return true}}
  try{
   await pause()
   get('#health')
   assert(document.documentElement.scrollWidth<=innerWidth,'dashboard width')
   if(capture('home'))return
   if(innerWidth<850)await click('button.mobile')
   await click('.hQuick')
   const search=get('.hSearchInput input')
   const find=async q=>{search.value=q;search.dispatchEvent(new Event('input',{bubbles:true}));await pause(300)}
   waitSearch=true
   await find(msg('hub.office'))
   const quick=get('.hFound .hHit')
   assert(releaseSearch&&quick.textContent===msg('hub.office'),'quick link waits for remote search')
   quick.focus()
   waitSearch=false;releaseSearch();await pause()
   assert(document.activeElement===quick,'remote results replaced the focused quick link')
   const results=[...document.querySelectorAll('[data-search-results] .hHit')]
   assert(results[0]?.textContent.includes(msg('hub.personal'))&&results[1]?.textContent.includes(msg('hub.workbench')),'same title has no assistant label')
   assert(results[2]?.textContent.includes(msg('lib.liveCopy'))&&results[3]?.textContent.includes(msg('lib.historyCopy'))&&
    !results[4]?.textContent.includes(msg('lib.liveCopy')),'only overlapping archives need source labels')
   fail.add('portal/search')
   await find('Project')
   assert(get('[data-search-results] [role=alert]').textContent.includes('offline'),'search failure shown as empty')
   fail.delete('portal/search')
   await click('[data-hub=search-retry]')
   assert(search.value==='Project'&&get('[data-search-results] .hHit'),'search retry lost the query')
   await click('dialog.hSearch [data-hub=close]')
   if(innerWidth<850)await click('.veil')
   get('[data-hub=pending]')
   await click('[data-hub=pending]')
   if(capture('pending'))return
   await click('dialog [data-hub=approval]')
   assert(get('dialog .hNotice').textContent.includes(msg('hub.partial')),'missing linked tasks')
   await click('[data-hub=close]')
   paginate=true
   await Portal.pending()
   await click('dialog [data-lib=page][data-val="2"]')
   get('dialog [data-hub=approval][data-value=tail]')
   await click('[data-hub=older]')
   get('dialog [data-hub=approval][data-value=end]')
   await click('[data-hub=newer]')
   get('dialog [data-hub=approval][data-value=start]')
   paginate=false
   await Portal.approval('test')
   await click('dialog [data-hub=approve]')
   assert(get('.confirmBox').textContent.includes('Member 123')&&!approved,'review before approving')
   await click('.confirmBox [value=yes]')
   assert(approved&&calls.find(c=>c.name==='members/approval').data.updatedAt==='rev','approval revision')
   await click('[data-hub=close]')
   await Portal.usage()
   const daysInput=get('[data-hsel=days]')
   daysInput.value='30';daysInput.dispatchEvent(new Event('change',{bubbles:true}));await pause()
   await click('[data-hub=close]')
   await Portal.usage()
   releaseUsage();await pause()
   await click('[data-hub=group][data-value=model]')
   assert(!get('dialog').textContent.includes('StaleModel'),'ignore late bill')
   await click('[data-hub=plans]')
   fail.add('portal/usage')
   await click('.hEditor button[type=submit]')
   assert(get('dialog').textContent.includes(msg('hub.ratesSaved')),'rates saved despite failed reload')
   fail.clear()
   await click('[data-hub=retry]')
   get('[data-hsel=days]')
   await click('[data-hub=close]')
   metrics.pendingMissing=['approvals'];metrics.approvals=[];metrics.attention=[]
   days[0]='2026-11-08'
   await Portal.refresh()
   assert(!get('[data-card=attention]').textContent.includes(msg('ui.youre_all_caught_up')),'partial pending')
   get('[data-day="2026-11-08"]')
   days[0]='2026-11-09';await Portal.refresh();get('[data-day="2026-11-09"]')
   home.missing=['Paperclip'];await Portal.refresh()
   assert(!get('[data-card=team]').textContent.includes(msg('ui.no_members_connected')),'unknown roster distinct from empty')
   home.missing=[];await Portal.refresh()
   const html=await Portal.usageSummary()
   assert(!html.includes('<button')&&html.includes('Hermes')&&html.includes('—'),'embedded partial usage')
   Portal.customize();await pause()
   assert(!Portal.dirty()&&get('.hBillButton').closest('[inert]'),'edit mode')
   await click('[data-hub=panel][data-value=attention]')
   get('input[name=count]').value=8
   assert(Portal.dirty(),'panel values before apply')
   await click('[data-hub=earlier]')
   assert(get('input[name=count]').value==='8'&&Portal.dirty(),'move preserves count')
   await click('.hEditor button[type=submit]')
   await click('[data-hub=save]')
   assert(home.layout.counts.attention===8&&!Portal.dirty(),'layout persisted')
   for(const name of ['portal/usage','portal/tasks','portal/approval','portal/perspectives']){
    if(name==='portal/perspectives')await click('[data-hub=office]')
    fail.add(name)
    await click(name==='portal/approval'?'[data-hub=pending]':({'portal/usage':'[data-hub=usage]','portal/tasks':'.trend [data-hub=tasks]','portal/perspectives':'[data-hub=profile]'})[name])
    if(name==='portal/approval')await click('dialog [data-hub=approval]')
    assert(!document.querySelector('dialog .hWait')&&get('dialog').textContent.includes('offline'),name+' retry')
    await click('[data-hub=close]')
    fail.clear()
    if(name==='portal/perspectives')await click('[data-hub=return]')
   }
   fail.add('portal/home');fail.add('checks');fail.add('portal/usage')
   await Portal.refresh()
   assert(!document.querySelector('#health .good,.hDash .hWait,.hBillButton'),'failed refresh')
   assert(!get('.hHomeAlert').hidden&&get('.hHomeAlert').textContent.includes(msg('hub.homeStale')),'show previous activity as stale')
   get('[data-day="2026-11-09"]')
   assert(get('#health').textContent.includes('Paperclip')&&get('#health').textContent.includes('OpenBao'),'services remain identifiable on failure')
   fail.clear();await Portal.refresh();get('#health .good');get('.hBillButton')
   assert(get('.hHomeAlert').hidden,'clear stale status after recovery')
   for(const [name,open] of [['pending',()=>Portal.pending()],['approval',()=>Portal.approval('app')],['task',()=>Portal.detail('task')]]){
    fail.add('portal/'+name)
    const body=await open()
    assert(body?.isConnected&&body.querySelector('[data-hub=retry]'),name+' retry is a visible navigation target')
    fail.clear();await click('[data-hub=retry]')
    assert(body.isConnected&&!body.querySelector('[data-hub=retry]'),name+' selection survives retry')
    await click('[data-hub=close]')
   }
   wrongId=true;await Portal.detail('task')
   assert(!get('dialog').textContent.includes('Expected task'),'reject wrong id')
   wrongId=false;await click('[data-hub=close]')
   await click('[data-hub=office]')
   const correct=async()=>{
    await click('[data-hub=profile]');await click('[data-hub=correct]')
    get('dialog textarea').value='New opinion';await click('.hEditor button[type=submit]')
   }
   await correct();await click('.hDialogTop [data-hub=resume]:last-child')
   await click('.confirmBox [value=yes]');await Portal.detail('task')
   releaseCorrection(false);await pause()
   assert(get('dialog .hAlert').hidden,'unrelated task must not receive correction error')
   await click('[data-hub=close]')
   await correct();releaseCorrection(false);await pause()
   assert(get('dialog .hAlert').textContent==='Correction failed'&&!get('.hEditor button[type=submit]').disabled&&get('dialog textarea').value==='New opinion','allow correction recovery')
   await click('.hEditor button[type=submit]')
   fail.add('portal/perspectives');releaseCorrection(true);await pause()
   assert(get('dialog').textContent.includes(msg('hub.correctionSaved')),'distinguish saved correction')
   fail.clear();await click('[data-hub=retry]')
   assert(calls.filter(c=>c.name==='portal/correct').length===3&&get('.hTimeline'),'retry only timeline')
   await click('[data-hub=close]')
   await showPanel('team');await pause()
   if(scene==='limited'){
    account.site={address:'192.0.2.5',origin:'http://192.0.2.5:8880',https:false}
    await load();await showPanel('team');await pause();capture('limited');return
   }
   get('#cxBinding [data-desk=forget]')
   const targetBot='22222222-2222-4222-8222-222222222222'
   remote={phase:'pairing',agent:targetBot,binding:'original',name:'Shared',shared:true,sharedBot:targetBot,bots:[{id:targetBot,name:'Shared'},{id:'other',name:'Other'}]}
   await memberTarget('grok:'+targetBot)
   await click('[data-desk=invite]')
   const renewed=calls.find(c=>c.name==='members/invite').data
   assert(renewed.binding==='original'&&renewed.bot===targetBot&&!Object.hasOwn(renewed,'route')&&!Object.hasOwn(renewed,'previousShared'),'renew pairing without a routing change')
   await click('[data-desk=close]')
   remote={phase:'new'}
   await loadMembers()
   get('#cxScope').value='scheduled'
   get('[data-hsel=byState]').value='blocked'
   await Portal.activity(true)
   const restore=window.memberBookmark()
   get('#cxScope').value='all'
   await restore(()=>true)
   const historyCall=calls.filter(c=>c.name==='portal/activity').at(-1)
   assert(historyCall.data.scope==='scheduled'&&historyCall.data.status==='blocked','restore agent activity')
   device.busy=true // Active team work is not listed among personal tasks.
   await click('[data-desk=forget]')
   await click('.confirmBox [value=yes]')
   assert(!calls.some(c=>c.name==='codex/forget')&&get('.confirmBox').textContent.includes('Old PC'),'abandon requires second confirmation')
   await click('.confirmBox [value=yes]')
   const forget=calls.find(c=>c.name==='codex/forget').data
   assert(forget.code==='old'&&forget.abandon==='1','offline revocation pinned')
   device.busy=false;device.reconnect=false;await syncDesk()
   await click('[data-desk=manage]')
   assert(get('#cxDialog').getAttribute('aria-labelledby')&&get('#cxDefault').value==='B','model')
   assert(get('#cxDialog').scrollWidth<=get('#cxDialog').clientWidth+1,'manage width')
   if(capture('manage'))return
   device.online=true
   await click('#cxDialog [data-desk=refresh]')
   assert(get('#cxDialog').textContent.includes(msg('ui.connected')),'live manage')
   const defaultModel=get('#cxDefault')
   assert(get('[data-desk=default-model]').disabled,'unchanged model cannot be saved again')
   defaultModel.value='A';defaultModel.dispatchEvent(new Event('change'))
   await click('[data-desk=default-model]')
   assert(device.defaultModel==='A'&&calls.find(c=>c.name==='codex/default-model').data.code==='old','save model for device')
   document.querySelector('#cxDialog')?.close()
   await click('[data-desk=to-codex]')
   assert(get('#cxModel').dataset.default==='A','new chat default')
   device.online=false
   device.threads=[{id:'old-chat',name:'Existing',root:'Demo',group:'Demo',model:'B',updated:12}]
   await syncDesk()
   await selectConversation('old-chat')
   assert(get('#cxStream').textContent.includes(msg('join.cxWait')),'offline history')
   device.online=true;await syncDesk();await pause(1000)
   assert(get('#cxStream').textContent.includes('Loaded history')&&get('#cxModel').dataset.default==='B','resume history and model')
   const returnToCodex=async()=>{await click('[data-desk=to-codex]');await pause()}
   const draft=message=>{
    const input=get('#cxPrompt')
    input.value=message;input.dispatchEvent(new Event('input',{bubbles:true}))
   }
   holdSend=true
   for(const timing of ['before','after','new draft','another project']){
    draft('send once')
    const count=writes.length
    await click('#cxSend');await showPanel('team');await pause()
    if(timing==='before'){releaseSend();await pause()}
    await returnToCodex()
    if(timing==='another project'){selectedRoot='Another';await selectConversation();draft('other')}
    if(timing==='new draft')draft('send once')
    if(timing!=='before'){releaseSend();await pause()}
    const expected=timing==='new draft'?'send once':timing==='another project'?'other':''
    assert(get('#cxPrompt').value===expected&&writes.length===count+1,'settle original draft '+timing)
    if(timing==='another project'){
     assert(selectedRoot==='Another'&&!selectedThread,'no switch after delayed receipt')
     selectedRoot='Demo';await selectConversation('old-chat',false)
     assert(!get('#cxPrompt').value,'original draft cleared')
    }
   }
   holdSend=false
   const prompt=get('#cxPrompt')
   prompt.value='Continue';prompt.dispatchEvent(new Event('input',{bubbles:true}))
   await click('#cxSend')
   const sent=calls.filter(c=>c.name==='codex/send').at(-1).data
   assert(sent.code==='old'&&sent.thread==='old-chat'&&!sent.model,'pin correct device and native model')
   pc.tasks=[{id:'job',thread:'old-chat',root:'Demo',kind:'send',prompt:'Continue',state:'syncing',answer:'Finished'}]
   await syncDesk()
   assert(get('#cxStream').textContent.includes(msg('join.cxUnconfirmed'))&&get('#cxSend').dataset.desk!=='stop','no stop during sync')
   pc.tasks[0].state='working';pc.tasks[0].followups=[{id:'later',kind:'queue',state:'pending',prompt:'Queued'}]
   await syncDesk();await click('[data-desk=cancel-followup]')
   assert(calls.find(c=>c.name==='codex/cancel-followup').data.id==='later','cancel a queued message')
   pc.tasks[0].state='failed';pc.tasks[0].unconfirmed=true;pc.tasks[0].canReconcile=true;await syncDesk()
   await click('[data-desk=reconcile]')
   assert(calls.find(c=>c.name==='codex/reconcile').data.id==='job','check original task')
   pc.tasks=[]
   await selectConversation()
   prompt.value='draft on old device';prompt.dispatchEvent(new Event('input',{bubbles:true}))
   device.code='other';await syncDesk()
   assert(!prompt.value,'no prompt carried to replacement computer')
   prompt.value='new';prompt.dispatchEvent(new Event('input',{bubbles:true}))
   fail.add('codex/send');await click('#cxSend')
   const original=calls.filter(c=>c.name==='codex/send').at(-1).data
   assert(original.requestId&&get('#cxSend').disabled,'unconfirmed send protected')
   fail.clear()
   const prior=writes.length
   await click('[data-desk=check-send]')
   assert(writes.length===prior&&get('#cxPrompt').value==='new'&&get('#cxSend').disabled,'missing task receipt is read only')
   known=true
   await click('[data-desk=check-send]')
   const checks=calls.filter(c=>c.name==='codex/send'&&c.data.checkOnly==='1')
   assert(checks.length===2&&checks.every(c=>JSON.stringify(c.data)===JSON.stringify({...original,checkOnly:'1'}))&&writes.length===prior,'same task read only')
   known=false
   await showPanel('team');await pause()
   chatMode='dot';view='chat';await workspace();await pause()
   if(innerWidth<790){
    await click('.dotTalk .cxSwitch')
    await click('#dotBack')
    assert(get('.dotTalk').getClientRects().length,'empty rail back')
   }
   remote={phase:'approval',agent:'one',approvalId:'app'}
   await click('#dotRefresh')
   remote={phase:'ready',agent:'one',binding:'r'}
   await click('#dotRefresh')
   const type=text=>{const el=get('#dotText');el.value=text;el.dispatchEvent(new Event('input'))}
   type('hello');fail.add('members/send');await click('#dotSend')
   type('hello!')
   assert(get('#dotSend').disabled&&calls.find(c=>c.name==='members/send').data.binding==='r','unknown send locked')
   assert(get('#dotText').value==='hello','keep unconfirmed original')
   if(capture('cloud'))return
   const receiptButton=get('#dotCheck')
   receiptButton.focus()
   document.dispatchEvent(new Event('visibilitychange'));await pause()
   assert(get('#dotCheck')===receiptButton&&document.activeElement===receiptButton,'status refresh keeps the original receipt action focused')
   fail.clear()
   await click('#dotCheck')
   assert(writes.length===prior&&get('#dotText').value==='hello'&&get('#dotSend').disabled,'missing cloud receipt is read only')
   known=true
   await click('#dotCheck')
   const attempts=calls.filter(c=>c.name==='members/send').map(c=>c.data)
   const unchanged=({checkOnly,...original})=>checkOnly==='1'&&JSON.stringify(original)===JSON.stringify(attempts[0])
   assert(attempts.length===3&&attempts[0].requestId&&attempts.slice(1).every(unchanged)&&writes.length===prior,'same request for read-only verification')
   assert(!get('#dotText').value,'confirmed clears original draft')
   type('append')
   fail.add('members/send');await click('#dotSend')
   fail.clear();known=false
   await click('#dotCheck')
   assert(writes.length===prior&&get('#dotSend').disabled&&calls.filter(c=>c.name==='members/send').at(-1).data.id==='work','read-only comment check')
   await click('#dotEdit')
   await click('.confirmBox [value=yes]')
   assert(!get('#dotSend').disabled&&get('#dotText').value==='append'&&writes.length===prior,'editing never submits')
   type('old Dots draft')
   fail.add('members/state');await click('#dotRefresh')
   assert(!get('#dotRefresh').disabled&&!document.querySelector('#dotReselect'),'temporary failure can refresh')
   fail.clear();await click('#dotRefresh')
   assert(!get('#dotSend').disabled,'temporary failure recovered')
   remote={phase:'ready',agent:'one',binding:'other'}
   await click('#dotRefresh')
   assert(get('#dotSend').disabled&&!get('#dotWarning').hidden,'stale cloud identity blocked')
   const oldCalls=calls.length
   await pause(21000)
   assert(get('#dotRefresh').disabled&&!calls.slice(oldCalls).some(c=>c.name==='members/state'),'old binding stopped polling')
   await click('#dotReselect')
   if(document.querySelector('.confirmBox[open]'))await click('.confirmBox [value=yes]')
   await click('[data-platform=dot] [data-desk=to-dot]')
   assert(get('#dotText').value===''&&!document.querySelector('#dotCheck'),'new binding does not inherit drafts or receipts')
   for(const provider of ['dot','grok']){
    remote={phase:'ready',agent:'member-'+provider,binding:'race',name:'Fixture'}
    remoteRows=['alpha','bravo','charlie'].map(id=>({id,title:id,status:'done'}))
    if(provider==='grok')grokAgent=remote.agent
    chatMode=provider;view='chat';await workspace();await pause()
    const rail=async()=>{if(innerWidth<790)await click('.dotTalk .cxSwitch')}
    const open=async id=>{await rail();await click('[data-task="'+id+'"]')}
    const before=writes.length
    await rail()
    await click('#dotFolder')
    await click('#cxDialog [data-desk=close]')
    assert(!document.querySelector('dialog[open]'),'empty group draft closes directly')
    await click('#dotFolder')
    get('#remoteFolderForm input').value='Unpublished group'
    get('#cxDialog').dispatchEvent(new MouseEvent('click',{bubbles:true,clientX:-1,clientY:-1}))
    await pause()
    await click('.confirmBox [value=cancel]')
    assert(get('#remoteFolderForm input').value==='Unpublished group','backdrop preserves group draft after cancellation')
    await click('#cxDialog [data-desk=close]')
    await click('.confirmBox [value=yes]')
    assert(!calls.some(c=>c.name==='members/chat-folder'),'discarded group was never saved')
    await click('[data-organize="alpha"]')
    await click('#remoteHide')
    assert(!document.querySelector('[data-task="alpha"]'),'archiving hides only the selected conversation')
    await click('#dotArchive')
    assert(get('[data-task="alpha"]')&&!document.querySelector('[data-task="bravo"]'),'archived conversation has a separate destination')
    if(innerWidth<790)await rail()
    await click('[data-organize="alpha"]')
    await click('#dotArchive')
    assert(get('[data-task="alpha"]'),'restore returns the original conversation to the active list')
    holdList=true
    holdRead='alpha'
    await click('#dotRefresh')
    assert(releaseList,'sidebar refresh held')
    const initial=calls.length
    await open('alpha')
    assert(releaseRead,'first conversation requested while list was pending')
    await open('bravo')
    assert(get('#dotLog').textContent.includes('body-bravo'),'selected conversation shown before sidebar')
    assert(!calls.slice(initial).some(c=>c.name==='members/list'),'selecting a conversation did not reload lists')
    holdRead=''
    releaseRead();releaseRead=null;await pause()
    assert(get('#dotLog').textContent.includes('body-bravo')&&!get('#dotLog').textContent.includes('body-alpha'),'slow earlier response did not replace active conversation')
    holdList=false
    releaseList();releaseList=null;await pause()
    remoteRows[1].archived=1
    await click('#dotRefresh')
    assert(get('#dotForm').hidden,'archived conversation is read only')
    remoteRows[1].archived=0
    holdList=true
    await click('#dotRefresh')
    assert(!get('#dotForm').hidden,'restored conversation editable before sidebar')
    holdList=false
    releaseList();releaseList=null;await pause()
    listError=true
    await click('#dotRefresh')
    assert(get('#dotList').textContent.includes('List unavailable')&&get('#dotLog').textContent.includes('body-bravo'),'list failure did not hide the active conversation')
    listError=false
    fail.add('members/read')
    await click('#dotRefresh')
    assert(get('#dotWarning').textContent.includes('offline')&&!document.querySelector('#dotListRetry')&&get('[data-task="alpha"]'),'read failure did not hide the side list')
    fail.delete('members/read')
    holdList=true
    await click('#dotRefresh')
    assert(releaseList,'old binding side list in flight')
    type('old binding draft')
    const readCount=calls.filter(c=>c.name==='members/read').length
    remote={...remote,binding:'rotated'}
    await open('charlie')
    assert(get('#dotReselect')&&get('#dotSend').disabled,'changed binding disabled conversation')
    assert(get('#dotText').value===''&&!get('#dotLog').textContent,'changed binding cleared old view')
    holdList=false
    releaseList();releaseList=null;await pause()
    assert(!get('#dotList').textContent,'old list did not repopulate after rebind')
    get('#dotForm').requestSubmit()
    assert(writes.length===before&&calls.filter(c=>c.name==='members/read').length===readCount,'stale binding did not read or send')
   }
   const identities=[{id:'grok-east',name:'Same'},{id:'grok-west',name:'Same'}]
   remoteBots=new Map(identities.map(bot=>[bot.id,{phase:'ready',agent:bot.id,binding:bot.id+'-binding',name:bot.name,bots:identities}]))
   grokAgent=identities[0].id;chatMode='grok';view='chat';await workspace();await pause()
   const switchBot=async id=>{
    if(innerWidth<790)await click('.dotTalk .cxSwitch')
    const select=get('#botMenu .botPicker')
    assert(select.options[0].text!==select.options[1].text,'same-name bots have distinct choices')
    select.value=id;select.dispatchEvent(new Event('change',{bubbles:true}));await pause()
   }
   type('First account draft')
   await switchBot(identities[1].id)
   assert(get('#dotText').value==='','a separate Grok account starts with its own draft')
   type('Second account draft')
   await switchBot(identities[0].id)
   assert(get('#dotText').value==='First account draft','returning restores only the first account draft')
   await switchBot(identities[1].id)
   assert(get('#dotText').value==='Second account draft','returning restores only the second account draft')
   remoteBots.set(identities[1].id,{phase:'error',agent:identities[1].id,reason:'api.paperclip_read',
    bots:identities.slice(0,1)})
   await workspace();await pause()
   if(innerWidth<790)await click('.dotTalk .cxSwitch')
   const recoveryPicker=get('#botMenu .botPicker')
   assert(!recoveryPicker.value&&get('#dotWarning').textContent===msg('api.paperclip_read'),'fresh chat keeps the failed status with its sole alternative')
   recoveryPicker.value=identities[0].id;recoveryPicker.dispatchEvent(new Event('change',{bubbles:true}));await pause()
   assert(get('#dotText').value==='First account draft','switching after a status failure restores only the selected Bot draft')
   assert(!issues.length,issues.join(' '))
  }catch(ex){issues.push(ex.stack||ex.message)}
  const out=document.createElement('pre');out.id='outcome';out.textContent=issues.join(' ')||'PASS';document.body.append(out)
 })
}
