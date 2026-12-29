/** Offline form behavior with a minimal DOM, no browser or network. */
import {readFileSync} from 'node:fs'
import vm from 'node:vm'
import assert from 'node:assert/strict'

const src=readFileSync(new URL('../web/app.js',import.meta.url),'utf8')
const ids=src.slice(src.indexOf('function requestId()'),src.indexOf('async function api('))
const nativeId='11111111-2222-4333-8444-555555555555'
assert.equal(vm.runInNewContext(ids+'requestId()', {crypto:{randomUUID:()=>nativeId}}),nativeId)
assert.equal(vm.runInNewContext(ids+'requestId()', {crypto:{getRandomValues:bytes=>bytes.fill(255)}}),'ffffffff-ffff-4fff-bfff-ffffffffffff')
console.log('PASS native and getRandomValues request IDs')
const fields=src.slice(src.indexOf('const ipSite='),src.indexOf('function choose()'))
const controls={},events={},requests=[]
const root={addEventListener:(type,fn)=>events[type]=fn}
const state={site:{address:'1.1.1.1',domain:''}}
let continued=false,redirect
const ctx=vm.createContext({
 root,state,atob,btoa,TextDecoder,preferredLanguage:null,location:{origin:'https://1.1.1.1',replace:url=>redirect=url},locale:'en',siteLanguagePrefix:'#cogniva-lang=',availableLanguages:['zh-CN','en'],localStorage:{getItem:()=>null},$:id=>controls[id],msg:k=>k,esc:s=>s,icon:()=>'',document:{...root,createElement:()=>({append(){},setAttribute(){}})},
 choose:()=>continued=true,
 api:async(name,payload)=>{
  requests.push({name,payload})
  if(name==='site'&&payload.mode==='import'&&!payload.password)throw Object.assign(Error('password'),{code:'api.cert_password'})
  return {domain:payload.domain,address:'1.1.1.1'}
 }
})
vm.runInContext(fields,ctx)
assert.match(ctx.certPanel(),/id="certExport"/)
assert.equal(ctx.domainFields().match(/type="file" multiple/g)?.length,1)
assert.match(ctx.domainFields(),/id="certFiles" type="file" multiple hidden/)
assert.equal(ctx.domainFields().match(/type="file"/g).length,1)
assert.match(ctx.domainFields(),/id="certImport" hidden/)
const form={id:'siteSetup',replaceWith(){},isConnected:true,querySelectorAll:()=>[],querySelector:id=>controls[id]}
const mockElement={textContent:'',hidden:true,focus(){}}
for(const id of ['[data-cert=browse]','[data-cert-confirm]','#certSelection','#certMessage','#certNextStep'])controls[id]={...mockElement}
for(const id of ['domain','siteHttps','certHint','sitePreview','certMode','certOptions','certFiles','certPassword','certLocked','certImport','certList','siteStatus','zone']){
 controls['#'+id]={id,form,value:'',hidden:true,scrollIntoView(){},querySelector:()=>null,replaceChildren(){},append(){},focus(){},matches:()=>false}
}
controls['#certList'].children=[]
controls['#zone'].value='UTC'
controls['#siteHttps'].checked=true
controls['#certMode'].value='keep'
controls['#certMode'].querySelector=()=>keepOption
const keepOption={disabled:false}
await ctx.bindSite(form)
assert.deepEqual(requests.map(x=>x.name),['zone'])
assert.equal(state.zone,'UTC')
assert.ok(continued)
continued=false
controls['#domain'].value='Desk.example'
events.input({target:controls['#domain']})
assert.equal(controls['#certOptions'].hidden,false)
assert.equal(controls['#certImport'].hidden,true)
controls['#certMode'].value='import'
events.change({target:controls['#certMode']})
assert.equal(controls['#certImport'].hidden,false)
const testFile=(name,bytes)=>({name,size:bytes.length,arrayBuffer:async()=>Uint8Array.from(bytes).buffer})
// Structurally representative DER for the local picker. OpenSSL tests cover validity.
const traditional='-----BEGIN RSA PRIVATE KEY-----\nProc-Type: 4,ENCRYPTED\nDEK-Info: AES-256-CBC,00000000\n\nAA==\n-----END RSA PRIVATE KEY-----'
assert.equal(ctx.certFileKind(Buffer.from(traditional)),'key')
const leaf=[48,6,48,0,48,0,3,0]
const key=[48,7,2,1,0,48,0,4,0]
const extraKey=[48,8,2,1,1,48,0,4,1,0]
const pkcs7=[48,13,6,9,42,134,72,134,247,13,1,7,2,160,0]
assert.equal(ctx.certFileKind(Buffer.from(pkcs7)),'pkcs7')
const streamed=[48,128,...pkcs7.slice(2,-1),128,0,0,0,0]
assert.equal(ctx.certFileKind(Buffer.from(streamed)),'pkcs7')
assert.equal(ctx.certFileKind(Buffer.from(streamed.slice(0,-1))),'')
assert.equal(ctx.certFileKind(Buffer.from(`-----BEGIN PKCS7-----\n${Buffer.from(pkcs7).toString('base64')}\n-----END PKCS7-----`)),'pkcs7')
const firstZipKey={kind:'key',source:'site.zip / nginx/site.key'}
assert.equal(ctx.certNextMessage({certDocuments:[{kind:'pkcs7'}]}),'ui.cert_add_key')
assert.equal(ctx.certNextMessage({certDocuments:[{kind:'pkcs7'},firstZipKey,{kind:'key',source:'site.zip / Tomcat/site.der'}]}),'')
assert.equal(ctx.certNextMessage({certDocuments:[{kind:'pkcs7'},firstZipKey,{kind:'key',source:'other.zip / site.der'}]}),'ui.cert_multiple_keys')
await ctx.addCertFiles(form,[testFile('unknown.pem',[0,1,2]),testFile('leaf.bin',leaf)])
assert.equal(form.certDocuments.length,1)
assert.equal(form.certDocuments[0].kind,'certificate')
assert.equal(ctx.certReady(form),false)
assert.equal(controls['#certNextStep'].textContent,'ui.cert_add_key')
assert.equal(controls['#certMessage'].textContent,'ui.cert_file_unknown')
await ctx.addCertFiles(form,[testFile('test.ZIP',[80,75,3,4])])
assert.equal(controls['#certMessage'].textContent,'ui.cert_unzip')
assert.equal(form.certDocuments.length,1)
await ctx.addCertFiles(form,[testFile('copy.cer',leaf)])
assert.equal(form.certDocuments.length,1)
assert.equal(controls['#certMessage'].textContent,'ui.cert_duplicate')
await ctx.addCertFiles(form,[testFile('secret.crt',key)])
assert.equal(form.certDocuments[1].kind,'key')
assert.equal(ctx.certReady(form),true)
await ctx.addCertFiles(form,[testFile('other.key',extraKey)])
assert.equal(ctx.certReady(form),false)
assert.equal(controls['#certNextStep'].textContent,'ui.cert_multiple_keys')
controls['#certList'].onclick({target:{closest:()=>({dataset:{certRemove:2}})}})
assert.equal(ctx.certReady(form),true)
await ctx.bindSite(form)
assert.equal(controls['#certLocked'].hidden,false)
assert.equal(continued,false)
controls['#certPassword'].value='fixture'
await ctx.bindSite(form)
assert.deepEqual(requests.map(x=>x.name),['zone','site','site'])
assert.deepEqual(JSON.parse(requests[2].payload.files),[leaf,key].map(bytes=>Buffer.from(bytes).toString('base64')))
assert.equal(state.site.domain,'desk.example')
assert.equal(continued,false)
assert.equal(redirect,'https://desk.example')
assert.match(ctx.certPanel(),/value="pem"/)
console.log('PASS IP continuation, domain options, content-based file roles, duplicates and conflict removal, password retry and default PEM export')

