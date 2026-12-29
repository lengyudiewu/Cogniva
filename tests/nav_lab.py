"""Run with Python 3, an isolated headless Chromium binary and a scratch directory."""
import ast
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import html as markup
import json
import mimetypes
import os
from pathlib import Path
import re
import subprocess
import sys
import time

web = Path(__file__).resolve().parents[1] / "web"
browser, scratch = map(Path, sys.argv[1:])
scratch = scratch.resolve()
scratch.mkdir(exist_ok=True)
packs = {p.stem: json.loads(p.read_text("utf8")) for p in (web/"locales").glob("*.json")}
module = ast.parse((web.parent/"studio.py").read_text("utf8"))
roles = next(ast.literal_eval(n.value) for n in module.body if isinstance(n, ast.Assign)
             and getattr(n.targets[0], "id", "") == "roles")
template = (web/"index.html").read_text("utf8")
scripts = re.findall(r'src="/(.*?\.js)"', template)
styles = re.findall(r'href="/(.*?\.css)"', template)
html = '<!doctype html><meta charset=utf-8><style>' + '\n'.join((web/f).read_text("utf8") for f in styles)
html += '</style><div id="root"></div><script>const languagePacks='+json.dumps(packs)+'</script>'
for f in scripts:
    if f != "locales.js":
        html += '<script src="/'+f+'"></script>'
