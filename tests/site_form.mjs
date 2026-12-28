/** Offline form behavior with a minimal DOM, no browser or network. */
import {readFileSync} from 'node:fs'
import vm from 'node:vm'
import assert from 'node:assert/strict'

const src=readFileSync(new URL('../web/app.js',import.meta.url),'utf8')
const fields=src.slice(src.indexOf('const ipSite='),src.indexOf('function choose()'))
const controls={},events={},requests=[]
const root={addEventListener:(type,fn)=>events[type]=fn}
const state={site:{address:'1.1.1.1',domain:''}}
let continued=false
const ctx=vm.createContext({
 root,state,btoa,locale:'en',siteLanguagePrefix:'#cogniva-lang=',availableLanguages:['zh-CN','en'],localStorage:{getItem:()=>null},$:id=>controls[id],msg:k=>k,esc:s=>s,document:{createElement:()=>({})},
 choose:()=>continued=true,
 api:async(name,payload)=>{
  requests.push({name,payload})
  if(name==='site'&&payload.mode==='import'&&!payload.password)throw Object.assign(Error('password'),{code:'api.cert_password'})
  return {domain:payload.domain,address:'1.1.1.1'}
 }
})
vm.runInContext(fields,ctx)
assert.equal(ctx.certPanel(),'')
assert.equal(ctx.domainFields().match(/type="file" multiple/g)?.length,1)
assert.match(ctx.domainFields(),/id="certImport" hidden/)
const form={id:'siteSetup',isConnected:true,querySelectorAll:()=>[],querySelector:id=>controls[id]}
for(const id of ['domain','certMode','certOptions','certFiles','certPassword','certLocked','certImport','certList','siteStatus','zone']){
 controls['#'+id]={id,form,value:'',hidden:true,querySelector:()=>null,replaceChildren(){},append(){},focus(){}}
}
controls['#zone'].value='UTC'
controls['#certMode'].value='auto'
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
for(const name of ['first','second']){
 const file={name,size:3,arrayBuffer:async()=>Uint8Array.from([0,1,2]).buffer}
 const picker=controls['#certFiles']
 picker.files=[file]
 events.change({target:picker})
}
await ctx.bindSite(form)
assert.equal(controls['#certLocked'].hidden,false)
assert.equal(form.certFilesSelected.length,2)
assert.equal(continued,false)
controls['#certPassword'].value='fixture'
await ctx.bindSite(form)
assert.deepEqual(requests.map(x=>x.name),['zone','site','site','zone'])
assert.deepEqual(JSON.parse(requests[2].payload.files),['AAEC','AAEC'])
assert.equal(state.site.domain,'desk.example')
assert.ok(continued)
assert.match(ctx.certPanel(),/value="pem"/)
console.log('PASS IP continuation, domain options, additive file selection, password retry and default PEM export')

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

// Domain commit succeeded, then the timezone write failed. Do not re-import or
// request a new certificate when retrying, even after reopening setup.
const changes=[]
state.site={address:'1.1.1.1',domain:''}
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
assert.deepEqual(changes,['site','zone','zone','zone'])
console.log('PASS post-commit timezone retry and resume without a duplicate certificate operation')

ctx.location={hostname:'1.1.1.1',origin:'https://1.1.1.1'}
assert.match(ctx.sitePanel(),/href="https:\/\/desk\.example" target="_blank" rel="noopener noreferrer"/)
ctx.location={hostname:'desk.example',origin:'https://desk.example'}
assert.match(ctx.sitePanel(),/href="https:\/\/1\.1\.1\.1"/)
state.site.domain=''
ctx.location={hostname:'1.1.1.1',origin:'https://1.1.1.1'}
assert.doesNotMatch(ctx.sitePanel(),/href=|certExport/)
console.log('PASS alternate domain and IP links, no IP certificate export')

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
assert.deepEqual(opened(destination),['en',destination,undefined])
assert.deepEqual(opened(destination,'zh-CN'),['zh-CN',destination,'zh-CN'])
ctx.location.search='?other=ignored'
ctx.location.hash='#ignored'
ctx.localStorage.getItem=k=>k==='cogniva.language'?'zh-CN':'unrelated'
const href=ctx.siteLink('desk.example').match(/href="([^"]+)"/)[1]
assert.equal(href,destination+'#cogniva-lang=zh-CN')
assert.deepEqual(opened(href,'en'),['zh-CN',destination,'zh-CN'])
assert.deepEqual(opened(destination+'#cogniva-lang=en','zh-CN'),['en',destination,'en'])
for(const invalid of ['zh','zh-CN&x=1','en-US','__proto__']){
 assert.deepEqual(opened(destination+'#cogniva-lang='+invalid,'en'),['en',destination,'en'])
}
const pair=destination+'dot-connect/fixture?manual=1#cogniva-lang=zh-CN'
assert.deepEqual(opened(pair,'en'),['en',pair,'en'])
let redirect
ctx.location.replace=url=>redirect=url
controls['#certMode'].value='auto'
ctx.api=async()=>({address:'1.1.1.1',domain:'desk.example'})
await ctx.bindSite({...form,id:'siteSettings'})
assert.equal(redirect,href)
ctx.localStorage.getItem=()=> 'zh-CN&other=value'
assert.doesNotMatch(ctx.siteLink('desk.example'),/#|other=/)
console.log('PASS explicit language on alternate link and redirect, root cleanup, direct and unsupported language handling')