// Existing domain with unavailable metadata must not imply automatic replacement.
assert.match(ctx.domainFields(),/value="keep"/)
const keep={disabled:false}
controls['#certMode'].querySelector=()=>keep
controls['#certMode'].value='keep'
controls['#domain'].value='other.example'
ctx.siteButton()
assert.equal(controls['#certMode'].value,'auto')
controls['#domain'].value=state.site.domain
ctx.siteButton()
assert.equal(controls['#certMode'].value,'keep')
controls['#certMode'].value='auto'
ctx.siteButton()
assert.equal(controls['#certMode'].value,'auto')

let finish,downloads=0
const picker=controls['#certFormat']={value:'pem'}
const password=controls['#exportPassword']={value:''}
controls['#exportLocked']={hidden:true}
controls['#certLinks']={replaceChildren(){}}
ctx.document.createElement=()=>({click(){downloads++}})
ctx.api=()=>new Promise(resolve=>finish=resolve)
const pending=ctx.exportCert(form)
assert.ok(picker.disabled&&password.disabled)
picker.value='cer'
finish({files:{pem:'AAEC'}})
await pending
assert.equal(downloads,0)
assert.ok(!picker.disabled&&!password.disabled)
console.log('PASS keep restoration, explicit automatic selection and stale export suppression')

