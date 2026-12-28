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
 root,state,btoa,$:id=>controls[id],msg:k=>k,esc:s=>s,document:{createElement:()=>({})},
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
