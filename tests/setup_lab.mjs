/** Real workspace scripts with synthetic responses on a disposable, insecure HTTP origin. */
import {createServer} from 'node:http'
import {once} from 'node:events'
import {readFileSync,mkdtempSync} from 'node:fs'
import {spawn} from 'node:child_process'
import {basename,resolve} from 'node:path'
import {tmpdir} from 'node:os'

const shell=process.env.HEADLESS_SHELL
if(!shell||!/^chrome-headless-shell(.exe)?$/i.test(basename(shell)))throw Error('Set HEADLESS_SHELL')
const read=file=>readFileSync(new URL('../web/'+file,import.meta.url))
const packs=Object.fromEntries(['zh-CN','en'].map(k=>[k,JSON.parse(read('locales/'+k+'.json'))]))
if(process.env.WORKSPACE_STRINGS){
 for(const [key,values] of Object.entries(JSON.parse(readFileSync(process.env.WORKSPACE_STRINGS)))){
  for(const [i,lang] of ['zh-CN','en'].entries())packs[lang].messages[key]=values[i]
 }
}
const server=createServer((req,res)=>{
 const file=req.url.slice(1)
 if(!file)return res.end(read('index.html').toString().replace('<head>','<head><script src="/fixture.js"></script>'))
 if(file==='render')return setTimeout(()=>res.end('ok'),120)
 if(file==='fixture.js')return res.end('('+fixture.toString()+')()')
 if(file==='locales.js')return res.end('const languagePacks='+JSON.stringify(packs))
 if(/^[\w.-]+$/.test(file)&&!file.includes('..'))try{
  if(file.endsWith('.js'))res.setHeader('Content-Type','text/javascript')
  if(file.endsWith('.css'))res.setHeader('Content-Type','text/css')
  if(file.endsWith('.svg'))res.setHeader('Content-Type','image/svg+xml')
  return res.end(read(file))
 }catch{}
 res.writeHead(404).end()
})
server.listen(0,'127.0.0.1')
await once(server,'listening')
try{
 for(const [width,lang] of [[390,'zh-CN'],[1280,'en']]){
  const profile=mkdtempSync(resolve(tmpdir(),'workspace-'))
  const args=['--user-data-dir='+profile,'--disable-background-networking','--disable-gpu','--no-first-run','--no-proxy-server',
   '--host-resolver-rules=MAP fixture.invalid 127.0.0.1, MAP * ~NOTFOUND','--window-size='+width+',844',
   '--dump-dom','--virtual-time-budget=12000','http://fixture.invalid:'+server.address().port+'/#cogniva-lang='+lang]
  const child=spawn(shell,args,{timeout:20000,windowsHide:true})
  let html='',errors=''
  child.stdout.setEncoding('utf8').on('data',chunk=>html+=chunk)
  child.stderr.on('data',chunk=>errors+=chunk)
  await once(child,'close')
  const result=html.match(/<pre id="outcome">([^<]+)/)?.[1]
  console.log(lang,width,result||errors.slice(-300)||'no outcome')
  if(result!=='PASS')process.exitCode=1
 }
}finally{server.close()}