// Same-origin certificate import succeeded, then the timezone write failed. Do not re-import or
// request a new certificate when retrying, even after reopening setup.
const changes=[]
state.site={address:'1.1.1.1',domain:'desk.example'}
state.zone=null
controls['#domain'].value='desk.example'
controls['#certMode'].value='import'
controls['#certPassword'].value='fixture'
let interrupted=true
ctx.siteSetup=()=>{
 assert.match(ctx.domainFields(),/value="keep"/)
 controls['#certMode'].value='keep'
 controls['#zone'].value='Europe/London'
}
ctx.clock=()=>{}
ctx.api=async (name,data)=>{
 changes.push(name)
 if(name==='site')return {address:'1.1.1.1',domain:data.domain,certificate:{manual:true}}
 if(interrupted){interrupted=false;throw Error('interrupted')}
 return {}
}
await ctx.bindSite(form)
assert.equal(state.zone,null)
assert.equal(controls['#zone'].value,'UTC')
assert.equal(controls['#certMode'].value,'keep')
assert.equal(state.site.domain,'desk.example')
await ctx.bindSite(form)
assert.deepEqual(changes,['site','zone','zone'])
controls['#certMode'].value='keep'
await ctx.bindSite(form)
assert.deepEqual(changes,['site','zone','zone'])
console.log('PASS post-commit timezone retry and resume without a duplicate certificate operation')

ctx.location={hostname:'1.1.1.1',origin:'https://1.1.1.1'}
assert.doesNotMatch(ctx.sitePanel(),/href=/)
assert.match(ctx.sitePanel(),/data-address="https:\/\/desk\.example"/)
ctx.location={hostname:'desk.example',origin:'https://desk.example'}
assert.doesNotMatch(ctx.sitePanel(),/href=/)
state.site.domain=''
ctx.location={hostname:'1.1.1.1',origin:'https://1.1.1.1'}
assert.doesNotMatch(ctx.sitePanel(),/href=/)
assert.match(ctx.sitePanel(),/certExport/)
console.log('PASS copy address, no alternate login prompt, IP certificate export')

