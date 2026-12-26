'use strict'
const desktopApi=(op,data={})=>api('codex/'+op,data)
const deskButton=(op,text,kind='link',id='')=>`<button type="button" class="${kind}" data-desk="${op}" data-id="${esc(id)}">${text}</button>`
let waitingForPC=false,overviewData,deskTimer,latestDesk=0,selectedRoot='',selectedThread='',taskScope='all',pendingSend=false
let cxHistory=[],cxHistoryState='',historySeq=0,lastView='',pendingThread='',cxDevice=''
let labels={assigning:msg('ui.assigning'),queued:msg('ui.waiting_for_computer'),working:msg('ui.working_2'),stopping:msg('ui.stopping'),syncing:msg('ui.returning_result'),done:msg('ui.completed'),failed:msg('ui.incomplete'),stopped:msg('ui.stopped')}
translations.push(()=>{labels={assigning:msg('ui.assigning'),queued:msg('ui.waiting_for_computer'),working:msg('ui.working_2'),stopping:msg('ui.stopping'),syncing:msg('ui.returning_result'),done:msg('ui.completed'),failed:msg('ui.incomplete'),stopped:msg('ui.stopped')}})
const ongoing=t=>!['done','failed','stopped'].includes(t.state)
const shortPath=x=>x.split(/[\\/]/).filter(Boolean).pop()||x
const cxMark='<img class="cxMark" src="/codex.png" alt="">'
const cxTime=t=>new Date(t*1000).toLocaleString('zh-CN',{timeZone:state.zone,month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})
function connectPane(){return '<div class="localBox" id="cxBinding"></div>'}
function enrollment(){
 frame(`<p class="lead">${msg('ui.connect_members_now_or_add_them_later')}</p><div class="enrollGrid">${connectPane()}${memberGrid(false)}</div>
 <div class="row actions">${cfg().active?deskButton('channels',msg('ui.back')):("<button class=\"link\" data-act=\"back\">"+msg('ui.back')+"</button>")}${deskButton('verify',msg('ui.check_settings_2')+icon('arrow',16),'primary')}</div>`,msg('ui.connect_members'),5)
 return syncDesk()
}
const refreshMark='<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="M20 10a8 8 0 1 0-2 7M20 4v6h-6"/></svg>'
const refreshControl=()=>deskButton('refresh',refreshMark+msg('ui.check_again'),'softBtn')
const livePill=(status,kind='')=>`<span class="connPill ${kind}" role="status">${status}</span>`
function chatTabs(){
 const choices={hermes:[portrait(),cfg().profile?.name||msg('ui.personal')],workbench:[workPortrait(),cfg().workName||msg('ui.role_workbench')],codex:[cxMark,'Codex'],dot:[memberMark('dot'),'Dots'],grok:[memberMark('grok'),'Grok Bot']}
 const item=k=>choices[k][0]+'<span>'+esc(choices[k][1])+'</span>'
 return `<details class="agentMenu"><summary aria-label="${msg('ui.chat_with')}">${item(chatMode||'hermes')}${icon('expand',16)}</summary>
 <div>${Object.keys(choices).map(k=>`<button type="button" data-desk="to-${k}" aria-pressed="${chatMode===k}">${item(k)}${chatMode===k?icon('check',16):''}</button>`).join('')}</div></details>`
}
function teamPage(){
 taskScope='all'
 return `<div class="roster">
 <div class="head"><h1>Agent</h1>${refreshControl()}</div>
 <div class="rosterCards">
 <section class="memberBox"><div class="memberHead">${portrait()}<div><h2>${esc(cfg().profile?.name||'Hermes')}</h2><small>Hermes · ${msg('ui.server_assistant')}</small></div><div id="hrHealth">${active()?livePill(msg('ui.checking'),'pending'):livePill(msg('ui.disabled'))}</div></div>
 <div class="memberState"><small>${msg('ui.default_model')}</small><b>${esc(cfg().model?.id||msg('ui.not_configured_2'))}</b><small>${msg('ui.channels_2')}</small><b>${Object.keys(cfg().channels||{}).map(k=>esc(platforms[k]||k)).join('、')||msg('ui.not_connected')}</b></div>
 <div class="memberActions">${active()?act('edit',msg('ui.model_credentials'),'softBtn','model')+act('edit',msg('ui.manage_channels'),'softBtn','channels'):act('manage',icon('settings',16)+msg('ui.settings'),'softBtn')}${active()?deskButton('to-hermes',icon('chat',16)+msg('ui.chats'),'softBtn accent'):''}</div></section>
 <section class="memberBox">${connectPane()}</section>${memberGrid(true)}
 </div>
 <section class="recentWork"><div class="row"><h2>${msg('ui.activity_2')}</h2><select id="cxScope" aria-label="${msg('ui.filter_activity')}"><option value="all">${msg('ui.all_activity')}</option><option value="self">${msg('ui.autonomous_tasks')}</option><option value="team">${msg('ui.collaboration')}</option></select></div><div id="cxLogBody"><small>${msg('ui.syncing')}</small></div></section>
 </div>`
}
let healthAt=0
async function assistantHealth(){
 healthAt=Date.now()
 const node=$('#hrHealth')
 if(!node||!active())return
 try{
  const status=await studio('status')
  if(node.isConnected)node.innerHTML=status.online?livePill(msg('ui.connected'),'good'):livePill(msg('ui.offline'),'bad')
 }catch{if(node.isConnected)node.innerHTML=livePill(msg('ui.check_failed'),'bad')}
}
const readingHistory=Symbol('readingHistory')
const cxLoading=label=>`<div class="cxLoading" role="status"><i class="runningMark" aria-hidden="true"></i>${esc(label)}</div>`
function codexPage(){
 return `<div class="cxPage"><div class="cxWorkspace" id="cxBoard"><div class="cxRail">
 <div class="row"><h2>${msg('ui.chats')}</h2></div>${chatTabs()}
 <div id="cxBinding" hidden></div>
 <div id="cxPicker" hidden>
 ${deskButton('new',icon('compose',17)+msg('ui.new_chat'),'cxNew')}
 <label class="cxSearch">${icon('search',17)}<input id="cxSearch" type="search" placeholder="${msg('ui.search_projects_or_chats')}" aria-label="${msg('ui.search_projects_or_chats')}"></label>
 <div id="cxThreads"></div></div></div>
 <div id="cxOpening">${cxLoading(msg('ui.loading_chat_list'))}</div>
 <div id="cxChat" hidden><div class="cxTop"><button class="cxSwitch" type="button" data-desk="switch" aria-label="${msg('ui.projects_and_chats')}">${icon('collapse')}</button>${cxMark}<div><h2 id="cxTitle"></h2><small id="cxSubtitle"></small></div>
 <button class="toggle" data-desk="reload" aria-label="${msg('ui.refresh_chat')}" title="${msg('ui.refresh_chat')}">${refreshMark}</button></div>
 <div id="cxStream" role="log" aria-live="polite"></div>
 <div class="cxFoot"><div class="cxInput">
 <textarea autocomplete="off" id="cxPrompt" rows="2" maxlength="16000" aria-label="${msg('ui.send_to_codex')}" placeholder="${msg('ui.message_codex')}"></textarea>
 <div class="row cxToolbar"><div class="cxOptions">
 <select class="chatModel" id="cxModel" aria-label="Codex ${msg('ui.model')}"></select>
 <select id="cxEffort" aria-label="${msg('ui.reasoning_effort')}" title="${msg('ui.reasoning_effort')}"></select>
 <select id="cxSpeed" aria-label="${msg('ui.speed')}" title="${msg('ui.speed')}"></select></div>
 <div class="followControls"><select id="cxFollow" aria-label="${msg('ui.while_running')}" hidden><option value="queue">${msg('ui.queue')}</option><option value="steer">${msg('ui.steer')}</option></select><button class="softBtn" data-desk="follow" hidden>${msg('ui.send')}</button>
 <button type="button" id="cxSend" data-desk="send" aria-label="${msg('ui.send')}" title="${msg('ui.send')}">↑</button></div></div></div></div></div>
 <div id="cxBlank" hidden><div>${cxMark}<h2>${msg('ui.codex_is_not_connected')}</h2><p>${msg('ui.connect_your_computer_in_agent_to_see')}</p><button type="button" data-act="team" class="primary">${msg('ui.open_agent')}</button></div></div>
 </div></div>`
}
function cxModal(title,body,cls=''){
 $('#cxDialog')?.remove()
 const el=document.createElement('dialog');el.id='cxDialog';el.className=cls
 el.innerHTML=`<div class="row"><h2>${title}</h2><button type="button" data-desk="close" class="toggle" aria-label="${msg('ui.off')}">×</button></div>${body}`
 root.append(el)
 el.onclose=()=>el.remove()
 el.onclick=e=>{if(e.target===el){const r=el.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)el.close()}}
 el.showModal()
}
function renderBinding(s){
 const d=s.device,p=s.request,team=!!$('.roster')
 if((d?.online||p)&&$('#cxGuide'))$('#cxDialog')?.close()
 if($('#cxBoard')){
  $('#cxOpening')?.remove()
  $('#cxPicker').hidden=$('#cxChat').hidden=!d
  $('#cxBlank').hidden=!!d
  $('#cxBoard').classList.toggle('unpaired',!d)
  return
 }
 if(d||p)waitingForPC=false
 const stamp=d?(d.online?livePill(msg('ui.connected'),'good'):livePill(msg('ui.offline_2'),'bad')):p?livePill(msg('ui.pending'),'pending'):waitingForPC?livePill(msg('ui.waiting_for_computer_2'),'pending'):livePill(msg('ui.not_connected'))
 const control=d?deskButton('manage',msg('ui.manage'),'softBtn'):p?deskButton('approve',msg('ui.confirm'),'primary'):deskButton('guide',msg('ui.instructions'),'softBtn accent')
 const busy=cxCurrent()
 const info=team?`<div class="memberState"><small>${msg('ui.computer_2')}</small><b>${esc(d?.machine||p?.machine||msg('ui.disconnected'))}</b><small>${msg('ui.activity')}</small><b>${!d?msg('ui.pending_2'):!d.online?msg('ui.offline'):busy?msg('ui.in_progress'):d.threads.some(t=>t.status==='active')?msg('ui.working'):msg('ui.idle')}${d?' · '+d.projects.length+msg('ui.projects_2')+d.threads.length+msg('ui.chats_2'):''}</b></div>`:''
 const html=`<div class="memberHead">${cxMark}<div><h2>${msg('ui.local_codex')}</h2><small>${team?'Codex · Windows':esc(d?.machine||msg('ui.windows_computer'))}</small></div>${stamp}</div>
 ${info}${p&&!d?`<p>${esc(p.machine)} · ${msg('ui.id')} <b>${esc(p.code)}</b></p><p>${p.allProjects?msg('ui.connect_all_current_and_future_projects_for'):esc(p.projects.join('、'))}</p>`:''}
 <div class="memberActions">${!team?refreshControl():''}${control}${team&&d?deskButton('to-codex',icon('chat',16)+msg('ui.chats'),'softBtn accent'):''}</div>`
 const box=$('#cxBinding')
 if(box.dataset.last!==html){box.innerHTML=html;box.dataset.last=html}
}
const collapsedSections=new Set()
let openGroups=new Set(),groupInit=false,cxModels=new Map(),cxEfforts=new Map(),cxSpeeds=new Map(),cxDrafts=new Map()
const cxKey=()=>selectedThread||'new:'+selectedRoot
const cxRead=new Map()
function grouped(d){
 const groups=(d.groups||d.projects.map(path=>({path,name:shortPath(path)}))).map(g=>({...g,items:[]}))
 const recent={path:':recent',name:msg('ui.recent'),items:[]}
 const map=new Map(groups.map(g=>[g.path,g]))
 const job=cxCurrent()
 if(job?.thread&&!d.threads.some(t=>t.id===job.thread)){
  const owner=map.get(job.root)||recent
  owner.items.push({id:job.thread,name:job.prompt,updated:job.created,root:job.root,status:'active',group:owner.path})
  openGroups.add(owner.path)
 }
 const pinned={name:msg('ui.pinned'),path:':pinned',items:[]}
 for(const t of d.threads)if(!t.archived)(t.pinned?pinned:map.get(t.group)||recent).items.push(t)
 if(pinned.items.length)groups.unshift(pinned)
 if(d.allProjects||recent.items.length)groups.push(recent)
 return groups
}
function projectChoices(d){
 const groups=grouped(d)
 if(!selectedRoot)selectedRoot=d.allProjects?':recent':groups.find(g=>g.path!==':pinned')?.path||''
 if(!groupInit){openGroups.add(':recent');openGroups.add(':pinned');const first=groups.find(g=>g.path!==':pinned'&&g.items.length);if(first)openGroups.add(first.path);groupInit=true}
 const query=$('#cxSearch').value.trim().toLowerCase()
 const busy=cxCurrent()
 function threadRow(t){
  const active=t.status==='active'||busy?.thread===t.id
  const latest=overviewData.tasks.find(x=>x.kind==='send'&&x.thread===t.id&&x.state==='done')
  const mark=String(t.updated)+'/'+(latest?.id||'')
  if(t.id===selectedThread&&!cxHistoryState)cxRead.set(t.id,mark)
  const unread=!active&&(t.unread||latest&&latest.created+10>=+t.updated)&&cxRead.get(t.id)!==mark
  const badge=active?("<i class=\"runningMark\" aria-label=\""+msg('ui.running')+"\"></i>"):unread?("<i class=\"unreadMark\" aria-label=\""+msg('ui.unread_result')+"\"></i>"):`<small>${cxTime(+t.updated).split(' ')[0]}</small>`
  return `<button type="button" data-desk="thread" data-id="${esc(t.id)}" title="${esc(t.name)} · ${cxTime(+t.updated)}" aria-pressed="${selectedThread===t.id}"><span>${esc(t.name||msg('ui.untitled'))}</span>${badge}</button>`
 }
 const drawGroup=({path,name,items,section})=>{
  const searchName=(section?.name||'')+' '+name
  const visible=items.filter(t=>!query||(searchName+' '+t.root+' '+t.name+' '+t.id).toLowerCase().includes(query))
  if(query&&!visible.length&&!searchName.toLowerCase().includes(query))return ''
  const open=query||openGroups.has(path),recent=path===':recent',pinned=path===':pinned'
  return `<div class="projectGroup ${recent?'recentGroup':''}"><div class="projectLine">
  <button type="button" data-desk="folder" data-id="${esc(path)}" aria-expanded="${!!open}" title="${esc(recent||pinned?name:path)}">${icon('expand',13)}${icon(pinned?'pin':recent?'clock':'folder',17)}<span>${esc(name)}</span></button>
  ${pinned?'':`<button type="button" data-desk="project" data-id="${esc(path)}" aria-label="${esc(msg('ui.create_in',{name}))}" title="${msg('ui.new_chat_3')}">${icon('compose',16)}</button>`}</div>
  ${open?visible.map(threadRow).join('')||("<small class=\"noThreads\">"+msg('ui.no_chats_yet_2')+"</small>"):''}</div>`
 }
 const sections=new Map(),extra=[]
 for(const g of groups){
  if(g.path.startsWith(':')){extra.push(g);continue}
  const key=g.section?'custom:'+g.section.rank+':'+g.section.name:'projects'
  if(!sections.has(key))sections.set(key,{title:g.section?.name||msg('ui.projects_3'),rank:g.section?.rank??-1,items:[]})
  sections.get(key).items.push(g)
 }
 const nodes=[...sections.entries()].sort((a,b)=>a[1].rank-b[1].rank).map(([key,section])=>{
  const body=section.items.sort((a,b)=>(a.section?.pos||0)-(b.section?.pos||0)).map(drawGroup).join('')
  if(!body)return ''
  const open=!!query||!collapsedSections.has(key)
  return `<div class="cxSection"><button class="sectionHeader" data-desk="section" data-id="${esc(key)}" aria-expanded="${open}"><b>${esc(section.title)}</b>${icon('expand',14)}</button>${open?body:''}</div>`
 }).join('')
 const html=extra.filter(g=>g.path===':pinned').map(drawGroup).join('')+nodes+extra.filter(g=>g.path===':recent').map(drawGroup).join('')||("<small>"+msg('ui.no_projects_or_chats_found')+"</small>")
 const rail=$('#cxThreads')
 if(rail.dataset.last!==html){rail.innerHTML=html;rail.dataset.last=html}
}

