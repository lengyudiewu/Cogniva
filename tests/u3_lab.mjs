// Disposable browser, no network. Only API replies and surrounding workspace are fixtures.
import {spawn} from 'node:child_process'
import {readFileSync,writeFileSync,mkdtempSync,existsSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {resolve,basename} from 'node:path'
import {once} from 'node:events'
const shell=process.env.HEADLESS_SHELL
if(!/^chrome-headless-shell(.exe)?$/i.test(basename(shell||'')))throw Error('Set HEADLESS_SHELL')
const read=name=>readFileSync(new URL('../web/'+name,import.meta.url),'utf8')
const packs=Object.fromEntries(['zh-CN','en'].map(k=>[k,JSON.parse(read('locales/'+k+'.json'))]))
const dir=process.env.U3_DIR
if(dir&&existsSync(resolve(dir,'strings.json')))for(const [k,v] of Object.entries(JSON.parse(readFileSync(resolve(dir,'strings.json'))))){
 packs['zh-CN'].messages[k]=v[0];packs.en.messages[k]=v[1]
}
const proc=spawn(shell,['--user-data-dir='+mkdtempSync(resolve(tmpdir(),'library-')),'--disable-background-networking','--disable-gpu','--no-first-run','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND','--remote-debugging-pipe','about:blank'],{stdio:['ignore','ignore','ignore','pipe','pipe'],windowsHide:true,timeout:60000})
let seq=0,buf='',sessionId
const pending=new Map()
proc.stdio[4].setEncoding('utf8').on('data',s=>{
 buf+=s
 while(buf.includes('\0')){
  const i=buf.indexOf('\0'),msg=JSON.parse(buf.slice(0,i));buf=buf.slice(i+1)
  if(msg.id){pending.get(msg.id)(msg);pending.delete(msg.id)}
 }
})
function call(method,params={}){
 const id=++seq
 return new Promise((ok,no)=>{
  pending.set(id,r=>r.error?no(Error(r.error.message)):ok(r.result))
  proc.stdio[3].write(JSON.stringify({id,method,params,sessionId})+'\0')
 })
}
async function run(expression){
 const r=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true})
 if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text)
 return r.result.value
}
try{
 const {targetId}=await call('Target.createTarget',{url:'about:blank'})
 sessionId=(await call('Target.attachToTarget',{targetId,flatten:true})).sessionId
 const css=['app','studio','library','portal','planner','migration','date-time'].map(k=>read(k+'.css')).join('\n')
 await run('document.head.innerHTML="<meta charset=utf-8>";document.head.append(Object.assign(document.createElement("style"),{textContent:'+JSON.stringify(css)+'}));void 0')
 await run('const languagePacks='+JSON.stringify(packs)+';('+setup.toString()+')()')
 const app=read('app.js')
 await run(app.slice(app.indexOf('const paths='),app.indexOf('const $='))+'\n;void 0')
 for(const f of ['date-time','map','library','migration'])await run(read(f+'.js')+'\n;void 0')
 for(const lang of ['en','zh-CN'])for(const width of [320,360,390,412,768,1280]){
  await call('Emulation.setDeviceMetricsOverride',{width,height:844,mobile:false,deviceScaleFactor:1})
  const result=await run('('+verify.toString()+')('+JSON.stringify(lang)+','+width+')')
  console.log(lang,width,JSON.stringify(result))
  if(result.length)process.exitCode=1
  if(dir&&[320,390,1280].includes(width))writeFileSync(resolve(dir,'tmp',lang+width+'.png'),Buffer.from((await call('Page.captureScreenshot')).data,'base64'))
 }
}finally{proc.kill();if(proc.exitCode==null&&proc.signalCode==null)await once(proc,'exit')}

