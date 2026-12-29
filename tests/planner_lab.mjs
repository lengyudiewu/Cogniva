// Disposable HTTP fixture. Real planner and styles, no account, server, or model.
import {createServer} from 'node:http'
import {readFileSync, mkdtempSync} from 'node:fs'
import {spawn} from 'node:child_process'
import {resolve,basename} from 'node:path'
import {tmpdir} from 'node:os'
import {once} from 'node:events'
const shell=process.env.HEADLESS_SHELL
if(!shell||!/^chrome-headless-shell(.exe)?$/i.test(basename(shell)))throw Error('Set HEADLESS_SHELL')
const read=name=>readFileSync(new URL('../web/'+name,import.meta.url),'utf8')
const packs=Object.fromEntries(['zh-CN','en'].map(k=>[k,JSON.parse(read('locales/'+k+'.json'))]))
if(process.env.PLANNER_STRINGS){
 const entries=Object.entries(JSON.parse(readFileSync(process.env.PLANNER_STRINGS,'utf8')))
 for(const [key,[zh,en]] of entries){packs['zh-CN'].messages[key]=zh;packs.en.messages[key]=en}
}
const app=read('app.js')
const draftHelpers=app.slice(app.indexOf('const paths='),app.indexOf('\n',app.indexOf('const icon=')))
 +'\n'+read('library.js').match(/Object\.assign\(paths,\{[\s\S]*?\n \}\)/)[0]
 +'\n'+app.slice(app.indexOf('function protectDraft('),app.indexOf('const secretAttrs='))
const server=createServer((req,res)=>{
 if(/^\/(planner\.js|date-time\.js|locale\.js|[a-z-]+\.css)$/.test(req.url)){
  res.setHeader('Content-Type',req.url.endsWith('js')?'text/javascript':'text/css')
  return res.end(read(req.url.slice(1)))
 }
 if(req.url!=='/'){res.writeHead(404);return res.end()}
 res.end('<!doctype html><meta charset="utf-8">'+read('index.html').match(/<link rel="stylesheet"[^>]*>/g).join('')+
 '<body><div id="root"><div id="desk"><main></main></div></div><pre id="outcome"></pre><script>'+draftHelpers+'\nconst languagePacks='+JSON.stringify(packs)+
 ';localStorage.setItem("cogniva.language",location.hash.slice(1))</script><script src="/locale.js"></script><script src="/date-time.js"></script><script src="/planner.js"></script><script>('+exercise.toString()+')()</script>')
})
server.listen(0,'127.0.0.1')
await once(server,'listening')
try{
 for(const [language,width] of [['zh-CN',390],['en',1280],['zh-CN',1280],['en',390]]){
  const profile=mkdtempSync(resolve(tmpdir(),'planner-'))
  const child=spawn(shell,['--user-data-dir='+profile,'--disable-background-networking','--disable-gpu','--no-first-run','--no-proxy-server',
   '--host-resolver-rules=MAP preview.invalid 127.0.0.1, MAP * ~NOTFOUND','--window-size='+width+',844','--dump-dom','--virtual-time-budget=4500',
   '--screenshot='+resolve(profile,'form.png'),'http://preview.invalid:'+server.address().port+'/#'+language],{windowsHide:true,timeout:20000})
  let html='',err=''
  child.stdout.setEncoding('utf8').on('data',s=>html+=s)
  child.stderr.on('data',s=>err+=s)
  await once(child,'close')
  const result=html.match(/<pre id="outcome">([^<]+)/)?.[1]
  if(result!=='PASS')throw Error(result||err.slice(-400)+html.slice(-300))
  console.log(language,width,result,profile)
 }
}finally{server.close()}

