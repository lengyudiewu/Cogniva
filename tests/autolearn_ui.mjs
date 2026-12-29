// Offline DOM doubles. Execute the shipped library module and its actual event handlers.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'
const read=name=>readFileSync(new URL('../web/'+name,import.meta.url),'utf8')
// Run the actual guide implementation when testing a combined workbench.
const studio=read('studio.js')
const start=studio.indexOf('function guideFor('),end=studio.indexOf('function stepResult(',start)
const tracking=studio.includes('async function trackedAction(')
if(tracking)assert.ok(start>=0&&end>start)
if(process.argv.includes('--require-guide'))assert.ok(tracking,'Missing integrated workbench guide')
for(const [locale,innerWidth] of [['zh-CN',390],['en',1440]]){
 const labels=JSON.parse(read('locales/'+locale+'.json')).messages
 let lost=false,legacy=false,saveError=false,refreshError=false,delay=null
 let enabled=false,changes=0,mode="combined",failed=false
 const node=()=>({isConnected:true,querySelector(){return null},querySelectorAll(){return []},contains(){return false},focus(){},setAttribute(){},removeAttribute(){}})
 const toggle=node(),recent=node(),list=node(),error=node()
 const selector=node(),feedback=node()
 const body={querySelector:k=>({'#aDocumentSearch':selector,'[data-search-status]':feedback,'[data-learning]':toggle,'[data-receipts] div':recent,'.aProcesses':list})[k]}
 const modal={isConnected:true,setAttribute(){},addEventListener(){},showModal(){this.open=true},close(){this.open=false},
   querySelector:k=>k==='.aModalBody'?body:k==='.aError'?error:node()}
 const document={createElement:()=>modal,body:{append(){}}}
 const desk={querySelector:k=>k==='.aPager'?null:node()}
 const window={addEventListener(){}}
 const api=async(path,data)=>{
   switch(path){
    case 'knowledge/list':return {items:[]}
    case 'knowledge/document-search':
     if(failed)throw Error('denied')
     mode=data.mode
     return {documentSearch:mode}
    case 'knowledge/settings':return {legacy,documentSearch:mode,model:'m',ready:true,automatic:enabled,extraction:{name:'example',provider:'Fixture'}}
    case 'knowledge/jobs':if(refreshError)throw Error('reload failed');return {jobs:{wiki:{runs:[],auto:true}},available:true}
    case 'knowledge/recent-learning':return {items:[{source:'<input>',state:'completed',kind:'document',role:'owner',changes:[{role:'owner',change:'adds',title:'<experience>',uri:'sample'}]}],memories:[]}
    case 'knowledge/automatic':
     if(delay)await delay
     if(saveError)throw Error('synthetic private failure')
     changes++;legacy=false;enabled=data.enable==='1'
     if(lost)throw Object.assign(Error('lost reply'),{unconfirmed:true})
     return {automatic:enabled}
    default:throw Error(path)
   }
 }
 const guides=new Map()
 const context=vm.createContext({paths:{},window,document,api,innerWidth,locale,view:'library',
   guides,current:'A',floatId:'A',floating:true,persona:()=>'workbench',
   $:key=>key==='.history'?null:desk,Portal:{profileBtn:()=>''},icon:()=>'',languagePacks:{[locale]:{messages:labels}},
   state:{},esc:s=>s.replaceAll('<','&lt;'),msg:k=>labels[k],setTimeout:()=>0,clearTimeout(){}})
 if(tracking)vm.runInContext(studio.slice(start,end),context)
 vm.runInContext(read('library.js'),context)
 await window.Library.mount()
 await window.Library.jobs()
 assert.equal(error.textContent,undefined)
 assert.match(body.innerHTML,/role="switch"/)
 assert.ok(!body.innerHTML.includes('name="model"')&&!body.innerHTML.includes('learn_'))
 assert.ok(body.innerHTML.includes('example · Fixture')&&body.innerHTML.includes(labels['lib.learningTip']))
 assert.ok(recent.innerHTML.includes('&lt;input>'))
 assert.ok(recent.innerHTML.includes('&lt;experience>'))
 assert.ok(recent.innerHTML.includes(labels["lib.memory_adds"]))
 assert.ok(body.innerHTML.includes(labels["lib.search_literal"]))
 selector.value='literal'
 await selector.onchange()
 assert.equal(mode,'literal')
 assert.equal(feedback.textContent,labels['lib.changed'])
 assert.ok(list.outerHTML.includes('data-lib="auto"'))
 assert.ok(list.outerHTML.includes('data-pause="1"'))
 for(const checked of [true,false]){
   toggle.checked=checked
   await toggle.onchange()
   assert.equal(enabled,checked)
   assert.equal(error.textContent,undefined)
 }
 assert.equal(changes,2)
 lost=true
 for(const checked of [true,false]){
   toggle.checked=checked
   await toggle.onchange()
   assert.equal(enabled,checked)
   assert.equal(toggle.checked,checked)
   assert.equal(error.textContent,undefined)
 }
 assert.equal(changes,4)
 lost=false
 assert.ok(body.innerHTML.includes('value="literal" selected'))
 failed=true
 selector.value='combined'
 await selector.onchange()
 assert.equal(error.textContent,'denied')
 assert.equal(selector.value,'literal')
 failed=false
 selector.value='combined'
 await selector.onchange()
 assert.equal(mode,'combined')
 if(tracking){
   const topic=(type='learning',chat='A')=>{
    const guide={index:0,value:type,feedback:{type,state:'opened'}}
    guides.set(chat,guide)
    return guide
   }
   const state=(guide,expected)=>assert.deepEqual(JSON.parse(JSON.stringify(guide.feedback)),{type:'learning',state:expected})
   const set=checked=>{toggle.checked=checked;return toggle.onchange()}
   const migrate=async()=>{
    const b={...node(),dataset:{lib:'upgradeLearning'}}
    body.onclick({target:{closest:()=>b}})
    await new Promise(resolve=>setImmediate(resolve))
   }
   const target=topic()
   const pending=set(true)
   state(target,'waiting')
   await pending
   state(target,'completed')
   saveError=true
   await set(false)
   state(target,'failed')
   assert.equal(toggle.checked,true)
   assert.equal(error.textContent,'synthetic private failure')
   saveError=false
   refreshError=true
   await set(false)
   state(target,'completed')
   assert.ok(list.innerHTML.includes('reload failed'))
   assert.ok(list.innerHTML.includes('data-lib="reloadJobs"'))
   assert.equal(error.hidden,true)
   refreshError=false
   legacy=true
   await window.Library.jobs()
   assert.ok(body.innerHTML.includes('data-lib="upgradeLearning"'))
   const upgrade=topic()
   saveError=true
   await migrate()
   state(upgrade,'failed')
   assert.equal(legacy,true)
   saveError=false
   await migrate()
   state(upgrade,'completed')
   assert.equal(legacy,false)
   const model=topic('model'),initial=model.feedback
   await set(false)
   saveError=true
   await set(true)
   assert.equal(model.feedback,initial)
   saveError=false
   let release
   delay=new Promise(resolve=>{release=resolve})
   const original=topic()
   const late=set(true)
   state(original,'waiting')
   const next=topic()
   release()
   await late
   state(next,'opened')
   const other=topic('learning','B')
   delay=new Promise(resolve=>{release=resolve})
   const lateFailure=set(false)
   state(next,'waiting')
   context.current='B'
   saveError=true
   release()
   await lateFailure
   state(other,'opened')
   assert.equal(toggle.checked,true)
   console.log(locale,innerWidth,'real trackedAction: save, rollback, migration, unrelated topic, stale success and failure OK')
 }
 // The real model link, edit, save and return journey is covered by nav_lab.py.
 assert.ok(body.innerHTML.includes('data-lib="models"'))
 console.log(locale,innerWidth,'switch, source, native search, failed save rollback and schedule controls OK')
}