function projectPicker(){
 const d=overviewData.device
 cxModal(msg('ui.new_chat_2'),`<label>${msg('ui.choose_project')}<select id="cxRoot">${d.allProjects?("<option value=\":recent\">"+msg('ui.no_project_recent')+"</option>"):''}${grouped(d).filter(g=>!g.path.startsWith(':')).map(g=>`<option value="${esc(g.path)}">${esc(g.name)} · ${esc(g.path)}</option>`).join('')}${d.allProjects?("<option value=\":custom\">"+msg('ui.choose_another_folder')+"</option>"):''}</select></label>
 <label id="cxCustom" hidden>${msg('ui.project_folder')}<input id="cxPath" placeholder="D:\\Projects\\Demo" autocomplete="off"></label>
 <div class="memberActions">${deskButton('close',msg('ui.cancel'),'softBtn')}${deskButton('start',msg('ui.start_chat'),'primary')}</div>`)

 $('#cxCustom').hidden=$('#cxRoot').value!==':custom'
}
let effortLabel={none:msg('ui.off'),minimal:msg('ui.minimal'),low:msg('ui.low'),medium:msg('ui.medium'),high:msg('ui.high'),xhigh:msg('ui.extra_high'),max:msg('ui.max'),ultra:msg('ui.ultra'),persistent:msg('ui.persistent')}
translations.push(()=>{effortLabel={none:msg('ui.off'),minimal:msg('ui.minimal'),low:msg('ui.low'),medium:msg('ui.medium'),high:msg('ui.high'),xhigh:msg('ui.extra_high'),max:msg('ui.max'),ultra:msg('ui.ultra'),persistent:msg('ui.persistent')}})
let tierLabel={standard:msg('ui.standard'),default:msg('ui.standard'),priority:msg('ui.fast'),fast:msg('ui.fast'),ultrafast:msg('ui.ultrafast')}
translations.push(()=>{tierLabel={standard:msg('ui.standard'),default:msg('ui.standard'),priority:msg('ui.fast'),fast:msg('ui.fast'),ultrafast:msg('ui.ultrafast')}})
const lastNativeSettings=new Map()
function modelChoices(d,t){
 const desktop=t?.desktop||t?.status==='active',key=cxKey()
 if(t){
  const signature=JSON.stringify([t.model,t.effort,t.speedPreference])
  const previous=lastNativeSettings.get(key)
  if((desktop&&!overviewData.tasks.some(job=>ongoing(job)&&job.kind==='send'&&job.thread===key))||(previous&&previous!==signature)){
   for(const store of [cxModels,cxEfforts,cxSpeeds])store.delete(key)
  }
  lastNativeSettings.set(key,signature)
 }
 function list(id,options,value,disabled){
  const el=$(id),html=options.map(([k,label])=>`<option value="${esc(k)}">${esc(label)}</option>`).join('')
  if(el.dataset.opts!==html){el.innerHTML=html;el.dataset.opts=html}
  el.disabled=disabled||!d.online
  el.value=value||''
  if(el.selectedIndex<0)el.selectedIndex=0
  return el.value
 }
 const rows=d.choices||[],fallback=t?.model||rows.find(x=>x.default)?.name
 const mode=desktop?(msg('ui.local_model')+(t.model?' · '+t.model:'')):selectedThread?(fallback||msg('ui.use_chat_model')):msg('ui.local_default')
 const model=list('#cxModel',[['',mode],...(desktop?[]:(d.models||[]).filter(m=>!selectedThread||m!==fallback).map(m=>[m,m]))],desktop?'':cxModels.get(key),desktop||!d.models?.length)
 $('#cxModel').title=desktop?msg('ui.desktop_controls_this_chat_messages_use_local'):msg('ui.select_codex_model')
 const caps=rows.find(m=>m.name===(model||fallback)),efforts=caps?.efforts||[],tiers=caps?.tiers||[]
 const base=(!model&&t?.effort)||caps?.reasoning
 $('#cxEffort').title=msg('ui.reasoning_effort')+(base?' · '+(effortLabel[base]||base):'')
 const effortOptions=efforts.map(v=>[v,effortLabel[v]||v])
 if(desktop){
  const speed=t.speedPreference
  list('#cxEffort',[['',t.effort?(effortLabel[t.effort]||t.effort):msg('ui.effort_unknown')]],'',true)
  list('#cxSpeed',[['',speed?msg('ui.preferred')+(tierLabel[speed]||speed):msg('ui.speed_unknown')]],'',true)
  $('#cxEffort').hidden=$('#cxSpeed').hidden=false
  $('#cxSpeed').title=msg('ui.local_model_preference_actual_turn_speed_unavailable')
  $('#cxEffort').title=msg('ui.last_recorded_effort')
  return
 }
 list('#cxEffort',[['',!model&&t&&t.effort?msg('ui.current')+(effortLabel[t.effort]||t.effort):msg('ui.default_effort')],...effortOptions],cxEfforts.get(key),desktop)
 list('#cxSpeed',[['',msg('ui.default_speed')],['default',msg('ui.standard')],...tiers.filter(v=>v!=='default').map(v=>[v,tierLabel[v]||v])],cxSpeeds.get(key),desktop)
 $('#cxEffort').hidden=!!desktop||!efforts.length
 $('#cxSpeed').hidden=!!desktop||!tiers.length
 $('#cxSpeed').title=$('#cxSpeed').value&&!['default',''].includes($('#cxSpeed').value)?msg('ui.fast_mode_increases_usage'):msg('ui.speed')
}
function sendOptions(){
 const value=id=>$(id).hidden||$(id).disabled?'':$(id).value
 return {model:value('#cxModel'),effort:value('#cxEffort'),speed:value('#cxSpeed')}
}
function cxCurrent(){return overviewData?.tasks.find(t=>ongoing(t)&&t.kind==='send')}
// Recognize only complete, structured automation envelopes. Everything remains escaped text.
function heartbeat(text){
 const raw=(text||'').trim()
 if(!raw.startsWith('<heartbeat>')||!raw.endsWith('</heartbeat>'))return null
 const field=key=>raw.match(new RegExp('<'+key+'>([\\s\\S]*?)</'+key+'>'))?.[1]?.trim()
 const id=field('automation_id')
 if(!id)return null
 const instructions=field('instructions'),message=field('message'),decision=field('decision')
 return instructions||message&&decision?{id,instructions,message,decision}:null
}
function showConversation(){
 const d=overviewData?.device
 if(!d||!$('#cxChat'))return
 if(pendingThread){
  const t=overviewData.tasks.find(t=>t.id===pendingThread)
  if(t?.thread){
   const key=cxKey()
   if(!selectedThread){
    for(const store of [cxModels,cxEfforts,cxSpeeds,cxDrafts])if(store.has(key)){store.set(t.thread,store.get(key));store.delete(key)}
   }
   selectedThread=t.thread;selectedRoot=t.root;openGroups.add(d.threads.find(x=>x.id===t.thread)?.group||':recent');pendingThread='';cxHistoryState=''}
 }
 projectChoices(d)
 const input=$('#cxPrompt')
 if(input.dataset.key!==cxKey()){
  input.dataset.key=cxKey()
  input.value=cxDrafts.get(cxKey())||''
 }
 const match=d.threads.find(t=>t.id===selectedThread)
 modelChoices(d,match)
 const custom=!selectedRoot
 $('#cxTitle').textContent=match?.name||(selectedThread?msg('ui.current_chat'):msg('ui.new_chat_2'))
 $('#cxSubtitle').textContent=custom?msg('ui.another_folder'):selectedRoot
 const busy=cxCurrent(),here=busy&&(busy.id===pendingThread||selectedThread&&busy.thread===selectedThread)
 const btn=$('#cxSend')
 const canFollow=!!(here&&busy.can_steer&&busy.state==='working')
 const follow=$('[data-desk=follow]')
 if(canFollow&&follow.dataset.turn!==busy.id){follow.dataset.turn=busy.id;$('#cxFollow').value='queue'}
 follow.hidden=$('#cxFollow').hidden=!canFollow
 follow.disabled=follow.dataset.sending==='1'||!d.online||!input.value.trim()||busy?.followups?.some(x=>x.kind===$('#cxFollow').value&&x.state==='pending')
 if(here)for(const el of document.querySelectorAll('.cxOptions select'))el.disabled=true
 paintDials($('.cxOptions'))
 input.placeholder=canFollow?($('#cxFollow').value==='steer'?msg('ui.steer_this_turn'):msg('ui.queue_a_message')):match?.desktop||match?.status==='active'?msg('ui.queue_on_desktop'):msg('ui.message_codex')

 btn.classList.toggle('stop',!!here)
 btn.dataset.desk=here?'stop':'send'
 btn.title=here?msg('ui.stop'):msg('ui.send');btn.setAttribute('aria-label',btn.title)
 btn.innerHTML=here?'<i></i>':'↑'
 const reading=cxHistoryState===readingHistory
 btn.disabled=pendingSend||!d.online||(here?busy.state==='stopping':!!busy||!input.value.trim()||reading)
 $('[data-desk=reload]').disabled=reading
 $('#cxSubtitle').textContent=(!d.online?msg('ui.computer_offline'):busy&&!here?msg('ui.another_chat_is_active'):'')+(selectedRoot===':recent'||match&&!match.group?msg('ui.recent_no_project'):!selectedRoot?msg('ui.choose_a_project'):selectedRoot)
 $('#cxSubtitle').title=selectedRoot===':recent'?'':selectedRoot
 const stream=$('#cxStream')
 if(reading){
  if(!stream.querySelector('.cxLoading'))stream.innerHTML=cxLoading(msg('ui.loading_chat'))
  lastView=''
  return
 }
 const bubble=(q,a,cls='')=>(q?`<div class="cxMine"><p>${esc(q)}</p></div>`:'')+(a?`<div class="cxReply ${cls}">${cxMark}<p>${esc(a)}</p></div>`:'')
 let html=cxHistory.map(m=>{
  const req=heartbeat(m.question),res=heartbeat(m.answer)
  if(req?.instructions||res?.message){
   const text=res?.message||m.answer
   const body=req?.instructions||m.question
   const at=res?.decision==='DONT_NOTIFY'?msg('ui.background_check'):msg('ui.automation')
   return `<div class="autoTurn"><details><summary>${icon('clock',14)}${at} · ${esc(req?.id||res.id)} ${icon('expand',14)}</summary><p>${esc(body)}</p></details>${text?`<p>${esc(text)}</p>`:''}</div>`
  }
  const job=overviewData.tasks.find(x=>x.thread===selectedThread&&x.turn&&x.turn===m.turn)
  const additions=(job?.followups||[]).filter(x=>!m.question.includes(x.prompt)).map(x=>bubble((x.state==='accepted'?msg('ui.steered'):msg('ui.not_delivered'))+' · '+x.prompt,'')).join('')
  return bubble(m.question,'')+additions+bubble('',m.answer)
 }).join('')
 const tasks=overviewData.tasks.filter(t=>t.kind==='send'&&((selectedThread&&t.thread===selectedThread)||t.id===pendingThread))
 for(const t of tasks.reverse()){
  if(t.turn&&cxHistory.some(m=>m.turn===t.turn&&m.answer))continue
  const text=t.state==='failed'?msg('ui.incomplete_2')+t.answer:t.answer||labels[t.state]+'…'
  html+=bubble(t.prompt,'')
  for(const item of t.followups||[]){
   const label=item.state==='missed'?msg('ui.not_delivered'):item.kind==='queue'?msg('ui.queued'):item.state==='accepted'?msg('ui.steered'):msg('ui.steering')
   html+=bubble(label+' · '+item.prompt,'')
  }
  html+=bubble('',text,t.state==='failed'?'bad':ongoing(t)?'pending':'')
 }
 if(cxHistoryState)html+=`<div class="cxReadError" role="alert"><span>${esc(cxHistoryState)}</span>${deskButton('reload',refreshMark+msg('ui.refresh_chat'),'softBtn')}</div>`
 if(!html)html=`<div class="cxWelcome">${cxMark}<h2>${selectedThread?msg('ui.continue_with_codex'):msg('ui.what_should_codex_do')}</h2><small>${custom?msg('ui.enter_the_project_path'):selectedRoot===':recent'?msg('ui.recent'):esc(shortPath(selectedRoot))}</small></div>`
 if(html!==lastView||!stream.childElementCount){
  const atEnd=stream.scrollHeight-stream.clientHeight-stream.scrollTop<90
  stream.innerHTML=html;lastView=html
  if(atEnd||!stream.dataset.thread||stream.dataset.thread!==selectedThread)stream.scrollTop=stream.scrollHeight
  stream.dataset.thread=selectedThread
 }
}
const providers={grok:{name:'Grok Bot',host:'Grok',glyph:'G'},dot:{name:'Dots',host:'ChatGPT',glyph:'D'}}
let memberPhase={verify:msg('ui.grok_verify'),rejected:msg('ui.grok_rejected'),recovery:msg('ui.grok_recovery'),expired:msg('ui.dot_expired'),local:msg('ui.not_connected'),new:msg('ui.not_connected'),disabled:msg('ui.disabled'),pairing:msg('ui.pairing'),approval:msg('ui.pending_approval'),subscribe:msg('ui.pending_subscription'),routine:msg('ui.set_up_wake_up'),checking:msg('ui.checking'),ready:msg('ui.connected'),error:msg('ui.check_failed')}
translations.push(()=>{memberPhase={verify:msg('ui.grok_verify'),rejected:msg('ui.grok_rejected'),recovery:msg('ui.grok_recovery'),expired:msg('ui.dot_expired'),local:msg('ui.not_connected'),new:msg('ui.not_connected'),disabled:msg('ui.disabled'),pairing:msg('ui.pairing'),approval:msg('ui.pending_approval'),subscribe:msg('ui.pending_subscription'),routine:msg('ui.set_up_wake_up'),checking:msg('ui.checking'),ready:msg('ui.connected'),error:msg('ui.check_failed')}})
let grokAgent=''
const cloudApi=(op,provider,data={})=>api('members/'+op,{provider,...(provider==='grok'?{bot:grokAgent}:{}),...data})
function botPicker(s){
 if(!(s.bots?.length>1))return ''
 return `<select class="botPicker" aria-label="${msg('ui.bot_name')}">${s.bots.map(b=>`<option value="${esc(b.id)}" ${b.id===s.agent?'selected':''}>${esc(b.name)}</option>`).join('')}</select>`
}
root.addEventListener('change',e=>{
 if(!e.target.matches('.botPicker'))return
 grokAgent=e.target.value
 if($('#dotBoard'))workspace()
 else detect('grok')
})
function memberGrid(full){
 return Object.keys(providers).map(k=>`<section data-platform="${k}" class="${full?'memberBox':'localBox'}">${cloudCard(k,{phase:'checking'},full)}</section>`).join('')
}
function cloudPill(phase){
 return livePill(memberPhase[phase]||msg('ui.pending'),phase==='ready'?'good':['error','expired','rejected','recovery'].includes(phase)?'bad':['local','new','disabled'].includes(phase)?'':'pending')
}
function cloudCard(k,s,full){
 const p=providers[k],ready=s.phase==='ready'
 return `<div class="memberHead">${memberMark(k)}<div><h2>${p.name}</h2><small>${esc(s.name||p.host)+(s.shared?' · '+msg('guide.unified'):'')}</small></div>${cloudPill(s.phase)}</div>
 ${full?`<div class="memberState"><small>${msg('ui.environment')}</small><b>${p.host} ${msg('ui.cloud')}</b><small>${msg('ui.activity')}</small><b>${ready?s.busy?msg('ui.working'):msg('ui.idle'):msg('ui.pending_2')}</b></div>`:''}
 ${botPicker(s)}
 <div class="memberActions">${k==='grok'&&s.agent&&ready?deskButton('add-bot',icon('compose',15)+msg('ui.grok_add'),'softBtn',k):''}${deskButton('probe',refreshMark+msg('ui.check_again'),'softBtn',k)}${deskButton('cloud',ready?msg('ui.connection_details'):msg('ui.instructions'),ready&&full?'softBtn':'softBtn accent',k)}${full&&ready?deskButton('to-'+k,icon('chat',16)+msg('ui.chats'),'softBtn accent'):''}</div>`
}
async function detect(k){
 const node=document.querySelector('[data-platform="'+k+'"]')
 let data
 const bot=grokAgent
 try{data=await cloudApi('state',k)}catch{data={phase:'error'}}
 if(k==='grok'&&bot!==grokAgent)return data
 if(k==='grok'&&data.agent)grokAgent=data.agent
 if(node?.isConnected){
  const html=cloudCard(k,data,!!node.closest('.roster'))
  if(node.dataset.last!==html){node.innerHTML=html;node.dataset.last=html}
 }
 return data
}
let cloudInfo=[],cloudAt=0
async function loadMembers(){
 cloudAt=Date.now()
 await Promise.all(Object.keys(providers).map(detect))
 const host=$('#cxLogBody')
 if(!host)return
 try{const r=await cloudApi('activity','');if(host.isConnected){cloudInfo=r.rows;showActivity()}}
 catch{host.innerHTML=("<small>"+msg('ui.cannot_sync_collaboration')+"</small>")}
}
function issueStates(){return {todo:msg('ui.pending_3'),backlog:msg('ui.planned'),in_progress:msg('ui.active'),in_review:msg('ui.in_review'),done:msg('ui.completed'),cancelled:msg('ui.cancelled'),blocked:msg('ui.blocked')}}
function showActivity(){
 const rows=cloudInfo.filter(r=>taskScope==='all'||(taskScope==='team')===!!r.target)
 const states=issueStates()
 $('#cxLogBody').innerHTML=rows.map(r=>{
  const parent=cloudInfo.find(x=>x.id===r.parent)
  return `<article class="activity"><div><small>${esc(r.source)}${r.target?' → '+esc(r.target):msg('ui.autonomous_tasks_2')}${parent?msg('ui.from')+esc(parent.number):''}</small><b>${esc(r.title)}</b></div><span>${esc(states[r.status]||r.status)}</span></article>`
 }).join('')||("<small>"+msg('ui.no'))+(taskScope==='all'?msg('ui.autonomous_tasks_or_collaboration'):taskScope==='team'?msg('ui.collaboration'):msg('ui.autonomous_tasks'))+'</small>'
}
async function cloudModal(k,action='state'){
 const p=providers[k]
 const input=action==='routine'?{revision:$('#hookURL').dataset.revision,url:$('#hookURL').value.trim(),key:$('#hookKey').value.trim()}:action==='invite'?{route:$('#botRoute')?.value||'named',add:$('#botName')?.dataset.add||'',name:$('#botName')?.value.trim()||p.name}:{}
 if(k==='grok'&&['routine','verify'].includes(action)){
  input.bot=$('#cloudGuide').dataset.bot;input.binding=$('#cloudGuide').dataset.binding
 }
 if(action==='routine'&&(!input.url||!input.key))throw Error(msg('ui.enter_a_webhook_url_and_key'))
 if(action==='invite'&&$('#botName')?.required&&!$('#botName').value.trim())throw Error(msg('guide.name'))
 let s=action==='add-bot'?{phase:'new'}:['state','edit-bot'].includes(action)?await detect(k):await cloudApi(action,k,input)
 if(action==='routine'&&s.phase==='verify')s=await cloudApi('verify',k,{bot:input.bot,binding:input.binding})
 if(k==='dot'&&action==='state'&&s.phase==='new')s=await cloudApi('invite',k,{})
 if(s.phase==='pairing'&&s.hasGuide)s=await cloudApi('guide',k,{bot:s.agent})
 if(k==='grok'&&s.agent)grokAgent=s.agent
 const button=(op,label)=>deskButton(op,label,'primary',k)
 let body='',next=''
 if(s.phase==='local'){
  body=`<p>${p.name} ${msg('ui.runs_in_the')} ${p.host} ${msg('ui.cloud_and_cannot_reach_localhost')}</p><small>${msg('ui.configure_a_paperclip_https_url_then_generate')}${k==='dot'?' Dot':' Bot'} ${msg('ui.target_chat')}</small>`
 }else if(s.code){
  const prompt=msg('guide.'+k,{url:s.endpoint})
  body=`<p>${msg('ui.send_instructions_to')} ${p.name}</p><textarea aria-label="${msg('ui.instructions')}" readonly rows="4">${esc(prompt)}</textarea>
  <p>${msg('guide.same_browser')}</p><details><summary>${msg('guide.manual_pair')}</summary><p>${msg('guide.pair',{host:esc(new URL(s.endpoint).host)})}</p>
  <div class="codeRow"><code>${esc(s.code)}</code>${deskButton('copy-code',msg('guide.code'),'softBtn',k)}</div>
  <small>${msg('ui.expires')} ${esc(new Date(s.expires).toLocaleString(locale,{timeZone:state.zone}))}</small>
  <small>${msg('guide.reconnect')}</small></details>`
  next=button('cloud-copy',msg('ui.copy_instructions'))
 }else if(['new','pairing','disabled'].includes(s.phase)){
  body=`<p>${msg('ui.create_a_one_time_paperclip_invitation_for')}${p.host} ${msg('ui.destination_chat')}</p>`
  if(k==='grok'&&s.phase!=='pairing'){
   const adding=action==='add-bot'
   body+=`<label>${msg('guide.routing_label')}<select id="botRoute"><option value="shared">${msg('guide.unified')}</option><option value="named" ${adding?'selected':''}>${msg('guide.named')}</option></select></label>
   <small>${msg('guide.routing')}</small><label id="botLabel" ${adding?'':'hidden'}>${msg('ui.bot_name')}<input autocomplete="off" id="botName" data-add="${adding?'1':''}" maxlength="100" ${adding?'required':''} placeholder="${msg('guide.name')}"></label>`
  }
  if(s.phase==='pairing')body+=("<small>"+msg('ui.a_new_code_invalidates_the_old_one')+"</small>")
  next=button('invite',s.phase==='pairing'?msg('ui.regenerate'):msg('ui.generate_instructions'))
 }else if(k==='dot'&&['expired','subscribe'].includes(s.phase)){
  body='<p>'+msg('ui.dot_subscribe')+'</p><textarea readonly rows="4" aria-label="'+msg('ui.instructions')+'">'+esc(msg('ui.dot_renew'))+'</textarea>'
  next=button('cloud-copy',msg('ui.copy_instructions'))+(s.subscribed?deskButton('event-test',msg('ui.test_wake_up'),'softBtn',k):'')
 }else if(k==='grok'&&(s.phase==='routine'||action==='edit-bot')){
  body=`<p>${msg('ui.create_a_webhook_only_grok_bot_routine')}</p><label>${msg('ui.webhook_url')}<input id="hookURL" type="url" autocomplete="off" data-revision="${s.revision||0}"></label><label>${msg('ui.webhook_key')}<input id="hookKey" ${secretAttrs}></label>`
  next=button('routine',msg('ui.save_routine'))
 }else if(k==='grok'&&['verify','rejected'].includes(s.phase)){
  body='<p>'+msg(s.phase==='verify'?'ui.grok_verify_help':'ui.grok_rejected_help')+'</p>'
  next=deskButton('edit-bot',msg('ui.grok_edit'),'softBtn',k)+button('verify-bot',msg('ui.test_wake_up'))
 }else if(k==='grok'&&s.phase==='recovery'){
  body='<p>'+msg('api.grok_recovery')+'</p>'
 }else{
  body=`<p>${esc(({ready:msg('ui.connected_to_paperclip'),checking:msg('ui.checking_wake_up_status'),subscribe:msg('ui.subscribe_to_paperclip_events_in_dot_then'),approval:msg('ui.approve_the_member_in_paperclip_first')})[s.phase]||msg('ui.check_paperclip_authorization_and_retry'))}</p>`
 }
 if(s.phase==='ready'&&action!=='edit-bot'){
  if(k==='grok')next=deskButton('edit-bot',msg('ui.grok_edit'),'softBtn',k)
  if(view==='team'||$('#dotBoard'))next+=button('to-'+k,msg('ui.open_chat'))
 }
 cxModal(msg('ui.connect_2')+esc(s.name||p.name),`<div id="cloudGuide" data-bot="${esc(s.agent)}" data-binding="${esc(s.binding)}">${cloudPill(s.phase)}${body}<div role="alert" class="bad" id="cloudError"></div><div class="memberActions">${deskButton('cloud',refreshMark+msg('ui.check_again'),'softBtn',k)}${next}</div>${s.binding?deskButton('remove-cloud',msg('ui.disconnect_2'),'softBtn resetRole',k):''}</div>`)
 if($('#botRoute'))$('#botRoute').onchange=e=>{
  const named=e.target.value==='named'||$('#botName').dataset.add==='1'
  $('#botLabel').hidden=!named;$('#botName').required=named
  if(!named)$('#botName').value=''
 }
 if(action!=='state')detect(k)
 const panel=$('#cloudGuide')
 if(s.code||['subscribe','checking','approval'].includes(s.phase)){
  const poll=async()=>{
   if(!panel.isConnected||!panel.closest('dialog')?.open)return
   const status=await detect(k)
   if(!panel.isConnected||!panel.closest('dialog')?.open)return
   if(status.phase!=='error'&&(status.phase!==s.phase||!!status.subscribed!==!!s.subscribed||s.code&&!status.hasGuide)){
    try{await cloudModal(k)}catch(ex){if(panel.isConnected)panel.querySelector('#cloudError').textContent=ex.message}return
   }
   setTimeout(poll,4000)
  }
  setTimeout(poll,4000)
 }
}