// Real locale bootstrap on an English browser, with independent per-origin storage.
const localeSource=readFileSync(new URL('../web/locale.js',import.meta.url),'utf8')
function opened(href,previous=null){
 const location=new URL(href),values=new Map(previous?[['cogniva.language',previous]]:[])
 const document={documentElement:{},addEventListener(){}}
 const history={replaceState(_,title,value){location.href=new URL(value,location).href}}
 vm.runInNewContext(localeSource,{location,history,languagePacks:{'zh-CN':{},en:{}},navigator:{languages:['en-US']},document,
  localStorage:{getItem:k=>values.get(k),setItem:(k,v)=>values.set(k,v)}})
 return [document.documentElement.lang,location.href,values.get('cogniva.language')]
}
const destination='https://desk.example/'
const refused={documentElement:{},addEventListener(){}}
vm.runInNewContext(localeSource,{
 document:refused,location:new URL(destination+'#cogniva-lang=zh-CN'),history:{replaceState(){}},
 navigator:{languages:['en']},languagePacks:{'zh-CN':{},en:{}},
 get localStorage(){throw Error('refused')}
})
assert.equal(refused.documentElement.lang,'zh-CN')
assert.deepEqual(opened(destination),['en',destination,undefined])
assert.deepEqual(opened(destination,'zh-CN'),['zh-CN',destination,'zh-CN'])
ctx.location.search='?other=ignored'
ctx.location.hash='#ignored'
ctx.preferredLanguage='zh-CN'
const href=ctx.siteLink('https://desk.example').match(/href="([^"]+)"/)[1]
assert.equal(href,destination+'#cogniva-lang=zh-CN')
assert.deepEqual(opened(href,'en'),['zh-CN',destination,'zh-CN'])
assert.deepEqual(opened(destination+'#cogniva-lang=en','zh-CN'),['en',destination,'en'])
for(const invalid of ['zh','zh-CN&x=1','en-US','__proto__']){
 assert.deepEqual(opened(destination+'#cogniva-lang='+invalid,'en'),['en',destination,'en'])
}
const pair=destination+'dot-connect/fixture?manual=1#cogniva-lang=zh-CN'
assert.deepEqual(opened(pair,'en'),['en',pair,'en'])
redirect=null
ctx.location.replace=url=>redirect=url
controls['#certMode'].value='auto'
ctx.api=async()=>({address:'1.1.1.1',domain:'desk.example'})
let submittedStatus
await ctx.bindSite({...form,id:'siteSettings',replaceWith(node){submittedStatus=node}})
assert.equal(submittedStatus,controls['#siteStatus'],'retire the saved form before leaving the site')
assert.equal(redirect,href)
ctx.preferredLanguage='zh-CN&other=value'
assert.doesNotMatch(ctx.siteLink('https://desk.example'),/#|other=/)
console.log('PASS explicit language on alternate link and redirect, root cleanup, direct and unsupported language handling')

const site=(secure,domain='')=>({
 address:'1.1.1.1',domain,https:secure,httpPort:8080,httpsPort:8443,
 origin:(secure?'https://':'http://')+(domain||'1.1.1.1')+(secure?':8443':':8080'),
 ipOrigin:(secure?'https://':'http://')+'1.1.1.1'+(secure?':8443':':8080')
})
ctx.askConfirm=async()=>true
const settings={...form,id:'siteSettings'}
const protocol=controls['#siteHttps'],mode=controls['#certMode'],domain=controls['#domain']
const posts=[]
ctx.api=async(name,data)=>{
 posts.push([name,data])
 return name==='site'?site(data.https==='1',data.domain):{}
}
ctx.location.origin='http://1.1.1.1:8080'
state.site=site(false)
state.zone=null
domain.value=''
protocol.checked=false
mode.value='auto'
ctx.siteButton()
assert.equal(controls['#certOptions'].hidden,true)
assert.equal(ctx.certPanel(),'')
assert.doesNotMatch(ctx.domainFields(),/id="siteHttps" checked/)
await ctx.bindSite(form)
assert.deepEqual(posts.map(([name])=>name),['zone'])
assert.equal(state.zone,'UTC')
assert.equal(ctx.siteUrl({address:'1.1.1.1',origin:'http://1.1.1.1'}),'http://1.1.1.1')
assert.equal(ctx.siteUrl({...site(true),httpsPort:443}),'https://1.1.1.1')
assert.equal(ctx.siteUrl({...site(false),httpPort:80}),'http://1.1.1.1')
console.log('PASS installed HTTP default, timezone only, standard ports and legacy fallback')

for(const target of ['', 'desk.example']){
 for(const secure of [true,false]){
  for(const choice of secure?['auto','import']:['import']){
   posts.length=0
   redirect=null
   state.site=site(!secure,target?'':'old.example')
   ctx.location.origin=state.site.origin
   domain.value=target
   protocol.checked=secure
   ctx.siteButton()
   mode.value=choice
   ctx.siteButton()
   const expected=site(secure,target)
   assert.equal(controls['#sitePreview'].textContent,expected.origin)
   assert.equal(controls['#certOptions'].hidden,!secure)
   assert.equal(controls['#certImport'].hidden,!secure||choice!=='import')
   assert.equal(controls['#certHint'].textContent,!secure?'ui.http_limited':'')
   await ctx.bindSite(settings)
   assert.equal(posts.length,1)
   const [[action,p]]=posts
   assert.equal(action,'site')
   assert.equal(p.https,secure?'1':'0')
   assert.equal(p.domain,target)
   assert.equal(p.mode,secure?choice:'keep')
   assert.equal('files' in p,secure&&choice==='import')
   assert.equal('password' in p,secure&&choice==='import')
   assert.equal(redirect,expected.origin)
  }
 }
}
console.log('PASS IP and domain, HTTP omits retained imports, HTTPS auto/import and exact port handoff')

// Always use the form target, including when changing back from a domain to IP.
const previousMsg=ctx.msg
ctx.msg=(key,args)=>key+(args?' '+Object.values(args).join(' '):'')
state.site={...site(true,'desk.example'),certificate:{manual:false}}
assert.doesNotMatch(ctx.domainFields(),/ui.cert_domain_renew|ui.site_reconnect/)
keep.disabled=false
mode.value='auto'
protocol.checked=true
for(const [host,expected] of [['','ui.cert_forward 8080'],['1.1.1.1','ui.cert_forward 8080'],['new.example','ui.cert_domain_renew 8080 8443']]){
 domain.value=host
 events.input({target:domain})
 assert.equal(controls['#certHint'].textContent,'')
 assert.equal(ctx.certificateHelp(state.site,host||state.site.address),expected)
}
assert.equal(ctx.certificateHelp({},'desk.example'),'ui.cert_domain_renew 80 443')
assert.equal(ctx.certificateHelp({},'1.1.1.1'),'ui.cert_renew')
assert.equal(ctx.siteHint(state.site,true,'import'),'')
assert.match(ctx.domainFields(),/<p class="certNotice">ui.cert_update<\/p>/)
state.site.certificate.manual=true
assert.equal(ctx.siteHint(state.site,true,'keep'),'ui.cert_update')
assert.equal(ctx.siteHint(state.site,true,'auto'),'')
ctx.msg=previousMsg
console.log('PASS public port guidance follows typed host, defaults, installed and replacement certificates')

posts.length=0
ctx.askConfirm=async()=>false
state.site=site(true)
protocol.checked=false
await ctx.bindSite(settings)
assert.equal(posts.length,0)
ctx.askConfirm=async()=>true
let remembered=''
ctx.localStorage.setItem=(k,v)=>remembered=v
ctx.localStorage.removeItem=k=>remembered=''
ctx.rememberHttpDismissal(site(false).origin)
assert.equal(remembered,'http://1.1.1.1:8080')
let reloaded=false
ctx.location.reload=()=>reloaded=true
ctx.location.origin=site(true).origin
state.site=site(true,'desk.example')
domain.value=''
protocol.checked=true
mode.value='keep'
await ctx.bindSite(settings)
assert.ok(reloaded)
assert.equal(remembered,'')
assert.equal(state.site.domain,'')
let exported
ctx.api=async(name,data)=>{exported=data;return {files:{pem:'AAEC'}}}
picker.value='pem'
await ctx.exportCert(form)
assert.equal(exported.domain,'1.1.1.1')
assert.equal(downloads,1)
console.log('PASS cancellation, switching from secondary IP to primary IP requires login, IP export')

state.step='check'
state.zone='Europe/London'
let enrolled=0
ctx.enrollment=()=>enrolled++
ctx.api=async()=>{throw Error('unexpected timezone write')}
await ctx.bindSite(form)
assert.equal(enrolled,1)
assert.equal(state.zone,'Europe/London')
let server=''
state.step='home'
ctx.showPanel=key=>server=key
await ctx.openSiteSettings()
assert.equal(server,'server')
state.site=null
assert.equal(await ctx.openSiteSettings(),false)
assert.equal(ctx.sitePanel(),'')
console.log('PASS member return, saved timezone, shared server settings and undeployed workspace')

// Use the saved origin as the baseline, even when only the configured port changed.
const impact=controls['#siteImpact']={members:[]}
ctx.msg=(key,args)=>key+(args?.names?' '+args.names:'')
state.site=site(true,'old.example')
domain.value='new.example'
protocol.checked=true
ctx.siteButton()
assert.equal(impact.hidden,true)
impact.members=[{name:'Work PC'},{name:'Dot <one>'}]
settings.querySelectorAll=()=>[protocol,domain]
let dialogs=[]
ctx.askConfirm=async(...args)=>{dialogs.push(args);return false}
for(const [name,secure,origin] of [
 ['new.example',true,'https://new.example:8443'],
 ['',true,'https://1.1.1.1:8443'],
 ['old.example',false,'http://old.example:8080'],
 ['old.example',true,'https://old.example:9443']
]){
 state.site.httpsPort=origin.endsWith('9443')?9443:8443
 domain.value=name
 protocol.checked=secure
 ctx.siteButton()
 assert.equal(impact.hidden,false)
 assert.match(impact.textContent,/Work PC.*Dot <one>/)
 dialogs=[]
 await ctx.bindSite(settings)
 assert.equal(dialogs.length,1)
 assert.equal(dialogs[0][0],secure?'ui.site_confirm':'ui.http_confirm')
 assert.ok(dialogs[0][1].includes(origin))
 assert.ok(dialogs[0][1].includes(impact.textContent))
 assert.equal(protocol.disabled,false)
}
state.site.httpsPort=8443
ctx.siteButton()
assert.equal(impact.hidden,true)
console.log('PASS connected members only, one confirmation including downgrade, changes to hostname, IP, scheme and port')

// A failed first address change must not mark the workspace step complete.
state.step='choose';state.zone=null;state.site=site(false)
domain.value='new.example';protocol.checked=true;mode.value='auto'
impact.members=[]
ctx.askConfirm=async()=>true
const firstChange=[]
ctx.api=async(name,data)=>{
 firstChange.push([name,data])
 if(name==='site')throw Error('DNS')
 return {}
}
await ctx.bindSite(form)
assert.equal(state.zone,null)
assert.deepEqual(firstChange.map(row=>row[0]),['site'])
assert.equal(firstChange[0][1].zone,controls['#zone'].value)
assert.equal(controls['#siteStatus'].textContent,'DNS')
assert.equal(domain.value,'new.example')
console.log('PASS failed address change does not commit first timezone')
const errors=[]
ctx.askConfirm=async(...args)=>{errors.push(args);return true}
ctx.api=async()=>{throw Object.assign(Error('TLS'),{code:'api.domain_tls'})}
await ctx.bindSite(form)
assert.equal(errors.at(-1)[0],'ui.cert_failed')
assert.match(errors.at(-1)[1],/TLS.*ui.cert_domain_renew/s)
assert.equal(errors.at(-1)[3],false)
assert.equal(domain.value,'new.example')
ctx.askConfirm=async()=>true

// A committed but unverified address must never be retried as a rejected certificate.
redirect=null
ctx.api=async()=>({...site(true,'new.example'),verificationPending:true})
await ctx.bindSite(form)
assert.equal(redirect,null)
assert.match(controls['#siteStatus'].innerHTML,/https:\/\/new.example:8443/)
assert.equal(state.site.verificationPending,true)
console.log('PASS unverified publication gives a link instead of a redirect')

const desktop=readFileSync(new URL('../web/desktop.js',import.meta.url),'utf8')
ctx.sessionEpoch=1
ctx.desktopApi=action=>{assert.equal(action,'status');return {device:{machine:'Demo',reconnect:true}}}
ctx.deskButton=(op,text)=>text
ctx.api=async(name,{provider,bot})=>{
 assert.equal(name,'members/state')
 if(provider==='dot')return {phase:'pairing',name:'Invitation'}
 if(bot==='lost')throw Error('offline')
 if(bot==='second')return {agent:bot,phase:'reconnect',name:'Green'}
 return {phase:'ready',agent:'first',name:'Blue',bots:[{id:'second'},{id:'lost'}]}
}
vm.runInContext(desktop.slice(desktop.indexOf('async function linkedMembers'),desktop.indexOf('function restrictedCard')),ctx)
const {found,incomplete}=await ctx.linkedMembers()
assert.equal(incomplete,true)
assert.deepEqual(Array.from(found,m=>m.name).sort(),['Blue','Codex · Demo','Green'])
assert.equal(found.filter(m=>m.reconnect).length,2)
const endpoint=state.site.origin
state.desktopHash='0'.repeat(64)
const pc=ctx.reconnectHelp('codex',{endpoint})
assert.ok(pc.includes('.\\cogniva-codex.exe --reconnect '+endpoint))
assert.match(pc,/download="cogniva-codex.exe"/)
assert.ok(ctx.reconnectHelp('dot',{endpoint:endpoint+'/mcp/runner'}).includes(endpoint+'/mcp/runner'))
for(const bad of ['https://other.example',endpoint+'?x=secret',endpoint+'; echo unexpected']){
 assert.doesNotMatch(ctx.reconnectHelp('codex',{endpoint:bad}),/--reconnect|secret|unexpected/)
}
delete state.desktopHash
assert.doesNotMatch(ctx.reconnectHelp('codex',{endpoint}),/--reconnect|download=/)
console.log('PASS partial reads, multi-bot lookup, pending invitations excluded, endpoint and connector checks')