function fixture(){
 const language=location.hash.split('=')[1],problems=[],calls=[]
 const pause=(ms=20)=>new Promise(r=>setTimeout(r,ms))
 const assert=(value,label)=>{if(!value)problems.push(label)}
 window.onerror=m=>problems.push(m)
 window.onunhandledrejection=e=>problems.push(e.reason.message)
 const blocked=()=>{throw new DOMException('storage refused','SecurityError')}
 if(language==='zh-CN')Object.defineProperty(window,'localStorage',{get:blocked})
 const account={step:'verify',zone:'UTC',zones:['UTC','Europe/London'],members:[],assistant:{active:false},idle_minutes:30}
 const healthy={web:true,database:true,paperclip:true,openviking:true,openbao:true}
 const first='11111111-1111-4111-8111-111111111111',second='22222222-2222-4222-8222-222222222222'
 const bots=[first,second].map(id=>({id,name:'Twin'}))
 let vectorWrites=0,stale=false,assistantStatus={online:true,installed:true,live:{}}
 let failedRead='',wrongId='',logoutCalls=0,expired=false,deferredSession,deferredIdle
 let multiple=false,phase='reconnect',failure=false,passwordError,estimate=0,vectorChange
 const model={name:'Example',key:'sample',id:'embedding',endpoint:'https://vector.example.invalid/v1',revision:'ab'.repeat(32)}
 let vector={stage:'ready',model:'BGE',local:true,dim:512}
 const render=window.fetch.bind(window,'/render')
 window.fetch=async(url,options={})=>{
  const name=url.slice(5),data=JSON.parse(options.body||'{}')
  calls.push(name)
  const ok=(value,status=200)=>new Response(JSON.stringify(value),{status})
  if(name==='session'&&expired)return ok({},401)
  if(name===failedRead){
   failedRead=''
   if(name==='portal/approval')throw new TypeError('offline')
   return ok({error:'Fixture read failed'},503)
  }
  if(name===wrongId){wrongId='';return ok({id:second,title:'Wrong object',summary:'Wrong object',children:[],messages:[],items:[]})}
  switch(name){
   case 'session':{
    const info={idle_minutes:account.idle_minutes,remaining:account.idle_minutes*60}
    const wait=deferredSession
    deferredSession=null
    if(wait)await wait
    return ok(info)
   }
   case 'idle':
    if(deferredIdle)await deferredIdle
    account.idle_minutes=Number(data.minutes)
    return ok({idle_minutes:account.idle_minutes,remaining:account.idle_minutes*60})
   case 'logout':logoutCalls++;return ok({})
   case 'studio/assistant-options':
    account.assistant.assistantOptions={review:data.review,compression:data.compression}
    return ok({assistantOptions:account.assistant.assistantOptions})
   case 'portal/task':return ok({id:data.id,title:'Fixture task',messages:[],children:[]})
   case 'state':return ok(account)
   case 'finish':return ok({code:'api.not_ready',error:'busy'},409)
   case 'checks':return failure?ok({error:'offline'},503):ok(healthy)
   case 'studio/status':return ok(assistantStatus)
   case 'studio/info':return ok({roles:['workbench','fallback'],catalog:{native:{label:'Native',mode:'key',models:['native-fast','native-pro']}},
    providers:{DeepSeek:'https://fixture.invalid/v1'}})
   case 'studio/compatible-models':return ok({models:data.ref==='second-ref'?['different']:['demo','another']})
   case 'knowledge/settings':return ok({models:[],mode:'off'})
   case 'codex/status':return ok({tasks:[]})
   case 'members/state':
    if(!multiple||data.provider!=='grok')return ok({phase:'new'})
    return ok({phase:data.bot===second?phase:'ready',bots,agent:data.bot||first,name:'Twin'})
   case 'knowledge/list':case 'cabinet/list':return ok({items:[],total:0})
   case 'knowledge/read':return ok({uri:data.uri,kind:'report',role:'owner',time:100,title:'Report',content:'Fixture article'})
   case 'portal/home':return ok({
    people:[],activity:[],missing:[],days:[],metrics:{approvals:[],attention:[],results:[]},
    layout:{cards:['health','trend','team','usage','results','attention'],counts:{},sizes:{},seats:[],paused:true}
   })
   case 'portal/pending':return ok({items:[{id:first,kind:'approval',type:'Fixture'}],missing:[],total:1})
   case 'portal/approval':return ok({id:data.id,summary:'Test decision',kind:'Fixture',items:[],status:'pending',updatedAt:1})
   case 'portal/usage':return ok({rows:[],missing:[]})
   case 'password':return ok({code:passwordError,error:msg(passwordError)},400)
   case 'knowledge/vector':
    if(data.action==='estimate'){
     estimate++
     await pause(140)
     return estimate===1?ok({error:'estimate unavailable'},503):ok({count:251,more:true})
    }
    if(data.action==='options')return ok({...vector,models:[model]})
    if(data.action==='change'){
     vectorWrites++
     if(stale)return ok({error:'stale',code:'api.connection_changed'},409)
     vectorChange=data;return ok({...vector,stage:'queued'})}
    return ok(vector)
   default:return ok({})
  }
 }
 window.addEventListener('load',async()=>{
  const change=(el,value)=>{el.value=value;el.dispatchEvent(new Event('change',{bubbles:true}))}
  const visible=el=>el?.getClientRects().length>0
  const waitFor=async test=>{
   for(let i=0;i<100;i++){if(test())return;await pause()}
   throw Error('Timeout '+test)
  }
  const checks=async()=>{
   const wouldBlockClose=()=>!window.dispatchEvent(new Event('beforeunload',{cancelable:true}))
   const exit=()=>{
    if(!visible($('aside')))$('.mobile[data-act=menu]').click()
    if($('#popup').hidden)$('[data-act=account]').click()
    assert(visible($('[data-act=out]')),'sign out reachable')
    $('[data-act=out]').click()
   }
   await waitFor(()=>document.querySelector('#finish:enabled'))
   assert(document.documentElement.lang===language&&!location.hash,'storage fallback and handoff')
   assert(!isSecureContext&&!crypto.randomUUID,'plain HTTP')
   if(typeof requestId==='function'){
    const ids=Array.from({length:50},requestId)
    assert(new Set(ids).size===50&&ids.every(id=>/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/.test(id)),'UUID format')
   }else problems.push('missing requestId')
   const retry=()=>$('[data-act=retry]')
   assert(!$('#finish').disabled&&!visible(retry())&&!visible($('.joinNote')),'clean review')
   assert($('.steps [aria-current=step]')?.textContent===msg('ui.check'),'current step')
   healthy.openbao=false
   $('#finish').click()
   await waitFor(()=>visible(retry())||!$('#error').hidden)
   assert($('#finish').disabled&&visible(retry())&&$('#services .bad')&&$('#error').hidden,'stale green checks after finish')
   healthy.openbao=true
   await check()
   assert(!$('#finish').disabled&&calls.filter(x=>x==='finish').length===1,'refresh without replaying finish')
   failure=true;await check()
   assert($('#finish').disabled&&visible(retry())&&$('#checkText').textContent==='offline','review failure')
   failure=false;multiple=true;retry().click();await waitFor(()=>!retry().disabled)
   assert(visible(retry())&&$('#services').textContent.includes(second)&&!$('#finish').disabled,'second bot and optional recovery')
   const resume=$('[data-receipt="'+second+'"] [data-desk=members]')
   resume.addEventListener('click',event=>event.stopPropagation())
   resume.click()
   assert(grokAgent===second,'resume selected bot')
   phase='ready';retry().click();await waitFor(()=>!retry().disabled)
   assert(!visible(retry())&&document.documentElement.scrollWidth<=innerWidth,'recovered review')
   account.assistant.active=true;healthy.assistant=true
   assistantStatus={...assistantStatus,degraded:true,stage:'Limited assistant support'}
   await load()
   assert(visible(retry())&&!$('#finish').disabled&&$('#services').innerText.includes(assistantStatus.stage),'noncritical degradation')
   assistantStatus={online:false,failed:true,stage:'Assistant unavailable',live:{}}
   await check()
   assert(visible(retry())&&$('#finish').disabled,'new assistant failure overrides old checks')
   assistantStatus={online:false,starting:true,live:{}}
   healthy.assistant=false
   const savedTick=tick
   let nextCheck,interval
   tick=(fn,ms)=>{nextCheck=fn;interval=ms}
   await check(true,25)
   tick=savedTick
   assert(typeof nextCheck==='function'&&interval>=3000&&$('#finish').disabled,'slow startup still polls')
   assistantStatus={online:true,live:{}}
   healthy.assistant=true
   if(nextCheck)await nextCheck()
   assert(!$('#finish').disabled&&!visible(retry()),'slow startup recovers without another click')
   account.assistant.active=false;delete healthy.assistant
   assistantStatus={online:true,live:{}}
   account.site={https:false,origin:'http://fixture.invalid',address:'fixture.invalid',domain:''}
   await load()
   const features=workFeatures(),shown=document.querySelector('#services')
   if(!Portal.dirty){
    // Exercise registration in a shell-only checkout. An integrated tree runs the real dialogs below.
    const seen=[]
    for(const name of ['health','usage','customize','pending','approval'])Portal[name]=async id=>{seen.push([name,id]);return shown}
    for(const name of ['check','usage','customize','pending'])assert(await features[name]?.select?.()===shown,name+' navigation')
    assert(await features.approval?.locate?.(second)===shown&&seen.at(-1)?.[1]===second,'approval identity')
   }
   assert(features.report.locate===Library.reportAt&&features.report.select===Library.reports,'report identity')
   assert(!workEntries().some(e=>e.target==='team:grok'),'restricted search')
   assert(workEntries().some(e=>e.target==='usage')&&workEntries().some(e=>e.target==='customize'),'shared features')
   account.step='home';view='home'
   account.site.collaborationStarting=true
   const atSwitch=calls.length
   const loading=load()
   await pause()
   assert(visible($('#siteStarting'))&&document.documentElement.scrollWidth<=innerWidth,'new address progress')
   assert(!calls.slice(atSwitch).some(k=>k==='members/state'||k==='portal/home'),'no reads against restarting service')
   failedRead='state'
   delete account.site.collaborationStarting
   await loading
   assert(!$('#siteStarting')&&calls.slice(atSwitch).filter(k=>k==='state').length===3,'resume even after a transient read failure')
   failedRead='session'
   reconnect()
   await recover()
   assert(visible($('#reconnect'))&&reconnectTimer&&!visible($('#error')),'busy session check keeps retrying')
   const atProbe=calls.length
   let finishProbe
   deferredSession=new Promise(resolve=>finishProbe=resolve)
   const probe=recover()
   window.dispatchEvent(new Event('online'))
   finishProbe()
   await probe
   assert(!$('#reconnect')&&!reconnectTimer&&!visible($('#error')),'reconnected without reloading')
   assert(calls.slice(atProbe).filter(k=>k==='session').length===1,'online and retry timer share one session probe')
   assert(await showPanel('services'),'service destination')
   const prior=calls.filter(k=>k==='checks').length
   if(Portal.dirty){
    assert(await showPanel('check')&&calls.filter(k=>k==='checks').length===prior+1,'run one check')
    assert(await showPanel('usage')&&$('.hTotals'),'usage destination')
    $('dialog[open]').close();await pause()
    assert(await showPanel('pending')&&$('[data-hub=approval]'),'pending destination')
    $('dialog[open]').close();await pause()
    assert(await showPanel('approval:'+first)&&$('dialog[open]').innerText.includes('Test decision')&&!calls.includes('members/approval'),'read-only approval destination')
    $('dialog[open]').close();await pause()
    for(const [key,target,expected] of [['pending','pending','[data-hub=approval]'],['approval','approval:'+first,'[data-hub=approve]'],['task','task:'+first,'[data-task]']]){
     const action='portal/'+key,reads=()=>calls.filter(k=>k===action).length,before=reads()
     failedRead=action
     assert(await showPanel(target,true)&&!currentObject(),key+' retry dialog without an active object')
     const retry=$('dialog[open] [data-hub=retry]')
     const expectedError=key==='approval'?msg('ui.cannot_reach_your_workspace_check_the_connection'):'Fixture read failed'
     assert(visible(retry)&&$('dialog[open]').innerText.includes(expectedError)&&!visible($('#error'))&&!$('.navFailure')&&!$('#reconnect'),key+' preserves one read error')
     retry.click()
     await waitFor(()=>visible($('dialog[open] '+expected))||$('dialog[open] .hDialogBody')?.matches(expected))
     if(key!=='pending')assert(currentObject()?.id===first&&currentObject()?.type===key,key+' restored original object')
     assert(reads()===before+2&&!calls.includes('members/approval')&&!visible($('#error'))&&!$('.navFailure'),key+' retries read only')
     $('dialog[open]').close();await pause()
     if(key!=='pending'){
      wrongId=action
      await showPanel(target,true)
      assert(!currentObject()&&!$('dialog[open]').innerText.includes('Wrong object')&&!visible($('#error'))&&!$('.navFailure')&&!$('dialog[open] [data-hub=approve]'),key+' rejects mismatched id')
      $('dialog[open]').close();await pause()
     }
    }
    assert(await showPanel('customize'),'open editor')
    $('[data-hub=panel][data-value=team]').click();await waitFor(()=>$('.hEditor'))
    $('.hEditor [name=count]').value='8'
    $('.hEditor').requestSubmit();await pause()
    assert(Portal.dirty()&&wouldBlockClose(),'layout dirty')
    const navigating=showPanel('report')
    await waitFor(()=>$('.confirmBox[open]'))
    $('.confirmBox [value=cancel]').click()
    await render() // Give the native dialog close event a real compositor frame under virtual time.
    await waitFor(()=>!$('.confirmBox'))
    assert(!await navigating&&Portal.dirty()&&view==='home','cancel preserves editor')
    $('[data-hub=cancel]').click();await pause()
   }
   assert(await showPanel('report'),'report list')
   const doc='viking://resources/compiled/briefing/example.md'
   assert(await showPanel('report:'+doc)&&$('.aArticle').innerText.includes('Fixture article'),'report article')
   for(const key of ['library','lock']){
    await showPanel(key)
    const before=calls.filter(k=>k.endsWith('/list')).length
    $('#aSearch').requestSubmit();await pause()
    assert(calls.filter(k=>k.endsWith('/list')).length===before+1,key+' search only')
   }
   account.step='choose';account.zone=null;await load()
   change($('#zone'),'Europe/London')
   $('#domain').value='new.example.invalid'
   $('#siteHttps').click();change($('#certMode'),'import')
   const file=new File([Uint8Array.from([48,6,48,0,48,0,3,0])], 'sample.der')
   const keyFile=new File([Uint8Array.from([48,7,2,1,0,48,0,4,0])],'sample.key')
   const transfer=new DataTransfer()
   await import('/jszip.js')
   const zip=new window.JSZip()
   zip.file('nginx/sample.der',await file.arrayBuffer())
   zip.file('apache/copy.crt',await file.arrayBuffer())
   zip.file('nginx/sample.key',await keyFile.arrayBuffer())
   zip.file('notes.txt','ignore')
   const archive=await zip.generateAsync({type:'blob',compression:'DEFLATE'})
   transfer.items.add(new File([archive],'site.ZIP'))
   $('#certFiles').files=transfer.files
   $('#certFiles').dispatchEvent(new Event('change',{bubbles:true}))
   await waitFor(()=>$('#siteSetup').certDocuments?.length===2)
   assert($('#siteSetup').certDocuments[1].kind==='key','ZIP key')
   const packageFiles=JSON.parse((await certPayload($('#siteSetup'),'new.example.invalid')).files)
   assert(packageFiles.length===2&&packageFiles.every(data=>atob(data).charCodeAt(0)===48),'send only ZIP contents')
   change($('#language'),language==='en'?'zh-CN':'en');await pause()
   assert($('#siteSetup').certDocuments[0].file.name===file.name&&$('#certMode').value==='import'&&$('#siteHttps').checked&&$('#zone').value==='Europe/London'&&$('#sitePreview').textContent==='https://new.example.invalid','preserve site')
   change($('#language'),language);await pause()
   window.fetchBefore=window.fetch
   window.fetch=async(url,opts)=>url==='/api/site'?new Response(JSON.stringify({origin:'https://new.example.invalid',domain:'new.example.invalid',https:true,verificationPending:true})):window.fetchBefore(url,opts)
   $('#siteSetup').requestSubmit()
   await waitFor(()=>$('#siteStatus a'))
   assert(!$('#siteSetup')&&$('#siteStatus a').href.startsWith('https://new.example.invalid/'),'unverified publication')
   change($('#language'),language==='en'?'zh-CN':'en');await pause()
   assert($('#siteStatus').textContent.includes(msg('ui.site_unverified')),'pending language')
   change($('#language'),language);await pause()
   window.fetch=window.fetchBefore
   account.zone='UTC';account.step='home';account.assistant={active:true,profile:{name:'Helper'},model:{id:'demo'},channels:{}}
   view='settings';await load()
   assert(workEntries().some(e=>e.target==='channels:weixin'),'unbound channel')
   const panel=$('#assistantOptions')
   panel.open=true;change($('#assistant-review'),'off')
   let finishOldSession,finishIdle
   deferredSession=new Promise(resolve=>finishOldSession=resolve)
   deferredIdle=new Promise(resolve=>finishIdle=resolve)
   const oldSession=api('session')
   change($('#idleMinutes'),'15')
   change($('#language'),language==='en'?'zh-CN':'en');await pause()
   assert($('#assistantOptions').open&&$('#assistant-review').value==='off','open settings keep edits')
   assert($('#idleMinutes').disabled&&$('#idleMinutes').value==='15','language redraw keeps the in-progress idle choice')
   finishIdle();deferredIdle=null
   await waitFor(()=>state.idle_minutes===15&&$('#idleMinutes').value==='15'&&!$('#idleMinutes').disabled)
   const newExpiry=expiryTimer
   finishOldSession()
   await oldSession
   assert(state.idle_minutes===15&&$('#idleMinutes').value==='15'&&expiryTimer===newExpiry,'earlier session reply cannot overwrite saved idle setting or expiry')
   $('#assistantOptions').open=false
   change($('#language'),language);await pause()
   assert(!$('#assistantOptions').open&&$('#assistant-review').value==='off'&&!$('#assistantOptions [type=submit]').disabled,'folded settings')
   assert(wouldBlockClose(),'unload prompts for folded assistant settings')
   exit();await waitFor(()=>$('.confirmBox[open]'))
   assert(logoutCalls===0,'changed settings require explicit discard')
   $('.confirmBox [value=cancel]').click();await render()
   await waitFor(()=>!$('.confirmBox'))
   assert(logoutCalls===0&&$('#assistant-review').value==='off'&&wouldBlockClose(),'cancel preserves edits')
   $('#assistantOptions form').requestSubmit()
   await waitFor(()=>!$('#assistant-review').disabled)
   assert(!wouldBlockClose(),'saved settings do not block close')
   exit();await waitFor(()=>$('#auth'))
   assert(logoutCalls===1,'saved settings logout without confirmation')
   view='settings';await load()
   change($('#assistant-review'),'both')
   exit();await waitFor(()=>$('.confirmBox[open]'))
   $('.confirmBox [value=yes]').click();await render()
   await waitFor(()=>$('#auth'))
   assert(logoutCalls===2&&!$('.confirmBox')&&!wouldBlockClose(),'discard signs out exactly once')
   view='settings';await load()
   change($('#assistant-review'),'both')
   expired=true;await checkExpiry();expired=false
   assert($('#auth')&&!$('.confirmBox')&&!wouldBlockClose(),'automatic expiry clears edits without prompting')
   view='settings';await load()
   $('#pwdForm').closest('details').open=true
   for(const [code,field] of [['api.password_wrong','old'],['api.password_length','new'],['api.password_reused','new'],['mismatch','confirm'],['api.service',null]]){
    passwordError=code
    for(const input of $('#pwdForm').querySelectorAll('input'))input.value='demo-password'
    if(code==='mismatch')$('#confirm').value='different'
    $('#pwdForm').requestSubmit();await pause()
    const invalid=$('#pwdForm [aria-invalid=true]')
    assert(field?invalid?.id===field&&invalid.getAttribute('aria-describedby')==='error':!invalid,code)
    if(invalid){invalid.dispatchEvent(new Event('input',{bubbles:true}));assert(!invalid.hasAttribute('aria-invalid'),'clear '+code)}
   }
   const search=document.createElement('form')
   search.onsubmit=e=>e.preventDefault()
   root.append(search);search.requestSubmit();await pause()
   assert(calls.filter(name=>name==='password').length===4,'local form ownership')
   account.assistant={active:true,profile:{name:'Helper'},
    model:{id:'provider/'+'a'.repeat(80),provider:'DeepSeek',url:'https://fixture.invalid/v1',ref:'fixture'},
    refs:{fixture:{url:'https://fixture.invalid/v1',label:'Fixture'},'second-ref':{url:'https://fixture.invalid/v1',label:'Second'}}}
   account.step='model';await load()
   assert(!$('#usageSummary')&&!$('#roles'),'setup avoids usage and inline auxiliary roles')
   $('[data-x=modelRoles]').click()
   assert($('.auxModels[open] [data-model-role=fallback]'),'auxiliary dialog')
   $('.auxModels button').click();await pause()
   $('[data-model-role=workbench] button').click();await pause()
   assert($('#reuse')?.type==='hidden'&&$('.roleModal [data-x=reuse]')&&$('.roleModal [data-x=roleNew]'),'single saved model is summarized with both actions')
   const modal=$('.roleModal[open]')
   assert(modal.scrollWidth<=modal.clientWidth+1,'long model identifiers fit the dialog')
   $('.roleModal [data-x=roleNew]').click();await pause()
   $('[data-x=listCompatible]').click();await pause()
   assert([...$('#modelList').options].some(o=>o.value==='another'),'second model with saved credential')
   change($('#modelList'),'another')
   assert(modelData($('form[data-form=model]')).model==='another'&&
    modelData($('form[data-form=model]')).ref==='fixture','fixed second model uses same credential')
   const modelForm=$('form[data-form=model]')
   const beforeLists=()=>calls.filter(name=>name==='studio/compatible-models').length
   let listed=beforeLists()
   change(modelForm.elements.provider,'native')
   assert(!$('#modelList').hidden&&[...$('#modelList').options].map(o=>o.value).join(',')==='native-fast,native-pro,','native list after reading compatible models')
   assert(!modelForm.elements.key.value&&modelForm.elements.key.required,'compatible credential stays isolated')
   modelForm.elements.key.value='native-fixture-only'
   change(modelForm.elements.provider,'DeepSeek')
   assert(!modelForm.elements.key.value&&modelForm.elements.key.disabled,'native key stays isolated')
   assert(beforeLists()===listed&&$('#modelList').hidden,'return to compatible without automatic requests')
   $('[data-x=listCompatible]').click();await pause()
   change(modelForm.elements.ref,'second-ref')
   assert($('#modelList').hidden&&![...$('#modelList').options].some(o=>o.value==='another'),'old models cleared on credential change')
   listed=beforeLists()
   $('[data-x=listCompatible]').click();await pause()
   assert(beforeLists()===listed+1&&[...$('#modelList').options].some(o=>o.value==='different'),'read models for second credential only')
   change($('#modelList'),'')
   assert(!$('[name=model]').disabled,'manual model entry')
   modelForm.elements.model.value='manual-fixture'
   assert(modelData(modelForm).model==='manual-fixture'&&modelData(modelForm).ref==='second-ref','manual model uses selected credential')
   change(modelForm.elements.provider,'native')
   assert(modelForm.elements.key.value==='native-fixture-only'&&
    [...$('#modelList').options].map(o=>o.value).join(',')==='native-fast,native-pro,','provider draft only restores its own key and models')
   $('.roleModal [data-x=roleBack]').click();await pause()
   account.assistant.routes={fallback:{id:'native-pro',native:'native',provider:'Native'}}
   await load()
   $('[data-model-role=workbench] button').click();await pause()
   assert($('#reuse')?.tagName==='SELECT'&&$('#reuse').options.length===2,'multiple saved models have a working selector')
   $('.roleModal [data-x=roleBack]').click();await pause()
   const openVector=async()=>{$('[data-vector-open]').click();await waitFor(()=>$('.vectorDialog[open] form'));return $('.vectorDialog[open] form')}
   let form=await openVector()
   change(form.elements.pick,'new')
   assert(!form.querySelector('[data-estimate]')&&estimate===0&&
    form.querySelector('[type=submit]').textContent===msg('ui.verify_and_save'),'setup vector fields')
   assert(!form.elements.allow.disabled&&form.elements.allow.required,'setup keeps disclosure and consent')
   $('.vectorDialog[open]').close();await pause()
   account.step='home';await setupView('model','',()=>true,account)
   form=await openVector()
   change(form.elements.pick,model.key)
   const submit=form.querySelector('[type=submit]')
   assert(submit.disabled&&form.innerText.includes(model.endpoint),'estimate wait and endpoint')
   form.elements.password.value='demo';form.elements.allow.checked=true
   form.requestSubmit();await pause()
   assert(!vectorChange,'submit while estimating')
   await pause(180)
   const retryEstimate=form.querySelector('[data-estimate-retry]')
   if(vectorChange)throw Error('premature vector change')
   assert(visible(retryEstimate)&&form.querySelector('[data-estimate]').textContent===vText('unknownSize'),'unknown estimate')
   retryEstimate?.click()
   change(form.elements.pick,'local')
   assert(!visible(submit),'cancel switch')
   change(form.elements.pick,model.key)
   await pause(180)
   assert(!submit.disabled&&form.textContent.includes('251')&&estimate===2,'retry estimate')
   assert(!form.elements.allow.checked,'switch clears consent')
   form.elements.allow.checked=true
   form.elements.password.value='demo'
   form.requestSubmit();await pause()
   assert(vectorChange?.revision===model.revision&&vectorChange?.pick===model.key,'pinned change')
   $('.vectorDialog[open]').close();await pause()
   vector={local:false,model:model.id,stage:'done',key:model.key,endpoint:'https://previous.invalid/v1',dim:512}
   form=await openVector()
   assert(form.elements.pick.value!==model.key,'changed target not active')
   $('.vectorDialog[open]').close();await pause()
   vector={...vector,endpoint:model.endpoint,available:false}
   form=await openVector()
   assert(form.elements.pick.value!==model.key&&!$('.vectorDialog[open]').innerText.includes(vText('done')),'invalid consent is not success')
   stale=true
   change(form.elements.pick,model.key)
   await waitFor(()=>!form.querySelector('[type=submit]').disabled)
   form.elements.password.value='demo'
   form.elements.allow.checked=true
   form.requestSubmit()
   await waitFor(()=>form.querySelector('[data-vector-refresh]:enabled'))
   assert(form.querySelector('[type=submit]').hidden&&form.innerText.includes(vText('refresh')),'stale revision needs refresh')
   const posted=vectorWrites
   model.endpoint='https://replacement.example.invalid/v1'
   model.revision='version-4'
   form.querySelector('[data-vector-refresh]').click()
   await waitFor(()=>!form.isConnected)
   form=$('.vectorDialog[open] form')
   change(form.elements.pick,model.key)
   assert(!form.elements.allow.checked&&form.innerText.includes(model.endpoint)&&form.innerText.includes(model.revision)&&vectorWrites===posted,'refresh then review new binding')
   $('.vectorDialog[open]').close()
   account.mustChangePassword=true
   delete account.assistant
   await load()
   change($('#language'),language==='en'?'zh-CN':'en');await pause()
   assert($('#initialPassword')&&document.documentElement.lang!==language,'initial language')
  }
  try{await checks()}catch(e){problems.push(e.stack)}
  await pause()
  const outcome=document.createElement('pre')
  outcome.id='outcome';outcome.textContent=problems.join(' | ')||'PASS'
  document.body.append(outcome)
 })
}
