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
// A sibling navigation checkout can exercise the real assistant before integration.
const nav=process.env.JOIN_NAV_WEB
const read=name=>readFileSync(resolve(nav&&['app.js','studio.js','portal.js','planner.js','library.js'].includes(name)?nav:web,name))
const packs=Object.fromEntries(['zh-CN','en'].map(k=>[k,JSON.parse(read('locales/'+k+'.json'))]))
if(process.env.WORKSPACE_STRINGS)for(const [key,[zh,en]] of Object.entries(JSON.parse(readFileSync(process.env.WORKSPACE_STRINGS)))){
 packs['zh-CN'].messages[key]=zh;packs.en.messages[key]=en
}
const server=createServer((req,res)=>{
 const name=req.url.slice(1)
 if(!name)return res.end(read('index.html').toString().replace('<head>','<head><script src="/fixture.js"></script>'))
 if(name==='fixture.js')return res.end('('+fixture.toString()+')('+Boolean(nav)+')')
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
  const profile=mkdtempSync(resolve(tmpdir(),'join-'))
  const child=spawn(shell,['--user-data-dir='+profile,'--disable-background-networking','--disable-gpu','--no-first-run','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1','--window-size='+width+',844','--dump-dom','--virtual-time-budget=50000','http://127.0.0.1:'+server.address().port+'/#'+language],{windowsHide:true,timeout:20000})
  let html='',err=''
  child.stdout.setEncoding('utf8').on('data',s=>html+=s)
  child.stderr.on('data',s=>err+=s)
  await once(child,'close')
  const result=html.match(/<pre id="outcome">([^<]+)/)?.[1]
  if(result!=='PASS')throw Error(result||err.slice(-500)+html.slice(-500))
  console.log(language,width,result)
 }
}finally{server.close()}