function setup(){
 const $=s=>document.querySelector(s)
 const issues=[]
 window.onerror=m=>issues.push(m)
 window.onunhandledrejection=e=>issues.push(String(e.reason))
 Object.assign(window,{$,issues,protectDraft:()=>{},state:{zone:'UTC'},Portal:{profileBtn:()=>''},secretAttrs:'type="password"',askConfirm:async()=>true,requestId:()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),v=>v.toString(16).padStart(2,'0')).join(''),
 msg:(k,p={})=>(languagePacks[locale].messages[k]||k).replace(/\{(\w+)\}/g,(_,s)=>p[s]??s),

 esc:s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;'),
 error:e=>issues.push(e.message)})
}
async function verify(lang,width){
 window.locale=lang;document.documentElement.lang=lang
 const check=(ok,name)=>{if(!ok)issues.push(name)}
 const pause=()=>new Promise(r=>setTimeout(r,15))
 const click=async s=>{if(!$(s))throw Error('Missing '+s+' '+document.body.innerText.slice(0,150));$(s).click();await pause()}
 const set=(el,v)=>{el.value=v;el.dispatchEvent(new Event('change',{bubbles:true}))}
 const file=(el,f)=>{const dt=new DataTransfer();dt.items.add(f);el.files=dt.files;el.dispatchEvent(new Event('change',{bubbles:true}))}
 const docs=['A','B'].map(title=>({role:'owner',uri:'viking://resources/'+title+'.md',title,kind:'knowledge',author:'owner',managed:true,editable:true,shared:true,documentTag:'tag',content:'visible '+title}))
 let writes=0,archiveMode='',generation='first',calls=[],saves=0,shares=0
 let capabilityLost=false,verified=0,mismatch=false,checks=[],jobFail=false,drift=false,broken=false,failed=false,received=0,list,offset=0,submitted=0,versionError=false
 window.api=async(name,d)=>{
  switch(name){
   case 'knowledge/list':list=d;return {items:d.role==='owner'?docs:[],more:false,partial:!!d.query}
   case 'knowledge/read':if(broken)throw Error('offline');return structuredClone(docs.find(r=>r.uri===d.uri))
   case 'knowledge/register':writes++;return {uri:docs[0].uri}
   case 'knowledge/revisions':if(versionError)throw Error('offline');return d.revision?{content:'old'}:{items:[1,2,3].map(id=>({id,time:'2026-01-0'+id}))}
   case 'knowledge/graph':return {edges:[],unreadable:0,offset:1,more:true}
   case 'knowledge/archive':return {enabled:true,generation,state:failed?'failed':'starting'}
   case 'knowledge/settings':return {model:failed?'':'example',models:[],ready:true}
   case 'knowledge/save':saves++;return {uri:docs[0].uri,readPending:true}
   case 'knowledge/share':{
    shares++
    const doc=docs.find(r=>r.uri===d.uri&&r.role===d.role)
    if(d.documentTag!==doc.documentTag)throw Error('stale document tag')
    doc.shared=d.value==='1';doc.documentTag='tag-'+shares
    return {uri:doc.uri,role:doc.role,shared:doc.shared,readPending:true}
   }
   case 'knowledge/import':{
    if(!d.items)return {offset,generation:archiveMode==='missing'?'':generation}
    calls.push(d)
    if(archiveMode==='restart'&&calls.length>1&&d.generation!==generation)throw Error('generation')
    const data=JSON.parse(d.items||'[]')
    if(data.verify){
     if(mismatch||archiveMode==='race'&&+d.offset>=offset)throw Error('different')
     verified+=data.verify.length
     return {offset:offset+received,verified:+d.offset+data.verify.length}
    }
    writes++
    received+=data.length
    if(archiveMode==='restart')generation='second'
    if(archiveMode==='race')return {offset:offset+received}
    if(archiveMode==='replay')return {offset:offset+received,written:false,verified:offset+received}
    return {offset:offset+received,written:true}
   }
   case 'knowledge/recent-learning':return {items:[],memories:[]}
   case 'knowledge/jobs':if(jobFail)throw Error('offline');return {partial:capabilityLost,available:!capabilityLost,jobs:{wiki:{runs:[],drift}}}
   case 'knowledge/compile':if(d.request)submitted++;return {}
   case 'cabinet/save':checks.push(d.request);throw Error('offline')
   case 'cabinet/list':return {items:[],actors:['knowledge','assistant'],today:'2026-01-01',required:{certificate:['certificate'],webhook:['hook']},types:{certificate:['domain','*certificate','*private','*passphrase'],webhook:['*hook','*secret'],api:['endpoint','auth','model','*secret']},auth:{bearer:['model','*secret'],key:['*secret']}}
   default:throw Error(name)
  }
 }
 async function page(v='library'){
  Library.leave();window.view=v
  document.body.innerHTML='<div id="desk" style="display:block"><main>'+Library.page()+'</main></div>'
  await Library.mount()
 }
 await page()
 await click('.aLineFilters [data-lib=kind]:last-child')
 const strip=$('.aLineFilters .aTabs').getBoundingClientRect()
 const active=$('.aLineFilters .aSelected').getBoundingClientRect()
 check(list.kind&&active.left>=strip.left-1&&active.right<=strip.right+1,'selected kind outside the visible filter strip')
 await click('.aLineFilters [data-lib=kind]:first-child')
 if(width===390||width===1280){
  await click('[data-lib=import]')
  const id='11111111-1111-4111-8111-111111111111'
  check($('dialog [data-lib=importFiles]').disabled,'can import empty selection')
  const discard=$('dialog input[type=file]')
  file(discard,new File(['{}'],'rollout-sample.jsonl'))
  await pause()
  check(writes===0&&!calls.length,'archive selection submitted before confirm')
  await click('dialog [data-file-remove]')
  check($('dialog [data-lib=importFiles]').disabled,'removed archive is still importable')
  async function sendFile(last,timestamp,invalid=false){
   while($('dialog [data-file-remove]'))await click('dialog [data-file-remove]')
   writes=0;calls=[]
   const rows=[{type:'session_meta',payload:{id}},...Array.from({length:82},(_,i)=>({type:'response_item',payload:{type:'message',role:'user',content:[{type:'input_text',text:i===81?last:'test'}]}}))]
   rows.at(-1).timestamp=timestamp
   const input=rows.map(r=>JSON.stringify(r)).join('\n')
   const pos=input.lastIndexOf(last)
   const parts=invalid?[input.slice(0,pos),new Uint8Array([255]),input.slice(pos+1)]:[input]
   file($('dialog input[type=file]'),new File(parts,'rollout-'+id+'.jsonl'))
   check(writes===0&&!calls.length&&!!$('dialog [data-file-remove]'),'archive selection state')
   await click('dialog [data-lib=importFiles]')
   for(let i=0;i<80&&$('dialog [data-file-picker]').inert;i++)await pause()
  }
  await sendFile('password: FICTIONAL')
  check(received===0,'rejected tail wrote '+received)
  check(!$('dialog input[type=file]').value,'cannot select same file')
  received=0;offset=90;await sendFile('fine')
  check(!$('dialog .aError').hidden,'short file accepted')
  received=offset=0;await sendFile('fine')
  check(received===82,'valid archive')
  check(calls.every(d=>d.generation===generation),'unbound history batches')
  received=0;await sendFile('xyz',undefined,true)
  check(!writes&&!$('dialog .aError').hidden,'invalid UTF-8 uploaded')
  for(const stamp of ['2026-02-30T00:00:00Z','2025-02-29T00:00:00Z','2026-01-01T24:00:00Z']){
   received=0;await sendFile('fine',stamp)
   check(!writes&&!$('dialog .aError').hidden,'invalid calendar uploaded '+stamp)
  }
  received=0;await sendFile('fine','2024-02-29T23:59:59.123456+08:00')
  check(received===82,'leap day rejected')
  for(offset of [0,1]){
   archiveMode='race';received=0;await sendFile('fine')
   check(writes===1&&!$('dialog .aError').hidden,'stale append continued after '+offset)
  }
  offset=0;received=0;archiveMode='replay';await sendFile('fine')
  check(writes===2&&$('dialog .aError').hidden,'verified replay rejected')
  archiveMode='restart';received=0;await sendFile('fine')
  check(writes===1&&!$('dialog .aError').hidden,'archive generation changed')
  archiveMode='';received=0;await sendFile('fine')
  check(!writes&&!$('dialog .aError').hidden,'stale panel authorized new cycle')
  await click('dialog [data-lib=status]')
  archiveMode='missing';received=0;await sendFile('fine')
  check(!writes&&!$('dialog .aError').hidden,'missing generation accepted')
  check(!$('dialog .aImportState').textContent.includes(msg('lib.archiveRetry')),'preflight falsely reported partial import')
  archiveMode='';verified=0
  offset=81;received=0;mismatch=true;await sendFile('fine')
  check(received===0&&!$('dialog .aError').hidden,'mismatch written')
  received=0;mismatch=false;await sendFile('fine')
  check(received===1&&verified===81&&calls.every(d=>d.generation===generation),'resume without prefix check')
  await click('[data-lib=dismiss]');failed=true;await click('[data-lib=import]')
  check(!!$('dialog [data-lib=switch][data-val="0"]:enabled'),'failed cannot pause')
  await click('[data-lib=dismiss]');failed=false
  await click('[data-lib=compile]');await click('[data-lib=run]')
  check(submitted===1,'manual run on HTTP')
  await click('[data-lib=dismiss]')
  drift=true;await click('[data-lib=compile]')
  check(!!$('dialog [data-lib=run]:disabled'),'drift still writable')
  await click('[data-lib=dismiss]');drift=false;jobFail=true
  await click('[data-lib=compile]');check(!!$('.aProcesses button:enabled'),'no job recovery')
  await click('[data-lib=dismiss]');jobFail=false
  capabilityLost=true
  await click('[data-lib=compile]')
  check(!!$('.aProcesses button:enabled'),'no recovery for partial capabilities')
  await click('[data-lib=dismiss]');capabilityLost=false
  if(!$('.aFolders'))await click('[data-lib=folders]')
  state.assistant={profile:{name:'Fixture <Personal>'},workName:'Fixture Workspace'}
  await page()
  for(const [role,shelf,label,heading] of [
   ['hermes','notebook','Hermes','taskSpaces'],['grok','notebook','Grok Bot','taskSpaces'],
   ['personal','sessions','Fixture <Personal>','chatSpaces'],['workbench','sessions','Fixture Workspace','chatSpaces']
  ]){
   if(!$('.aFolders'))await click('[data-lib=folders]')
   const choice=`[data-lib=shelf][data-val="${role}:${shelf}"]`
   const group=$(choice)?.closest('details').querySelector('summary')
   check(group?.textContent.includes(label),'wrong group '+role)
   if(group&&!group.closest('details').open)group.click()
   if(width===1280&&role==='workbench')$(choice).scrollIntoView({block:'nearest'})
   await click(choice)
   check(list.role===role&&list.shelf===shelf,'wrong knowledge scope '+role)
   check($('.aEmpty')?.textContent.includes(msg('lib.noRecords')),'empty scope '+role)
   check($('.aTrail')?.textContent.includes(label)&&$('.aTrail').textContent.includes(msg('lib.'+heading)),'missing breadcrumb identity '+role)
   if(width===1280&&role==='workbench'){
    const folders=$('.aFolders')
    const bounds=folders.getBoundingClientRect()
    const current=$(choice).getBoundingClientRect()
    const heading=$(choice).closest('details').querySelector('summary').getBoundingClientRect()
    check(folders.scrollTop>0&&heading.top>=bounds.top&&current.bottom<=bounds.bottom,'active archive hidden after redraw')
    folders.scrollTop=40
    const outer=window.scrollY,main=$('main').scrollTop
    set($('[data-pick=sort]'),'oldest');await pause()
    check($('.aFolders').scrollTop===40,'same archive redraw moves folder scroll')
    check(window.scrollY===outer&&$('main').scrollTop===main,'archive redraw scrolls the page')
   }
  }
  delete state.assistant
  if(!$('.aFolders'))await click('[data-lib=folders]')
  check(!!$('[data-val="owner:memory"]'),'no owner experience')
  await click('[data-val="owner:memory"]')
  check(list.role==='owner'&&list.shelf==='memory','wrong owner memory query')
  await Library.locate({...docs[0],kind:'experience',uri:'viking://user/owner/memories/experiences/demo.md'})
  check(list.shelf==='memory','direct experience scope')
  await Library.locate(docs[0])
  await click('[data-lib=edit]')
  check($('dialog').textContent.includes(msg('lib.shared')),'missing sharing scope')
  broken=true;await click('dialog [type=submit]')
  check(saves===1&&!!$('dialog textarea')&&$('dialog').innerText.includes(msg('lib.written')),'no document receipt')
  await click('dialog [type=submit]')
  check(saves===1&&$('dialog textarea')?.value===docs[0].content&&$('dialog textarea').readOnly,'lost draft on failed read')
  broken=false
  if($('dialog [type=submit]'))await click('dialog [type=submit]')
  check(saves===1&&!$('dialog[open]'),'document retried by writing')
  if($('dialog[open]'))await click('[data-lib=dismiss]')
  await Library.locate(docs[0])
  for(const shared of [false,true]){
   await click('[data-lib=share]')
   check($('.aArticle .aBody')?.textContent==='visible A'&&$('.aArticle>small')?.textContent.includes(msg(shared?'lib.shared':'lib.private')),'saved share dropped the original document or ACL')
   check(!!$('[data-lib=readShare]')&&!$('[data-lib=share]')&&!$('[data-lib=edit]'),'stale share or edit action remained available')
   broken=true;await click('[data-lib=readShare]')
   check(!!$('[data-lib=readShare]')&&Library.current()?.id===docs[0].uri,'failed share read lost its document')
   broken=false;await click('[data-lib=readShare]')
   check($('[data-lib=share]')?.textContent===msg(shared?'lib.unshare':'lib.share')&&!!$('[data-lib=edit]'),'share read did not restore actions with the saved ACL')
  }
  check(shares===2,'share read repeated a write')
  await Library.locate(docs[0]);await click('[data-lib=revisions]')
  versionError=true;set($('[data-pick=revision]'),'2');await pause()
  check($('[data-pick=revision]').value==='1','version mismatch')
  await click('[data-lib=live]')
  docs[0].content='paragraph\n\n'.repeat(100)
  await Library.locate(docs[0]);$('.aArticle').scrollTop=160
  await click('[data-lib=related]')
  check(!!$('[data-lib=view]').getClientRects().length,'no exit')
  check(!Library.current(),'wrong graph context')
  check(!$('.mapArea [data-lib=compile]'),'partial graph incorrectly empty')
  await click('[data-lib=view][data-val=entries]')
  check($('.aArticle').scrollTop>=150,'lost reading position')
  await click('[data-lib=related]')
  $('.mapControls input').value='needle'
  $('.mapControls form').requestSubmit()
  const restore=Library.bookmark()
  await page();await restore(()=>true);await pause()
  check($('.mapControls input')?.value==='needle','lost map query')
  await Library.locate(docs[1]);check(Library.current()?.id===docs[1].uri,'search in graph')
  await page()
  broken=true;await click('.aRow[data-val="1"]')
  check(!Library.current(),'failed read still selected')
  broken=false;await click('[data-lib=retry]')
  check(Library.current()?.id===docs[1].uri,'retry switched document')
  let escaped=false;document.body.onsubmit=()=>{escaped=true}
  if(width===390)await click('[data-lib=back]')
  $('#aSearch input').value='example';$('#aSearch').requestSubmit();await pause()
  check(!escaped&&document.body.innerText.includes(msg('lib.partialSearch')),'partial search')
  docs[0].deliveryTag='tag';docs[0].delivery='sent'
  await Library.locate(docs[0])
  check($('.aArticle').innerText.includes(msg('cal.sent')),'missing receipt')
  await page('lock');await click('[data-lib=add]')
  check($('[name=kind]').required&&!$('[name=kind]').value&&!$('[name=item-private]'),'all categories should not preselect a type')
  await click('[data-lib=dismiss]')
  if(!$('[data-lib=shelf][data-val="owner:certificate"]'))await click('[data-lib=folders]')
  await click('[data-lib=shelf][data-val="owner:certificate"]')
  await click('[data-lib=add]')
  check($('[name=kind]').value==='certificate','selected category should prefill new credential')
  check(!$('[name=item-private]').required,'certificate needs private')
  const original=File.prototype.text
  const f=new File(['-----BEGIN PRIVATE KEY-----\nexample\n-----END PRIVATE KEY-----'],'sample.pem')
  let unblock
  File.prototype.text=function(){return new Promise(r=>unblock=r)}
  file($('[data-file=private]'),f)
  set($('[name=kind]'),'webhook');set($('[name=kind]'),'certificate')
  unblock('-----BEGIN PRIVATE KEY-----\nexample\n-----END PRIVATE KEY-----')
  await pause()
  File.prototype.text=original
  check(!$('[name=item-private]').value,'late attachment filled wrong field')
  $('dialog [name=vname]').value='example'
  $('[name=item-certificate]').value='fictional'
  for(const bad of ['bad','-----BEGIN PRIVATE KEY-----\nexample\n-----END CERTIFICATE-----',new Uint8Array(150001),null]){
   file($('[data-file=private]'),f);await pause()
   check(!!$('.attached [data-file=private]'),'attachment not accepted')
   if(bad===null)File.prototype.text=async()=>{throw Error('unreadable')}
   file($('[data-file=private]'),new File([bad],'bad.pem'));await pause()
   File.prototype.text=original
   check(!$('.attached [data-file=private]'),'stale attachment badge')
   await click('dialog [type=submit]')
   check(checks.length===0,'old attachment submitted')
   checks=[]
   if(bad==='bad'){
    await click('dialog [data-keep]')
    check($('[name=item-private]').validity.valid&&$('[name=item-private]').value.includes('example'),'keep previous value')
   }
  }
  file($('[data-file=private]'),f);await pause()
  check($('[name=item-private]').validity.valid,'valid replacement blocked')
  check($('[data-attachment-status]').textContent.includes('sample.pem'),'selected filename')
  await click('[data-attachment-status] button')
  check(!document.querySelector('[data-attachment-status]'),'selection removed')
  set($('[name=kind]'),'webhook');check(!$('[name=item-secret]').required,'hook needs secret')
  set($('[name=kind]'),'api');$('[name=item-model]').value='sample'
  set($('[name=item-auth]'),'key');set($('[name=item-auth]'),'bearer')
  check($('[name=item-model]').value==='sample','lost model')
  $('dialog [name=vname]').value='demo';$('[name=item-secret]').value='fixture'
  await click('dialog [type=submit]');await click('dialog [type=submit]')
  check(!!checks[0]&&checks.length===2&&checks[0]===checks[1],'lost request id')
  for(const value of ['demo2','demo']){
   const field=$('dialog [name=vname]');field.value=value;field.dispatchEvent(new Event('input',{bubbles:true}))
  }
  await click('dialog [type=submit]')
  check(checks[2]===checks[0],'edited retry duplicated request')
  await click('[data-lib=dismiss]')
  const vault=window.api
  let answer,copied=false
  Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async()=>{copied=true}}})
  window.api=async(name,d)=>{
   if(name==='cabinet/read')return {kind:'webhook',id:'demo',values:{},grants:[],filled:['hook'],version:1}
   if(name==='cabinet/reveal')return new Promise(done=>answer=done)
   return vault(name,d)
  }
  await Library.locate({id:'demo',name:'sample',kind:'webhook'})
  await click('[data-lib=protected]');$('dialog input').value='fixture';await click('dialog [type=submit]')
  await click('[data-lib=dismiss]');answer({value:'demo'});await pause()
  check(!copied,'late reveal copied')
  let revocations=0
  window.api=async(name,d)=>{
   if(name==='cabinet/read')return {kind:'api',name:'sample',id:'demo',values:{auth:'bearer',model:'test'},grants:['knowledge'],filled:['secret'],expires:'2026-01-01',version:1}
   if(name==='cabinet/grant'){
    if(d.assistant)throw Object.assign(Error('denied'),{code:'api.object_denied'})
    if(!d.knowledge)revocations++
    return {}
   }
   return vault(name,d)
  }
  await Library.locate({id:'demo',name:'sample',kind:'api'})
  await click('[data-lib=grant]');await click('dialog [name=assistant]');await click('dialog [type=submit]')
  check($('dialog [name=assistant]:disabled')&&!$('dialog [name=knowledge]').disabled,'new grants still enabled after expiry')
  await click('dialog [name=knowledge]');await click('dialog [type=submit]')
  check(revocations===1,'revocation blocked')
  Library.leave()
  const previous=window.api;await migration();window.api=previous
 }
 await page()
 check(!!$('.aRow'),'failed last view')
 if(lang==='zh-CN')check($('.aTop button').offsetHeight<=42,'split Chinese label')
 check([...document.querySelectorAll('.aTop button')].every(b=>b.offsetHeight<=52),'split word')
 check([...document.querySelectorAll('.aTop button')].every(b=>b.getBoundingClientRect().right<=width+1)&&document.documentElement.scrollWidth<=width,'overflow '+document.documentElement.scrollWidth)
 return issues.splice(0)

 async function migration(){
  document.body.innerHTML=Migration.page()
  let active=null,lost=false,parts=[],scenario='',applied=0,previews=[],reloads=0
  const stale=()=>Object.assign(Error(msg('api.migration_stale')),{code:'api.migration_stale'})
  const summary={added:1,skipped:0,conflicts:0,items:[],warnings:[]}
  window.latest=async()=>{if(!reloads++)throw Error('offline')}
  window.api=async (name,d)=>{
   if(name==='migration/status'){if(lost){lost=false;throw Error('offline')}return active||{}}
   if(name==='migration/begin'){if(active)throw Error('pending');return active={id:'one',size:+d.size,kind:d.kind,offset:0}}
   if(active?.id!==d.id)throw stale()
   if(name==='migration/cancel'){active=null;return {}}
   if(name==='migration/preview'){previews.push(d.id);return {...summary,proof:'demo'}}
   if(name==='migration/apply'){
    if(scenario==='password')throw Object.assign(Error(msg('api.password_wrong')),{code:'api.password_wrong'})
    applied++
    if(scenario==='swap'){active={...active,id:'B'};throw Error('lost')}
    if(scenario==='partial'){active={...active,partial:true};throw Error(msg('api.migration_partial'))}
    active=null;return summary
   }
   throw Error(name)
  }
  window.fetch=async(url,opt)=>{
   const byte=(new Uint8Array(await opt.body.slice(0,1).arrayBuffer()))[0]
   if(active.offset&&parts.length===1&&!window.cut){window.cut=true;lost=true;throw Error('lost')}
   parts.push(byte);active={...active,offset:active.offset+opt.body.size}
   return new Response(JSON.stringify(active))
  }
  window.cut=false
  Migration.mount();await pause();await click('[data-move=content]')
  const select=n=>file($('#migration [type=file]'),new File([new Uint8Array(3*1024*1024).fill(n)],n+'.zip'))
  select(1)
  await pause()
  check(!active&&!parts.length&&!!$('[data-file-remove]')&&!!$('#migration input[data-staged]'),'backup was not staged')
  await click('[data-file-remove]')
  check($('form [type=submit]').disabled&&!active&&!parts.length&&!$('#migration input[data-staged]'),'removed backup still submittable')
  select(1);await click('form [type=submit]');await pause()
  check(!$('#migration progress'),'stale upload progress')
  if($('#migration [type=file]'))select(2)
  await click('form [type=submit]')
  if(active?.offset<active?.size&&$('form [type=submit]'))await click('form [type=submit]')
  check(parts.join(',')==='1,1','mixed or stalled upload '+parts)
  await click('[data-move=cancel]')
  await click('[data-move=safe]')
  active={id:'old',kind:'safe',size:3145728,offset:2097152}
  select(2);await click('form [type=submit]')
  check(!$('form [type=submit]')&&!!$('[data-move=cancel]'),'foreign upload can resume')
  await click('[data-move=cancel]')
  await click('[data-move=safe]')
  select(2);await click('form [type=submit]');await pause()
  check(parts.join(',')==='1,1,2,2','replacement did not start at zero')
  $('[name=passphrase]').value='bad';await click('form [type=submit]')
  check($('[role=alert]').textContent===msg('move.phraseRule'),'invalid import phrase')
  active={...active,partial:true}
  document.body.innerHTML=Migration.page()
  Migration.mount();await pause()
  check($('form').textContent.includes(msg('api.migration_partial')),'lost partial migration warning')
  active=null;document.body.innerHTML=Migration.page();Migration.mount();await pause()
  await click('[data-move=content]')
  active={id:'other',kind:'content',scopes:['history'],size:3145728,offset:3145728}
  select(1);await click('form [type=submit]')
  check(!$('[name=scopes]')&&$('form').innerText.includes(msg('move.replaced')),'begin silently adopted foreign complete upload')
  const mount=async()=>{
   active={id:'A',kind:'content',scopes:['history','resources','settings'],size:12,offset:12}
   document.body.innerHTML=Migration.page();Migration.mount();await pause()
   check($('[value=resources]').checked&&!$('[value=settings]').checked,'resource files selected independently of settings')
  }
  const confirm=async()=>{
   $('[value=settings]').checked=true;await click('form [type=submit]')
   $('[name=password]').value='example';await click('form [type=submit]')
  }
  for(const button of ['[data-move=cancel]','form [type=submit]']){
   await mount();active=null;await click(button)
   check(!$('#migration').firstElementChild.hidden,'expired preview stuck '+button)
  }
  await mount();active=null;lost=true;await click('[data-move=cancel]')
  check($('form').innerText.includes(msg('move.recheck')),'expired offline recheck missing')
  if($('form [type=submit]'))await click('form [type=submit]')
  check(!$('#migration').firstElementChild.hidden,'stale recheck failed')
  for(const button of ['[data-move=cancel]','form [type=submit]']){
   await mount();active={...active,id:'B'};await click(button)
   check($('form').innerText.includes(msg('move.replaced'))&&!$('[name=scopes]'),'replacement not detected '+button)
   active={...active,id:'C'};await click('form [type=submit]')
   check(!$('[name=scopes]')&&active.id==='C','second change silently adopted')
  }
  await mount();scenario='swap';await confirm()
  check(!$('[name=scopes]')&&$('form').innerText.includes(msg('move.replaced')),'switched to B without confirmation')
  if($('form [type=submit]'))await click('form [type=submit]')
  check(!previews.includes('B')&&!!$('[name=scopes]'),'replacement implicitly previewed')
  await mount();scenario='partial';await confirm()
  check(!!$('[name=scopes]')&&$('form').textContent.includes(msg('api.migration_partial')),'partial apply cannot preview')
  await mount();scenario='password';await confirm()
  check(!!$('[name=password]')&&!$('[name=password]').value&&$('[role=alert]').textContent===msg('api.password_wrong'),'wrong password discarded the migration preview')
  scenario=''
  if($('[name=password]')){
   $('[name=password]').value='correct';await click('form [type=submit]')
  }
  check(!!$('[data-move=reloadSettings]')&&$('[role=status]').innerText.includes(msg('move.result')),'lost applied result')
  if($('[data-move=reloadSettings]'))await click('[data-move=reloadSettings]')
  check(reloads===2&&applied===3&&!$('[data-move=reloadSettings]'),'settings retry repeated apply')

 }
}
