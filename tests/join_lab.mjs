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
const server=createServer((req,res)=>{
 const name=req.url.slice(1)
 if(!name)return res.end(read('index.html').toString().replace('<head>','<head><script src="/fixture.js"></script>'))
 if(name==='fixture.js')return res.end('('+fixture.toString()+')()')
 if(name==='locales.js')return res.end('const languagePacks='+JSON.stringify(packs))
 if(/^[a-z0-9.-]+$/i.test(name)&&!name.includes('..')){
  try{
   const file=read(name)
   if(name.endsWith('.css'))res.setHeader('Content-Type','text/css')
   return res.end(file)
  }catch{}
 }
 res.writeHead(404).end()
})
server.listen(0,'127.0.0.1')
await once(server,'listening')
try{
 for(const [language,width] of [['zh-CN',390],['en',1280]]){
  const profile=mkdtempSync(resolve(tmpdir(),'join-'))
  const child=spawn(shell,['--user-data-dir='+profile,'--disable-background-networking','--disable-gpu','--no-first-run','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1','--window-size='+width+',844','--dump-dom','--virtual-time-budget=3500','http://127.0.0.1:'+server.address().port+'/#'+language],{windowsHide:true,timeout:20000})
  let html='',err=''
  child.stdout.setEncoding('utf8').on('data',s=>html+=s)
  child.stderr.on('data',s=>err+=s)
  await once(child,'close')
  const result=html.match(/<pre id="outcome">([^<]+)/)?.[1]
  if(result!=='PASS')throw Error(result||err.slice(-500)+html.slice(-500))
  console.log(language,width,result)
 }
}finally{server.close()}

function fixture(){
 localStorage.setItem('cogniva.language',location.hash.slice(1))
 const account={step:'channels',desktopHash:'a'.repeat(64),zone:'UTC',zones:['UTC'],members:[],assistant:{active:true,profile:{name:'Test'},model:{id:'mock'},channels:{}}}
 const pc={tasks:[]},calls=[],problems=[]
 let previewAgent='wrong',dot={phase:'pairing',agent:'a',binding:'b',hasGuide:true},grok={phase:'new'},qr=0,fail=false,connected=false,checkError=false
 window.onerror=m=>problems.push(m)
 window.onunhandledrejection=e=>problems.push(e.reason.message)
 window.fetch=async(url,options={})=>{
  const name=url.slice(5),data=JSON.parse(options.body||'{}')
  calls.push(name)
  const ok=(data,status=200)=>new Response(JSON.stringify(data),{status})
  switch(name){
   case 'dot-mcp/requests/fixture-request':return ok({id:'fixture-request',agentConnection:true,clientName:'Client',redirectOrigin:'https://example.invalid'})
   case 'dot-mcp/requests/fixture-request/dot-pairing/preview':return ok({providerKind:'openai_dot',agent:{id:previewAgent,name:'Fixture'},company:{name:'Test'},permissions:'read',accessDuration:'limited'})
   case 'members/pending':return ok({items:[{kind:'dot',agent:'a',name:'Fixture',binding:'b'}]})
   case 'state':return ok(account)
   case 'studio/info':return ok({roles:['workbench'],catalog:{}})
   case 'studio/status':return ok({installed:true,online:true,live:{telegram:connected?'connected':'failed'}})
   case 'studio/go':account.step=data.step;return ok({})
   case 'studio/qr':qr++;return ok({error:'QR failed'},400)
   case 'studio/bind':return ok({error:'Invalid fixture'},400)
   case 'members/state':return data.provider==='dot'?ok(dot):fail?ok({error:'Offline'},503):ok(grok)
   case 'members/guide':return ok({...dot,code:'sample',endpoint:'https://example.invalid/mcp',expires:new Date(Date.now()+90000)})
   case 'codex/status':return ok(pc)
   case 'checks':return checkError?ok({error:'Check failed'},503):ok({database:true,web:true,openbao:true,paperclip:true,openviking:true,...(account.assistant.active?{assistant:!account.assistant.channels.telegram||connected}:{})})
   case 'finish':account.step='home';return ok({})
   default:return ok({})
  }
 }
 window.addEventListener('load',async()=>{
  const pause=()=>new Promise(r=>setTimeout(r,25))
  const assert=(condition,label)=>{if(!condition)throw Error(label)}
  const get=q=>{const el=document.querySelector(q);assert(el,q);return el}
  const click=async q=>{const el=get(q);assert(el.getClientRects().length&&!el.disabled,'inaccessible '+q);el.click();await pause()}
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
   await click('[data-x=done]')
   assert(!get('.enrollGrid section:first-child').querySelector('button'),'managed')
   assert(document.documentElement.scrollWidth<=innerWidth,'width')
   await click('[data-desk=guide]')
   assert(get('#joinMode').value==='read'&&get('#joinScope').value==='current','scope')
   pc.request={machine:'fixture',code:'123',projects:['demo'],readOnly:true}
   document.dispatchEvent(new Event('visibilitychange'));await pause()
   assert(get('[data-desk=approve]').dataset.id==='123'&&!calls.includes('codex/approve'),'explicit approval')
   const count=calls.length
   await click('[data-desk=probe-pc]')
   assert(calls.slice(count).join()==='codex/status','single probe')
   await click('[data-platform=dot] [data-desk=cloud]')
   assert(get('#cloudGuide textarea').value.includes('example.invalid')&&!calls.includes('members/invite'),'reuse')
   dot={...dot,phase:'subscribe',hasGuide:false,subscribed:true}
   document.dispatchEvent(new Event('visibilitychange'));await pause()
   get('[data-desk=event-test]')
   assert(!calls.includes('members/event-test'),'no implicit wake')
   await click('[data-desk=close]')
   await click('[data-platform=grok] [data-desk=cloud]')
   get('#botRoute').value='named'
   get('#botRoute').dispatchEvent(new Event('change'))
   get('#botName').value='Fixture'
   await click('#cloudGuide [data-desk=cloud]')
   assert(get('#botName').value==='Fixture'&&get('#guideStatus').textContent,'preserve bot name')
   await click('[data-desk=close]')
   fail=true
   await click('[data-platform=grok] [data-desk=probe]')
   assert(get('[data-platform=grok] [role=alert]').textContent==='Offline','row error')
   fail=false;grok={phase:'routine',agent:'g',binding:'r',revision:1}
   await click('[data-platform=grok] [data-desk=cloud]')
   get('#hookURL')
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
   await click('[data-desk=verify]')
   await load()
   get('#finish')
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
   account.assistant={active:true}
   await channelDestination('',()=>true)
   assert(!document.querySelector('.channelList'),'stale destination')
   dot={phase:'pairing',agent:'a',binding:'b',hasGuide:true}
   await pairPage('fixture-request')
   assert(get('#grantApprove').disabled,'wrong member blocked')
   previewAgent='a'
   await pairPage('fixture-request')
   assert(!get('#grantApprove').disabled&&get('#grantPreview').textContent.includes('read'),'review permissions')
   assert(!calls.some(n=>/invite|approve|install-dot|event-test|routine|deliver|dot-pairing$/.test(n)),'no grants or sends')
   assert(!problems.length,problems.join(','))
  }catch(e){result=e.message+' '+e.stack+' '+problems.join(',')}
  const out=document.createElement('pre');out.id='outcome';out.textContent=result;document.body.append(out)
 })
}