function fixture(requireNavigation){
 localStorage.setItem('cogniva.language',location.hash.slice(1))
 const account={step:'channels',desktopHash:'a'.repeat(64),zone:'UTC',zones:['UTC'],members:[],assistant:{active:true,profile:{name:'Test'},model:{id:'mock'},channels:{}}}
 const pc={tasks:[]},calls=[],problems=[],messages=[],requests=[],contexts=[]
 const first='11111111-1111-4111-8111-111111111111',second='22222222-2222-4222-8222-222222222222'
 const bots=[first,second].map(id=>({id,name:'Same'}))
 let paperclip=true,target,answer='',multiple=false
 let previewAgent='wrong',dot={phase:'pairing',agent:'a',binding:'b',hasGuide:true},grok={phase:'new'},qr=0,fail=false,connected=false,checkError=false
 let disconnect,recover,pcStatusError=false,firstReadFailed=false,secondReadFailed=false
 window.onerror=m=>problems.push(m)
 window.onunhandledrejection=e=>problems.push(e.reason.message)
 window.fetch=async(url,options={})=>{
  const name=url.slice(5),data=JSON.parse(options.body||'{}')
  calls.push(name)
  const ok=(data,status=200)=>new Response(JSON.stringify(data),{status})
  const grokReadError=agent=>ok({phase:'error',agent,name:'Same',bots,reason:'api.paperclip_read'})
  switch(name){
   case 'dot-mcp/requests/fixture-request':return ok({id:'fixture-request',agentConnection:true,clientName:'Client',redirectOrigin:'https://example.invalid'})
   case 'dot-mcp/requests/fixture-request/dot-pairing/preview':return ok({providerKind:multiple?'grok_bot':'openai_dot',agent:{id:previewAgent,name:'Fixture'},company:{name:'Test'},permissions:'read '.repeat(480),accessDuration:'limited'})
   case 'members/pending':return ok({items:multiple?bots.map(b=>({kind:'grok',agent:b.id,name:b.name,binding:b.id===first?'other':'wanted'})):[{kind:'dot',agent:'a',name:'Fixture',binding:'b'}]})
   case 'state':return ok(account)
   case 'studio/info':return ok({roles:['workbench'],catalog:{}})
   case 'studio/status':return ok({installed:true,online:true,live:{telegram:connected?'connected':'failed'}})
   case 'studio/go':account.step=data.step;return ok({})
   case 'studio/qr':qr++;return ok({error:'QR failed'},400)
   case 'studio/bind':return ok({error:'Invalid fixture'},400)
   case 'portal/activity':return ok({items:[],people:[]})
   case 'studio/chat-list':return ok({items:[{id:'trial',title:'Trial',created:1}],folders:[]})
   case 'studio/chat-new':return ok({id:'trial'})
   case 'studio/chat-read':return ok({messages:messages.slice()})
   case 'studio/chat-say':
    contexts.push(JSON.parse(data.page))
    messages.push({question:data.value,answer})
    return ok({answer})
   case 'members/disconnect':
    disconnect=data
    return ok({error:'Binding changed'},400)
   case 'members/recover':
    recover=data
    target={...target,phase:'verify',recovery:''}
    return ok(target)
   case 'members/routine':
    requests.push({bot:data.bot,binding:data.binding})
    if(requests.length===1)return grokReadError(second)
    target={...target,phase:'verify',revision:4}
    return ok(target)
   case 'members/verify':
    target={...target,phase:'checking'}
    return ok(target)
   case 'codex/approve':return ok({error:'Pairing expired'},409)
   case 'members/state':
    if(data.provider==='dot')return ok(dot)
    if(secondReadFailed&&data.bot===second)return grokReadError(second)
    if(target&&data.bot===second)return ok(target)
    if(firstReadFailed&&(!data.bot||data.bot===first))return grokReadError(first)
    return fail?ok({error:'Offline'},503):ok(grok)
   case 'members/guide':return ok({...(data.bot===second?target:dot),code:'sample',endpoint:'https://example.invalid/mcp',expires:new Date(Date.now()+90000)})
   case 'codex/status':return pcStatusError?ok({error:'Unavailable'},503):ok(pc)
   case 'checks':return checkError?ok({error:'Check failed'},503):ok({database:true,web:true,openbao:true,paperclip,openviking:true,...(account.assistant.active?{assistant:!account.assistant.channels.telegram||connected}:{})})
   case 'finish':account.step='home';return ok({})
   default:return ok({})
  }
 }
 window.addEventListener('load',async()=>{
  const pause=(ms=25)=>new Promise(r=>setTimeout(r,ms))
  const assert=(condition,label)=>{if(!condition)throw Error(label)}
  const get=q=>{const el=document.querySelector(q);assert(el,q);return el}
  const click=async q=>{
   const el=get(q),dialog=el.closest('.confirmBox')
   assert(el.getClientRects().length&&!el.disabled,'inaccessible '+q)
   el.click();await pause()
   // Virtual time may suspend the animation frame that dispatches the native close event.
   if(dialog?.isConnected&&!dialog.open){dialog.dispatchEvent(new Event('close'));await pause()}
  }
  let result='PASS'
  try{
   await pause()
   assert(!get('#notify').offsetWidth&&!calls.includes('studio/status'),'web only')
   await click('[data-v=weixin]')
   await click('#authPanel [data-x=bind]')
   assert(qr===2&&get('#authPanel [role=alert]').textContent==='QR failed','retry QR')
   await click('[data-x=cancelBind]')
   await click('[data-v=telegram]')
   get('[name=token]').value='sample'
   get('[name=user]').value='123'
   await click('#authPanel button.primary')
   assert(get('#authPanel [role=alert]').textContent==='Invalid fixture'&&get('[name=user]').value==='123','keep fields')
   await click('[data-x=cancelBind]')
   assert(get('.confirmBox').open,'confirm discarding the unsaved channel form')
   await click('.confirmBox [value=yes]')
   await click('[data-x=done]')
   assert(!get('.enrollGrid section:first-child').querySelector('button'),'managed')
   assert(!memberGrid(true).includes('data-desk="probe"'),'no duplicate probe during initial detection')
   assert(document.documentElement.scrollWidth<=innerWidth,'width')
   if(window.openSiteSettings){
    const start=calls.length
    const site=account.site={address:'192.0.2.5',domain:'',origin:'http://192.0.2.5:8880',httpPort:8880,httpsPort:8443,https:false}
    const limited=()=>{
     assert(!document.querySelector('.httpNotice,.httpWarning'),'no generic warning on member page')
     assert(document.querySelectorAll('.httpsMember').length===3,'three restricted members')
     assert(document.querySelectorAll('[data-desk=https]').length===1,'shared HTTPS entry')
     const next=document.querySelector('[data-desk=verify]')
     if(next)assert(next.textContent.trim()===msg('ui.next'),'onboarding continues with next')
     assert(!document.querySelector('[data-desk=cloud],[data-desk=guide],[data-desk=approve]'),'no insecure actions')
     for(const el of document.querySelectorAll('.memberBox,.enrollGrid,.enrollGrid>*'))
      assert(el.scrollWidth<=el.clientWidth+1,'card overflow '+el.className)
    }
    await load();limited()
    await click('[data-desk=https]')
    assert(!get('#siteSetup #siteHttps').checked&&account.step==='check','setup entry')
    assert(!document.querySelector('.httpWarning')&&get('#certHint').textContent===msg('ui.http_limited'),'only local HTTP hint')
    await click('#siteHttps')
    get('#certMode').value='import'
    get('#certMode').dispatchEvent(new Event('change',{bubbles:true}))
    await click('#certSelection')
    assert(get('#certDialog').open&&get('.certNotice').textContent.includes(msg('ui.http_key')),'private key risk remains in import dialog')
    assert(get('.certFooter button').disabled,'empty certificate cannot be applied')
    await click('.certHeader [data-cert=done]')
    await click('[data-act=siteBack]');limited()
    assert(!calls.slice(start).some(x=>x.startsWith('members/')||x.startsWith('codex/')),'no remote probes')
    await click('[data-desk=verify]')
    assert(!get('#finish').disabled,'HTTP can finish')
    await click('#finish')
    await showPanel('team');await pause();limited()
    assert(get('#hrHealth .good')&&get('[data-desk=to-hermes]'),'Hermes stays available')
    assert((await memberTarget('grok:'+second)).dataset.platform==='grok'&&!document.querySelector('dialog[open]'),'restricted deep link')
    await click('[data-desk=https]')
    get('#siteSettings')
    account.step='check';site.https=true
    for(const host of ['192.0.2.5:8443','demo.example.org:8443','192.0.2.5']){
     site.origin='https://'+host
     await load();await click('[data-desk=guide]')
     assert(get('#cxPromptText').value.includes(site.origin+'/cogniva-codex.exe'),'connector address '+host)
     get('#cxDialog').close()
     assert(document.querySelectorAll('[data-desk=cloud]').length===2,'HTTPS unblocked')
    }
    delete account.site
    await load()
   }
   await click('[data-desk=guide]')
   assert(!document.querySelector('#cxBinding [data-desk=probe-pc],[data-platform=grok] [data-desk=probe]'),'unconnected members only offer connection')
   assert(get('#joinMode').value==='read'&&get('#joinScope').value==='current','scope')
   const scope=get('#joinScope'),mode=get('#joinMode'),path=get('#joinPath'),instruction=get('#cxPromptText')
   const swap=(el,value)=>{el.value=value;el.dispatchEvent(new Event('change'))}
   swap(scope,'path')
   path.value='Projects\\Example';path.dispatchEvent(new Event('input'))
   assert(get('[data-desk=copy]').disabled&&!instruction.value,'relative project path cannot be copied')
   path.value="D:\\Projects\\Owner's demo";path.dispatchEvent(new Event('input'))
   assert(!get('[data-desk=copy]').disabled&&instruction.value.includes("'D:\\Projects\\Owner''s demo' --read-only"),'absolute project path and access in the preview')
   swap(mode,'write')
   assert(instruction.value.includes('--writable')&&!instruction.value.includes('--read-only'),'write scope updates the command preview')
   swap(scope,'all');swap(mode,'read')
   assert(instruction.value.includes('--all-projects --read-only')&&path.hidden,'whole-computer preview switches scopes without carrying a directory')
   swap(scope,'current')
   pc.request={machine:'fixture',code:'123',projects:['*'],allProjects:true,readOnly:true,memoryAvailable:true}
   pc.memoryModel=true
   document.dispatchEvent(new Event('visibilitychange'));await pause()
   assert(get('[data-desk=approve]').dataset.id==='123'&&!calls.includes('codex/approve'),'explicit approval')
   const memory='#cxBinding [name=memory]',importHistory='#cxBinding [name=historyImport]'
   await click(memory);await click(importHistory)
   pcStatusError=true
   const count=calls.length
   await click('[data-desk=probe-pc]')
   assert(calls.slice(count).join()==='codex/status'&&!document.querySelector(memory),'failed read, single probe')
   pcStatusError=false
   await click('[data-desk=probe-pc]')
   assert(get(memory).checked&&get(importHistory).checked&&!calls.includes('codex/approve'),'restore draft for same request')
   pc.request={...pc.request,code:'456'}
   await syncDesk(true)
   assert(!get(memory).checked&&!get(importHistory).checked,'replacement request has no choices from the previous one')
   pc.request={...pc.request,code:'123'}
   await syncDesk(true)
   assert(!get(memory).checked&&!calls.includes('codex/approve'),'older request draft was discarded')
   await click('[data-platform=dot] [data-desk=cloud]')
   assert(get('#cloudGuide textarea').value.includes('example.invalid')&&!calls.includes('members/invite'),'reuse')
   dot={...dot,phase:'subscribe',hasGuide:false,subscribed:true}
   document.dispatchEvent(new Event('visibilitychange'));await pause()
   get('[data-desk=event-test]')
   assert(!calls.includes('members/event-test'),'no implicit wake')
   await click('[data-desk=close]')
   await click('[data-platform=grok] [data-desk=cloud]')
   await click('[data-desk=close]')
   assert(!document.querySelector('dialog[open]'),'pristine bot dialog closes directly')
   await click('[data-platform=grok] [data-desk=cloud]')
   get('#botRoute').value='named'
   get('#botRoute').dispatchEvent(new Event('change'))
   get('#botName').value='Fixture'
   for(const value of ['shared','named']){
    get('#botRoute').value=value;get('#botRoute').dispatchEvent(new Event('change'))
   }
   assert(get('#botName').value==='Fixture','route keeps draft')
   await click('#cloudGuide [data-desk=cloud]')
   assert(get('#botName').value==='Fixture'&&get('#guideStatus').textContent,'preserve bot name')
   get('#cxDialog').dispatchEvent(new MouseEvent('click',{bubbles:true,clientX:-1,clientY:-1}))
   await pause()
   await click('.confirmBox [value=cancel]')
   assert(get('#botName').value==='Fixture','keep editing after backdrop close')
   get('#cxDialog').dispatchEvent(new Event('cancel',{cancelable:true}))
   await pause()
   await click('.confirmBox [value=cancel]')
   assert(get('#botName').value==='Fixture','keep editing after Escape')
   await click('[data-desk=close]')
   await click('.confirmBox [value=yes]')
   await click('[data-platform=grok] [data-desk=cloud]')
   assert(get('#botName').value==='','discard bot name on confirmed close')
   await click('[data-desk=close]')
   fail=true
   await detect('grok')
   await click('[data-platform=grok] [data-desk=probe]')
   assert(get('[data-platform=grok] [role=alert]').textContent==='Offline','row error')
   fail=false;grok={phase:'routine',agent:'g',binding:'r',revision:1}
   await click('[data-platform=grok] [data-desk=cloud]')
   assert(get('#routineSteps [aria-current=step]').dataset.step==='1','start at routine list')
   assert(get('.routineExampleRow strong').textContent==='知衍','unnamed routine display')
   assert(routineName({name:'Grok Bot'})==='知衍','default provider display name is unnamed')
   assert(routinePrompt({binding:'bind-fixture',name:'慕婉'}).includes('知衍 · 慕婉'),'named routine prompt')
   assert(routinePrompt({binding:'bind-fixture',name:'慕婉'}).includes('bindingId bind-fixture'),'prompt keeps matching binding')
   assert(!get('#hookURL').getClientRects().length,'credentials are only displayed on step two')
   assert(get('.routineExampleList').children.length===3,'routine example has list context')
   await click('#routineExampleNext')
   assert(get('#routineSteps [aria-current=step]').dataset.step==='2'&&get('#hookURL').getClientRects().length,'illustration opens webhook fields')
   assert(get('#routineStep2 figcaption b').textContent==='知衍','same routine on the detail example')
   assert(document.querySelectorAll('.routineExampleField.isTarget').length===2&&document.querySelectorAll('.routineExampleField').length===3,'only URL and key highlighted')
   assert(get('#hookURL').value===''&&get('#hookKey').value==='','example values stay out of the real form')
   await click('[data-desk=close]')
   await click('[data-desk=verify]')
   assert(!document.querySelector('#reportSetup')&&!get('#finish').disabled,'optional pending')
   assert(account.step==='verify','review persisted')
   await load()
   get('#finish')
   await click('.actions [data-desk=members]')
   assert(account.step==='check','back persisted')
   await load()
   await click('[data-desk=verify]')
   checkError=true
   await click('[data-act=retry]')
   assert(get('#checkText').textContent==='Check failed'&&get('#finish').disabled,'check failed')
   checkError=false
   await click('[data-act=retry]')
   assert(!get('#finish').disabled,'check recovered')
   account.assistant.channels.telegram='@fixture'
   account.step='channels'
   await load()
   assert(get('[data-x=done]').disabled,'offline channel blocked')
   connected=true
   await click('[data-x=probe-channel]')
   assert(!get('[data-x=done]').disabled,'probe existing connection')
   await click('[data-x=done]')
   connected=false
   await click('[data-desk=verify]')
   assert(get('#finish').disabled,'failed enabled check')
   await click('#returnChannel')
   get('.channelList')
   const beforeSkip=calls.length
   account.step='check'
   account.assistant={active:false,channels:{weixin:'old'}}
   await load()
   assert(get('.enrollGrid').children.length===3,'skip assistant')
   const checks=()=>calls.filter(x=>x==='checks').length
   paperclip=false
   await click('[data-desk=verify]')
   assert(get('#finish').disabled,'block during Paperclip restart')
   const initial=checks()
   await pause(2200)
   assert(checks()===initial+1&&get('#finish').disabled,'automatic Paperclip recheck')
   paperclip=true
   const priorGrok=grok
   grok={phase:'ready',agent:'g',name:'Grok Bot'}
   await pause(4100)
   assert(get('.joinCheck .state.good').textContent===msg('ui.ready'),'normal member style')
   grok=priorGrok
   assert(checks()===initial+2&&!get('#finish').disabled,'automatic Paperclip recovery')
   paperclip=false
   await load()
   const restored=checks()
   await pause(31000)
   assert(checks()===restored+4&&get('#finish').disabled&&get('#services .bad'),'bounded Paperclip retries')
   await click('[data-act=retry]')
   paperclip=true
   await click('[data-act=retry]')
   const manual=checks()
   await pause(2300)
   assert(!get('#finish').disabled&&checks()===manual,'manual success cancels scheduled check')
   assert(!calls.slice(beforeSkip).includes('studio/status')&&!get('#services').textContent.includes('WeChat'),'skip channels')
   await click('#finish')
   get('#desk [data-act=home].selected')
   account.assistant={active:true}
   await load()
   get('#desk [data-act=home].selected')
   await showPanel('settings')
   assert(!workFeatures().channels&&!document.querySelector('[data-v=channels]'),'incomplete settings')
   await click('[data-v=install]')
   get('form[data-form=profile]')
   assert(!calls.includes('studio/install'),'resume without reinstall')
   await openModelSettings('extract')
   get('[data-model-role=extract]')
   assert(!document.querySelector('[data-model-role=main]'),'no assistant model without profile')
   account.assistant.profile={name:'Fixture'}
   await load()
   assert(!workFeatures().channels,'profile only')
   await openModelSettings('main')
   get('[data-model-role=main]')
   account.assistant.model={id:'mock'}
   view='home'
   await load()
   get('#desk [data-act=home].selected')
   assert(workFeatures().channels,'enabled channels')
   const integrated=workFeatures().team.locate===memberTarget
   assert(!requireNavigation||integrated,'navigation not linked')
   const send=async (question,reply)=>{
    answer=reply
    const input=get('.composer textarea')
    input.value=question;input.form.requestSubmit();await pause()
   }
   grok={phase:'pairing',agent:first,name:'Same',binding:'other',bots,hasGuide:true}
   target={phase:'pairing',agent:second,name:'Same',binding:'wanted',bots,hasGuide:true}
   const wanted='grok:'+second
   if(integrated){
    await click('[data-x=float]')
    await send('Connect Grok','Which one? [[cogniva:team:grok:'+first+']] [[cogniva:team:'+wanted+']]')
    assert(!memberContext()&&document.querySelectorAll('.pageAction').length===2,'ambiguous waits')
    await send('Second one','[[navigate:team:'+wanted+']]')
    assert(currentObject()?.id===wanted&&current==='trial','assistant exact target')
   }else{
    await showPanel('team')
    await memberTarget(wanted)
   }
   assert(memberContext()?.id===wanted&&get('#cloudGuide').dataset.binding==='wanted','same name exact')
   const options=get('.botPicker').options
   assert(options[0].text!==options[1].text&&options[1].selected,'distinguish duplicates')
   get('#cloudGuide textarea')
   assert(!calls.includes('members/invite'),'no replacement')
   target={...target,phase:'routine',revision:3,hasGuide:false}
   document.dispatchEvent(new Event('visibilitychange'));await pause()
   assert(get('.routineExampleRow strong').textContent==='知衍 · Same','selected bot name without display disambiguation')
   await click('[data-step="2"]')
   get('#hookURL').value='https://example.invalid/fixture'
   get('#hookKey').value='fixture-only'
   await click('[data-step="1"]')
   assert(!get('#hookKey').getClientRects().length&&get('#hookKey').value==='fixture-only','back hides rather than discards draft')
   await click('#routineNext')
   assert(get('#hookKey').value==='fixture-only','next restores draft')
   const viewBounds=get('#cxDialog').getBoundingClientRect()
   const stepBounds=get('#routineSteps').getBoundingClientRect()
   assert(stepBounds.width>0&&stepBounds.left>=viewBounds.left&&stepBounds.right<=viewBounds.right,'steps fit the dialog')
   secondReadFailed=true
   await click('#wakeRead')
   assert(get('#hookKey').value==='fixture-only'&&get('#cloudError').textContent===msg('gw.readFail'),'failed refresh keeps the open routine draft')
   await click('#wakeSubmit')
   assert(!requests.length&&get('#hookKey').value==='fixture-only'&&get('#cloudError').textContent===msg('gw.readFail'),'failed preflight keeps draft without writing')
   secondReadFailed=false
   await click('#wakeSubmit')
   assert(get('#wakeSubmit').hidden&&get('#hookKey').value==='fixture-only'&&get('#cloudError').textContent===msg('gw.saveFail'),'failed read after save keeps draft and blocks resend')
   await click('#wakeRead')
   assert(get('#hookKey').value==='fixture-only'&&get('#hookURL').value.endsWith('/fixture')&&!get('#wakeSubmit').hidden,'restore same revision')
   assert(requests.length===1&&requests[0].bot===second&&requests[0].binding==='wanted','single intended write')
   await click('#wakeSubmit')
   assert(requests.length===2&&requests.every(r=>r.bot===second&&r.binding==='wanted')&&memberContext().phase==='checking','manual retry same target')
   target={...target,phase:'ready',revision:4}
   await click('#wakeRead')
   assert(memberContext()?.phase==='ready'&&!document.querySelector('#hookKey'),'confirmed clears form')
   await click('[data-desk=close]')
   if(integrated){
    await send('What happened?','Checked')
    const context=contexts.at(-1)
    assert(context.feedback?.id===wanted&&context.feedback.state==='completed','next question feedback')
    assert(context.previous?.id===wanted,'same object retained across approval')
    assert(!JSON.stringify(context).includes('fixture-only'),'private fields excluded')
    await closeFloat()
   }
   await click('[data-platform=grok] [data-desk=add-bot]')
   get('#botName').value='Extra'
   await click('#cloudGuide [data-desk=cloud]')
   assert(get('#botName').value==='Extra','new bot draft does not adopt an existing member')
   await click('[data-desk=close]')
   await click('.confirmBox [value=yes]')
   target={...target,phase:'reconnect'}
   assert(await memberTarget(wanted),'reconnect target')
   await click('[data-desk=remove-cloud]')
   assert(get('.confirmBox').textContent.includes(second)&&get('.confirmBox').textContent.includes('Same'),'disconnect specific member')
   await click('.confirmBox [value=cancel]')
   assert(!calls.includes('members/disconnect')&&memberContext().id===wanted,'cancel keeps original')
   await click('[data-desk=remove-cloud]')
   await click('.confirmBox [value=yes]')
   assert(disconnect.bot===second&&disconnect.binding==='wanted'&&get('#cloudError').textContent==='Binding changed','disconnect only the selected binding')
   await click('[data-desk=close]')
   target={...target,phase:'recovery',recovery:'proof'}
   await memberTarget(wanted)
   await click('#wakeRecover')
   assert(!recover&&get('.confirmBox').textContent.includes(second),'no automatic recovery')
   await click('.confirmBox [value=yes]')
   assert(recover.bot===second&&recover.binding==='wanted'&&recover.recovery==='proof'&&recover.revision==='4'&&memberContext().phase==='verify','recovery pinned to reviewed bot')
   await click('[data-desk=close]')
   dot={phase:'error',agent:'a',binding:'b',cleanup:true}
   await memberTarget('dot:a')
   assert(get('[data-desk=remove-cloud]')&&!document.querySelector('[data-desk=invite]'),'cleanup before reinvite')
   await click('[data-desk=close]')
   dot={phase:'ready',agent:'a',binding:'b',dotTools:'sent'}
   await memberTarget('dot:a')
   assert(get('#cloudGuide').textContent.includes(msg('join.installPending'))&&!document.querySelector('[data-desk=install-dot]'),'uncertain tools are not reinstalled')
   await click('[data-desk=close]')
   let valid=true
   const late=memberTarget(wanted,()=>valid)
   valid=false
   assert(!await late&&!document.querySelector('dialog[open]'),'late response')
   const probe=await memberTarget('codex')
   assert(probe.dataset.desk==='approve'&&!calls.includes('codex/approve'),'codex approval focus only')
   await click('[data-desk=approve]')
   assert(get('#cxBinding [role=alert]').textContent==='Pairing expired'&&!probe.disabled,'expired approval recoverable')
   target={...target,phase:'routine',revision:5}
   await memberTarget(wanted)
   get('#hookKey').value='do-not-reuse'
   target={...target,binding:'replaced'}
   await click('#wakeRead')
   assert(!document.querySelector('#hookKey')&&get('#cloudGuide [role=alert]').textContent,'old Grok binding invalidated')
   await click('[data-desk=close]')
   dot={phase:'subscribe',agent:'a',binding:'b',subscribed:true}
   await memberTarget('dot:a')
   get('[data-desk=event-test]')
   dot={...dot,binding:'new-binding'}
   document.dispatchEvent(new Event('visibilitychange'));await pause()
   assert(get('#cloudGuide [role=alert]')&&!document.querySelector('[data-desk=event-test]'),'stale dot binding')
   await click('[data-desk=close]')
   let wrong=false
   try{await memberTarget('dot:wrong')}catch{wrong=true}
   assert(wrong&&!document.querySelector('dialog[open]'),'wrong dot')
   const grokCard='[data-platform=grok]'
   grok={...grok,phase:'ready',agent:first,binding:'other',revision:6}
   target={...target,phase:'ready',agent:second,binding:'wanted',revision:6,bots}
   grokAgent=first
   await detect('grok')
   assert(!document.querySelector(grokCard+' [data-desk=probe]'),'connected members use the roster refresh')
   fail=true
   await click('.hubControls [data-desk=refresh]')
   const accountPicker=get(grokCard+' .botPicker')
   assert(accountPicker.value===first&&get(grokCard+' [role=alert]').textContent==='Offline','failed status preserves the known other Bot choices')
   accountPicker.value=second;accountPicker.dispatchEvent(new Event('change',{bubbles:true}));await pause()
   assert(get(grokCard+' .botPicker').value===second&&get(grokCard+' [data-desk=to-grok]'),'another Bot can be selected while the first read fails')
   fail=false
   const failureStart=calls.length
   grokAgent='';firstReadFailed=true
   await workspace()
   const initialPicker=get(grokCard+' .botPicker')
   assert(initialPicker.value===first&&get(grokCard+' [role=alert]').textContent===msg('api.paperclip_read'),'first Bot read failure displays other choices and a translated error')
   await workspace()
   const recreated=get(grokCard+' .botPicker')
   assert(!initialPicker.isConnected&&recreated.value===first&&get(grokCard+' [role=alert]').textContent===msg('api.paperclip_read'),'recreated card keeps choices and the selected failed Bot')
   recreated.value=second;recreated.dispatchEvent(new Event('change',{bubbles:true}));await pause()
   assert(get(grokCard+' [data-desk=to-grok]')&&get(grokCard+' .botPicker').value===second,'fresh chooser reaches the other Bot')
   assert(!calls.slice(failureStart).some(k=>['invite','disconnect','routine','verify','recover'].some(op=>k==='members/'+op)),'failed Bot read and switching only read member data')
   firstReadFailed=false
   account.assistant={active:true}
   await channelDestination('',()=>true)
   assert(!document.querySelector('.channelList'),'stale destination')
   dot={phase:'pairing',agent:'a',binding:'b',hasGuide:true}
   await pairPage('fixture-request')
   assert(get('#grantApprove').disabled,'wrong member blocked')
   previewAgent='a'
   await pairPage('fixture-request')
   assert(!get('#grantApprove').disabled&&get('#grantPreview').textContent.includes('read'),'review permissions')
   multiple=true
   target={phase:'pairing',agent:second,binding:'wanted'}
   const longGrant=get('#grantPreview')
   assert(longGrant.clientHeight<longGrant.scrollHeight&&getComputedStyle(longGrant).overflowY==='auto','bounded permission review')
   longGrant.scrollTop=longGrant.scrollHeight
   assert(longGrant.scrollTop>0,'can scroll grant')
   previewAgent=first
   await pairPage('fixture-request')
   const select=get('#pendingAgent')
   assert(select.value===''&&select.options[1].text!==select.options[2].text,'no same-name default')
   select.value='1';select.dispatchEvent(new Event('change'));await pause()
   assert(get('#grantApprove').disabled,'other agent blocked')
   previewAgent=second
   await click('#readAgain')
   assert(get('#pendingAgent').value==='1'&&!get('#grantApprove').disabled,'retain selection after retry')
   const previousLanguage=locale,otherLanguage=locale==='zh-CN'?'en':'zh-CN'
   const language=get('#language'),section=get('#grantPreview'),previousGrant=section.innerHTML
   section.scrollTop=section.scrollHeight
   const scroll=section.scrollTop,previousCalls=calls.length,previousHeading=get('#start h1').textContent
   function switchLanguage(value){language.value=value;language.dispatchEvent(new Event('change',{bubbles:true}))}
   switchLanguage(otherLanguage)
   assert(document.documentElement.lang===otherLanguage&&get('#start h1').textContent!==previousHeading&&
    get('#grantApprove').textContent===msg('guide.allow')&&get('#readAgain').textContent===msg('ui.check_again')&&
    section.getAttribute('aria-label')===msg('guide.authorize'),'authorization controls follow language')
   assert(get('#pendingAgent').value==='1'&&get('#grantPreview')===section&&section.innerHTML===previousGrant&&section.scrollTop===scroll&&
    !get('#grantApprove').disabled&&calls.length===previousCalls,'switch language in place without changing consent')
   switchLanguage(previousLanguage)
   assert(calls.filter(n=>n==='codex/approve').length===1&&calls.filter(n=>n==='members/verify').length===1,'only manual test and approval')
   assert(!calls.some(n=>/invite|install-dot|event-test|deliver|dot-pairing$/.test(n)),'no grants or sends')
   assert(!problems.length,problems.join(','))
  }catch(e){result=e.message+' '+e.stack+' '+problems.join(',')}
  const out=document.createElement('pre');out.id='outcome';out.textContent=result;document.body.append(out)
 })
}