html += """<script>window.onerror=(m,f,l)=>document.documentElement.dataset.error=m+' '+l</script><script>

;(()=>{
const fixture={step:'home',zone:'UTC',zones:[],assistant:{active:true,model:{id:'mock'},profile:{name:'mock'}}}
const messages=[],errors=[]
const roles=ROLES_FIXTURE
let selection='',automatic=false
let reportGate,reportReads=0
let release,answer='',context,modelFails=false,chatCount=0,receiptState='failed',taskQuery
const taskId='ccf5b880-6fd9-48bf-a57c-7468064a1555',doc='viking://resources/library/results.md'
const day='2026-12-20T09:00:00Z'
const taskRow=(id)=>({id,title:'Same task',number:'T-2',status:'done',at:day})
window.onerror=(message,file,line)=>errors.push(message+' '+file+':'+line)
window.onunhandledrejection=e=>errors.push(e.reason?.stack||String(e.reason))
view='settings'
const handleError=error;error=e=>{if(e.message!==msg('ui.target_missing')&&e.message!=='private-raw-failure')errors.push(e.stack);handleError(e)}
api=async (path,data={})=>{
 switch(path){
 case 'state':return fixture
 case 'codex/status':return {tasks:[]}
 case 'members/state':return {phase:'new'}
 case 'studio/status':return {live:{weixin:'connected'}}
 case 'studio/info':return {catalog:{},roles}
 case 'knowledge/vector':return {local:true,stage:'ready'}
 case 'knowledge/settings':return {ready:true,model:selection,modelId:selection,mode:selection?'fixed':'off',
  models:[{key:'existing',name:'Example',provider:'Fixture'}],automatic}
 case 'knowledge/jobs':return {jobs:{},available:true}
 case 'knowledge/recent-learning':return {items:[],memories:[]}
 case 'knowledge/automatic':automatic=data.enable==='1';return {}
 case 'studio/model':
  if(modelFails)throw Error('private-raw-failure')
  if(data.role!=='extract'||data.mode!=='fixed'||data.reuse!=='existing')throw Error('Unexpected model change')
  selection=data.reuse;return fixture
 case 'studio/chat-list':return {items:[{id:'c',title:'Chat',created:1}],folders:[]}
 case 'studio/chat-new':return {id:'c'}
 case 'studio/chat-read':return {messages:messages.slice()}
 case 'studio/chat-say':
  chatCount++;context=JSON.parse(data.page)
  if(!answer)await new Promise(resolve=>release=resolve)
  messages.push({question:data.value,answer})
  return {answer}
 case 'portal/tasks':
  taskQuery=data
  return {items:Array.from({length:10},(_,i)=>taskRow(i===7&&+data.page===2?taskId:'other-'+i)),more:+data.page===1,total:20}
 case 'portal/task':return {...taskRow(data.id),document:doc,body:'Private task text '.repeat(250),messages:[],children:[]}
 case 'plans/receipts':return {items:[{id:data.receipt==='removed'?'another':data.receipt,name:'Daily',instant:day,kind:'agent',state:receiptState}],total:1,page:1}
 case 'portal/home':return {people:['a','b'].map(id=>({id,name:'Sam',role:'dot',status:'busy'})),activity:[],missing:[],layout:{paused:true}}
 case 'plans/targets':return {members:[]}
 case 'plans/list':return {jobs:[{id:'j'+data.page,name:'Job',target:{kind:'agent'},state:'paused'}],page:+data.page,more:data.page==='1',total:11}
 case 'knowledge/list':return {items:[],total:0}
 case 'knowledge/read':
  if(reportGate&&data.uri===doc){reportReads++;await reportGate}
  return {uri:data.uri,kind:'report',role:'owner',time:100,title:'Result',content:'Document'}
 default:return {}
 }
}
const pause=()=>new Promise(resolve=>setTimeout(resolve,20))
const verify=(a,label)=>{if(!a)throw Error(label+' '+errors.join(' ')+' '+document.body.innerText.slice(-400))}
async function run(){
 await pause()
 verify(state,$('#error')?.textContent||'startup')
 const base=workFeatures
 let title='Alpha',enabled=true,nav=true
 workFeatures=()=>({...base(),...enabled?{extra:{name:title,nav,icon:'home',render:()=>'<h2 id="extra">OK</h2>'}}:{}})
 for(const label of ['Alpha','Beta','Moved','Disabled']){
  title=label;enabled=label!=='Disabled';nav=label!=='Moved'
  await workspace()
  verify(!!$('[data-act=extra]')===(enabled&&nav),'nav '+label)
  verify(pageActions().extra===(enabled?title:undefined),'actions '+label)
  $('[data-hub=search]').click();await pause()
  const hit=[...document.querySelectorAll('.hHit')].find(b=>b.textContent===title)
  verify(!!hit===enabled,'search '+label)
  if(label==='Beta'){
   const field=$('.hSearchInput input')
   field.value='Bet';field.dispatchEvent(new Event('input'));await new Promise(r=>setTimeout(r,300))
   verify($('.hHit')?.textContent==='Beta','filtered search')
   $('.hHit').click();await pause();verify($('#extra'),'filtered result');view='settings';continue
  }
  if(hit){hit.click();await pause();verify($('#extra'),'destination '+label);view='settings'}
 }
 for(const mode of ['rename','disable','move']){
  workFeatures=()=>{
   const features=base()
   if(mode==='disable')delete features.model
   else Object.assign(features.model,{name:'Model ABC',placement:mode==='move'?'office':'settings'})
   return features
  }
  await workspace()
  const entry=$('[data-x=edit][data-v=model]')
  verify(mode==='rename'?entry?.textContent==='Model ABC':!entry,'real model button '+mode)
  verify(mode==='disable'?!pageActions().model:pageActions().model==='Model ABC','model actions '+mode)
  $('[data-hub=search]').click();await pause()
  const hits=[...document.querySelectorAll('.hHit')].map(x=>x.textContent)
  verify(mode==='disable'?!hits.includes(msg('ui.extraction_model')):hits.includes('Model ABC'),'model search '+mode)
  $('dialog[open]').close();await pause()
  if(mode==='disable')verify(!await showPanel('model:extract')&&!$('#modelPanel'),'stale model link')
  if(mode==='move'){
   await showPanel('office')
   verify($('[data-x=edit][data-v=model]')?.textContent==='Model ABC','moved model button')
   await showPanel('library')
   $('[data-lib=compile]').click();await pause()
   $('[data-lib=models]').click();await pause()
   verify($('#modelPanel')&&document.activeElement.closest('[data-model-role]')?.dataset.modelRole==='extract','moved model from library')
   $('#studioSettingsDialog header [data-x=closeStudioSettings]').click();await pause()
   $('dialog[open]').close();await pause();view='settings'
  }
 }
 workFeatures=base
 await workspace()
 $('[data-x=float]').click();await pause()
 verify($('.bubble')&&!$('.suggest'),'empty')
 const bubble=$('.bubble')
 const send=async (text,question='?')=>{
  answer=text
  const input=$('.composer textarea');input.value=question;input.form.requestSubmit();await pause()
 }
 await send('[[navigate:team:b]]')
 verify(currentObject()?.id==='b'&&$('.navResult')&&current==='c'&&bubble===$('.bubble'),'same name')
 verify(context.actions.home&&context.view==='settings','context')
 $('[data-x=pageBack]').click();await pause()
 verify(view==='settings'&&current==='c','back')
 await send('')
 $('[data-act=schedule]').click();await pause()
 answer='[[navigate:team:a]]';release();await pause()
 verify(view==='schedule'&&$('.pageAction')&&bubble===$('.bubble'),'late')
 verify($('.navResult[data-state=stale]'),'late response shows a manual link')
 $('.pageAction[data-v="team:a"]').click();await pause()
 verify(currentObject()?.id==='a','manual')
 verify(await showPanel('schedule:j2')&&document.activeElement.dataset.v==='j2','pagination')
 verify(!await showPanel('schedule:removed')&&$('.navFailure'),'missing')
 verify(await showPanel('report:viking://resources/r.md')&&currentObject()?.type==='report'&&$('.aArticle').innerText.includes('Document'),'report')
 await send('[[navigate:report:viking://resources/library/original.md]]')
 await showPanel('office')
 $('[data-hub=tasks]').click();await pause()
 const filter=$('[data-hsel=filter]');filter.value='done';filter.dispatchEvent(new Event('change',{bubbles:true}));await pause()
 $('#hList [data-lib=page][data-val="2"]').click();await pause()
 const taskList=$('.hDialogBody');taskList.scrollTop=60
 const offset=taskList.scrollTop;verify(offset>0,'list can scroll')
 $('#hList [data-value="'+taskId+'"]').click();await pause()
 const detail=$('.hDialogBody[data-task]');detail.scrollTop=140
 verify(detail.dataset.task===taskId&&detail.scrollTop===140,'manual task detail')
 $('.hDialogTop .aBtn:not([data-hub])').click();await pause()
 verify($('.stepTopic')&&!$('dialog[open]'),'ask inside task')
 let finishRead
 reportGate=new Promise(resolve=>finishRead=resolve)
 await send('[[navigate:report:'+doc+']]','带我看看它的结果')
 const reportButton=$('.workStep:has([data-state=waiting]) .pageAction')
 verify(reportReads===1&&reportButton?.dataset.v==='report:'+doc,'report opening')
 reportButton.click();reportButton.click();await pause()
 finishRead();await pause();reportGate=null
 verify(reportReads===1&&reportButton.disabled,'pending report cannot be reopened')
 verify($('.workStep:has([data-state=opened]) .pageAction:enabled[data-v="report:'+doc+'"]'),'report enabled after opening')
 verify(context.previous?.id==='viking://resources/library/original.md'&&context.object?.id===taskId&&context.feedback?.state==='opened','previous report vs selected task')
 verify(!JSON.stringify(context).includes('Private task text')&&currentObject()?.id===doc&&current==='c','matching result, same session')
 $('[data-x=pageBack]').click();await pause()
 verify($('.hDialogBody')?.dataset.task===taskId&&$('.hDialogBody').scrollTop===140,'task restored')
 $('[data-hub=tasks-back]').click();await pause()
 verify(taskQuery.status==='done'&&taskQuery.page==='2'&&$('[data-hsel=filter]').value==='done'&&$('.hDialogBody').scrollTop===offset,'filter and page restored')
 $('dialog[open]').close();await pause()
 await send('[[navigate:schedule:receipt:run:2]]')
 verify(currentObject()?.id==='receipt:run:2'&&$('dialog[open] .calBlurb .red')&&JSON.parse(assistantPage().info).feedback.state==='failed','specific failed receipt')
 $('dialog[open]').close();await pause()
 receiptState='working'
 await send('[[navigate:schedule:receipt:run:3]]')
 verify(JSON.parse(assistantPage().info).feedback.state==='waiting','receipt pending')
 $('dialog[open]').close();await pause()
 receiptState='done'
 await send('[[navigate:schedule:receipt:run:4]]')
 verify(JSON.parse(assistantPage().info).feedback.state==='completed','receipt complete')
 $('dialog[open]').close();await pause()
 await send('[[navigate:schedule:receipt:removed]]')
 verify(!$('dialog[open]')&&JSON.parse(assistantPage().info).feedback.state==='unavailable','wrong receipt rejected')
 await showPanel('settings')
 const password=$('#pwdForm input')
 password.closest('details').open=true;password.value='sample-unused-draft'
 await send('[[navigate:team:b]]')
 verify(password.isConnected&&JSON.parse(assistantPage().info).feedback?.state==='stale'&&!JSON.stringify(context).includes(password.value),'protected existing edit')
 const latestLink=()=>[...document.querySelectorAll('.pageAction')].at(-1)
 latestLink().click();await pause()
 const closed=new Promise(r=>$('.confirmBox').addEventListener('close',r,{once:true}))
 $('.confirmBox [value=cancel]').click();await closed;await pause()
 verify(password.isConnected&&password.value==='sample-unused-draft'&&JSON.parse(assistantPage().info).feedback.state==='cancelled','cancelled safe')
 password.value=''
 latestLink().click();await pause()
 verify(currentObject()?.id==='b','retry after editing')
 verify(await showPanel('channels:weixin')&&$('#dot-weixin')&&bubble===$('.bubble'),'channel')
 await closeStudioSettings()
 fixture.assistant.channels={weixin:'Test'}
 await send('[[navigate:channels:weixin]]')
 verify($('#dot-weixin.good')&&JSON.parse(assistantPage().info).feedback?.state==='opened','existing channel only opened')
 await closeStudioSettings()
 delete fixture.assistant.channels
 verify(!await showPanel('channels:invalid'),'invalid')
 const realApi=api
 let deferred
 api=(path,data)=>path==='state'?new Promise(resolve=>deferred=resolve):realApi(path,data)
 const opening=showPanel('channels:feishu')
 await pause()
 await showPanel('schedule')
 deferred(fixture);api=realApi
 verify(!await opening&&view==='schedule'&&!$('.channelList'),'late channel response')
 verify(!automaticTarget('[[navigate:team:a]] [[navigate:team:b]]'),'ambiguous')
 verify(!automaticTarget('[[cogniva:home]]'),'consult')
 const choices=assistantReply('[[cogniva:team:a]] [[cogniva:team:b]]',77)
 verify(choices.includes('Agent · a')&&choices.includes('Agent · b'),'disambiguation')
 verify(!assistantReply('[[cogniva:__proto__]]',77).includes('pageAction'),'unknown')
 await showPanel('settings')
 await send('')
 const input=$('.composer textarea');input.value='draft';input.dispatchEvent(new Event('input',{bubbles:true}))
 answer='[[navigate:team:b]]';release();await pause()
 verify(view==='settings'&&$('.composer textarea').value==='draft','typing')
 await send('[[cogniva:team:b]]')
 verify(view==='settings'&&$('.pageAction'),'advice')
 $('[data-x=expand-chat]').click();await pause()
 verify(view==='chat'&&current==='c'&&!floating,'full chat')
 await send('[[navigate:team:b]]')
 verify(floating&&currentObject()?.id==='b'&&current==='c','from full')
 $('[data-x=pageBack]').click();await pause()
 verify(view==='chat'&&!floating&&current==='c','back full')
 await send('[[navigate:schedule:j2]]')
 verify(floating&&document.activeElement.dataset.v==='j2','from full schedule')
 await send('[[navigate:team:b]]')
 $('[data-x=pageBack]').click();await pause()
 verify(view==='schedule'&&$('[data-plan=about]').dataset.v==='j2','restore page 2')
 verify(assistantReply('[[cogniva:task:t1]]',0).includes(msg('hub.record')),'task record label')
 verify(await showPanel('task:t1')&&currentObject()?.id==='t1','task')
 $('dialog[open]').close();await pause()
 verify(!await showPanel('team:gone')&&!currentObject(),'removed')
 await showPanel('settings')
 verify(!$('.httpNotice'),'local workspace without site')
 fixture.cloudPairingAvailable=false
 await showPanel('team')
 verify($('[data-platform=dot] .httpsMember')&&$('[data-platform=grok] .httpsMember'),'local cloud cards unavailable')
 const localNotice=$('.roster .memberLimit')
 verify(!$('#cxBinding .httpsMember')&&localNotice?.textContent===msg('api.paperclip_url')&&!localNotice.querySelector('button'),'local cloud notice without a configure action')
 const loopback=JSON.parse(assistantPage().info)
 verify(loopback.descriptions.team===msg('api.paperclip_url')&&!loopback.actions['team:grok']&&!loopback.actions['team:dot'],'local cloud assistant targets hidden')
 verify(loopback.actions['team:codex']&&loopback.actions['team:hermes']&&!destination('team:dot:old').item,'local actions retained and stale cloud action blocked')
 fixture.cloudPairingAvailable=true
 await workspace()
 verify(!$('[data-platform=grok] .httpsMember')&&pageActions()['team:grok']&&pageActions()['team:dot'],'separate Paperclip HTTPS')
 delete fixture.cloudPairingAvailable
 await showPanel('settings')
 fixture.site={address:'192.0.2.1',domain:'',origin:'http://192.0.2.1:8080',httpPort:8080,httpsPort:8443,https:false}
 await workspace()
 verify(!$('.httpNotice'),'no banner outside HTTP home')
 await showPanel('home')
 const notice=$('.httpNotice')
 verify(notice?.innerText.includes('HTTP')&&notice.scrollWidth<=notice.clientWidth,'HTTP notice fits')
 verify(notice.getBoundingClientRect().left>=$('.mobile').getBoundingClientRect().right,'menu clear')
 const locked=JSON.parse(assistantPage().info)
 verify(locked.descriptions.server.includes('HTTPS')&&!locked.actions['team:grok']&&!locked.actions['team:dot']&&!locked.actions['team:codex']&&locked.actions['team:hermes'],'HTTP actions')
 verify(!locked.descriptions.server.includes('192.0.2.1')&&destination('team:b').item,'no address or office lock')
 await send('[[navigate:team:grok:b]]')
 verify(view==='home'&&!$('.pageAction[data-v="team:grok:b"]')&&!$('#cloudGuide'),'old member link blocked')
 notice.querySelector('[data-x=configureHttp]').click();await pause()
 verify(view==='server'&&$('#siteSettings')&&current==='c','configure from HTTP notice')
 verify(!$('.httpNotice')&&!$('#siteHttps').checked,'current HTTP choice without banner')
 await showPanel('home')
 $('.httpNotice [data-x=dismissHttp]').click();await pause()
 await showPanel('settings')
 verify(!$('.httpNotice')&&JSON.parse(assistantPage().info).descriptions.server,'HTTP guidance after dismissal')
 await showPanel('home')
 verify(!$('.httpNotice')&&localStorage.getItem('cogniva.dismissedHttpSite')===fixture.site.origin,'dismissal saved across navigation')
 fixture.site.origin='http://192.0.2.1:8081'
 await workspace()
 verify($('.httpNotice'),'different HTTP address not silenced')
 fixture.site.origin='http://192.0.2.1:8080'
 await workspace()
 verify(!$('.httpNotice'),'saved choice belongs to its address')
 await showPanel('settings')
 await send('[[navigate:server]]')
 verify(view==='server'&&$('#siteSettings')&&context.descriptions.server&&current==='c','assistant to access settings')
 $('[data-x=pageBack]').click();await pause()
 verify(view==='settings'&&current==='c','back from access settings')
 fixture.site={address:'192.0.2.1',domain:''}
 await workspace()
 verify(!$('.httpNotice')&&pageActions()['team:dot'],'legacy site unaffected')
 view='home'
 fixture.site.origin='http://192.0.2.1:8080'
 await workspace()
 verify($('.httpNotice')&&!destination('team:dot:old').item,'origin fallback')
 fixture.site.https=true;fixture.site.origin='https://192.0.2.1:8443'
 await workspace()
 verify(!$('.httpNotice')&&!JSON.parse(assistantPage().info).descriptions,'HTTPS restored')
 fixture.site.https=false;fixture.site.origin='http://192.0.2.1:8080'
 await workspace()
 verify($('.httpNotice'),'new HTTP period after HTTPS')
 delete fixture.site
 await showPanel('settings')
 const roleFocus=()=>document.activeElement.closest('[data-model-role]')?.dataset.modelRole
 const entries=pageActions()
 verify(entries['team:grok']===providers.grok.name && entries['team:dot']===providers.dot.name,'member discovery')
 verify(destination('team:grok:b').item&&destination('team:b').item&&!destination('model:unknown').item,'object and model targets')
 verify(assistantReply('Open [[cogniva:team:grok]] please.',0).includes('Open Grok Bot please.'),'inline action keeps its label')
 verify(entries.model===msg('ui.model_settings')&&entries.learning===msg('lib.learning'),'page names')
 const find=async name=>{
  $('[data-hub=search]').click();await pause()
  const field=$('.hSearchInput input')
  field.value=name;field.dispatchEvent(new Event('input'));await new Promise(r=>setTimeout(r,300))
  const hit=[...document.querySelectorAll('.hHit')].find(b=>b.textContent===name)
  verify(hit,'missing search '+name);hit.click();await pause()
 }
 await find(msg('ui.extraction_model'))
 verify(roleFocus()==='extract'&&$('#studioSettingsDialog #modelPanel')&&!$('#start'),'real model panel')
 const rows=[...document.querySelectorAll('[data-model-role]'),...$('#extraModelRoles').content.querySelectorAll('[data-model-role]')]
 verify(rows.length===roles.length+3,'all roles rendered')
 for(const row of rows){
  const key='model:'+row.dataset.modelRole
  verify(entries[key]===row.querySelector('b').textContent,'shared caption '+key)
  verify(await showPanel(key)&&roleFocus()===row.dataset.modelRole,'focus '+key)
 }
 $('.auxModels[open]')?.close();await pause()
 $('#studioSettingsDialog header [data-x=closeStudioSettings]').click();await pause()
 await find(msg('ui.role_vision'))
 verify(roleFocus()==='vision'&&$('#roles').closest('dialog').open,'auxiliary role search')
 $('.auxModels[open]')?.close();await pause()
 $('#studioSettingsDialog header [data-x=closeStudioSettings]').click();await pause()
 await find(msg('lib.learning'))
 verify($('dialog[open] [data-learning]').disabled,'learning needs model')
 $('dialog[open]').close();await pause()
 await showPanel('settings')
 const chatBubble=$('.bubble')
 await send('[[navigate:learning]]')
 verify(context.actions['model:extract']===msg('ui.extraction_model')&&context.actions.learning,'context targets')
 verify($('dialog[open] [data-learning]').disabled,'assistant to switch')
 $('[data-lib=models]').click();await pause()
 verify(roleFocus()==='extract','from learning to extraction')
 $('[data-model-role=extract] button').click();await pause()
 verify($('.roleModal[open]')&&floating&&current==='c','edit without losing chat')
 $('#extractChoice').value='existing';$('#extractChoice').dispatchEvent(new Event('change'))
 $('[data-x=saveExtract]').click();await pause()
 verify(selection==='existing'&&roleFocus()==='extract'&&currentObject()?.id==='extract','save and focus')
 verify($('#studioSettingsDialog[open]')&&$('dialog[open] [data-learning]'),'learning stays open beneath model settings')
 $('#studioSettingsDialog header [data-x=closeStudioSettings]').click();await pause()
 const toggle=$('dialog[open] [data-learning]')
 verify(toggle&&!toggle.disabled&&!toggle.checked&&document.activeElement===toggle,'resume learning after save')
 toggle.click();await pause();verify(automatic,'can continue')
 $('dialog[open]').close();await pause()
 verify(chatBubble===$('.bubble')&&current==='c','same bubble')
 $('[data-x=pageBack]').click();await pause()
 verify(view==='settings','return before learning')
 await send('[[navigate:model:extract]]')
 verify(roleFocus()==='extract','direct assistant model')
 const before=chatCount
 verify($('.workStep button svg')&&$('.workStep').getBoundingClientRect().width<=innerWidth,'action card fits')
 $('[data-x=guideNext]').click();await pause()
 verify(chatCount===before&&$('.composer textarea').value===msg('ui.guide_prompt'),'user must send')
 $('.composer textarea').value=''
 modelFails=true;selection=''
 $('[data-model-role=extract] button').click();await pause()
 $('#extractChoice').value='existing';$('#extractChoice').dispatchEvent(new Event('change'))
 $('[data-x=saveExtract]').click();await pause()
 verify($('.roleModal[open]')&&$('#extractChoice').value==='existing'&&JSON.parse(assistantPage().info).feedback.state==='failed','failed save retains input')
 modelFails=false
 $('[data-x=saveExtract]').click();await pause()
 verify(JSON.parse(assistantPage().info).feedback.state==='completed'&&chatCount===before,'real save, no auto prompt')
 await closeStudioSettings()
 await send('[[navigate:model:extract]]','下一步')
 verify(context.feedback?.state==='completed'&&context.feedback?.id==='extract'&&!JSON.stringify(context).includes('private-raw-failure'),'next turn has safe receipt')
 $('[data-x=guideStop]').click();await pause()
 verify(!JSON.parse(assistantPage().info).feedback&&chatCount===before+1,'guide stopped')
 $('[data-model-role=extract] button').click();await pause()
 $('[data-x=roleBack]').click();await pause()
 $('#studioSettingsDialog header [data-x=closeStudioSettings]').click();await pause()
 verify(view==='settings'&&chatBubble===$('.bubble')&&current==='c','return after editing')
 await send('[[navigate:model:workbench]]')
 verify(roleFocus()==='workbench','workbench model')
 $('[data-x=min]').click();await pause()
 $('#studioSettingsDialog header [data-x=closeStudioSettings]').click();await pause()
 verify(view==='settings'&&$('#desk')&&!floating,'manual collapse keeps source')
 $('[data-x=float]').click();await pause()
 verify(current==='c','reopen same workbench conversation')
 await send('')
 $('[data-x=min]').click();await pause()
 answer='[[navigate:team:b]]';release();await pause()
 verify(!floating&&view==='settings','collapsed while awaiting')
 $('[data-x=float]').click();await pause()
 verify(view==='settings'&&JSON.parse(assistantPage().info).feedback?.state==='stale','manual link after reopen')
 $('[data-x=new]').click();await pause()
 const fresh=JSON.parse(assistantPage().info)
 verify(!current&&!fresh.previous&&!fresh.feedback,'new session isolated')
 await showPanel('settings')
 fixture.assistant={active:false};await workspace()
 verify(!$('#float')&&!pageActions().channels&&pageActions().model,'disabled')
 verify(!await showPanel('channels:weixin'),'old channel')
 verify(!chatTabs().includes('to-workbench')&&!chatTabs().includes('to-hermes'),'disabled chat options')
 verify(!pageActions()['model:workbench']&&!pageActions()['model:main']&&pageActions()['model:extract'],'only knowledge roles')
 verify(!await showPanel('model:workbench'),'disabled old target')
 verify(await showPanel('model:search')&&roleFocus()==='search','knowledge')
 $('#studioSettingsDialog header [data-x=closeStudioSettings]').click();await pause()
 await showPanel('library')
 $('[data-lib=compile]').click();await pause()
 $('[data-lib=models]').click();await pause()
 verify(roleFocus()==='extract'&&!floating,'manual knowledge')
 $('#studioSettingsDialog header [data-x=closeStudioSettings]').click();await pause()
 verify(view==='library'&&$('dialog[open] [data-learning]')?.checked,'manual resume without assistant')
 $('dialog[open]').close();await pause()
 fixture.assistant={active:true,model:{id:'mock'},profile:{name:'mock'}}
 await workspace()
 verify($('#float')&&pageActions().channels,'reenabled')
 verify(!errors.length,'errors')
 verify(innerWidth===expectedWidth,'width '+innerWidth)
}
window.addEventListener('load',()=>run().then(()=>parent.postMessage('PASS','*')).catch(e=>parent.postMessage(e.stack,'*')))
})()
</script>"""
html = html.replace("ROLES_FIXTURE", json.dumps(roles))
assets = {p.name for p in web.iterdir() if p.suffix in (".svg", ".ico", ".webp", ".png")}