async function exercise(){
 const $=window.$=q=>document.querySelector(q)
 const check=(ok,s)=>{if(!ok)throw Error(s)}
 const wait=()=>new Promise(ok=>setTimeout(ok,8))
 const click=async q=>{check($(q),'Missing '+q);$(q).click();await wait()}
 try{
  check(!isSecureContext,'expected plain HTTP')
  let revision='first',mutations=[]
  let fail=true,submitted=[],recovery=0,manualLost=true,historyFailed=true
  let listCase='empty',targetReads=0,deleted=0,desktopState='offline'
  Object.assign(window,{state:{zone:'UTC'},view:'schedule',active:()=>true,platforms:{weixin:'WeChat'},
   esc:s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;'),icon,workFeedback:()=>{},
   Library:{pager:()=>'',bindPages:()=>{}},Migration:{page:()=>'',mount:()=>{}},api:async(op,args)=>{
    if(op==='plans/context')return {zone:'Asia/Shanghai',notify:'preview',channel:'weixin'}
    if(op==='plans/list'){
     if(listCase==='failed')throw Error('fixture list unavailable')
     const jobs=[{revision,id:'test',name:'Fixed zone',zone:'America/New_York',ref:'',target:{kind:'native'},
      schedule:{kind:'once',run_at:'2099-03-03T02:30:00Z'},state:'scheduled'},{id:'old',name:'Old',target:{kind:'agent',agent:'A'},revision:'legacy',needsReview:true,prompt:'Read',schedule:{kind:'cron',expr:'0 9 * * *'},state:'scheduled'}]
     const retained={id:'asleep',name:'Project proof',prompt:'Read',zone:'Asia/Shanghai',revision:'pinned',
      target:{kind:'agent',agent:'C',partners:[],bindings:{C:'paired-computer'}},
      schedule:{kind:'cron',expr:'0 9 * * *'},state:'scheduled'}
     const visible=listCase==='empty'?[]:listCase==='partial'?jobs.slice(0,1):listCase==='offline'?[retained]:jobs
     const unavailable=listCase==='partial'?['OpenViking']:[]
     return {jobs:visible,total:visible.length,page:1,ready:true,channel:'weixin',notify:'preview',zone:'Asia/Shanghai',limited:!!unavailable.length,unavailable}
    }
    if(op==='plans/targets'){
     targetReads++
     if(fail)throw Error('503')
     if(listCase==='offline')return {members:desktopState==='revoked'?[]:
      [{id:'C',name:'Codex',available:false,binding:desktopState==='rebound'?'different-computer':'paired-computer'}],unavailable:true}
     return {members:[{id:'A',name:'Sample',models:['m1']},{id:'B',name:'Sample'}]}
    }
    if(op==='plans/history'){
     if(historyFailed){historyFailed=false;throw Error('history error')}
     return {items:[]}
    }
    if(op==='plans/resolve')return {saved:true}
    if(op==='plans/receipts'&&args.receipt==='live'){
     if(++recovery===2)throw Error('retry receipt')
     return {items:[{id:'live',kind:'agent',edition:true,state:recovery===1?'assigned':'done',delivery:recovery===1?null:'sent'}]}
    }
    if(op==='plans/discard'){
     check(args.id==='old'&&args.checksum==='sample','wrong backup')
     deleted++;return {}
    }
    if(op==='plans/receipts')return {items:[{id:'old',kind:'backup',checksum:'sample',copyAvailable:!deleted,bytes:256,state:'done'}],page:1,total:1}
    if(op==='plans/update'&&['trigger','remove'].includes(args.op)){
     mutations.push(args)
     if(mutations.length===1)throw Error('lost trigger reply')
     return {requested:true}
    }
    if(op==='plans/update'||op==='plans/backup'){
     submitted.push(args)
     if(op==='plans/backup'&&manualLost){manualLost=false;throw Error('network')}
     if(submitted.length===1)throw Error('lost response')
     return {id:'job'}
    }
    throw Error(op)
   }})
  // The common helper may be integrated later than this isolated group.
  if(typeof requestId==='undefined')window.requestId=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('')
  const mount=async()=>{$('main').innerHTML=Planner.page();await Planner.mount()}
  await mount()
  check($('.calEmpty')?.textContent.includes(msg('cal.none'))&&!targetReads,'empty plans wait for targets')
  listCase='partial'
  await click('.calTools [data-plan=refresh]')
  check(!!$('.calRow')&&$('.calNotice').textContent.includes('OpenViking')&&!targetReads,'partial list loses readable source')
  listCase='failed'
  await click('.calNotice [data-plan=refresh]')
  check($('.calNotice').hidden&&$('[data-plan=new]').disabled,'list failure keeps previous readiness')
  check($('.calEmpty')?.textContent.includes('fixture list unavailable'),'list failure has no error')
  listCase='complete'
  await click('.calEmpty [data-plan=refresh]')
  check(document.querySelectorAll('.calRow').length===2&&!$('[data-plan=new]').disabled,'list retry does not restore plans')
  await click('[data-plan=new]')
  check($('dialog'),'HTTP editor')
  check($('dialog [type=submit]').disabled,'unknown members')
  $('textarea').value='Draft'
  fail=false
  await click('dialog [data-members]')
  check($('textarea').value==='Draft','draft on retry')
  await click('[name=kind][value=edition]')
  const select=$('[name=reportModel]')
  select.value='m1'
  await click('[name=kind][value=backup]')
  check($('[name=scopes][value=resources]').checked,'new scheduled backup includes resources')
  await click('[name=kind][value=edition]')
  check(select.value==='m1','retained model')
  const clock=$('[name=time]')
  check(clock.type==='text'&&clock.value==='08:00','24-hour display')
  clock.value='24:00'
  check(!clock.checkValidity(),'invalid hour')
  clock.value='2360'
  clock.dispatchEvent(new Event('input',{bubbles:true}))
  check(!clock.checkValidity(),'invalid minute')
  clock.value='0000'
  clock.dispatchEvent(new Event('input',{bubbles:true}))
  check(clock.value==='00:00'&&clock.checkValidity(),'midnight')
  clock.value='08:00'
  check($('[name=notify]').value==='','quiet by default')
  const period=$('[name=repeat]')
  period.value='weekly'
  period.dispatchEvent(new Event('change',{bubbles:true}))
  await click('dialog [type=submit]')
  await click('dialog [type=submit]')
  check(submitted.length===2&&submitted[0].request===submitted[1].request,'stable request')
  check(submitted[0].repeat==='weekly'&&submitted[0].zone==='Asia/Shanghai'&&submitted[0].models==='{"A":"m1"}','intent')
  await click('[data-plan=edit]')
  check($('[name=date]').value==='2099-03-02'&&$('dialog').textContent.includes('America/New_York'),'native local date')
  await click('dialog [data-plan=close]')
  await click('[data-plan=about]')
  await click('dialog [data-plan=log]')
  await click('dialog [data-plan=log]')
  check(!$('.calNative .hWait'),'history recovered')
  await click('dialog [data-plan=close]')
  await click('[data-plan=about]')
  await click('dialog [data-plan=trigger]')
  revision='second'
  await Planner.bookmark()()
  await click('dialog [data-plan=commit]')
  await click('dialog [data-plan=commit]')
  check(mutations.length===2&&mutations.every(m=>m.revision==='first'),'confirmation version changed')
  check(mutations[0].request&&mutations[0].request===mutations[1].request,'trigger retry request')
  await click('[data-plan=about]')
  await click('dialog [data-plan=trigger]')
  await click('dialog [data-plan=commit]')
  check(mutations[2].request!==mutations[1].request,'new trigger intent')
  await click('[data-plan=about]')
  revision='third'
  await Planner.bookmark()()
  await click('dialog [data-plan=remove]')
  await click('dialog [data-plan=commit]')
  check(mutations[3].revision==='second','remove changed after refresh')
  await click('[data-plan=about][data-v=old]')
  check(!$('dialog [data-plan=trigger]')&&$('dialog').textContent.includes(msg('cal.reviewLegacy')),'old plan review gate')
  await click('dialog [data-plan=edit]')
  check($('textarea').value==='Read'&&$('dialog').textContent.includes(msg('cal.reviewLegacy')),'old plan review details')
  await click('dialog [data-plan=close]')
  const original=setTimeout
  window.setTimeout=(f,n,...rest)=>original(f,n===4400?80:n,...rest)
  await Planner.locate('receipt:live',()=>true)
  check($('dialog').textContent.includes(msg('cal.edition'))&&$('dialog').textContent.includes(msg('cal.pending')),'pending edition')
  await new Promise(ok=>original(ok,240))
  window.setTimeout=original
  check(recovery===3&&$('dialog').textContent.includes(msg('cal.sent')),'auto receipt recovery')
  await Planner.locate('receipt:old',()=>true)
  await click('dialog [data-plan=get]')
  check($('[name=password]'),'direct download')
  Planner.leave()
  view='backups'
  await mount()
  const discard=()=>$('.confirmBox[open]')
  async function respond(value){
   const question=discard()
   await click('.confirmBox[open] button[value='+value+']')
   check(!question.open&&question.returnValue===value,'Confirmation returns selected action')
   // The virtual-time harness can defer the native close event until its final frame.
   if(question.isConnected)question.dispatchEvent(new Event('close'))
   await wait()
  }
  await click('[data-plan=record]')
  await click('dialog [data-plan=discard]')
  await respond('cancel')
  check(!deleted&&$('dialog [data-plan=get]'),'cancel must preserve download')
  await click('dialog [data-plan=discard]')
  await respond('yes')
  check(deleted===1&&!$('[data-plan=get]')&&$('[data-plan=record]'),'remove one server copy')
  await click('[data-plan=record]')
  check(!$('dialog [data-plan=discard]')&&$('dialog').textContent.includes(msg('cal.copyGone')),'keep receipt only')
  await click('dialog [data-plan=close]')
  await click('[data-plan=manual]')
  await click('dialog [type=submit]')
  check(submitted[2].scopes.includes('knowledge')&&submitted[2].scopes.includes('resources'),'manual backup')
  await click('[name=scopes][value=knowledge]')
  await click('dialog [type=submit]')
  check(submitted.length===3&&$('dialog .hAlert').textContent===msg('api.plan_changed'),'changed scope recovery')
  Planner.leave()
  view='schedule'
  await mount()
  await click('[data-plan=new]')
  await click('[name=kind][value=edition]')
  await click('[name=kind][value=agent]')
  const choice=$('[name=notify]')
  choice.value='preview'
  choice.dispatchEvent(new Event('change',{bubbles:true}))
  check(!$('[data-delivery]').hidden,'delivery disclosure')
  $('.hDialogBody').scrollTop=$('.hDialogBody').scrollHeight
  check($('dialog').scrollWidth<=$('dialog').clientWidth+1,'horizontal overflow')
  const changeField=(selector,value)=>{const field=$(selector);field.value=value
   field.dispatchEvent(new Event('change',{bubbles:true}))}
  const expectDiscard=async(selector,message)=>{
   await click(selector)
   check(discard()?.textContent.includes(msg('ui.guide_discard')),message)
   await respond('cancel')
   check(!discard()&&$('dialog.calDialog[open]'),'Keep the editor open')
  }

  await expectDiscard('.calFoot [data-plan=close]','Changing only the notification requires confirmation')
  await click('dialog .hDialogTop [data-plan=close]')
  await respond('yes')
  check(!$('dialog[open]'),'Discard closes the editor')

  await click('[data-plan=new]')
  await click('[name=kind][value=backup]')
  await click('dialog .hDialogTop [data-plan=close]')
  if(discard())await respond('yes')
  Planner.leave()
  view='backups'
  await mount()
  await click('[data-plan=manual]')
  await click('[name=scopes][value=history]')
  await expectDiscard('.calFoot [data-plan=close]','Changing only a backup checkbox is protected')

  Planner.leave()
  view='schedule'
  listCase='offline'
  await mount()
  const asleep='[data-plan=edit][data-v=asleep]'
  await click(asleep)
  check($('[name=agent]').selectedOptions[0].textContent.includes(msg('cal.memberOffline')),'Retained member is identified as offline')
  check(!$('dialog [type=submit]').disabled,'Same authorized offline member can keep the plan')
  await click('dialog .hDialogTop [data-plan=close]')
  check(!discard()&&!$('dialog[open]'),'Untouched edit closes without a confirmation')

  await click(asleep)
  changeField('[name=name]','Edited name')
  const escEvent=new Event('cancel',{cancelable:true})
  $('dialog.calDialog').dispatchEvent(escEvent)
  await wait()
  check(escEvent.defaultPrevented&&discard(),'Escape protects a changed name')
  await respond('cancel')
  check($('[name=name]').value==='Edited name','Cancel keeps the name')
  changeField('[name=name]','Project proof')
  changeField('[name=time]','22:00')
  await click('dialog [type=submit]')
  check(submitted.at(-1).op==='edit'&&submitted.at(-1).agent==='C'&&submitted.at(-1).time==='22:00','Changed time without replacing the offline member')
  check(!discard()&&!$('dialog[open]'),'Saved edit closes without a confirmation')

  desktopState='revoked'
  await mount()
  await click(asleep)
  check($('dialog [type=submit]').disabled,'A revoked member cannot be kept')
  Planner.leave()
  desktopState='rebound'
  await mount()
  await click(asleep)
  check($('dialog [type=submit]').disabled,'Replacement binding cannot be kept')
  Planner.leave()

  desktopState='offline'
  await mount()
  await click('[data-plan=new]')
  check(!$('[name=agent]')&&$('dialog [type=submit]').disabled,'Offline members cannot be assigned to a new plan')
  Planner.leave()
  await mount()
  await click(asleep)
  changeField('[name=repeat]','cron')
  changeField('[name=expression]','19 22 * * 1-5')
  await expectDiscard('.calFoot [data-plan=close]','Changing a Cron expression requires confirmation')
  check($('[name=expression]').value==='19 22 * * 1-5','Cron expression remains after cancel')
  $('#outcome').textContent='PASS'
 }catch(e){$('#outcome').textContent=e.stack}
}
