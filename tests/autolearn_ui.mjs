// Offline DOM doubles. Execute the shipped library module and its actual event handlers.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'
const read=name=>readFileSync(new URL('../web/'+name,import.meta.url),'utf8')
for(const [locale,innerWidth] of [['zh-CN',390],['en',1440]]){
 const labels=JSON.parse(read('locales/'+locale+'.json')).messages
 let enabled=false,changes=0
 const node=()=>({isConnected:true,setAttribute(){},removeAttribute(){}})
 const toggle=node(),recent=node(),list=node(),error=node()
 const body={querySelector:k=>({'[data-learning]':toggle,'[data-receipts] div':recent,'.aProcesses':list})[k]}
 const modal={setAttribute(){},addEventListener(){},showModal(){this.open=true},close(){this.open=false},
   querySelector:k=>k==='.aModalBody'?body:k==='.aError'?error:node()}
 const document={createElement:()=>modal,body:{append(){}}}
 const desk={querySelector:k=>k==='.aPager'?null:node()}
 const window={addEventListener(){}}
 const api=async(path,data)=>{
   switch(path){
    case 'knowledge/list':return {items:[]}
    case 'knowledge/settings':return {model:'m',ready:true,automatic:enabled,extraction:{name:'example',provider:'Fixture'}}
    case 'knowledge/jobs':return {jobs:{wiki:{runs:[],auto:true}},available:true}
    case 'knowledge/recent-learning':return {items:[{source:'<input>',state:'completed',kind:'document',role:'owner'}],memories:[]}
    case 'knowledge/automatic':changes++;enabled=data.enable==='1';return {}
    default:throw Error(path)
   }
 }
 vm.runInNewContext(read('library.js'),{paths:{},window,document,api,innerWidth,locale,view:'library',
   $:()=>desk,Portal:{profileBtn:()=>''},icon:()=>'',languagePacks:{[locale]:{messages:labels}},
   state:{},esc:s=>s.replaceAll('<','&lt;'),msg:k=>labels[k],setTimeout:()=>0,clearTimeout(){}})
 await window.Library.mount()
 await window.Library.jobs()
 assert.equal(error.textContent,undefined)
 assert.match(body.innerHTML,/role="switch"/)
 assert.ok(!body.innerHTML.includes('name="model"')&&!body.innerHTML.includes('learn_'))
 assert.ok(body.innerHTML.includes('example · Fixture')&&body.innerHTML.includes(labels['lib.learningTip']))
 assert.ok(recent.innerHTML.includes('&lt;input>'))
 assert.ok(list.outerHTML.includes('data-lib="auto"'))
 for(const checked of [true,false]){
   toggle.checked=checked
   await toggle.onchange()
   assert.equal(enabled,checked)
   assert.equal(error.textContent,undefined)
 }
 assert.equal(changes,2)
 // The real model link, edit, save and return journey is covered by nav_lab.py.
 assert.ok(body.innerHTML.includes('data-lib="models"'))
 console.log(locale,innerWidth,'switch, source escaping, schedule controls OK')
}