async function syncDesk(){
 clearTimeout(deskTimer)
 const binding=$('#cxBinding')
 if(!binding)return
 if(!$('#cxBoard')&&(!binding.innerHTML||Date.now()-cloudAt>15000))loadMembers()
 if(view==='team'&&(!binding.innerHTML||Date.now()-healthAt>30000))assistantHealth()
 const seq=++latestDesk
 try{
  const data=await desktopApi('status')
  if(seq!==latestDesk||!binding.isConnected)return
  if(cxDevice!==data.device?.code){
   groupInit=false;collapsedSections.clear();openGroups.clear();cxModels.clear();cxEfforts.clear();cxSpeeds.clear();cxDrafts.clear();lastNativeSettings.clear()
   cxDevice=data.device?.code;selectedRoot=selectedThread=pendingThread=cxHistoryState='';cxHistory=[];historySeq++
  }
  overviewData=data;renderBinding(data);showConversation()
 }catch(e){
  if(seq!==latestDesk||!binding.isConnected)return
  const opening=$('#cxOpening')
  if(!opening)throw e
  opening.innerHTML=`<div class="cxReadError" role="alert"><span>${esc(e.message)}</span>${deskButton('retry-list',refreshMark+msg('ui.check_again'),'softBtn')}</div>`
 }finally{
  if(seq===latestDesk&&binding.isConnected)deskTimer=setTimeout(()=>syncDesk().catch(error),cxCurrent()?1200:3200)
 }
}
// The desktop accepts one job at a time. Finish polling it before requesting the latest selection.
let historyRead=Promise.resolve()
async function readHistory(root,thread){
 const job=await desktopApi('history',{root,thread})
 for(let i=0;i<70;i++){
  await new Promise(r=>setTimeout(r,800))
  const row=await desktopApi('history-result',{id:job.id})
  if(row.state==='done')return JSON.parse(row.answer)
  if(!ongoing(row))throw Error(row.answer||msg('ui.action_failed_try_again'))
 }
 throw Error(msg('ui.timed_out_refresh_to_try_again'))
}
async function selectConversation(tid='',request=true){
 historySeq++
 const n=historySeq
 selectedThread=tid;pendingThread='';cxHistory=[];cxHistoryState=''
 $('#cxBoard').classList.remove('choose')
 $('#cxPrompt').value=cxDrafts.get(cxKey())||''
 if(!tid||!request||cxCurrent()||!overviewData.device?.online){showConversation();return}
 cxHistoryState=readingHistory;showConversation()
 try{
  await historyRead
  if(n!==historySeq)return
  const requestHistory=readHistory(selectedRoot,tid)
  historyRead=requestHistory.catch(()=>{})
  const messages=await requestHistory
  if(n===historySeq){cxHistory=messages;cxHistoryState=''}
 }catch(e){if(n===historySeq)cxHistoryState=e.message}
 finally{if(n===historySeq)showConversation()}
}
function localCommand(base,hash,auto=false){
 if(!/^(?:https:\/\/[a-z0-9.-]+|http:\/\/(?:127\.0\.0\.1|localhost))(?::\d+)?$/i.test(base)||!/^[a-f0-9]{64}$/i.test(hash))throw Error(msg('api.host'))
 return `& { $ErrorActionPreference='Stop'; if (!(Get-Command codex.exe -ErrorAction SilentlyContinue)) {throw 'Codex not found'}; $p=Join-Path $env:LOCALAPPDATA 'Cogniva\\${new URL(base).host.replace(':','_')}\\${hash.slice(0,12)}'; New-Item -ItemType Directory -Force -Path $p | Out-Null; $f=Join-Path $p cogniva-codex.exe; if (!(Test-Path -LiteralPath $f)) {Write-Host 'Downloading Cogniva...'; $tmp=Join-Path $p ([guid]::NewGuid().ToString()+'.tmp'); Invoke-WebRequest -UseBasicParsing -Uri '${base}/cogniva-codex.exe' -OutFile $tmp; if ((Get-FileHash -LiteralPath $tmp).Hash -ne '${hash}') {throw 'SHA-256 mismatch'}; Move-Item -LiteralPath $tmp -Destination $f}; if ((Get-FileHash -LiteralPath $f).Hash -ne '${hash}') {throw 'SHA-256 mismatch'}; $child=Start-Process -FilePath $f -WorkingDirectory $p -ArgumentList @('--connect','${base}','--all-projects') -WindowStyle Minimized -PassThru; Start-Sleep -Seconds 2; if ($child.HasExited) {throw 'Check Codex sign-in or existing connection'}; ${auto?`$shortcut=Join-Path ([Environment]::GetFolderPath('Startup')) 'Cogniva-${new URL(base).host.replace(':','_')}.lnk'; $link=(New-Object -ComObject WScript.Shell).CreateShortcut($shortcut); $link.TargetPath=$f; $link.WorkingDirectory=$p; $link.WindowStyle=7; $link.Description='Cogniva Codex · ${base}'; $link.Save(); `:''}Write-Host '${msg('guide.confirm_pc')}' }`
}
function guide(){
 if(!state.desktopHash)throw Error(msg('ui.codex_connector_missing_check_installation'))
 const base=location.origin
 const command=msg('guide.windows',{base,hash:state.desktopHash})
 cxModal(msg('ui.connect_local_codex'),`<div id="cxGuide"><div id="guideState">${waitingForPC?livePill(msg('ui.waiting_for_computer_2'),"pending"):livePill(msg('ui.not_connected'))}</div><p>${msg('guide.ps')}</p>
 <label class="loginReconnect"><input type="checkbox" id="loginReconnect">${msg('guide.login_start')}</label>
 <textarea id="cxCommand" readonly rows="3" aria-label="PowerShell">${esc(localCommand(base,state.desktopHash))}</textarea>
 <small>${msg('guide.manual')}</small><div class="row">${refreshControl()}${deskButton('copy-ps',msg('guide.copy_start'),'primary')}</div>
 <details><summary>${msg('ui.send_these_instructions_in_any_desktop_codex')}</summary>
 <textarea id="cxPromptText" readonly rows="5">${esc(command)}</textarea>${deskButton('copy',msg('ui.copy_instructions'),'softBtn')}</details></div>`)
}
root.addEventListener('input',e=>{
 if(e.target.id==='loginReconnect'){
  $('#cxCommand').value=localCommand(location.origin,state.desktopHash,e.target.checked)
  $('#cxGuide [data-desk=copy-ps]').textContent=msg('guide.copy_start')
 }
 if(e.target.id==='cxSearch')projectChoices(overviewData.device)
 if(e.target.id==='cxPrompt'){cxDrafts.set(cxKey(),e.target.value);showConversation()}
})
root.addEventListener('keydown',e=>{
 if(e.target.id==='cxPrompt'&&e.key==='Enter'&&!e.shiftKey&&!e.isComposing){
  e.preventDefault()
  if($('#cxSend').dataset.desk==='send')$('#cxSend').click()
  else if(!$('#cxFollow').hidden)$('[data-desk=follow]').click()
 }
})
root.addEventListener('change',e=>{
 if(e.target.id==='cxRoot'){
  $('#cxCustom').hidden=e.target.value!==':custom'
  if(!$('#cxCustom').hidden)$('#cxPath').focus()
 }
 if(e.target.id==='cxFollow')showConversation()
 if(e.target.id==='cxModel'){
  cxModels.set(cxKey(),e.target.value);cxEfforts.delete(cxKey());cxSpeeds.delete(cxKey());showConversation()
 }
 if(e.target.id==='cxEffort')cxEfforts.set(cxKey(),e.target.value)
 if(e.target.id==='cxSpeed'){cxSpeeds.set(cxKey(),e.target.value);showConversation()}
 if(e.target.id==='cxScope'){taskScope=e.target.value;showActivity()}
})
root.addEventListener('click',async e=>{
 const b=e.target.closest('[data-desk]')
 if(!b||b.disabled)return
 const {desk:k,id}=b.dataset
 try{
 if(k==='retry-list'){
  $('#cxOpening').innerHTML=cxLoading(msg('ui.loading_chat_list'))
  return await syncDesk()
 }
 if(k==='refresh'){
  const initial=b.innerHTML
  b.disabled=true;b.innerHTML=refreshMark+msg('ui.checking')
  try{
   await Promise.all([syncDesk(),assistantHealth(),loadMembers()])
   if(b.isConnected)b.innerHTML=icon('check',16)+msg('ui.checked')
  }finally{
   setTimeout(()=>{b.innerHTML=initial;b.disabled=false},1300)
  }
  return
 }
 if(k==='probe'){
  b.disabled=true;b.innerHTML=refreshMark+msg('ui.checking')
  try{await detect(id);if(b.isConnected)b.innerHTML=icon('check',16)+msg('ui.checked')}
  finally{setTimeout(()=>{b.disabled=false;b.innerHTML=refreshMark+msg('ui.check_again')},1200)}
  return
 }
 if(k==='remove-cloud'){
  const panel=$('#cloudGuide'),data={bot:panel.dataset.bot,binding:panel.dataset.binding}
  const dialog=$('#cxDialog');dialog.close()
  if(!await askConfirm(msg('ui.unlink_cloud',{name:providers[id].name})))return cloudModal(id)
  await cloudApi('disconnect',id,data)
  return detect(id)
 }
 if(k==='copy-code'){await navigator.clipboard.writeText($('#cloudGuide code').textContent);b.textContent=msg('ui.copied');return}
 if(k==='cloud-copy'){await navigator.clipboard.writeText($('#cloudGuide textarea').value);b.textContent=msg('ui.copied');return}
 if(['cloud','invite','routine','verify-bot','event-test','add-bot','edit-bot'].includes(k)){
  b.disabled=true
  try{await cloudModal(id,k==='cloud'?'state':k==='verify-bot'?'verify':k)}
  catch(ex){if($('#cloudError'))$('#cloudError').textContent=ex.message;else error(ex)}
  finally{b.disabled=false}
  return
 }
 if(k==='close')return $('#cxDialog').close()
 if(k==='guide')return guide()
 if(k==='channels')return await go('channels')
 if(k==='verify')return await verify()
 if(k==='members')return await enrollment()
 if(k==='switch')return $('#cxBoard').classList.toggle('choose')
 if(k==='copy'||k==='copy-ps'){
  await navigator.clipboard.writeText($('#cxGuide '+(k==='copy'?'#cxPromptText':'#cxCommand')).value)
  if(!b.isConnected)return
  waitingForPC=true;b.textContent=msg('ui.copied')
  renderBinding(overviewData)
  $('#guideState').innerHTML=livePill(msg('ui.waiting_for_computer_2'),'pending')
  return
 }
 if(['to-hermes','to-workbench','to-codex','to-dot','to-grok'].includes(k)){
  if(floating)await closeFloat()
  await draft()
  if(chatMode!==k.slice(3)){current='';thread=null;chatSeq++}
  chatMode=k.slice(3)
  view='chat';archive=false
  return await workspace()
 }
 if(k==='section'){
  if(collapsedSections.has(id))collapsedSections.delete(id);else collapsedSections.add(id)
  projectChoices(overviewData.device);return
 }
 if(k==='folder'){
  if(openGroups.has(id))openGroups.delete(id);else openGroups.add(id)
  projectChoices(overviewData.device);return
 }
 if(k==='new')return projectPicker()
 if(k==='start'||k==='project'){
  const dest=k==='project'?id:$('#cxRoot').value===':custom'?$('#cxPath').value.trim():$('#cxRoot').value
  if(!dest){$('#cxPath').focus();return}
  $('#cxDialog')?.close()
  selectedRoot=dest;openGroups.add(dest);$('#cxSearch').value=''
  await selectConversation();$('#cxPrompt').focus();return
 }
 if(k==='thread'||k==='reload'){
  if(k==='thread'){const t=grouped(overviewData.device).flatMap(g=>g.items).find(t=>t.id===id);if(!t)return;selectedRoot=t.root;openGroups.add(t.pinned?':pinned':t.group||':recent')}
  if(k==='reload'&&!selectedThread){await syncDesk();return}
  if(k==='thread'&&id===selectedThread&&(cxHistoryState===readingHistory||(!cxHistoryState&&cxHistory.length))){$('#cxBoard').classList.remove('choose');return}
  await selectConversation(k==='thread'?id:selectedThread)
   return
 }
 const d=overviewData?.device
 if(k==='manage'){
  cxModal(msg('ui.local_codex'),`<p>${esc(d.machine)} · ${d.online?msg('ui.connected'):msg('ui.offline_2')}</p><small>${d.online?msg('ui.unarchived_chats_sync_automatically'):msg('ui.restart_the_connector_on_the_original_computer')}</small><small>${msg('guide.startup_remove')}</small><div class="row">${d.online?'':deskButton('guide',msg('guide.reconnect_pc'),'softBtn')}${deskButton('forget',msg('ui.disconnect_2'),'softBtn bad')}${refreshControl()}</div>`)
  return
 }
 if(k==='follow'){
  const busy=cxCurrent(),input=$('#cxPrompt'),prompt=input.value.trim(),key=cxKey()
  if(!busy||!prompt||$('#cxFollow').hidden)return
  b.disabled=true;b.dataset.sending='1'
  try{
   await desktopApi('followup',{id:busy.id,mode:$('#cxFollow').value,prompt})
   if(input.value.trim()===prompt&&key===cxKey()){cxDrafts.delete(key);input.value=''}
   await syncDesk()
  }finally{b.dataset.sending='';showConversation()}
  return
 }
 if(k==='approve')await desktopApi('approve',{code:overviewData.request.code})
 if(k==='forget'){
  if(!await askConfirm(msg('ui.disconnect_codex_chats_and_project_files_will')))return
  await desktopApi('forget');$('#cxDialog')?.close()
 }
 if(k==='stop'){
  const t=cxCurrent()
  if(!t)return
  await desktopApi('stop',{id:t.id})
 }
 if(k==='send'){
  const prompt=$('#cxPrompt').value.trim()
  if(!prompt||pendingSend||cxCurrent())return
  const project=selectedRoot
  if(!project){projectPicker();return}
  pendingSend=true;showConversation()
  const dest=selectedThread,scope=selectedRoot
  try{
   const draftId=cxKey()
   const task=await desktopApi('send',{prompt,thread:dest,root:project,...sendOptions()})
   if(cxDrafts.get(draftId)?.trim()===prompt)cxDrafts.delete(draftId)
   if($('#cxPrompt')&&dest===selectedThread&&scope===selectedRoot){
    pendingThread=task.id
    if($('#cxPrompt').value.trim()===prompt)$('#cxPrompt').value=''
   }
  }finally{pendingSend=false}
 }
 await syncDesk()

 }catch(ex){if($('#cxDialog'))$('#cxDialog').close();error(ex);showConversation()}
})




