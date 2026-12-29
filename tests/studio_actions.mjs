// Offline browser regression. Disposable profile, fixture responses only, no real accounts.
import {createServer} from 'node:http'
import {readFileSync,mkdtempSync,existsSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {once} from 'node:events'
import {spawn} from 'node:child_process'
import {join,basename} from 'node:path'
const shell=process.env.HEADLESS_SHELL
if(!shell||!/^chrome-headless-shell(.exe)?$/i.test(basename(shell)))throw Error('Set HEADLESS_SHELL')
const read=name=>readFileSync(new URL('../web/'+name,import.meta.url))
const packs=Object.fromEntries(['zh-CN','en'].map(k=>[k,JSON.parse(read('locales/'+k+'.json'))]))
const preview=process.env.STUDIO_PREVIEW
if(preview&&!['model','pending','channel','credential','setup-model','aux-model','setup-vector'].includes(preview))throw Error('Unknown preview')
const extra=process.env.U1_STRINGS
if(extra&&existsSync(extra))for(const [key,[zh,en]] of Object.entries(JSON.parse(readFileSync(extra)))){
 packs['zh-CN'].messages[key]=zh;packs.en.messages[key]=en
}
let finish
let uploadFailures=1,assetFiles=new Map()
const listing=()=>({
 items:[...assetFiles.values()].map(file=>({id:file.id,name:file.name,bytes:file.body.length,type:'image',created:file.id,group:0,tags:[],gone:false})),
 groups:[{id:0,parent:0,name:''}],tags:[]
})
const server=createServer((req,res)=>{
 const path=req.url.slice(1)
 if(path==='api/resources/list'){res.setHeader('Content-Type','application/json');return res.end(JSON.stringify(listing()))}
 if(path==='api/resources/upload'&&req.method==='POST'){
  const chunks=[]
  req.on('data',chunk=>chunks.push(chunk)).on('end',()=>{
   const name=decodeURIComponent(req.headers['x-file-name']||'')
   res.setHeader('Content-Type','application/json')
   if(req.headers['x-resource-source']!=='avatar'){res.statusCode=400;return res.end(JSON.stringify({error:'Expected avatar source'}))}
   setTimeout(()=>{
    if(uploadFailures-->0){res.statusCode=503;return res.end(JSON.stringify({error:'Fixture upload failed'}))}
    const body=Buffer.concat(chunks)
    const known=[...assetFiles.values()].find(f=>f.body.equals(body))
    if(known)return res.end(JSON.stringify({id:known.id,reused:true}))
    const id=assetFiles.size+1
    assetFiles.set(id,{id,body,name})
    res.end(JSON.stringify({id}))
   },280)
  })
  return
 }
 if(/^api\/resources\/\d+$/.test(path)){
  const item=assetFiles.get(Number(path.split('/').pop()))
  if(!item){res.writeHead(404).end();return}
  res.setHeader('Content-Type','image/png');return res.end(item.body)
 }
 if(path==='result'&&req.method==='POST'){
  let report=''
  req.setEncoding('utf8').on('data',s=>report+=s).on('end',()=>{res.end();finish(report)})
  return
 }
 if(!path)return res.end(read('index.html').toString().replace('<head>','<head><script src="/fixture.js"></script>'))
 if(path==='fixture.js')return res.end('('+fixture.toString()+')('+JSON.stringify(preview)+')')
 if(path==='locales.js')return res.end('const languagePacks='+JSON.stringify(packs))
 if(/^[a-z0-9-]+\.(js|css|svg|ico|png|webp)$/i.test(path))try{
  const file=read(path)
  if(path.endsWith('.css'))res.setHeader('Content-Type','text/css')
  if(path.endsWith('.svg'))res.setHeader('Content-Type','image/svg+xml')
  return res.end(file)
 }catch{}
 res.writeHead(404).end()
})
server.listen(0,'127.0.0.1')
await once(server,'listening')
try{
 for(const [lang,width] of [['zh-CN',390],['en',1280]]){
  uploadFailures=1;assetFiles=new Map()
  const profile=mkdtempSync(join(tmpdir(),'studio-'))
  const report=new Promise(resolve=>{finish=resolve})
  const child=spawn(shell,['--user-data-dir='+profile,'--disable-background-networking','--disable-gpu','--no-first-run','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1','--window-size='+width+',844',...(preview?['--screenshot='+join(tmpdir(),preview+'-'+width+'.png'),'--virtual-time-budget=10000']:[]),'http://127.0.0.1:'+server.address().port+'/#'+lang],{windowsHide:true,timeout:30000})
  child.stdout.resume();child.stderr.resume()
  const closed=once(child,'close')
  if(preview){
   await closed
   if(child.exitCode||!existsSync(join(tmpdir(),preview+'-'+width+'.png')))throw Error('Preview failed')
   continue
  }
  const result=await Promise.race([report,closed.then(()=>null)])
  if(result)child.kill()
  await closed
  console.log(lang,width,result||'No report')
  if(result!=='PASS')process.exitCode=1
 }
}finally{server.close()}

function fixture(preview){
 localStorage.setItem('cogniva.language',location.hash.slice(1))
 const problems=[],requests=[],routes={},wait=(ms=24)=>new Promise(resolve=>setTimeout(resolve,ms))
 const check=(ok,label)=>{if(!ok)problems.push(label)}
 const calls=name=>requests.filter(x=>x.name===name)
 const pause=name=>{
  let release
  routes[name]=new Promise(r=>{release=r})
  return value=>{delete routes[name];release(value)}
 }
 const model={provider:'Demo',id:'sample',ref:'one',url:'mock'}
 const account={step:'channels',zone:'UTC',zones:['UTC'],members:[],profileModels:{main:{...model,personal:true,workbench:true},extra:{...model,id:'other'}},assistant:{active:true,profile:{name:'Test'},model,refs:{one:{url:'mock',label:'One'},two:{url:'mock',label:'Two'}},channels:{telegram:'Sample'},notify:'telegram',bindings:{telegram:'version1'}}}
 const items=['A','B','C'].map(id=>({id,created:1,folder:'',title:'Chat '+id}))
 const history=Object.fromEntries(items.map(({id})=>[id,[{question:'Q'+id,answer:'Reply '+id}]]))
 const info={roles:['workbench'],providers:{Demo:'mock'},catalog:{}}
 const fail={error:'Fixture failure'}
 const responses={
  state:account,'studio/info':info,'studio/status':{online:true,live:{telegram:'connected'}},
  'studio/qr':{nonce:'mock-qr',png:''},'studio/bind':{waiting:true},
  'studio/chat-list':{items,folders:['group']},'studio/chat-read':d=>({chat:items.find(x=>x.id===d.id),messages:history[d.id],choice:{},persona:d.persona}),
  'studio/chat-say':d=>{history[d.id].push({question:d.value,answer:'Done'});return {answer:'Done'}},
  'knowledge/vector':{stage:'ready',local:true,available:true},'knowledge/settings':{models:[]}
 }
 window.onerror=(m,file,line)=>problems.push(m+' '+line)
 window.onunhandledrejection=e=>problems.push(String(e.reason))
 const post=window.fetch.bind(window)
 window.fetch=async(url,options={})=>{
  if(url.startsWith('/api/resources/'))return post(url,options)
  const name=url.slice(5),data=JSON.parse(options.body||'{}')
  requests.push({name,data})
  const request=routes[name]??responses[name]??{}
  const body=await (typeof request==='function'?request(data):request)
  return new Response(JSON.stringify(body),{status:body.error?(body.status||503):200})
 }
 addEventListener('load',async()=>{
  const click=async q=>{const el=$(q);if(!el||el.disabled)throw Error('Missing or disabled '+q);el.click();await wait()}
  const change=async(q,v)=>{const el=$(q);el.value=v;el.dispatchEvent(new Event('change',{bubbles:true}));await wait()}
  const input=()=>$('.composer textarea')
  const select=id=>click('[data-x=select][data-v='+id+']')
  const send=async()=>{input().form.requestSubmit();await wait()}
  try{
   await wait()
   if(['setup-model','aux-model','setup-vector'].includes(preview)){
    account.step='model'
    info.roles=['workbench','fallback','vision','title_generation']
    responses['knowledge/vector']={stage:'ready',local:true,available:true,model:'BGE',dim:512,models:[]}
    await load()
    if(preview==='aux-model')await click('[data-x=modelRoles]')
    if(preview==='setup-vector'){
     await click('[data-vector-open]')
     await change('.vectorDialog [name=pick]','new')
    }
    return
   }
   const nativeConfirm=askConfirm
   askConfirm=async()=>true
   await click('[data-x=preview]')
   const delivery=calls('studio/deliver')[0]?.data
   check(delivery?.platform==='telegram'&&delivery.binding==='version1','delivery lost target')
   await click('[data-x=bind][data-v=weixin]')
   await click('[data-x=cancelBind]')
   check(calls('studio/qr-cancel')[0]?.data.nonce==='mock-qr','QR not cancelled')
   await click('[data-x=bind][data-v=feishu]')
   $('[name=app]').value='example'
   if(preview==='channel')return
   check($('[data-home]').disabled&&$('[data-v=telegram][data-x=bind]').disabled,'binding draft can be overwritten')
   const bind=pause('studio/bind')
   $('[name=user]').value='fixture';$('[name=token]').value='fixture'
   await click('[data-form=bind] .primary')
   check($('[data-x=cancelBind]').disabled,'bind cancelled during verification')
   bind({...fail,status:400,code:'api.user_id'});await wait()
   check(!$('[data-x=cancelBind]').disabled&&$('[name=app]').value==='example','channel draft lost on failure')
   await click('[data-x=cancelBind]')
   // U3 #4. A successful write is final even if the following state read fails.
   // A new state snapshot cannot silently change the target of existing controls.
   cfg().bindings.telegram='version2'
   const homeToggle=async()=>{
    const input=$('[data-home]')
    input.click();await wait(60)
   }
   routes.state=fail
   await homeToggle()
   check($('[data-home]').checked&&$('[data-home]').disabled&&$('[data-x=reloadChannels]'),'saved home reverted after failed state')
   delete routes.state
   if($('[data-x=reloadChannels]'))await click('[data-x=reloadChannels]')
   else await setupView('channels')
   check(calls('studio/home').length===1,'home replayed')
   check(calls('studio/home')[0].data.binding==='version1','stale page used newer binding')
   await change('#notify','')
   await change('#notify','telegram')
   check(calls('studio/notify').at(-2).data.binding===''&&calls('studio/notify').at(-1).data.binding==='version1','notification binding')
   await click('[data-x=unlink][data-v=telegram]')
   check(calls('studio/unlink').at(-1).data.binding==='version1','unlink binding')
   check(calls('studio/bind').at(-1).data.binding==='','initial binding')
   routes['studio/home']={...fail,status:400,code:'api.bind'}
   await homeToggle()
   check(!$('[data-home]').checked&&!$('[data-home]').disabled,'explicit home rejection should revert')
   routes['studio/home']=fail
   await homeToggle()
   check($('[data-home]').disabled&&$('[data-x=reloadChannels]'),'unknown home not blocked')
   delete routes['studio/home']
   if($('[data-x=reloadChannels]'))await click('[data-x=reloadChannels]')
   else await setupView('channels')
   await click('[data-x=bind][data-v=feishu]')
   $('[name=app]').value='example';$('[name=user]').value='fixture';$('[name=token]').value='fixture'
   routes['studio/bind']={ok:true};routes.state=fail
   const writes=calls('studio/bind').length
   await click('[data-form=bind] .primary')
   check(!$('[data-form=bind]')&&$('[data-x=reloadChannels]'),'accepted binding still submittable')
   delete routes.state;delete routes['studio/bind']
   if($('[data-x=reloadChannels]'))await click('[data-x=reloadChannels]')
   check(calls('studio/bind').length===writes+1,'reloaded binding submitted twice')
   await click('[data-x=bind][data-v=feishu]')
   $('[name=app]').value='example';$('[name=user]').value='fixture';$('[name=token]').value='fixture'
   routes['studio/bind']=fail
   await click('[data-form=bind] .primary')
   check($('[data-form=bind] .primary').disabled&&$('[data-x=reloadChannels]'),'bind replay after unknown write')
   const countBind=calls('studio/bind').length
   await click('[data-x=reloadChannels]')
   check(calls('studio/bind').length===countBind&&!$('[data-form=bind]'),'bind replay on recheck')
   delete routes['studio/bind']
   state.step=account.step='home'
   view='chat';chatMode='workbench';current='A'
   await workspace()
   check(!$('.history').textContent.includes('undefined'),'undefined chat label')
   const ready=pause('studio/status')
   account.assistant.rev=state.assistant.rev='switching'
   const updated=refreshChatOptions('switching')
   input().value='while restarting'
   const submit=$('.composer [type=submit]')
   check(submit.disabled&&submit.textContent===msg('ui.connecting'),'can submit before new model is ready')
   check($('.hermesDials').inert,'old capabilities available while connecting')
   ready({failed:true,rev:'switching'});await updated;await wait()
   check(!submit.disabled&&submit.textContent===msg('ui.retry_connection'),'no retry on a failed model update')
   routes['studio/status']={online:true,rev:'switching'}
   await click('.composer [type=submit]')
   check(!calls('studio/chat-say').length&&!$('.hermesDials').inert,'connection retry sent text or left options locked')
   delete routes['studio/status']
   check(!submit.disabled&&input().value==='while restarting','model readiness lost draft or kept send disabled')
   input().value=''
   delete account.assistant.rev;delete state.assistant.rev
   const dash=document.createElement('div')
   dash.className='dashboard hDash'
   dash.innerHTML=healthCard()
   root.append(dash)
   const healthy=Object.fromEntries(Object.keys(names).map(k=>[k,true]))
   $('#health').innerHTML=healthItems(healthy)
   const retry=$('.health [data-x=refresh]'),height=$('.health').offsetHeight
   check(getComputedStyle(retry).visibility==='hidden'&&$('#health .state.good'),'normal services still show recheck')
   retry.style.visibility='visible'
   check($('.health').offsetHeight===height,'service card height changed')
   retry.style.visibility=''
   $('#health').innerHTML=healthItems({...healthy,database:false})
   check(getComputedStyle(retry).visibility==='visible','failed services lack retry')
   $('#health').innerHTML=healthItems(healthy)
   check(getComputedStyle(retry).visibility==='hidden','recovered service retry still visible')
   dash.remove()
   const first=pause('studio/chat-read')
   await select('B')
   delete routes['studio/chat-read']
   await select('C')
   first(responses['studio/chat-read']({id:'B',persona:'workbench'}));await wait()
   check(current==='C'&&$('.history').textContent.includes('Reply C'),'late B replaced C')
   await select('A')
   if(!$('.rail').getClientRects().length)await click('.talkTop [data-x=rail]')
   for(const action of ['folder','rename']){
    if(action==='rename')await click('[data-x=more][data-v=A]')
    const button='[data-x='+action+']',field='[data-form='+action+'] input'
    await click(button)
    $(field).value='Keep'
    await click(button)
    check(document.querySelectorAll(field).length===1&&$(field).value==='Keep','duplicate '+action)
    $(field).dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))
    check(!$(field)&&document.activeElement===$(button),'escape '+action)
   }
   input().value='draft A'
   await click('[data-x=archiveList]')
   check(archive&&$('.rail').getClientRects().length&&!$('.composer')&&!$('.welcome'),'archive opened into empty chat')
   await click('[data-x=archiveList]')
   await select('A')
   check(input()?.value==='draft A','archive lost current text')
   const read=pause('studio/chat-read')
   await select('B')
   check(current==='A','optimistic target switch')
   await send()
   check(!calls('studio/chat-say').length,'sent during switch')
   read(fail);await wait()
   check(current==='A'&&input()?.value==='draft A','lost draft on failed switch')
   check($('.chatRecovery')?.textContent.includes('Chat B'),'load error omitted target')
   await select('A')
   input().value='retained'
   await select('B')
   check(!input().value,'leaked draft')
   await select('A')
   check(input().value==='retained','lost draft on return')
   routes['studio/chat-choice']=fail
   await change('#hermesModel','extra')
   check(!$('#hermesModel').value,'failed model retained')
   delete routes['studio/chat-choice']
   const before=calls('studio/chat-say').length
   input().value='sent once'
   routes['studio/chat-list']=fail
   await send()
   check(!!$('[data-x=reloadChat]')&&!$('.history').textContent.includes(msg('ui.replying')),'no recovery after read failure')
   await click('[data-x=reloadChat]')
   check($('.composer [type=submit]').disabled,'failed refresh unexpectedly re-enabled send')
   delete routes['studio/chat-list']
   if($('[data-x=reloadChat]'))await click('[data-x=reloadChat]')
   else await openChat()
   check(calls('studio/chat-say').length===before+1,'refresh sent a second message')
   const pending=pause('studio/chat-say')
   input().value='lost request'
   await send()
   input().value='next draft'
   input().focus()
   input().setSelectionRange(2,4)
   pending(fail);await wait()
   check(document.activeElement===input()&&input().selectionStart===2&&input().selectionEnd===4,'newer input lost focus')
   check(input()?.value==='next draft'&&$('#conversation').textContent.includes('lost request'),'unconfirmed text vanished')
   if(preview==='pending')return
   const count=calls('studio/chat-say').length
   await send()
   check(calls('studio/chat-say').length===count,'unconfirmed send repeated')
   await select('B')
   await select('A')
   check($('.history').textContent.includes('lost request'),'switch dropped unconfirmed text')
   if($('[data-x=reloadChat]'))await click('[data-x=reloadChat]')
   check(input().value==='next draft','retry dropped next draft')
   await click('[data-x=more][data-v=A]')
   routes['studio/chat-move']=fail
   await change('[data-chat=A]','group')
   check($('[data-chat=A]').value==='','move rollback')
   await click('[data-x=pin]')
   check(calls('studio/chat-pin').at(-1)?.data.enabled==='1','toggle pin')
   await click('[data-x=archive][data-v=C]')
   check(calls('studio/chat-archive').at(-1)?.data.enabled==='1','toggle archive')
   routes['studio/chat-list']={items,folders:[],pending:[{id:'D',title:'',folder:'',pending:true,created:1}]}
   await openChat()
   routes['studio/chat-read']={chat:{id:'D'},pending:true,messages:[]}
   await select('D')
   check($('[data-x=reloadChat]')&&$('.composer [type=submit]').disabled,'pending first reply')
   routes['studio/chat-read']={chat:{id:'D'},pending:false,messages:[{question:'Recovered',answer:'Done'}]}
   await click('[data-x=reloadChat]')
   check(!$('.composer [type=submit]').disabled&&$('.history').textContent.includes('Recovered'),'first reply recheck')
   delete routes['studio/chat-list'];delete routes['studio/chat-read']
   await select('A')
   // U3 #5. The idle conversation explains the lock, but never inherits an error.
   for(const result of [{answer:'Ok'},{...fail,status:400,code:'api.model_gone'},fail]){
    input().value='question A'
    const finish=pause('studio/chat-say')
    await send();await select('B')
    check($('[data-x=returnSending]')&&$('.composer [type=submit]').disabled,'unexplained wait on B')
    input().value='keep B'
    if(result.answer){
     await click('[data-x=returnSending]')
     check(current==='A'&&$('.history').textContent.includes(msg('ui.replying')),'wait does not lead to A')
     await select('B')
    }
    finish(result);await wait()
    check(input().value==='keep B'&&!$('.composer [type=submit]').disabled&&!$('[data-x=returnSending]')&&$('#error').hidden,'A settled into B')
    await select('A')
    if(result.error)check($('#conversation').textContent.includes('question A')||input().value==='question A','missing failure on A')
    if($('[data-x=reloadChat]'))await click('[data-x=reloadChat]')
    if($('.stepTopic'))await click('.stepTopic')
   }
   const declined=pause('studio/chat-say')
   input().value='earlier question'
   await send()
   input().value='next thought'
   declined({...fail,status:400,code:'api.chat_history_unsupported'});await wait()
   const reason=$('.chatRecovery')?.textContent
   await select('B');await select('A')
   check(reason&&$('.chatRecovery')?.textContent===reason&&!$('[data-x=reloadChat]'),'definite rejection became uncertain')
   check(input().value==='next thought'&&$('.history').textContent.includes('earlier question'),'lost a draft after rejection')
   const oldReply=pause('studio/chat-say')
   input().value='before switching'
   await send()
   input().value='another thought'
   const slowRead=pause('studio/chat-read')
   await select('B')
   oldReply({answer:'Available'})
   await wait()
   slowRead(fail);await wait()
   check(current==='A'&&input()?.value==='another thought'&&$('.history').textContent.includes('Available')&&!$('.history').textContent.includes(msg('ui.replying')),'failed switch obscured completed reply')
   const g=guideFor(current)
   stepResult(g,'team:codex',0,'opened')
   workFeedback({type:'team',id:'codex'},'completed')
   check(g.feedback.state==='opened','repaint completed a guide')
   stepResult(g,'team:grok',0,'opened')
   const ticket=workFeedback({type:'team',id:'grok:first'},'waiting',{action:true,from:'grok'})
   workFeedback({type:'team',id:'grok:other'},'completed')
   workFeedback({type:'team',id:'grok:first'},'completed')
   check(g.feedback.id==='grok:first'&&g.feedback.state==='waiting','member identity')
   workFeedback({type:'team',id:'grok:first'},'completed',{ticket})
   check(g.feedback.state==='completed','member completion')
   const oldTicket=workFeedback({type:'team',id:'grok:first'},'waiting',{action:true})
   workFeedback({type:'team',id:'grok:first'},'waiting',{action:true})
   workFeedback({type:'team',id:'grok:first'},'completed',{ticket:oldTicket})
   check(g.feedback.state==='waiting','stale ticket')
   const nativeFeatures=workFeatures
   view='home';floating=true
   workFeatures=()=>{
    const all=nativeFeatures()
    all.check={...all.check,parent:'home',inPlace:true,select:async()=>$('.talkTop')}
    return all
   }
   await navigateReply('check','A',0)
   check(g.feedback.state==='completed','real check not completed')
   workFeatures=()=>{
    const all=nativeFeatures()
    all.check={...all.check,parent:'home',inPlace:true,select:async()=>{throw Error('Failed')}}
    return all
   }
   await navigateReply('check','A',0)
   check(g.feedback.state==='failed','failed check reported opened')
   workFeatures=nativeFeatures;view='chat';floating=false
   const stamp=pageStamp()
   document.dispatchEvent(new KeyboardEvent('keydown',{key:'Tab',bubbles:true}))
   check(pageStamp()!==stamp,'keyboard intent ignored')
   view='settings'
   await workspace()
   // U3 #2. Declining never closes the bubble or clears the draft/back path.
   if(Portal.usageSummary){
    let prompts=0
    askConfirm=async()=>{prompts++;return false}
    await change('#assistant-compression','off')
    await click('[data-act=out]')
    check(prompts===1&&!calls('logout').length&&$('#assistant-compression').value==='off','settings logout ignored changes')
    const closing=new Event('beforeunload',{cancelable:true})
    window.dispatchEvent(closing)
    check(closing.defaultPrevented,'settings close ignored changes')
    await change('#assistant-compression','both')
   }
   const dirty=Portal.dirty
   for(const action of ['new','expand-chat']){
    view='settings';await workspace();floatId='A'
    if(!floating)await chatAction('float')
    input().value='stay here'
    const bubble=$('.bubble'),steps=backSteps
    let confirms=0
    Portal.dirty=()=>true
    askConfirm=async()=>{confirms++;return false}
    await click('[data-x='+action+']')
    check(confirms===1&&bubble.isConnected&&input()?.value==='stay here'&&backSteps===steps,'unconfirmed jump '+action)
    Portal.dirty=dirty
    if(floating)await closeFloat()
   }
   view='settings';await workspace();floatId='A';await chatAction('float')
   let confirms=0
   Portal.dirty=()=>true;askConfirm=async()=>{confirms++;return true}
   await showPanel('chat',true)
   check(confirms===1&&view==='chat','duplicate confirmation')
   view='settings';await workspace();floatId='';await chatAction('float')
   input().value='unsent question'
   confirms=0
   await click('.bubble [data-x=new]')
   check(confirms===1&&view==='chat'&&!input().value,'one confirmation for the page and unsent question')
   Portal.dirty=dirty
   view='settings';await workspace();floatId='A';await chatAction('float')
   // U3 #3. The bubble stays mounted while an object changes.
   const contextBefore=window.memberContext
   let object='grok:A'
   window.memberContext=()=>({type:'team',id:object})
   meta.roles=null
   const roles=pause('studio/info'),sent=calls('studio/chat-say').length
   input().value='about A'
   await send();object='grok:B';roles(info);await wait(70)
   check(calls('studio/chat-say').length===sent&&input().value==='about A'&&$('.chatRecovery'),'implicit target retargeted')
   const same=pause('studio/info')
   meta.roles=null
   input().value='same target'
   await send();document.dispatchEvent(new Event('wheel'));same(info);await wait(60)
   check(JSON.parse(calls('studio/chat-say').at(-1).data.page).object?.id==='grok:B','unrelated event cancelled send')
   await askAbout({type:'task',id:'x'},'Reference',()=>{})
   meta.roles=null
   const explicit=pause('studio/info')
   input().value='explicit A';await send();object='grok:C';explicit(info);await wait(70)
   check(JSON.parse(calls('studio/chat-say').at(-1).data.page).object?.id==='x','explicit reference retargeted')
   window.memberContext=contextBefore
   // U3 #6. A newly opened retry dialog is not a missing destination.
   const retryFeatures=workFeatures
   for(const value of ['pending','approval:case','task:case']){
    const key=value.split(':')[0]
    if(Portal.pending&&Portal.approval){
     const path='portal/'+key
     routes[path]=fail
     const before=calls(path).length
     workFeatures=()=>({...retryFeatures(),[key]:{name:key,parent:'settings',open:id=>key==='task'?Portal.detail(id):key==='pending'?Portal.pending():Portal.approval(id)}})
     await navigateReply(value,current,0)
     const modal=$('.hDialog[open]')
     check(modal?.querySelector('[data-hub=retry]')&&!$('.navFailure')&&!currentObject(),'native retry duplicated '+key)
     if(key!=='pending'){
      routes[path]={id:'wrong',title:'Wrong data',kind:'Wrong data'}
      await click('[data-hub=retry]')
      check(!modal.textContent.includes('Wrong data')&&!currentObject(),'wrong id '+key)
     }
     routes[path]={id:'case',title:'Ready',kind:'Ready',items:[],messages:[],children:[],status:'done'}
     await click('[data-hub=retry]')
     check(!modal.querySelector('[data-hub=retry]')&&guideFor(current).feedback.state==='opened'&&calls(path).length-before===(key==='pending'?2:3),'native recovery '+key)
     modal.close();await wait()
     continue
    }
    let dialog
    const open=()=>{
     dialog=document.createElement('dialog')
     dialog.innerHTML='<div class="hDialogBody"><p>Read failed</p><button data-hub="retry">Retry</button></div>'
     document.body.append(dialog);dialog.showModal()
     dialog.querySelector('button').onclick=()=>{dialog.querySelector('.hDialogBody').textContent='Ready'}
    }
    workFeatures=()=>({...retryFeatures(),[key]:{name:key,parent:'settings',open}})
    await navigateReply(value,current,0)
    check(!$('.navFailure')&&guideFor(current).feedback.state!=='unavailable','duplicate missing '+key)
    dialog.querySelector('button').click();await wait()
    check(dialog.textContent==='Ready'&&guideFor(current).feedback.state==='opened','retry failed '+key)
    dialog.close();dialog.remove();$('.navFailure')?.remove()
   }
   workFeatures=retryFeatures
   const childPage=p=>({items:[{id:'child-'+p,title:'Child page '+p,status:'todo',at:1}],more:p<3})
   routes['portal/task']={id:'parent',title:'Parent',messages:[],children:childPage(1).items,more:true,status:'todo',at:1}
   responses['portal/children']=d=>childPage(Number(d.page))
   await Portal.detail('parent')
   const page=n=>click('.hChildren [data-lib=page][data-val="'+n+'"]')
   await page(2)
   const third=pause('portal/children')
   await page(3);delete routes['portal/children']
   await page(1)
   third(childPage(3));await wait()
   const showingChild=$('.hChildren .hLine b')?.textContent
   check(showingChild==='Child page 1','late child page result: '+showingChild+' for '+JSON.stringify(calls('portal/children').map(x=>x.data)))
   $('.hDialog[open]').close();await wait()
   delete routes['portal/task'];delete responses['portal/children']
   floatId='A'
   await askAbout({type:'task',id:'x'},'Sample task',()=>{})
   const earlierChat=current
   input().value='keep while switching'
   await click('[data-x=recentChats]')
   const recentId=current==='B'?'C':'B'
   $('#recentFilter').value='Chat '+recentId
   $('#recentFilter').dispatchEvent(new Event('input',{bubbles:true}))
   routes['studio/chat-read']=fail
   await click('[data-x=resumeRecent][data-v='+recentId+']')
   check($('#recentFilter').value==='Chat '+recentId&&$('#recentItems [data-x=retryRecentChat]')?.dataset.v===recentId&&$('#error').hidden,'recent read failure escaped the selected row')
   delete routes['studio/chat-read']
   await click('[data-x=retryRecentChat]')
   check(current===recentId&&$('#recentChats').hidden&&$('.history').textContent.includes('Reply '+recentId),'recent read retry failed')
   await askAbout({type:'task',id:'x'},'Sample task',()=>{})
   input().value='expand me'
   routes['studio/chat-list']=fail
   await click('[data-x=expand-chat]')
   delete routes['studio/chat-list']
   await click('[data-x=reloadChat]')
   check(input().value==='expand me'&&assistantPage().object?.id==='x','promotion dropped reference')
   routes['studio/chat-say']={...fail,code:'api.model_gone'}
   await send()
   check(assistantPage().object?.id==='x'&&input().value==='expand me','retry dropped reference')
   await click('.stepTopic')
   check(!assistantPage().reference,'reference not removed')
   delete routes['studio/chat-say']
   await select(earlierChat)
   check(input().value==='keep while switching','opening in chats dropped another draft from the bubble')
   const newChat={id:'new-fixture',created:1,folder:'',title:''}
   responses['studio/chat-new']=()=>{items.push(newChat);history[newChat.id]=[];return {id:newChat.id}}
   await jump(true)
   await change('#hermesModel','extra')
   input().value='new chat draft'
   const created=calls('studio/chat-new').length,beforeChoiceRetry=calls('studio/chat-say').length
   routes['studio/chat-choice']=fail
   await send()
   check(current===newChat.id&&input()?.value==='new chat draft'&&$('.chatRecovery')?.textContent.includes('Fixture failure')&&calls('studio/chat-say').length===beforeChoiceRetry,'choice failure lost the new chat or sent its draft')
   delete routes['studio/chat-choice']
   await send()
   check(calls('studio/chat-new').length===created+1&&calls('studio/chat-choice').at(-1)?.data.id===newChat.id&&calls('studio/chat-say').at(-1)?.data.id===newChat.id&&calls('studio/chat-say').length===beforeChoiceRetry+1,'choice retry created a second chat')
   await select('A')
   input().value='leave as a draft'
   await click('.rail [data-x=new]')
   check(!current&&!input().value,'new chat did not start blank')
   await select('A')
   check(input().value==='leave as a draft','new chat discarded the previous conversation draft')
   await showPanel('settings')
   await showPanel('chat')
   check(input().value==='leave as a draft','settings round trip discarded the chat draft')
   await click('[data-desk=to-hermes]')
   await select('A')
   check(!input().value,'another assistant received the draft')
   input().value='separate draft'
   await click('[data-desk=to-workbench]')
   await select('A')
   check(input().value==='leave as a draft','switching assistant discarded the draft')
   view='home';await workspace()
   floatId='A'
   await askAbout({type:'task',id:'draft-fixture'},'Draft reference',()=>{})
   input().value='keep in the bubble'
   await click('.bubble [data-x=min]')
   await click('[data-x=float]')
   check(input().value==='keep in the bubble'&&assistantPage().reference?.object.id==='draft-fixture','collapsing discarded the draft or reference')
   await click('.bubble [data-x=new]')
   check(!current&&!input().value,'new from bubble should open an empty chat')
   await select('A')
   check(input().value==='keep in the bubble','new from bubble lost the active draft')
   account.assistant.active=state.assistant.active=false
   check(chatPage().includes(msg('ui.hermes_is_disabled')),'silent codex fallback')
   account.assistant.active=state.assistant.active=true
   const nativeUsage=!!Portal.usageSummary
   let details=0
   routes['portal/usage']=fail
   if(!nativeUsage){
    Portal.usageSummary=async()=>{
     if(routes['portal/usage']===fail)throw Error('Fixture failure')
     return '<div class="hBillButton hEmbed"><span><small>Cost</small><strong>¥2.80</strong></span><span><small>Tokens</small><strong>32,000</strong></span><span><small>Model</small><b>Demo-sample-very-long-name</b></span></div>'
    }
    Portal.usage=async()=>{details++}
   }
   await setupView('model');await wait()
   check($('[data-x=refreshUsage]')&&$('[data-x=role]'),'failed usage blocked model')
   routes['portal/usage']={missing:[],rows:[{model:'Demo-sample-very-long-name',input:24000,output:8000,share:2.8,agent:'hermes'}]}
   await click('[data-x=refreshUsage]')
   await click('[data-x=viewUsage]')
   if(nativeUsage){
    check(calls('portal/usage').every(r=>r.data.days==='7')&&$('.hDialog[open]')?.textContent.includes('Demo-sample'),'seven day usage details')
    $('.hDialog[open]')?.close();await wait(80)
   }else check(details===1,'usage details')
   check($('#usageSummary').textContent.includes('Demo-sample')&&document.documentElement.scrollWidth<=innerWidth,'usage summary')
   if(preview==='model')return
   const confirmBeforeModel=askConfirm
   const cancelRole=async()=>{$('.modelDialog').dispatchEvent(new Event('cancel',{cancelable:true}));await wait()}
   let leavePrompts=0
   askConfirm=async()=>{leavePrompts++;return false}
   const savedRoutes=cfg().routes
   cfg().routes={...savedRoutes,workbench:{...model,id:'fixed-workbench'}}
   await click('[data-x=role][data-v=workbench]')
   check($('#reuse').value==='workbench'&&$('#reuse').selectedOptions[0].textContent.includes('fixed-workbench'),'fixed Workbench model was not selected')
   await change('#reuse','main')
   check($('#reuse').selectedOptions[0].textContent.includes(model.id),'main model cannot be picked for Workbench')
   await change('#reuse','workbench')
   await cancelRole()
   cfg().routes=savedRoutes
   await click('[data-x=role][data-v=main]')
   await cancelRole()
   check(!$('.modelDialog[open]')&&leavePrompts===0,'untouched model prompted for discard')
   await click('[data-x=role][data-v=main]')
   $('[name=model]').value='draft'
   await cancelRole()
   await click('.modelDialog [data-x=roleBack]')
   check($('.modelDialog[open]')&&$('[name=model]').value==='draft'&&leavePrompts===2,'close or Escape did not preserve model draft')
   $('[name=model]').value='sample'
   await click('.modelDialog [data-x=roleBack]')
   check(!$('.modelDialog[open]')&&leavePrompts===2,'restored model field prompted for discard')
   await click('[data-x=role][data-v=main]')
   await change('[name=provider]','自定义')
   $('[name=url]').value='https://draft.invalid/v1'
   $('[name=model]').value='provider draft'
   await change('[name=provider]','Demo')
   await cancelRole()
   check(!!$('.modelDialog[open]')&&leavePrompts===3,'editing another provider was not protected')
   await change('[name=provider]','自定义')
   check($('[name=url]').value==='https://draft.invalid/v1'&&$('[name=model]').value==='provider draft','return to provider lost its draft')
   $('[name=url]').value=$('[name=model]').value=''
   await change('[name=provider]','Demo')
   await cancelRole()
   check(!$('.modelDialog[open]')&&leavePrompts===3,'return from a restored provider prompted for discard')
   askConfirm=confirmBeforeModel
   await click('[data-x=role][data-v=main]')
   await change('[name=ref]','two')
   await change('[name=ref]','')
   const rect=$('.roleModal').getBoundingClientRect()
   check(rect.width<=innerWidth&&rect.top>=0&&rect.bottom<=innerHeight,'model dialog bounds')
   if(preview==='credential')return
   if($('[data-x=cancelKey]'))await click('[data-x=cancelKey]')
   check($('[name=ref]').value==='two','cancel credential')
   await change('[name=ref]','one')
   routes['studio/model']=fail
   await click('.roleModal [type=submit]')
   check(calls('studio/model').length===1&&!!$('.roleModal[open]'),'verify skipped')
   if(!$('.roleModal[open]'))await click('[data-x=role][data-v=main]')
   $('[name=model]').value='slow'
   const previousConfirm=askConfirm
   askConfirm=nativeConfirm
   const finish=pause('studio/model')
   await click('.roleModal [type=submit]')
   check($('.confirmBox[open]')?.textContent.includes(msg('ui.assignments_tip')),'changed main model confirms follower impact')
   await click('.confirmBox [value=cancel]')
   for(let i=0;i<20&&$('.roleModal [type=submit]')?.disabled;i++)await wait()
   check(calls('studio/model').length===1&&$('[name=model]').value==='slow','cancel preserves model draft without saving')
   await click('.roleModal [type=submit]')
   await click('.confirmBox [value=yes]')
   askConfirm=previousConfirm
   const old=$('.roleModal')
   old.close();old.onclose()
   editRole(roleDialog('extract',''))
   $('[name=model]').value='stay'
   finish(account);await wait()
   check($('[name=model]')?.value==='stay','old verification destroyed new draft')
   const stale=$('.roleModal')
   stale.close();stale.onclose()
   await setupView('model')
   state.assistant.knowledge={id:'old'}
   routes['knowledge/archive']={enabled:true}
   routes['studio/model']=()=>{
    routes['knowledge/archive']={enabled:false}
    return {...account,assistant:{...account.assistant,rev:'mock-rev',knowledge:{id:'new'}}}
   }
   routes['studio/status']={online:true,rev:'mock-rev'}
   account.assistant.rev='mock-rev'
   account.chatOptions={extra:{efforts:['low']}}
   await click('[data-x=role][data-v=main]')
   await click('.roleModal [type=submit]')
   check($('[role=status].modelWarning')&&state.chatOptions?.extra?.efforts[0]==='low','archive notice or model capabilities')
   await setupView('profile')
   check($('[name=call]').maxLength===50,'nickname max length')
   for(const key of ['style','workStyle'])check(getComputedStyle($('[name='+key+']')).resize==='none','resizable '+key)
   check(!$('[data-x=upload]'),'duplicate avatar upload')
   await click('#photo-personal button')
   await click('.cropper [data-tab=upload]')
   check(!$('.cropper input[type=file]')&&!$('.cropper .resourcePick'),'duplicate library entrance')
   await click('.cropper .dropZone')
   const picker=()=>$('.assetChooser[open] input[type=file]')
   const upload=async file=>{
    const bundle=new DataTransfer()
    bundle.items.add(file);picker().files=bundle.files;picker().dispatchEvent(new Event('change'));await wait(90)
   }
   const until=async(selector,condition=el=>!!el)=>{
    for(let n=0;n<100&&!condition($(selector));n++)await wait()
    check(condition($(selector)),'Picker condition not reached '+selector)
   }
   const canvas=document.createElement('canvas')
   const png=await new Promise(resolve=>canvas.toBlob(resolve))
   const file=new File([png],'demo.png',{type:'image/png'})
   await upload(file)
   await until('.assetChooser[open] [role=progressbar]:not([hidden])')
   await until('.assetChooser[open] .assetActions:not([hidden])')
   check($('.assetChooser[open] .assetUpload small')?.textContent==='Fixture upload failed','wrong response after first upload')
   await click('.assetChooser[open] .assetActions button')
   await until('.assetChooser[open] [data-id="1"][aria-pressed=true]')
   await click('.assetChooser[open] [data-r-view=list]')
   check(!!$('.assetList .assetItems [data-id="1"][aria-pressed=true]'),'view switch lost the selection')
   await click('.assetChooser[open] .rFlipOrder')
   check(!!$('.assetItems [data-id="1"][aria-pressed=true]'),'reverse order lost the selection')
   await click('.assetChooser[open] [data-action=use]')
   await until('.cropper .primary',el=>el&&!el.disabled)
   await click('.cropper [data-pick]')
   await until('.assetChooser[open] input[type=file]')
   await upload(new File(['bad'],'broken.txt',{type:'text/plain'}))
   await until('.assetChooser[open] .assetActions:not([hidden])')
   await click('.assetChooser[open] header [data-action=close]')
   check(!$('.cropper .primary').disabled&&!$('.cropper .cropArea').hidden,'invalid replacement lost existing crop')
   const drag=new DataTransfer();drag.items.add(file)
   $('.cropper').dispatchEvent(new DragEvent('drop',{dataTransfer:drag,bubbles:true,cancelable:true}))
   await until('.assetChooser[open] [data-id="1"][aria-pressed=true]')
   check(document.querySelectorAll('.assetChooser[open] [data-id]').length===1,'deduplicated upload was added twice')
   await click('.assetChooser[open] [data-action=use]')
   await until('.cropper .primary',el=>el&&!el.disabled)
   await click('.cropper [data-pick]')
   await upload(file)
   await until('.assetChooser[open] [data-progress=saving]')
   const pendingAsset=$('.assetChooser[open] .assetUpload')
   const closedProgress=pendingAsset.querySelector('small')
   const beforeClose=closedProgress.textContent
   check($('.assetChooser[open] header [data-action=close]').disabled,'picker permits closing during upload')
   // Ending the session can still close the dialog while the response is in flight.
   $('.assetChooser[open]').close()
   await wait(330)
   check(!$('.assetChooser[open]')&&closedProgress.textContent===beforeClose&&!$('.cropper .primary').disabled,
    'late upload response changed the closed picker or the active crop')
   await click('.cropper .primary')
   check(draftPhotos.personalResource==='1','crop did not retain the original resource ID')
   routes['studio/status']=fail
   await setupView('install').catch(()=>{})
   check(!!$('[data-x=retryProgress]'),'no progress retry')
   routes['studio/status']={progress:62,stage:'Preparing'}
   await click('[data-x=retryProgress]')
   check($('#installStatus progress').value===62&&!calls('studio/install').length,'progress retry started install')
  }catch(e){problems.push(e.message+' '+e.stack?.slice(0,190))}
  await post('/result',{method:'POST',body:problems.join(' | ')||'PASS'})
 })
}