class Result(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        name = self.path.lstrip("/")
        if not name:
            payload, mime = self.server.page, "text/html"
        elif name in assets:
            payload = (web/name).read_bytes()
            mime = mimetypes.guess_type(name)[0]
        elif name in scripts + styles:
            payload = (web/name).read_bytes()
            mime = "text/javascript" if name.endswith(".js") else "text/css"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", mime+"; charset=utf-8")
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        self.server.result = self.rfile.read(min(int(self.headers["Content-Length"]), 5000)).decode()
        self.send_response(204)
        self.end_headers()

# Native dialog close events require real animation frames. Serve only the test
# document and bundled scripts on an ephemeral loopback port, without a backend.
for width, language in [(1366, "zh-CN"), (390, "en")]:
    frame = html.replace("view='settings'", "const expectedWidth="+str(width)+";locale='"+language+"';view='settings'", 1)
    outer = """<!doctype html><meta charset=utf-8><body><script>onmessage=e=>{
 if(e.source===document.querySelector('iframe').contentWindow)fetch('/result',{method:'POST',body:e.data})
}</script>"""
    with ThreadingHTTPServer(("127.0.0.1", 0), Result) as server:
        server.page = (outer+f'<iframe width="{width}" height="840" srcdoc="{markup.escape(frame)}"></iframe>').encode()
        server.timeout = 0.25
        server.result = None
        url = f"http://127.0.0.1:{server.server_port}/"
        args = [str(browser), "--headless", "--no-first-run", "--disable-background-networking",
                "--disable-sync", "--disable-extensions", "--disable-gpu", "--disable-crash-reporter",
                "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1", "--user-data-dir="+str(scratch/"profile"),
                "--window-size="+str(width)+",900", url]
        proc = subprocess.Popen(args, env=dict(os.environ, TEMP=str(scratch), TMP=str(scratch)),
                                cwd=scratch, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            end = time.monotonic()+30
            while server.result is None and proc.poll() is None and time.monotonic()<end:
                server.handle_request()
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=10)
        print(width, language, server.result or "No browser result")
        if server.result != "PASS":
            sys.exit(1)