document.addEventListener('click',e=>{
 for(const box of document.querySelectorAll('.agentMenu[open]'))if(!box.querySelector('summary').contains(e.target))box.open=false
})
document.addEventListener('keydown',e=>{
 if(e.key==='Escape')for(const box of document.querySelectorAll('.agentMenu[open]')){box.open=false;box.querySelector('summary').focus()}
})

// Use the signed-in owner's outstanding invite and Paperclip's native consent.
async function pairPage(id){
 const manual=()=>location.replace(location.pathname+'?manual=1')
 const base='/api/dot-mcp/requests/'+id
 const native=async(path,code)=>{
  const response=await fetch(base+path,{credentials:'omit',cache:'no-store',redirect:'error',
   ...(code?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({pairingCode:code})}:{})})
  if(!response.ok)throw Error(msg('guide.invalid'))
  return response.json()
 }
 const label=msg('guide.authorize')
 frame(`<p>${msg('ui.checking')}</p>`,label)
 try{
  const req=await native('')
  if(!req.agentConnection||req.id!==id||!req.redirectOrigin||!req.redirectOrigin.startsWith('https://'))return manual()
  const items=(await api('members/pending',{})).items
  if(!items.length)return manual()
  const client=`<b>${esc(req.clientName)}</b><p>${esc(req.clientOrigin||req.redirectOrigin)}</p>
   <small>${msg('guide.callback')} ${esc(req.redirectOrigin)}</small>`
  frame(`${client}<label>${msg('ui.connect_members')}<select id="pendingAgent">${items.map((item,i)=>`<option value="${i}">${item.kind==='dot'?'Dots':'Grok Bot'} · ${esc(item.name)}</option>`).join('')}</select></label>
   <div id="grantPreview"></div><div class="row actions"><button class="softBtn" id="manualPair">${msg('guide.manual_pair')}</button><button class="primary" id="grantApprove" disabled>${msg('guide.allow')}</button></div>`,label)
  const select=$('#pendingAgent'),preview=$('#grantPreview'),approve=$('#grantApprove')
  $('#manualPair').onclick=manual
  let grant,seq=0
  const show=async()=>{
   const n=++seq
   grant=null;approve.disabled=true;preview.textContent=msg('ui.checking')
   try{
    const row=items[Number(select.value)]
    const guide=await api('members/guide',{provider:row.kind,bot:row.agent})
    if(!guide.code||guide.binding!==row.binding||guide.agent!==row.agent)throw Error()
    const info=await native('/dot-pairing/preview',guide.code)
    if(n!==seq)return
    if(info.agent?.id!==row.agent||(info.providerKind==='grok_bot')!==(row.kind==='grok'))throw Error()
    preview.innerHTML=`<p><b>${esc(info.company.name)} · ${esc(info.agent.name)}</b></p>
    <p>${esc(info.permissions)}</p><small>${esc(info.accessDuration)}</small>`
    grant=guide.code;approve.disabled=false
   }catch{if(n===seq)preview.textContent=msg('guide.invalid')}
  }
  select.onchange=show
  approve.onclick=async()=>{
   if(!grant||approve.disabled)return
   approve.disabled=select.disabled=true
   try{
    const dest=new URL((await native('/dot-pairing',grant)).redirectUrl)
    if(dest.protocol!=='https:'||dest.origin!==req.redirectOrigin)throw Error()
    location.replace(dest.href)
   }catch{preview.textContent=msg('guide.invalid');select.disabled=false}
  }
  await show()
 }catch{manual()}
}
