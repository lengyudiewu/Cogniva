'use strict'
const desktopApi=(op,data={})=>api('codex/'+op,data)
const deskButton=(op,text,kind='link',id='')=>`<button type="button" class="${kind}" data-desk="${op}" data-id="${esc(id)}">${text}</button>`
let waitingForPC=false,overviewData,deskTimer,latestDesk=0,selectedRoot='',selectedThread='',pendingSend=false
let cxHistory=[],cxHistoryState='',historySeq=0,lastView='',pendingThread='',cxDevice=''
let labels={assigning:msg('ui.assigning'),queued:msg('ui.waiting_for_computer'),working:msg('ui.working_2'),stopping:msg('ui.stopping'),syncing:msg('ui.returning_result'),done:msg('ui.completed'),failed:msg('ui.incomplete'),stopped:msg('ui.stopped')}
translations.push(()=>{labels={assigning:msg('ui.assigning'),queued:msg('ui.waiting_for_computer'),working:msg('ui.working_2'),stopping:msg('ui.stopping'),syncing:msg('ui.returning_result'),done:msg('ui.completed'),failed:msg('ui.incomplete'),stopped:msg('ui.stopped')}})
const ongoing=t=>!['done','failed','stopped'].includes(t.state)
const shortPath=x=>x.split(/[\\/]/).filter(Boolean).pop()||x
const cxMark='<img class="cxMark" src="/codex.png" alt="">'
const cxTime=t=>new Date(t*1000).toLocaleString(locale,{timeZone:state.zone,month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23'})
const memberRestricted=()=>!!state.site&&!siteSecure(state.site)
// Managed site status is refreshed in place when the address changes.
const cloudMembersRestricted=()=>state.site?memberRestricted():state.cloudPairingAvailable===false
// Inspect existing identities only. Never open a pairing guide or change the selected bot here.
async function linkedMembers(){
 const found=[],epoch=sessionEpoch
 async function cloud(kind,bot=''){
  if(epoch!==sessionEpoch)return
  const item=await api('members/state',{provider:kind,...(bot?{bot}:{})})
  if(bot&&item.agent!==bot)throw Error(msg('api.connection_changed'))
  if(['ready','reconnect','routine','verify','rejected','recovery','checking','subscribe','expired'].includes(item.phase)){
   const botName=item.bots?.find(b=>b.id===item.agent)
   const name=botName?memberLabel(item.bots,botName):item.name||providers[kind].name
   found.push({kind,name,agent:item.agent,reconnect:item.phase==='reconnect'})
  }
  if(kind==='grok'&&!bot){
   const others=(item.bots||[]).filter(b=>b.id&&b.id!==item.agent)
   const reads=await Promise.allSettled(others.map(b=>cloud(kind,b.id)))
   if(reads.some(r=>r.status==='rejected'))throw Error(msg('api.connection_changed'))
  }
  if(item.phase==='error')throw Error(msg('api.connection_changed'))
 }
 async function pc(){
  const {device}=await desktopApi('status')
  if(device)found.push({kind:'codex',name:'Codex · '+device.machine,reconnect:device.reconnect})
 }
 const results=await Promise.allSettled([pc(),cloud('dot'),cloud('grok')])
 return {found,incomplete:results.some(r=>r.status==='rejected')}
}
function scanSiteMembers(){
 if(!state?.site||memberRestricted())return
 const impact=$('#siteImpact'),main=$('#desk main')
 if(!impact&&(!main||view!=='home'))return
 const owner=impact||main
 async function scan(attempt=0){
  if(!owner.isConnected)return
  const {found,incomplete}=await linkedMembers()
  if(!owner.isConnected)return
  if(impact){
   impact.checkedAt=Date.now()
   impact.members=found
   impact.incomplete=incomplete
   impact.textContent=siteImpact(state.site,$('#sitePreview').textContent)
   impact.hidden=!impact.textContent
  }else{
   const pending=found.filter(m=>m.reconnect)
   const previous=main.querySelector('.memberResume')
   if(!pending.length&&!incomplete)previous?.remove()
   if(pending.length){
    const html=pending.map(m=>deskButton('resume-site',esc(m.name),'link',m.kind+(m.agent?':'+m.agent:''))).join('')
    const notice=previous||document.createElement('div')
    notice.className='memberResume'
    notice.setAttribute('role','status')
    const content='<span>'+msg('ui.site_resume')+'</span>'+html
    if(notice.innerHTML!==content)notice.innerHTML=content
    if(!previous)main.prepend(notice)
   }
  }
  if(!impact&&attempt<4&&(incomplete||found.some(m=>m.reconnect)))setTimeout(()=>scan(attempt+1),2000*(attempt+1))
 }
 owner.scan=scan()
}
function reconnectHelp(kind,item){
 const pc=kind==='codex',origin=state.site?.origin||location.origin
 const url=origin+(pc?'':'/mcp/runner')
 if(url!==item.endpoint||!/^https:\/\/[a-z0-9.-]+(?::\d{1,5})?$/i.test(origin))return '<small role="alert">'+msg('api.connection_changed')+'</small>'
 const copy=(text,key)=>'<div><code>'+esc(text)+'</code>'+deskButton('copy-endpoint',msg(key),'link')+'</div>'
 const connector=pc&&/^[a-f0-9]{64}$/i.test(state.desktopHash)?
  '<div><a href="/cogniva-codex.exe" download="cogniva-codex.exe">'+msg('ui.site_download')+'</a></div>'+
  copy('.\\cogniva-codex.exe --reconnect '+origin,'ui.site_command'):''
 return '<div class="memberRecovery"><strong>'+msg('ui.site_recover')+'</strong><p>'+msg(pc&&!connector?'ui.codex_connector_missing_check_installation':pc?'ui.site_codex':kind==='dot'?'ui.site_dot':'ui.site_grok')+'</p>'+copy(url,'ui.site_copy')+connector+'</div>'
}
function restrictedCard(k){
 const pc=k==='codex'
 return `<div class="memberHead httpsMember" aria-disabled="true">${pc?cxMark:memberMark(k)}<div><h2>${pc?msg('ui.local_codex'):providers[k].name}</h2></div></div>`
}
function restrictedNotice(){
 if(memberRestricted())return `<div class="memberLimit"><span>${msg('api.member_https')}</span>${deskButton('https',msg('join.configureHttps'),'softBtn')}</div>`
 return cloudMembersRestricted()?`<div class="memberLimit"><span>${msg('api.paperclip_url')}</span></div>`:''
}
function connectPane(){return '<div class="localBox" id="cxBinding"></div>'}
function enrollment(){
 const assistant=cfg().active?`<section class="localBox"><div class="memberHead">${portrait()}<div><h2>${esc(cfg().profile?.name||'Hermes')}</h2><small>Hermes · ${msg('join.managed')}</small></div>${livePill(msg('join.joined'),'good')}</div></section>`:''
 frame(`<p class="lead">${msg('ui.connect_members_now_or_add_them_later')}</p><div class="enrollGrid">${assistant}${connectPane()}${memberGrid(false)}</div>${restrictedNotice()}
 <div class="row actions">${cfg().active?deskButton('channels',msg('ui.back')):("<button class=\"link\" data-act=\"back\">"+msg('ui.back')+"</button>")}${deskButton('verify',msg('ui.next')+icon('arrow',16),'primary')}</div>`,msg('ui.connect_members'),5)
 $('#cxBinding').innerHTML=`<div class="memberHead">${cxMark}<div><h2>${msg('ui.local_codex')}</h2></div>${livePill(msg('ui.checking'),'pending')}</div>`
 loadMembers()
 return syncDesk(true)
}
document.addEventListener('visibilitychange',()=>{
 if(document.hidden)return
 $('#cloudGuide')?.resumePoll?.()
 if(!$('.enrollGrid'))return
 syncDesk(true).catch(error)
 if(!$('#cxDialog[open]'))loadMembers()
})
const refreshMark='<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="M20 10a8 8 0 1 0-2 7M20 4v6h-6"/></svg>'
const refreshControl=()=>deskButton('refresh',refreshMark+msg('ui.check_again'),'softBtn')
const livePill=(status,kind='')=>`<span class="connPill ${kind}" role="status">${status}</span>`
function chatTabs(){
 const choices={hermes:[portrait(),cfg().profile?.name||msg('ui.personal')],workbench:[workPortrait(),cfg().workName||msg('ui.role_workbench')],codex:[memberPicture('codex'),'Codex'],dot:[memberPicture('dot'),'Dots'],grok:[memberPicture('grok'),'Grok Bot']}
 if(memberRestricted()&&active())delete choices.codex
 if(cloudMembersRestricted()){delete choices.dot;delete choices.grok}
 if(!active()){delete choices.hermes;delete choices.workbench}
 const item=k=>choices[k][0]+'<span>'+esc(choices[k][1])+'</span>'
 return `<details class="agentMenu"><summary aria-label="${msg('ui.chat_with')}">${item(choices[chatMode]?chatMode:active()?'hermes':'codex')}${icon('expand',16)}</summary>
 <div>${Object.keys(choices).map(k=>`<button type="button" data-desk="to-${k}" aria-pressed="${chatMode===k}">${item(k)}${chatMode===k?icon('check',16):''}</button>`).join('')}</div></details>`
}
function teamPage(){
 return `<div class="roster">
 <div class="head"><h1>Agent</h1><div class="hubControls">${Portal.officeBtn()}${refreshControl()}</div></div>
 <div class="rosterCards">
 <section class="memberBox"><div class="memberHead">${active()?avatarButton('personal',portrait()):portrait()}<div><h2>${esc(cfg().profile?.name||'Hermes')}</h2><small>Hermes · ${msg('ui.server_assistant')}</small></div><div id="hrHealth">${active()?livePill(msg('ui.checking'),'pending'):livePill(msg('ui.disabled'))}</div></div>
 <div class="memberState"><small>${msg('ui.default_model')}</small><b>${esc(cfg().model?.id||msg('ui.not_configured_2'))}</b><small>${msg('ui.channels_2')}</small><b>${Object.keys(cfg().channels||{}).map(k=>esc(platforms[k]||k)).join('、')||msg('ui.not_connected')}</b></div>
 <div class="memberActions">${active()?act('edit',msg('ui.model_credentials'),'softBtn','model')+act('edit',msg('ui.manage_channels'),'softBtn','channels'):act('manage',icon('settings',16)+msg('ui.settings'),'softBtn')}${active()?deskButton('to-hermes',icon('chat',16)+msg('ui.chats'),'softBtn accent'):''}</div></section>
 <section class="memberBox">${connectPane()}</section>${memberGrid(true)}
 </div>
 ${restrictedNotice()}${Portal.teamLog()}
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
 if(memberRestricted())return '<section class="memberBox">'+restrictedCard('codex')+restrictedNotice()+'</section>'
 return `<div class="cxPage"><div class="cxWorkspace" id="cxBoard"><div class="cxRail">
 <div class="row"><h2>${msg('ui.chats')}</h2></div>${chatTabs()}
 <div id="cxBinding" hidden></div>
 <div id="cxPicker" hidden>
 ${deskButton('new',icon('compose',17)+msg('ui.new_chat'),'cxNew')}
 <label class="cxSearch">${icon('search',17)}<input id="cxSearch" type="search" placeholder="${msg('ui.search_projects_or_chats')}" aria-label="${msg('ui.search_projects_or_chats')}"></label>
 <div id="cxThreads"></div></div></div>
 <div id="cxOpening">${cxLoading(msg('ui.loading_chat_list'))}</div>
 <div id="cxChat" hidden><div class="cxTop"><button class="cxSwitch" type="button" data-desk="switch" aria-label="${msg('ui.projects_and_chats')}">${icon('collapse')}</button>${memberPicture('codex')}<div><h2 id="cxTitle"></h2><small id="cxSubtitle"></small></div>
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
 <div id="cxBlank" hidden><div>${cxMark}<h2>${msg('ui.not_connected')}</h2><p>${msg('ui.chat_connect_hint')}</p><button type="button" data-act="team" class="primary">${msg('ui.connect')}</button></div></div>
 </div></div>`
}
let cloudOpenSeq=0
function cxModal(title,body,cls='',dismissOutside=true){
 cloudOpenSeq++
 $('#cxDialog')?.remove()
 const el=document.createElement('dialog');el.id='cxDialog';el.className=cls
 el.setAttribute('aria-labelledby','cxDialogTitle')
 el.innerHTML=`<div class="row"><h2 id="cxDialogTitle">${title}</h2><button type="button" data-desk="close" class="toggle" aria-label="${msg('ui.close')}">×</button></div>${body}`
 root.append(el)
 el.onclose=()=>el.remove()
 el.onclick=e=>{if(dismissOutside&&e.target===el){const r=el.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)el.querySelector('[data-desk=close]').click()}}
 el.showModal()
}
function pcScope(d){
 const scope=d.allProjects?msg('ui.connect_all_current_and_future_projects_for'):esc(d.projects.join(' · '))
 const mode=msg(d.readOnly===true?'join.read':d.readOnly===false?'join.write':'join.unknown')
 const team=!d.allProjects?'join.single':d.team===true?'join.team':'join.noTeam'
 const writable=d.readOnly===false&&!d.allProjects
 return `${scope} · ${mode}<br>${msg(team)}${writable?'<br>'+msg('join.scopedResume'):''}`
}
function waitingDevice(p){
 return p?`<small class="joinNote">${esc(msg('join.waiting',{machine:p.machine,code:p.code}))}</small>`:''
}
let approvedPC=null
const cxReceipts=new Map()
const memberRequestId=()=>typeof requestId==='function'?requestId():crypto.randomUUID()
function pcMemoryFields(item,model,paired=false){
 const canEnable=item.memoryAvailable&&model&&!item.reconnect
 const canImport=canEnable&&item.allProjects&&!item.historyImported
 return `<fieldset class="cxMemoryOptions">
  <label><input type="checkbox" name="memory" aria-describedby="${paired?'cxMemoryInfo':'cxPairMemoryInfo'}" ${item.memory?'checked':''} ${canEnable||item.memory?'':'disabled'}>${msg('ui.cx_memory')}</label>
  <small id="${paired?'cxMemoryInfo':'cxPairMemoryInfo'}">${msg('ui.cx_memory_scope')}</small>
  ${canEnable||item.memory?'':`<small>${msg(!item.memoryAvailable?'ui.cx_memory_unsupported':!model?'api.knowledge_model':'ui.site_pending')}</small>`}
  ${item.historyImported?`<small>${msg('ui.cx_history_imported')}</small>`:canImport?`<div data-cx-history ${item.memory?'':'hidden'}>
   <label><input type="checkbox" name="historyImport" ${item.historyImport?'checked':''} ${item.memory?'':'disabled'}>${msg('ui.cx_history')}</label>
   <small>${msg('ui.cx_history_scope')}</small></div>`:item.allProjects?'':`<small data-cx-history ${item.memory?'':'hidden'}>${msg('ui.cx_history_all')} ${msg('ui.cx_source_all')}</small>`}
  ${canEnable&&!item.memory?`<small data-cx-memory-prereq hidden>${msg('ui.cx_memory_requirements')}</small>`:''}
 </fieldset>`
}
function pcMemoryChoices(box){
 const enabled=box.querySelector('[name=memory]')?.checked
 const history=box.querySelector('[name=historyImport]')
 return {memory:enabled?'1':'0',historyImport:enabled&&history?.checked?'1':'0'}
}
function pairMemoryTarget(status){
 const request=status?.request
 if(!request||status.device)return
 const {code,machine,allProjects,projects,readOnly,team,memoryAvailable,reconnect,memory,historyImport,historyImported}=request
 return JSON.stringify([sessionEpoch,code,machine,allProjects,allProjects?null:projects,readOnly,team,
  memoryAvailable,reconnect,status.memoryModel,memory,historyImport,historyImported])
}
function pcMemoryInput(box){
 const choices=pcMemoryChoices(box)
 const history=box.querySelector('[data-cx-history]'),check=box.querySelector('[name=historyImport]')
 if(history)history.hidden=choices.memory!=='1'
 const prerequisite=box.querySelector('[data-cx-memory-prereq]')
 if(prerequisite)prerequisite.hidden=choices.memory!=='1'
 if(check)check.disabled=history.hidden
 const save=box.querySelector('[data-desk=memory]')
 if(save)save.disabled=box.busy||JSON.stringify(choices)===box.savedChoices
}
const pcMemoryNeedsCheck=item=>item.memoryStatus==='trust'||item.memoryStatus==='error'
function managePCMemory(item){
 const el=$('#cxManageMemory')
 if(!el)return
 const stateLabels={off:'ui.cx_memory_state_off',setup:'ui.cx_memory_state_setup',ready:'ui.cx_memory_state_ready',trust:'ui.cx_memory_state_trust',error:'ui.cx_memory_state_error'}
 const memoryStatus=item.memoryStatus
 const status=el.querySelector('[role=status]')
 const statusLabel=msg(stateLabels[memoryStatus]||stateLabels.off)
 if(status.textContent!==statusLabel)status.textContent=statusLabel
 const help=el.querySelector('[data-cx-memory-help]')
 const recovery=pcMemoryNeedsCheck(item)
 help.hidden=!recovery
 help.querySelector('small').textContent=!recovery?'':msg(memoryStatus==='trust'?'ui.cx_memory_help_trust':!overviewData.memoryModel?'api.knowledge_model':'ui.cx_memory_help_error')
 const historyNote=el.querySelector('[data-cx-history-note]')
 const historyText=item.historyImport&&Number.isSafeInteger(item.historyBlocked)&&item.historyBlocked>0
  ?msg('ui.cx_history_blocked',{count:item.historyBlocked}):''
 if(historyNote.textContent!==historyText)historyNote.textContent=historyText
 historyNote.hidden=!historyText
 if(el.busy)return
 const content=pcMemoryFields(item,overviewData.memoryModel,true)
 if(content===el.content)return
 el.content=content
 const previous=el.savedChoices&&JSON.parse(el.savedChoices)
 const draft=pcMemoryChoices(el)
 const form=el.querySelector('[data-cx-memory-fields]')
 form.innerHTML=content
 const saved=pcMemoryChoices(el)
 el.savedChoices=JSON.stringify(saved)
 for(const name of ['memory','historyImport']){
  const control=form.querySelector(`[name=${name}]`)
  if(control&&previous?.[name]===saved[name]&&!control.disabled)control.checked=draft[name]==='1'
  pcMemoryInput(el)
 }
}
function managePC(d){
 const el=$('#cxManage')
 if(!el)return
 if(!d||el.dataset.code!==d.code){el.closest('dialog').close();return}
 managePCMemory(d)
 const selected=el.querySelector('select')?.value
 const current=d.defaultModel??overviewData.defaultModel??''
 const models=[...new Set([current,...d.models||[]].filter(Boolean))]
 const missing=!d.online||d.catalogStale||!d.models?.length
 const html=`<p>${esc(d.machine)} · ${esc(d.code)} · ${msg(d.reconnect?'ui.site_pending':d.online?'ui.connected':'ui.offline_2')}</p>
  <small>${msg(d.online?'ui.unarchived_chats_sync_automatically':'ui.restart_the_connector_on_the_original_computer')}</small>
  <small>${msg('guide.startup_remove')}</small>${waitingDevice(overviewData.request)}
  <label>${msg('ui.default_model')}<select id="cxDefault"><option value="">${msg('ui.local_default')}</option>
   ${models.map(m=>'<option value="'+esc(m)+'" '+(m===current?'selected':'')+'>'+esc(m)+'</option>').join('')}</select></label>
  <small>${msg('join.cxDefault')}</small>
  ${missing||current&&!d.models?.includes(current)?'<small role="alert">'+msg('join.cxCatalog')+'</small>':''}
  <div class="memberActions">${deskButton('default-model',msg('ui.save'),'primary',d.code)}
   ${d.online||d.reconnect?'':deskButton('guide',msg('guide.reconnect_pc'),'softBtn')}${deskButton('forget',msg('ui.disconnect_2'),'softBtn bad',d.code)}${pcMemoryNeedsCheck(d)?'':refreshControl()}</div><p role="status" id="cxModelNote"></p>`
 if(html===el.previous)return
 el.innerHTML=el.previous=html
 if(el.dataset.model===current&&models.concat('').includes(selected))$('#cxDefault').value=selected
 el.dataset.model=current
 const picker=$('#cxDefault'),save=el.querySelector('[data-desk=default-model]')
 const validate=()=>save.disabled=picker.value===current||!!picker.value&&(missing||!d.models?.includes(picker.value))
 picker.onchange=validate;validate()
}
function renderBinding(s){
 const d=s.device,p=s.request,team=!!$('.roster')
 managePC(d)
 if(approvedPC&&d?.code===approvedPC.code&&d.online){
  if(approvedPC.epoch===sessionEpoch&&approvedPC.ticket)memberFeedback('codex','completed',{ticket:approvedPC.ticket})
  approvedPC=null
 }
 if(state.avatarIds)state.avatarIds.codex=d?.avatarId
 if((d?d.online:p)&&$('#cxGuide'))$('#cxDialog')?.close()
 if($('#cxBoard')){
  $('#cxOpening')?.remove()
  $('#cxPicker').hidden=$('#cxChat').hidden=!d
  $('#cxBlank').hidden=!!d
  $('#cxBoard').classList.toggle('unpaired',!d)
  return
 }
 if(d||p)waitingForPC=false
 const stamp=d?.reconnect?livePill(msg('ui.site_pending'),'pending'):d?(d.online?livePill(msg('ui.connected'),'good'):livePill(msg('ui.offline_2'),'bad')):p?livePill(msg('ui.pending'),'pending'):waitingForPC?livePill(msg('ui.waiting_for_computer_2'),'pending'):livePill(msg('ui.not_connected'))
 const control=d?.reconnect?deskButton('forget',msg('ui.disconnect_2'),'softBtn bad',d.code):d?(team||d.online?deskButton('manage',msg('ui.manage'),'softBtn'):deskButton('guide',msg('guide.reconnect_pc'),'softBtn')+deskButton('forget',msg('ui.disconnect_2'),'softBtn',d.code)):p?deskButton('approve',msg('ui.confirm_connection'),'primary',p.code):deskButton('guide',msg(waitingForPC?'join.resume':'ui.connect'),'softBtn accent')
 const busy=cxCurrent()
 const recheck=d?.reconnect||!team&&(p||waitingForPC||d&&!d.online)
 const pcActivity=team&&d?`<small>${msg('ui.activity')}</small><b>${!d.online?msg('ui.offline'):busy?msg('ui.in_progress'):d.threads.some(t=>t.status==='active')?msg('ui.working'):msg('ui.idle')} · ${d.projects.length}${msg('ui.projects_2')}${d.threads.length}${msg('ui.chats_2')}</b>`:''
 const info=team?`<div class="memberState"><small>${msg('ui.computer_2')}</small><b>${esc(d?.machine||p?.machine||msg('ui.disconnected'))}</b>${pcActivity}</div>`:''
 const html=`<div class="memberHead">${d?.avatarId?memberPicture('codex',d.avatarId,true):cxMark}<div><h2>${msg('ui.local_codex')}</h2><small>${team?'Codex · Windows':esc(d?.machine||msg('ui.windows_computer'))}</small></div>${stamp}</div>
 ${info}${team&&d?'<small>'+msg('ui.default_model')+' · '+esc(d.defaultModel||s.defaultModel||msg('ui.local_default'))+'</small>':''}${p&&!d?`<p>${esc(p.machine)} · ${msg('ui.id')} <b>${esc(p.code)}</b></p><p>${pcScope(p)}</p>`:d?`<small class="joinNote">${pcScope(d)}</small>${waitingDevice(p)}`:!state.desktopHash?`<small class="joinNote bad">${msg('ui.codex_connector_missing_check_installation')}</small>`:''}
 ${p&&!d?pcMemoryFields(p,s.memoryModel):''}
 ${d?.reconnect?reconnectHelp('codex',d):''}
 <div class="memberActions">${recheck?deskButton('probe-pc',refreshMark+msg('ui.check_again'),'softBtn'):''}${control}${team&&d&&!d.reconnect?deskButton('to-codex',icon('chat',16)+msg('ui.chats'),'softBtn accent'):''}</div>`
 const box=$('#cxBinding')
 const draft=box.memoryDraft
 const invalidDraft=draft&&draft.target!==pairMemoryTarget(s)
 if(invalidDraft)delete box.memoryDraft
 if(box.dataset.last!==html||invalidDraft){
  box.innerHTML=html;box.dataset.last=html
  if(box.memoryDraft){
   const options=box.querySelector('.cxMemoryOptions'),choices=draft.choices
   const memory=options.querySelector('[name=memory]'),history=options.querySelector('[name=historyImport]')
   if(!memory.disabled)memory.checked=choices.memory==='1'
   pcMemoryInput(options)
   if(history&&!history.disabled)history.checked=choices.historyImport==='1'
  }
 }
}
const collapsedSections=new Set()
let openGroups=new Set(),groupInit=false,cxModels=new Map(),cxEfforts=new Map(),cxSpeeds=new Map(),cxDrafts=new Map()
const cxKey=()=>selectedThread||'new:'+selectedRoot
// Version by input event: a later, identical message is a separate draft.
function settleDraft(key,draft){
 if(cxDrafts.get(key)!==draft)return false
 cxDrafts.delete(key)
 const input=$('#cxPrompt')
 if(input&&input.dataset.key===key)input.value=''
 return true
}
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
 const rows=d.choices||[],preferred=selectedThread?'':d.defaultModel||overviewData.defaultModel
 const fallback=t?.model||preferred||rows.find(x=>x.default)?.name
 const mode=desktop?(msg('ui.local_model')+(t.model?' · '+t.model:'')):selectedThread?(fallback||msg('ui.use_chat_model')):preferred?msg('ui.default_model')+' · '+preferred:msg('ui.local_default')
 const model=list('#cxModel',[['',mode],...(desktop?[]:(d.models||[]).filter(m=>!selectedThread||m!==fallback).map(m=>[m,m]))],desktop?'':cxModels.get(key),desktop||!d.models?.length)
 $('#cxModel').dataset.default=fallback||''
 $('#cxModel').title=desktop?msg('ui.desktop_controls_this_chat_messages_use_local'):msg('ui.select_codex_model')
 const caps=rows.find(m=>m.name===(model||fallback)),efforts=(caps?.efforts||[]).filter(v=>v!=='none'),tiers=caps?.tiers||[]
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
  input.value=cxDrafts.get(cxKey())?.text||''
 }
 const receipt=cxReceipts.get(cxKey())
 input.readOnly=!!receipt
 if(receipt&&cxDrafts.get(cxKey())===receipt.draft)input.value=receipt.data.prompt
 const match=d.threads.find(t=>t.id===selectedThread)
 modelChoices(d,match)
 const custom=!selectedRoot
 $('#cxTitle').textContent=match?.name||(selectedThread?msg('ui.current_chat'):msg('ui.new_chat_2'))
 $('#cxSubtitle').textContent=custom?msg('ui.another_folder'):selectedRoot
 const busy=cxCurrent(),here=busy&&(busy.id===pendingThread||selectedThread&&busy.thread===selectedThread)
 const btn=$('#cxSend')
 const canFollow=!!(!receipt&&here&&busy.can_steer&&busy.state==='working')
 const follow=$('[data-desk=follow]')
 if(canFollow&&follow.dataset.turn!==busy.id){follow.dataset.turn=busy.id;$('#cxFollow').value='queue'}
 follow.hidden=$('#cxFollow').hidden=!canFollow
 follow.disabled=follow.dataset.sending==='1'||!d.online||!input.value.trim()||busy?.followups?.some(x=>x.kind===$('#cxFollow').value&&x.state==='pending')
 if(here)for(const el of document.querySelectorAll('.cxOptions select'))el.disabled=true
 paintDials($('.cxOptions'))
 input.placeholder=canFollow?($('#cxFollow').value==='steer'?msg('ui.steer_this_turn'):msg('ui.queue_a_message')):match?.desktop||match?.status==='active'?msg('ui.queue_on_desktop'):msg('ui.message_codex')

 const stoppable=here&&['assigning','queued','working'].includes(busy.state)
 btn.classList.toggle('stop',!!stoppable)
 btn.dataset.desk=stoppable?'stop':'send'
 btn.title=stoppable?msg('ui.stop'):msg('ui.send');btn.setAttribute('aria-label',btn.title)
 btn.innerHTML=stoppable?'<i></i>':'↑'
 const reading=cxHistoryState===readingHistory
 btn.disabled=pendingSend||!d.online||(!stoppable&&(!!receipt||!!busy||!input.value.trim()||reading||!!cxHistoryState))
 $('[data-desk=reload]').disabled=reading
 $('#cxSubtitle').textContent=(!d.online?msg('ui.computer_offline'):busy&&!here?msg('ui.another_chat_is_active'):'')+(selectedRoot===':recent'||match&&!match.group?msg('ui.recent_no_project'):!selectedRoot?msg('ui.choose_a_project'):selectedRoot)
 $('#cxSubtitle').title=selectedRoot===':recent'?'':selectedRoot
 const stream=$('#cxStream')
 if(reading){
  if(!stream.querySelector('.cxLoading'))stream.innerHTML=cxLoading(msg('ui.loading_chat'))
  lastView=''
  return
 }
 const bubble=(q,a,cls='')=>(q?`<div class="cxMine"><p>${esc(q)}</p></div>`:'')+(a?`<div class="cxReply ${cls}">${memberPicture('codex')}<p>${esc(a)}</p></div>`:'')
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
 const tasks=overviewData.tasks.filter(t=>t.kind==='send'&&(
  selectedThread&&t.thread===selectedThread||t.id===pendingThread||
  !selectedThread&&!t.thread&&t.root===selectedRoot&&t.unconfirmed||
  receipt?.data.requestId&&receipt.data.requestId===t.requestId))
 for(const t of tasks.reverse()){
  if(t.unconfirmed||t.state==='syncing')html+='<div class="cxReadError" role="status">'+msg('join.cxUnconfirmed')+(t.canReconcile?deskButton('reconcile',msg('join.receipt'),'softBtn',t.id):'')+'</div>'
  if((t.state==='done'&&!t.prompt&&!t.answer)||(t.turn&&cxHistory.some(m=>m.turn===t.turn&&m.answer)))continue
  const text=t.state==='failed'?msg('ui.incomplete_2')+t.answer:t.answer||labels[t.state]+'…'
  html+=bubble(t.prompt,'')
  for(const item of t.followups||[]){
   const label=item.state==='missed'?msg('ui.not_delivered'):item.kind==='queue'?msg('ui.queued'):item.state==='accepted'?msg('ui.steered'):msg('ui.steering')
   html+=bubble(label+' · '+item.prompt,'')
   if(item.kind==='queue'&&item.state==='pending'&&item.id)html+=deskButton('cancel-followup',msg('join.cancelQueued'),'softBtn',item.id)
  }
  html+=bubble('',text,t.state==='failed'?'bad':ongoing(t)?'pending':'')
 }
 if(receipt)html+='<div class="cxReadError" role="status">'+msg('join.cxUnconfirmed')+deskButton('check-send',msg('join.receipt'),'softBtn')+deskButton('edit-send',msg('join.reviewed'),'link')+'</div>'
 if(d.catalogStale)html+='<div class="cxReadError" role="status">'+msg('join.cxCatalog')+'</div>'
 if(cxHistoryState)html+=`<div class="cxReadError" role="alert"><span>${cxHistoryState===waitingHistory?msg('join.cxWait'):esc(cxHistoryState)}</span>${deskButton('reload',refreshMark+msg('ui.refresh_chat'),'softBtn')}</div>`
 if(!html)html=`<div class="cxWelcome">${memberPicture('codex')}<h2>${selectedThread?msg('ui.continue_with_codex'):msg('ui.what_should_codex_do')}</h2><small>${custom?msg('ui.enter_the_project_path'):selectedRoot===':recent'?msg('ui.recent'):esc(shortPath(selectedRoot))}</small></div>`
 if(html!==lastView||!stream.childElementCount){
  const atEnd=stream.scrollHeight-stream.clientHeight-stream.scrollTop<90
  stream.innerHTML=html;lastView=html
  if(atEnd||!stream.dataset.thread||stream.dataset.thread!==selectedThread)stream.scrollTop=stream.scrollHeight
  stream.dataset.thread=selectedThread
 }
}
const providers={grok:{name:'Grok Bot',host:'Grok',glyph:'G'},dot:{name:'Dots',host:'ChatGPT',glyph:'D'}}
function memberTargets(){
 return {hermes:'Hermes',codex:msg('ui.local_codex'),...Object.fromEntries(Object.entries(providers).map(([k,v])=>[k,v.name]))}
}
let memberPhase={verify:msg('ui.grok_verify'),rejected:msg('ui.grok_rejected'),recovery:msg('ui.grok_recovery'),expired:msg('ui.dot_expired'),local:msg('ui.not_connected'),new:msg('ui.not_connected'),disabled:msg('ui.disabled'),pairing:msg('ui.pairing'),approval:msg('ui.pending_approval'),subscribe:msg('ui.pending_subscription'),routine:msg('ui.set_up_wake_up'),checking:msg('ui.checking'),ready:msg('ui.connected'),error:msg('ui.check_failed')}
translations.push(()=>{memberPhase={verify:msg('ui.grok_verify'),rejected:msg('ui.grok_rejected'),recovery:msg('ui.grok_recovery'),expired:msg('ui.dot_expired'),local:msg('ui.not_connected'),new:msg('ui.not_connected'),disabled:msg('ui.disabled'),pairing:msg('ui.pairing'),approval:msg('ui.pending_approval'),subscribe:msg('ui.pending_subscription'),routine:msg('ui.set_up_wake_up'),checking:msg('ui.checking'),ready:msg('ui.connected'),error:msg('ui.check_failed')}})
let grokAgent=''
const cloudApi=(op,provider,data={})=>api('members/'+op,{provider,...(provider==='grok'?{bot:grokAgent}:{}),...data})
// Shared by the Agent page and workspace navigation. Never infer a bot from its label.
function memberPlatform(id){
 return Object.hasOwn(memberTargets(),id)||Object.hasOwn(providers,id.split(':',1)[0])
}
function memberContext(){
 const panel=$('#cxDialog[open] #cloudGuide')
 if(panel?.dataset.member)return {type:'team',id:panel.dataset.member,phase:panel.dataset.phase}
 if($('#cxDialog[open] #cxGuide'))return {type:'team',id:'codex'}
 return null
}
function memberFeedback(id,state,options){
 return window.workFeedback?.({type:'team',id},state,options)
}
function beginMember(id){
 return memberFeedback(id,'waiting',{action:true,from:id.split(':')[0]})
}
function guidePhase(panel,k,s){
 const id=s.agent?k+':'+s.agent:k
 panel.dataset.member=id;panel.dataset.phase=s.phase
 panel.dataset.name=s.name||providers[k].name
 panel.dataset.busy=String(!!s.busy)
 if(!panel.ticket)return
 if(s.phase==='ready')memberFeedback(id,'completed',{ticket:panel.ticket})
 else if(['error','recovery','rejected','expired'].includes(s.phase))memberFeedback(id,'failed',{ticket:panel.ticket})
 else if(!['new','disabled','local'].includes(s.phase))memberFeedback(id,'waiting',{ticket:panel.ticket})
}
async function memberTarget(id,valid=()=>true){
 if(!valid())return null
 if(!memberPlatform(id))return Portal.member(id)
 if(id==='hermes')return $('#hrHealth')?.closest('.memberBox')
 if(id==='codex'){
  const box=$('#cxBinding')
  return box?.querySelector('[data-desk=approve],[data-desk=guide],[data-desk=manage]')||box
 }
 const [k,agent,...extra]=id.split(':')
 const card=$('[data-platform="'+k+'"]')
 if(!card||extra.length)return null
 if(agent===undefined||cloudMembersRestricted())return card
 if(!/^[a-z0-9_-]{1,100}$/i.test(agent))return null
 const current=memberContext()
 if(current?.id===id)return current.phase==='error'?null:$('#cloudGuide')
 if($('#cxDialog[open]'))return null
 const live=()=>valid()&&card.isConnected
 await cloudModal(k,'state',agent,live)
 return live()&&memberContext()?.id===id?$('#cloudGuide'):null
}
function memberLabel(items,item){
 return items.some(other=>other!==item&&other.name===item.name)?item.name+' · '+(item.id||item.agent):item.name
}
function botPicker(s){
 const missing=s.phase==='error'&&s.agent&&!s.bots?.some(b=>b.id===s.agent)
 if(!s.bots?.length||s.bots.length===1&&!missing)return ''
 const placeholder=missing?`<option value="" selected disabled>${msg('ui.choose_another')}</option>`:''
 return `<select class="botPicker" aria-label="${msg('ui.bot_name')}">${placeholder}${s.bots.map(b=>`<option value="${esc(b.id)}" ${b.id===s.agent?'selected':''}>${esc(memberLabel(s.bots,b))}</option>`).join('')}</select>`
}
root.addEventListener('change',e=>{
 if(!e.target.matches('.botPicker'))return
 cloudOpenSeq++
 grokAgent=e.target.value
 if($('#dotBoard'))workspace()
 else{
  const card=e.target.closest('[data-platform]')
  card.inert=true
  detect('grok').finally(()=>{card.inert=false})
 }
})
function memberGrid(full){
 return Object.keys(providers).map(k=>`<section data-platform="${k}" class="${full?'memberBox':'localBox'}">${cloudCard(k,{phase:'checking'},full)}</section>`).join('')
}
function cloudPill(phase){
 if(phase==='reconnect')return livePill(msg('ui.site_pending'),'pending')
 return livePill(memberPhase[phase]||msg('ui.pending'),phase==='ready'?'good':['error','expired','rejected','recovery'].includes(phase)?'bad':['local','new','disabled'].includes(phase)?'':'pending')
}
function cloudCard(k,s,full){
 if(cloudMembersRestricted())return restrictedCard(k)
 const p=providers[k],ready=s.phase==='ready'
 const recheck=!ready&&!['checking','new','local','disabled'].includes(s.phase)
 return `<div class="memberHead">${ready&&s.agent?memberPicture(k,k+':'+s.agent,true):memberMark(k)}<div><h2>${p.name}</h2><small>${esc(s.name||p.host)+(s.shared?' · '+msg('guide.unified'):'')}</small></div>${cloudPill(s.phase)}</div>
 ${full?`<div class="memberState"><small>${msg('ui.environment')}</small><b>${p.host} ${msg('ui.cloud')}</b>${ready?`<small>${msg('ui.activity')}</small><b>${msg(s.busy?'ui.working':'ui.idle')}</b>`:''}</div>`:''}
 ${botPicker(s)}
 ${s.phase==='reconnect'?reconnectHelp(k,s):''}
 ${s.phase==='error'&&s.reason?'<small role="alert">'+esc(s.reason)+'</small>':''}
 ${!full&&s.phase==='subscribe'&&s.subscribed?'<small>'+msg('join.subscribed')+'</small>':''}
 <div class="memberActions">${k==='grok'&&s.agent&&ready?deskButton('add-bot',icon('compose',15)+msg('ui.grok_add'),'softBtn',k):''}${recheck?deskButton('probe',refreshMark+msg('ui.check_again'),'softBtn',k):''}${deskButton('cloud',ready||s.phase==='reconnect'?msg('ui.connection_details'):msg(s.hasGuide||s.binding?'join.resume':'ui.connect'),(ready||s.phase==='reconnect')&&full?'softBtn':'softBtn accent',k)}${full&&ready?deskButton('to-'+k,icon('chat',16)+msg('ui.chats'),'softBtn accent'):''}</div>`
}
function detect(k){return detectCloud(k,()=>true)}
async function detectCloud(k,valid,expected=''){
 if(cloudMembersRestricted())return {phase:'local'}
 const epoch=sessionEpoch,page=generation
 const node=document.querySelector('[data-platform="'+k+'"]')
 const serial=node?(node.readSeq=(node.readSeq||0)+1):0
 let data
 const bot=grokAgent
 try{data=await cloudApi('state',k,expected?{bot:expected}:{})}catch(e){data={phase:'error',reason:e.message}}
 if(data.reason==='api.paperclip_read')data={...data,reason:msg(data.reason)}
 if(expected&&node&&serial!==node.readSeq)return null
 if(expected&&data.agent!==expected)throw Error(data.reason||msg('api.connection_changed'))
 if(epoch!==sessionEpoch||page!==generation||node&&(!node.isConnected||serial!==node.readSeq)||!valid(data))return data
 if(k==='grok'&&((!expected&&bot!==grokAgent)||$('#cxDialog[open] #wakeRead')))return data
 if(k==='grok'&&data.agent)grokAgent=data.agent
 if(data.agent&&state.avatarIds)state.avatarIds[k]=k+':'+data.agent
 if(node?.isConnected){
  const unavailable=k==='grok'&&data.phase==='error'&&!data.bots
  const shown=unavailable?{...data,agent:data.agent||bot,bots:node.bots}:data
  node.dataset.bot=shown.agent||''
  if(k==='grok'&&!unavailable){
   node.shared=data.sharedBot||data.bots?.find(b=>b.shared)?.id||(data.shared?data.agent:'')
   node.bots=data.bots||[]
  }
  const html=cloudCard(k,shown,!!node.closest('.roster'))
  if(node.dataset.last!==html){node.innerHTML=html;node.dataset.last=html}
 }
 return data
}
let cloudAt=0
async function loadMembers(){
 cloudAt=Date.now()
 await Promise.all([Portal.activity(),...Object.keys(providers).filter(k=>k!=='grok'||!$('#cxDialog[open] #wakeRead')).map(k=>detect(k))])
}
function issueStates(){return {todo:msg('ui.pending_3'),backlog:msg('ui.planned'),in_progress:msg('ui.active'),in_review:msg('ui.in_review'),done:msg('ui.completed'),cancelled:msg('ui.cancelled'),blocked:msg('ui.blocked')}}
function routineName(member){
 const name=member.name?.trim()
 return name&&name!==providers.grok.name?'知衍 · '+name:'知衍'
}
function routinePrompt(member){
 return msg('gw.template',{binding:member.binding,routine:routineName(member)})
}
function routineGuide(member,editable,button){
 const entry=editable?`<div class="routineEntry"><label>${msg('ui.webhook_url')}<input id="hookURL" type="url" spellcheck="false" autocomplete="off"></label><label>${msg('ui.webhook_key')}<input id="hookKey" ${secretAttrs}></label></div>`:''
 const name=esc(routineName(member))
 const toggle='<span class="routineToggle" aria-hidden="true"></span>'
 const paused=key=>`<div class="routineExampleRow">${icon('clock',17)}<span><strong>${msg('gw.'+key)}</strong><span>${msg('gw.examplePaused')}</span></span>${toggle}</div>`
 const copy='<svg width="15" height="15" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M8 8h12v13H8zM4 16V3h12"/></svg>'
 const masked='••••••••••••••••••••'
 const field=(label,value,highlight)=>`<div class="routineExampleField ${highlight?'isTarget':''}"><span>${label}</span><div><b>${value}</b>${copy}</div></div>`
 const example=`<span class="routineExampleLabel">${msg('gw.example')}</span>`
 return `<div class="routineGuide" role="group" aria-label="${msg('gw.pathLabel')}">
  <ol id="routineSteps">${['findStep','copyStep'].map((key,i)=>`<li><button type="button" data-step="${i+1}" aria-controls="routineStep${i+1}"><span>${i+1}</span>${msg('gw.'+key)}</button></li>`).join('')}</ol>
  <div id="routineStep1">
   <p>${msg('gw.openReply')}</p>
   <figure class="routineExample">
    <figcaption><b>${msg('gw.routines')}</b>${example}</figcaption>
    <div class="routineExampleList">
     <button id="routineExampleNext" type="button" class="routineExampleRow isTarget">${icon('clock',17)}<span><strong>${name}</strong><span>${msg('gw.trigger')}</span></span>${toggle}</button>
     ${paused('exampleSummary')}${paused('exampleUsage')}
    </div>
   </figure>
   <details><summary>${msg('gw.routineMissing')}${icon('expand',14)}</summary>
    <p>${msg('gw.appFallback')}</p>
    ${button('wakeCopy','gw.copy')}
    <p id="routineCopyFeedback" role="status"></p>
    <textarea id="wakePrompt" aria-label="${msg('ui.instructions')}" readonly rows="4" hidden></textarea>
   </details>
  </div>
  <div id="routineStep2" hidden>
   <p>${msg('gw.copyFields')}</p>
   <figure class="routineExample">
    <figcaption><b title="${name}">${name}</b>${example}</figcaption>
    <div class="routineExampleWebhook">Webhook</div>
    ${field('POST URL','https://example.invalid/…',true)}
    ${field(msg('gw.exampleKey'),masked,true)}
    ${field(msg('gw.exampleHeader'),masked,false)}
   </figure>
   ${entry}
  </div>
 </div>`
}
const grokWrites=new Set()
function grokSetup(s,ticket){
 let editing=false,routineStep=1
 const bot=s.agent,binding=s.binding
 if(!bot||!binding||!Number.isSafeInteger(s.revision)||s.revision<0)throw Error(msg('api.connection_changed'))
 cxModal(msg('ui.connect_2')+esc(s.name||providers.grok.name),'<div id="cloudGuide" data-bot="'+esc(bot)+'" data-binding="'+esc(binding)+'"></div>','routineDialog',false)
 const panel=$('#cloudGuide'),dialog=panel.closest('dialog')
 const active=()=>panel.isConnected&&dialog.open&&bot===grokAgent
 panel.ticket=ticket
 const find=id=>panel.querySelector('#'+id)
 const text=(id,key)=>{if(active()&&find(id))find(id).textContent=key?msg(key):''}
 let current=s,timer,serial=0,busy=false,until=0,confirming=false
 const hasDraft=()=>!!(find('hookURL')?.value||find('hookKey')?.value)
 dialog.requestClose=async()=>{
  if(busy||confirming)return
  confirming=true
  try{
   if(!hasDraft()||await askConfirm(msg('gw.discardTitle'),msg('gw.discardDetail'),msg('gw.discard'))){
    if(dialog.open&&panel.isConnected)dialog.close()
   }
  }finally{confirming=false}
 }
 dialog.oncancel=e=>{e.preventDefault();dialog.requestClose()}
 const button=(id,key,primary=false)=>'<button type="button" class="'+(primary?'primary':'softBtn')+'" id="'+id+'">'+msg(key)+'</button>'
 function matchesBinding(v){
  if(v?.agent===bot&&v.phase==='error'&&v.reason==='api.paperclip_read')throw Error()
  return v?.agent===bot&&v.binding===binding&&Number.isSafeInteger(v.revision)&&v.revision>=0
 }
 // Only the rejection the user saw can be retried. Never adopt a new attempt on preflight.
 const rejection=v=>v.phase==='rejected'&&typeof v.grokAttempt==='string'&&v.grokAttempt.length?v.grokAttempt:null
 const paintCard=v=>{
  const card=$('[data-platform="grok"]')
  if(card&&active()){
   const html=cloudCard('grok',v,!!card.closest('.roster'))
   if(card.dataset.last!==html){card.innerHTML=html;card.dataset.last=html}
  }
 }
 function lock(value){
  busy=value
  for(const b of panel.querySelectorAll('button,input'))b.disabled=value
 }
 function stop(){
  clearTimeout(timer)
  serial++
  lock(false)
  panel.dataset.phase='error';if(panel.ticket)memberFeedback(panel.dataset.member,'failed',{ticket:panel.ticket})
  panel.querySelectorAll('input').forEach(i=>i.value='')
  panel.innerHTML='<p class="bad" role="alert">'+msg('api.connection_changed')+'</p>'+deskButton('cloud',msg('ui.check_again'),'softBtn','grok')
 }
 function poll(){
  clearTimeout(timer)
  if(!active()||busy||editing||!['checking','verify'].includes(current.phase))return
  const elapsed=Date.now()-until
  if(elapsed>=0){
   if(current.phase!=='checking'||elapsed>=480000){text('wakeStatus','gw.paused');return}
   text('wakeStatus','gw.timeout')
  }
  timer=setTimeout(()=>read(false),elapsed>=0?15000:4000)
 }
 async function read(manual){
  if(!active()||busy)return
  const n=++serial
  if(manual){panel.ticket=beginMember('grok:'+bot);lock(true);text('wakeStatus','ui.checking')}
  try{
   const v=await cloudApi('state','grok',{bot})
   if(!active()||n!==serial)return
   if(!matchesBinding(v)){stop();return}
   if(v.phase==='error')throw Error()
   if(!manual&&v.revision!==current.revision){stop();return}
   paintCard(v)
   if(manual)until=Date.now()+120000
   if(find('hookURL')&&v.revision===current.revision&&v.phase===current.phase){
    if(!grokWrites.has(bot))find('wakeSubmit').hidden=false
    text('wakeStatus','gw.unchanged');text('cloudError','');return
   }
   if(!manual&&current.phase===v.phase&&current.grokWake===v.grokWake&&current.revision===v.revision){
    if(!find('wakeSubmit')?.hidden)text('cloudError','');return
   }
   updateFromRead(v,manual?'gw.refreshed':'')
  }catch{
   if(active()&&n===serial){text('cloudError','gw.readFail');if(manual)text('wakeStatus','')}
  }finally{
   if(active()&&n===serial){if(manual)lock(false);poll()}
  }
 }
 async function submit(save){
  if(busy||!active()||grokWrites.has(bot))return
  const expected=current.revision,attempt=save?null:rejection(current)
  if(!save&&current.phase!=='verify'&&!current.canVerifyReconnect&&!attempt)return
  const input={bot,binding,revision:String(expected)}
  if(save){
   input.url=find('hookURL').value.trim()
   input.key=find('hookKey').value.trim()
   if(!input.url||!input.key){text('cloudError','ui.enter_a_webhook_url_and_key');return}
   let u
   try{u=new URL(input.url)}catch{}
   if(!u||u.protocol!=='https:'||u.username||u.password||u.hash||u.search||input.url.length>2048||!/^[!-~]{1,16384}$/.test(input.key)){
    text('cloudError','gw.invalid');return
   }
  }
  panel.ticket=beginMember('grok:'+bot)
  clearTimeout(timer);serial++;grokWrites.add(bot);lock(true)
  text('cloudError','');text('wakeStatus','ui.checking')
  let stage='read',saved=false
  try{
   let v=await cloudApi('state','grok',{bot})
   if(!active())return
   if(!matchesBinding(v)){stop();return}
   if(v.phase==='error')throw Error()
   if(v.revision!==expected||v.phase!==current.phase||(!save&&(rejection(v)!==attempt||v.canVerifyReconnect!==current.canVerifyReconnect))){
    updateFromRead(v,'gw.changed');return
   }
   if(save){
    stage='save';text('wakeStatus','gw.saving')
    v=await cloudApi('routine','grok',input)
    if(!active())return
    if(!matchesBinding(v)||v.revision!==expected+1){stop();return}
    saved=true;editing=false
    find('hookKey').value='';find('hookURL').value=''
    if(v.phase==='verify'){draw(v,'gw.saved');lock(true)}
   }
   if(v.phase==='verify'||v.canVerifyReconnect||attempt){
    stage='verify';text('wakeStatus',saved?'gw.saved':'gw.testing')
    const revision=save?expected+1:expected
    v=await cloudApi('verify','grok',{bot,binding,revision:String(revision),...(attempt?{grokAttempt:attempt}:{})})
    if(!active())return
    if(!matchesBinding(v)){stop();return}
    if(v.revision!==revision){stop();return}
   }
   until=Date.now()+120000
   draw(v,v.phase==='verify'?'gw.unconfirmed':v.phase==='rejected'?'gw.rejected':'')
  }catch{
   if(!active())return
   text('wakeStatus','')
   if(panel.ticket)memberFeedback(panel.dataset.member,'failed',{ticket:panel.ticket})
   text('cloudError',stage==='read'?'gw.readFail':stage==='save'?'gw.saveFail':saved?'gw.partial':'gw.verifyFail')
   // An uncertain write must be checked before retry. Keep input in this dialog only.
   if(stage!=='read'){
    const submit=find('wakeSubmit')
    if(submit)submit.hidden=true
   }
  }finally{
   grokWrites.delete(bot)
   if(active()){lock(false);poll()}
  }
 }
 function updateFromRead(v,note){
  if(hasDraft()&&v.phase==='routine'){
   current=v;paintCard(v);guidePhase(panel,'grok',v)
   if(find('wakeSubmit'))find('wakeSubmit').hidden=false
   text('wakeStatus','gw.draftRetained');text('cloudError','')
   return
  }
  const discarded=hasDraft()
  editing=false
  draw(v,discarded?'gw.draftDiscarded':note)
 }
 function setRoutineStep(step,focus=false){
  const steps=find('routineSteps')
  if(!steps)return
  routineStep=step
  for(const button of steps.querySelectorAll('button')){
   if(Number(button.dataset.step)===step){
    button.setAttribute('aria-current','step')
    if(focus)button.focus({preventScroll:true})
   }else button.removeAttribute('aria-current')
  }
  find('routineStep1').hidden=step!==1
  find('routineStep2').hidden=step!==2
  if(find('routineSubmit'))find('routineSubmit').hidden=step!==2
  if(find('routineNext'))find('routineNext').hidden=step!==1
 }
 function draw(v,note=''){
  current=v;paintCard(v);guidePhase(panel,'grok',v)
  const phase=v.phase,form=phase==='routine'||editing
  const waiting=phase==='checking',canTest=['verify','rejected'].includes(phase)
  const wake=waiting&&['sending','delivered','acknowledged'].includes(v.grokWake)?v.grokWake:'waiting'
  const detail=waiting?'gw.'+wake:({verify:'ui.grok_verify_help',ready:'ui.connected_to_paperclip',rejected:'ui.grok_rejected_help',recovery:'api.grok_recovery'})[phase]
  if(!form&&!detail&&phase!=='reconnect'){stop();return}
  let body=form?(editing?'<p>'+msg('gw.replace')+'</p>':''):phase==='reconnect'?reconnectHelp('grok',v):phase==='ready'?'':'<p>'+msg(detail)+'</p>'
  if(!form&&phase==='rejected'&&!rejection(v))body+='<small>'+msg('gw.noRetry')+'</small>'
  if(form||canTest)body+=routineGuide(v,form,button)
  let actions=button('wakeRead','ui.check_again')
  if(form)actions+=button('routineNext','ui.next',true)+'<span id="routineSubmit" hidden>'+button('wakeSubmit','ui.save_routine',true)+'</span>'
  if(!form&&(canTest||phase==='ready'||phase==='reconnect'))actions+=button('wakeEdit','ui.grok_edit')
  if(!form&&(phase==='verify'||v.canVerifyReconnect||rejection(v)))actions+=button('wakeSubmit',phase==='rejected'?'gw.retry':'ui.test_wake_up',true)
  if(phase==='ready'&&!form&&(view==='team'||$('#dotBoard')))actions+=deskButton('to-grok',msg('ui.open_chat'),'primary','grok')
  if(phase==='recovery'&&v.recovery&&!v.busy)actions+=button('wakeRecover','join.recover')
  if($('.roster')&&!v.busy)actions+=deskButton('remove-cloud',msg('ui.disconnect_2'),'softBtn resetRole','grok')
  panel.innerHTML=(form?'':cloudPill(phase))+body+'<p role="status" id="wakeStatus"></p><div role="alert" class="bad" id="cloudError"></div><div class="memberActions">'+actions+'</div>'
  text('wakeStatus',note)
  find('wakeRead').onclick=()=>read(true)
  if(find('routineSteps')){
   setRoutineStep(routineStep)
   find('routineSteps').onclick=e=>{
    const chosen=e.target.closest('button[data-step]')
    if(chosen)setRoutineStep(Number(chosen.dataset.step))
   }
  }
  for(const id of ['routineNext','routineExampleNext'])if(find(id))find(id).onclick=()=>setRoutineStep(2,true)
  if(find('wakeRecover'))find('wakeRecover').onclick=async()=>{
   if(!await askConfirm(msg('join.recover')+' · '+(v.name||'Grok')+' · '+bot,msg('join.recoverWarning'))||!active()||busy||current!==v)return
   panel.ticket=beginMember('grok:'+bot)
   lock(true)
   try{
    await cloudApi('recover','grok',{bot,binding,revision:String(v.revision),recovery:v.recovery,confirm:'1'})
    if(active()){lock(false);await read(true)}
   }catch(e){
    if(!active())return
    lock(false);find('wakeRecover').hidden=true;find('cloudError').textContent=e.message
    memberFeedback(panel.dataset.member,'failed',{ticket:panel.ticket})
   }
  }
  if(find('wakeEdit'))find('wakeEdit').onclick=()=>{serial++;clearTimeout(timer);editing=true;routineStep=2;draw(current)}
  if(find('wakeSubmit'))find('wakeSubmit').onclick=()=>submit(form)
  if(find('wakeCopy'))find('wakeCopy').onclick=async()=>{
   const prompt=routinePrompt(v),field=find('wakePrompt')
   try{
    await navigator.clipboard.writeText(prompt)
    if(!active()||!field.isConnected)return
    field.hidden=true;field.value=''
    text('routineCopyFeedback','ui.copied')
   }catch{
    if(!active()||!field.isConnected)return
    field.value=prompt;field.hidden=false;if(routineStep===1)field.select()
    text('routineCopyFeedback','join.manualCopy')
   }
  }
  if(note==='gw.unconfirmed'&&find('wakeSubmit'))find('wakeSubmit').hidden=true
  if(grokWrites.has(bot)&&!busy){text('wakeStatus','gw.busy');if(find('wakeSubmit'))find('wakeSubmit').hidden=true}
 }
 until=Date.now()+120000
 draw(s);poll()
}

async function cloudModal(k,action='state',expected='',valid=()=>true){
 // A card can outlive its selection, and detect can adopt the default Bot.
 const ticket=++cloudOpenSeq,epoch=sessionEpoch,page=generation,origin=root.firstElementChild
 const opened=$('#cxDialog[open]'),selected=grokAgent
 const live=s=>valid()&&ticket===cloudOpenSeq&&epoch===sessionEpoch&&page===generation&&origin?.isConnected&&
  opened===$('#cxDialog[open]')&&(k!=='grok'||selected===grokAgent||expected&&grokAgent===expected||(!selected&&grokAgent===s?.agent))
 try{await openCloud(k,action,live,expected)}
 catch(ex){if(live())throw ex}
}
async function openCloud(k,action,live,expected){
 const p=providers[k]
 const input=action==='invite'?{binding:''}:{}
 const botName=$('#cxDialog[open] #botName')
 if(action==='invite'&&k==='grok'&&botName){
  input.route=$('#botRoute').value
  input.add=botName.dataset.add
  input.name=botName.required?botName.value.trim():p.name
  if(!input.name)throw Error(msg('guide.name'))
 }
 const guide=$('#cxDialog[open] #cloudGuide')?.dataset
 if(action==='install-dot'||action==='event-test'){input.bot=guide.bot;input.binding=guide.binding}
 if(action==='invite'&&guide?.renew===k&&!botName){
  const valid=id=>id&&!/^(null|undefined)$/i.test(id)&&!/\s/.test(id)
  if(!valid(guide.binding)||k==='grok'&&!valid(guide.bot))throw Error(msg('api.connection_changed'))
  input.binding=guide.binding
  if(k==='grok')input.bot=guide.bot
 }
 const currentPanel=$('#cxDialog[open] #cloudGuide')
 if(action==='invite'&&k==='grok'&&input.route==='shared'){
  const card=$('[data-platform=grok]'),old=card?.shared||''
  input.previousShared=old
  if(input.add){
   const previous=card?.bots?.find(b=>b.id===old)
   const target=previous?memberLabel(card.bots,previous):old||msg('ui.not_configured_2')
   if(!await askConfirm(msg('guide.unified'),msg('join.switchRoute',{old:target,name:input.name}))||!live())return
  }
 }
 let ticket=currentPanel?.ticket
 if(action!=='state'&&action!=='add-bot'&&guide?.bot)currentPanel.ticket=ticket=beginMember(k+':'+guide.bot)
 let s=action==='add-bot'?{phase:'new'}:action==='state'?await detectCloud(k,live,expected):await cloudApi(action,k,input)
 if(!s||!live(s))return
 if(s.phase==='error'&&s.reason&&!s.cleanup)throw Error(s.reason)
 if(guide?.bot&&action==='state'&&(guide.bot!==s.agent||guide.binding&&guide.binding!==s.binding)){
  throw Error(msg('api.connection_changed'))
 }
 if(action==='state'&&currentPanel?.querySelector('#botName')&&($('#botName').dataset.add==='1'||['new','disabled'].includes(s.phase))){
  $('#cloudError').textContent=''
  $('#guideStatus').textContent=msg('gw.unchanged')
  return
 }
 if(s.phase==='pairing'&&s.hasGuide){
  const saved=await cloudApi('guide',k,{bot:s.agent})
  if(saved.agent!==s.agent||saved.binding!==s.binding||!saved.code)throw Error(msg('api.connection_changed'))
  s=saved
 }
 if(!live(s))return
 if(action==='invite'&&s.agent&&!ticket)ticket=beginMember(k+':'+s.agent)
 if(k==='grok'){
  if(s.agent)grokAgent=s.agent
  if(['routine','verify','rejected','checking','recovery','ready','reconnect'].includes(s.phase))return grokSetup(s,ticket)
 }
 const refreshed=action==='state'&&!!guide
 const button=(op,label)=>deskButton(op,label,'primary',k)
 let body='',next=''
 if(s.cleanup||s.dotTools==='revoking'){
  body='<p role="alert">'+msg('join.cleanup')+'</p>'
 }else if(s.phase==='reconnect'){
  body=reconnectHelp(k,s)
  if(k==='dot'&&s.subscribed)next=button('event-test',msg('ui.test_wake_up'))
 }else if(s.phase==='local'){
  body='<p>'+msg('guide.publicAddress',{name:esc(p.name)})+'</p>'
 }else if(s.code){
  const prompt=msg('guide.'+k,{url:s.endpoint})+(k==='grok'&&s.binding?'\n\n'+routinePrompt(s):'')
  body=`<p>${msg(k==='grok'?'guide.stepsGrok':'guide.stepsDot')}</p><textarea aria-label="${msg('ui.instructions')}" readonly rows="4" hidden>${esc(prompt)}</textarea>
  ${k==='grok'?'<small>'+msg('guide.grokAccount')+'</small>':''}
  <details><summary>${msg('guide.manualFallback')}</summary><div class="codeRow"><code>${esc(s.code)}</code>${deskButton('copy-code',msg('guide.code'),'softBtn',k)}</div>
  <small>${msg('ui.expires')} ${esc(new Date(s.expires).toLocaleString(locale,{timeZone:state.zone,hourCycle:'h23'}))}</small>
  </details>`
  next=button('cloud-copy',msg(k==='grok'?'gw.onboard':'ui.copy_instructions'))
 }else if(['new','pairing','disabled'].includes(s.phase)){
  body=`<p>${msg(k==='grok'?'guide.stepsGrok':'guide.stepsDot')}</p>`
  if(k==='grok'&&s.phase!=='pairing'){
   const adding=action==='add-bot'
   body+=`<label>${msg('guide.routing_label')}<select id="botRoute"><option value="shared">${msg('guide.unified')}</option><option value="named" ${adding?'selected':''}>${msg('guide.named')}</option></select></label>
   <label id="botLabel" ${adding?'':'hidden'}>${msg('ui.bot_name')}<input autocomplete="off" id="botName" data-add="${adding?'1':''}" maxlength="100" ${adding?'required':''} placeholder="${msg('guide.name')}"></label>`
  }
  if(s.phase==='pairing')body+=("<small>"+msg('ui.a_new_code_invalidates_the_old_one')+"</small>")
  next=button('invite',s.phase==='pairing'?msg('ui.regenerate'):msg('ui.generate_instructions'))
 }else if(k==='dot'&&s.phase==='subscribe'&&s.subscribed){
  body='<p>'+msg('join.subscribed')+'</p>'
  next=button('event-test',msg('ui.test_wake_up'))
 }else if(k==='dot'&&['expired','subscribe'].includes(s.phase)){
  body='<p>'+msg('ui.dot_subscribe')+'</p><textarea hidden readonly rows="4" aria-label="'+msg('ui.instructions')+'">'+esc(msg('ui.dot_renew'))+'</textarea>'
  next=button('cloud-copy',msg('ui.copy_instructions'))
 }else{
  if(s.phase!=='ready')body=`<p>${esc(({checking:msg('ui.checking_wake_up_status'),subscribe:msg('ui.subscribe_to_paperclip_events_in_dot_then'),approval:msg('ui.approve_the_member_in_paperclip_first')})[s.phase]||msg('ui.check_paperclip_authorization_and_retry'))}</p>`
 }
 if(s.phase==='approval'&&s.approvalId){
  body='<p>'+msg('ui.pending_approval')+'</p>'
  next=deskButton('open-approval',msg('hub.approval'),'primary',s.approvalId)
 }
 if(s.phase==='ready'&&!s.cleanup){
  if(s.dotTools==='installed')body+='<p role="status">'+msg('join.installed')+'</p>'
  if(s.dotTools==='sent')body+='<p role="status">'+msg('join.installPending')+'</p>'
  if(k==='dot'&&s.offerDotTools&&!['sent','installed','revoking'].includes(s.dotTools)){
   body+='<p>'+esc(msg('ui.dot_tools_scope'))+'</p>'
   next=button('install-dot',msg('ui.dot_tools_install'))
  }
  if(view==='team'||$('#dotBoard'))next+=button('to-'+k,msg('ui.open_chat'))
 }
 cxModal(msg('ui.connect_2')+esc(s.name||p.name),`<div id="cloudGuide" data-renew="${s.phase==='pairing'&&typeof s.binding==='string'&&s.binding?k:''}" data-bot="${esc(s.agent||'')}" data-binding="${esc(s.binding||'')}">${cloudPill(s.phase)}<small role="status" id="guideStatus">${refreshed?msg('ui.checked'):''}</small>${body}<div role="alert" class="bad" id="cloudError"></div><div class="memberActions">${deskButton('cloud',refreshMark+msg('ui.check_again'),'softBtn',k)}${next}</div>${s.agent&&s.binding&&!s.busy&&($('.roster')||s.cleanup)?deskButton('remove-cloud',msg('ui.disconnect_2'),'softBtn resetRole',k):''}</div>`)
 const route=$('#botRoute'),name=$('#botName')
 if(route){
  const initialRoute=route.value
  route.onchange=()=>{
   const named=route.value==='named'||name.dataset.add==='1'
   $('#botLabel').hidden=!named;name.required=named
  }
  protectDraft(route.closest('dialog'),'[data-desk=close]',()=>!!name.value.trim()||route.value!==initialRoute)
 }
 if(action!=='state')detect(k)
 const panel=$('#cloudGuide')
 panel.ticket=ticket
 guidePhase(panel,k,s)
 if(s.code||['expired','subscribe','checking','approval','pairing'].includes(s.phase)){
  let timer,reading=false
  const until=Date.now()+120000
  panel.resumePoll=()=>{if(!reading){clearTimeout(timer);poll()}}
  const poll=async()=>{
   if(!panel.isConnected||!panel.closest('dialog')?.open)return
   reading=true
   const status=await detect(k)
   reading=false
   if(!panel.isConnected||!panel.closest('dialog')?.open)return
   const feedback=panel.querySelector('#guideStatus')
   if(status.phase!=='error'&&s.agent&&(status.agent!==s.agent||s.binding&&status.binding!==s.binding)){
    panel.innerHTML='<p class="bad" role="alert">'+msg('api.connection_changed')+'</p>'
    panel.dataset.phase='error';if(panel.ticket)memberFeedback(panel.dataset.member,'failed',{ticket:panel.ticket})
    return
   }
   if(status.phase==='error'){
    feedback.textContent=status.reason||msg('ui.check_failed')
    if(panel.ticket)memberFeedback(panel.dataset.member,'failed',{ticket:panel.ticket})
   }
   else if(feedback.textContent!==msg('ui.checked')&&feedback.textContent){
    feedback.textContent=''
    guidePhase(panel,k,status)
   }
   if(status.phase!=='error'&&(status.phase!==s.phase||!!status.subscribed!==!!s.subscribed||
      s.phase==='pairing'&&(!!s.code!==!!status.hasGuide||s.binding!==status.binding))){
    try{await cloudModal(k,'state',s.agent||'');if(!panel.isConnected)return}
    catch(ex){if(panel.isConnected)panel.querySelector('#cloudError').textContent=ex.message}
   }
   if(Date.now()<until)timer=setTimeout(poll,4000)
   else feedback.textContent=msg('gw.paused')
  }
  timer=setTimeout(poll,4000)
 }
}

async function syncDesk(pcOnly=false){
 clearTimeout(deskTimer)
 const binding=$('#cxBinding')
 if(!binding)return
 const due=$('.enrollGrid')?Date.now()-cloudAt>5000:!binding.innerHTML||Date.now()-cloudAt>15000
 if(!pcOnly&&!$('#cxBoard')&&!$('#cxDialog[open]')&&due)loadMembers()
 if(!pcOnly&&view==='team'&&(!binding.innerHTML||Date.now()-healthAt>30000))assistantHealth()
 const seq=++latestDesk
 if(memberRestricted()){
  if(!binding.querySelector('.httpsMember'))binding.innerHTML=restrictedCard('codex')
  return
 }
 try{
  const data=await desktopApi('status')
  if(seq!==latestDesk||!binding.isConnected)return
  if(!overviewData||cxDevice!==data.device?.code){
   cxReceipts.clear()
   if($('#cxPrompt'))delete $('#cxPrompt').dataset.key
   groupInit=false;collapsedSections.clear();openGroups.clear();cxModels.clear();cxEfforts.clear();cxSpeeds.clear();cxDrafts.clear();lastNativeSettings.clear()
   cxDevice=data.device?.code;selectedRoot=selectedThread=pendingThread=cxHistoryState='';cxHistory=[];historySeq++
  }
  overviewData=data;renderBinding(data);showConversation()
  if($('#cxBoard')&&cxHistoryState===waitingHistory&&data.device?.online&&!cxCurrent()&&selectedThread)selectConversation(selectedThread)
  return data
 }catch(e){
  if(seq!==latestDesk||!binding.isConnected)return
  const opening=$('#cxOpening')
  if($('.enrollGrid')){
   delete binding.dataset.last
   binding.innerHTML=`<b>${msg('ui.local_codex')}</b><p role="alert">${esc(e.message)}</p>${deskButton('probe-pc',msg('ui.check_again'),'softBtn')}`
   return {phase:'error'}
  }
  if(!opening)throw e
  opening.innerHTML=`<div class="cxReadError" role="alert"><span>${esc(e.message)}</span>${deskButton('retry-list',refreshMark+msg('ui.check_again'),'softBtn')}</div>`
 }finally{
  if(seq===latestDesk&&binding.isConnected)deskTimer=setTimeout(()=>syncDesk().catch(error),cxCurrent()?1200:3200)
 }
}
// The desktop accepts one job at a time. Finish polling it before requesting the latest selection.
const waitingHistory=Symbol('waitingHistory')
let historyRead=Promise.resolve()
async function readHistory(root,thread){
 const job=await desktopApi('history',{root,thread,code:cxDevice})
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
 $('#cxPrompt').value=cxDrafts.get(cxKey())?.text||''
 if(!tid||!request){showConversation();return}
 if(cxCurrent()||!overviewData.device?.online){cxHistoryState=waitingHistory;showConversation();return}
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
function guide(){
 if(overviewData?.device){
  cxModal(msg('guide.reconnect_pc'),`<div id="cxGuide"><p>${msg('join.restart')}</p>${refreshControl()}</div>`)
  return
 }
 if(!state.desktopHash)throw Error(msg('ui.codex_connector_missing_check_installation'))
 const base=state.site?.origin||location.origin
 if(!/^(?:https:\/\/[a-z0-9.-]+|http:\/\/(?:127\.0\.0\.1|localhost))(?::\d+)?$/i.test(base)||!/^[a-f0-9]{64}$/i.test(state.desktopHash))throw Error(msg('api.host'))
 cxModal(msg('ui.connect_local_codex'),`<div id="cxGuide">
  <label>${msg('join.scope')}<select id="joinScope">
   <option value="current">${msg('join.current')}</option><option value="path">${msg('join.path')}</option><option value="all">${msg('join.all')}</option>
  </select></label>
  <input id="joinPath" aria-label="${msg('join.path')}" placeholder="D:\\Projects\\Demo" autocomplete="off" hidden>
  <label>${msg('join.permissions')}<select id="joinMode"><option value="read">${msg('join.read')}</option><option value="write">${msg('join.write')}</option></select></label>
  <small id="joinHint"></small><p>${msg('ui.send_these_instructions_in_any_desktop_codex')}</p>
  <textarea id="cxPromptText" aria-label="${msg('ui.instructions')}" readonly rows="4"></textarea>
  <div class="row"><div id="guideState" role="status"></div>${deskButton('copy',msg('ui.copy_instructions'),'primary')}</div>
 </div>`)
 const scope=$('#joinScope'),path=$('#joinPath'),mode=$('#joinMode'),copy=$('#cxGuide [data-desk=copy]')
 function preview(){
  const all=scope.value==='all',custom=scope.value==='path',dir=path.value.trim()
  path.hidden=!custom
  const invalid=custom&&(!/^[a-z]:[\\/][^<>:"|?*\x00-\x1f]+$/i.test(dir)||dir.split(/[\\/]/).some(x=>x==='.'||x==='..')||!dir.slice(3).replace(/[\\/]/g,''))
  copy.disabled=invalid
  copy.textContent=msg('ui.copy_instructions')
  $('#guideState').textContent=invalid?msg('join.invalid'):''
  $('#joinHint').textContent=msg(all?'join.teamScope':'join.single')+' '+msg(mode.value==='read'?'join.readHint':all?'join.allWriteHint':'join.writeHint')
  const project=custom?"'"+dir.replaceAll("'","''")+"'":`"<${msg('join.absolute')}>"`
  const access=mode.value==='read'?' --read-only':all?'':' --writable'
  const args=(all?'--all-projects':'--project '+project)+access
  $('#cxPromptText').value=invalid?'':msg('guide.windows',{base,hash:state.desktopHash,args,scope:msg(all?'join.all':custom?'join.path':'join.resolve')})
 }
 scope.onchange=mode.onchange=path.oninput=preview
 preview()
}
async function copyGuide(button,text){
 await navigator.clipboard.writeText(text)
 if(!button.isConnected||text!==$('#cxPromptText').value)return
 waitingForPC=true;button.textContent=msg('ui.copied')
 if(overviewData)renderBinding(overviewData)
 $('#guideState').innerHTML=livePill(msg('ui.waiting_for_computer_2'),'pending')
}
root.addEventListener('input',e=>{
 if(e.target.id==='cxSearch')projectChoices(overviewData.device)
 if(e.target.id==='cxPrompt'){cxDrafts.set(cxKey(),{text:e.target.value});showConversation()}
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
 if(e.target.id==='cxEffort'){cxEfforts.set(cxKey(),e.target.value);paintDials($('.cxOptions'))}
 if(e.target.id==='cxSpeed'){cxSpeeds.set(cxKey(),e.target.value);showConversation()}
 if(e.target.name==='memory'||e.target.name==='historyImport'){
  const options=e.target.closest('.cxMemoryOptions')
  if(!options)return
  const box=options.closest('#cxBinding'),target=box&&pairMemoryTarget(overviewData)
  if(target&&e.target.name==='memory'&&!e.target.checked){
   const history=options.querySelector('[name=historyImport]')
   if(history)history.checked=false
  }
  pcMemoryInput(options.closest('#cxManageMemory')||options)
  if(target)box.memoryDraft={target,choices:pcMemoryChoices(options)}
 }
})
root.addEventListener('click',async e=>{
 const b=e.target.closest('[data-desk]')
 if(!b||b.disabled)return
 const {desk:k,id}=b.dataset
 try{
 if(k==='resume-site'){
  return await showPanel('team:'+id)
 }
 if(k==='copy-endpoint'){
  const field=b.parentElement.querySelector('code')
  try{await navigator.clipboard.writeText(field.textContent);b.textContent=msg('ui.copied')}
  catch{window.getSelection().selectAllChildren(field);b.textContent=msg('join.manualCopy')}
  return
 }
 if(k==='https')return await window.openSiteSettings()
 if(k==='retry-list'){
  $('#cxOpening').innerHTML=cxLoading(msg('ui.loading_chat_list'))
  return await syncDesk()
 }
 if(k==='refresh'){
  const initial=b.innerHTML
  b.disabled=true;b.innerHTML=refreshMark+msg('ui.checking')
  try{
   await Promise.all([syncDesk(true),assistantHealth(),loadMembers()])
  }finally{
   b.innerHTML=initial;b.disabled=false
  }
  return
 }
 if(k==='probe'||k==='probe-pc'){
  b.disabled=true;b.innerHTML=refreshMark+msg('ui.checking')
  try{
   const agent=b.closest('[data-platform]')?.dataset.bot
   const target=(k==='probe'?id:'codex')+(agent?':'+agent:'')
   const ticket=beginMember(target)
   let status
   try{status=k==='probe'?await detect(id):await syncDesk(true)}
   catch(e){if(ticket)memberFeedback(target,'failed',{ticket});throw e}
   if(ticket&&status){
    const ready=k==='probe'?status.phase==='ready':status.device?.online
    if(!agent||status.agent===agent)memberFeedback(target,ready?'completed':status.phase==='error'?'failed':'waiting',{ticket})
   }
   if(!b.isConnected)return
   if(status?.phase==='error'){b.textContent=msg('ui.check_failed');return}
   b.innerHTML=icon('check',16)+msg('ui.checked')
  }finally{setTimeout(()=>{b.disabled=false;b.innerHTML=refreshMark+msg('ui.check_again')},1200)}
  return
 }
 if(k==='open-approval'){
  $('#cxDialog')?.close()
  return await Portal.approval(id)
 }
 if(k==='remove-cloud'){
  const panel=$('#cloudGuide'),data={bot:panel.dataset.bot,binding:panel.dataset.binding}
  const dialog=panel.closest('dialog')
  if(!data.bot||!data.binding||panel.dataset.busy==='true')return
  const name=[providers[id].name,panel.dataset.name,data.bot].filter(Boolean).join(' · ')
  if(!await askConfirm(msg('join.remove',{name}),msg('join.withdraw'),msg('ui.disconnect_2'))||!dialog.open||!b.isConnected)return
  panel.inert=true
  const ticket=beginMember(panel.dataset.member)
  try{
   await cloudApi('disconnect',id,data)
   if(!dialog.open)return
   memberFeedback(panel.dataset.member,'completed',{ticket})
   dialog.close()
   await detect(id)
  }catch(ex){
   if(!dialog.open)return
   memberFeedback(panel.dataset.member,'failed',{ticket})
   panel.querySelector('#cloudError').textContent=ex.message
  }finally{panel.inert=false}
  return
 }
 if(k==='copy-code'||k==='cloud-copy'){
  const field=$(k==='copy-code'?'#cloudGuide code':'#cloudGuide textarea')
  try{await navigator.clipboard.writeText(field.value||field.textContent);b.textContent=msg('ui.copied')}
  catch{if(field.isConnected){field.hidden=false;window.getSelection().selectAllChildren(field);field.select?.();b.textContent=msg('join.manualCopy')}}
  return
 }
 if(['cloud','invite','event-test','install-dot','add-bot'].includes(k)){
  const label=b.innerHTML
  b.disabled=true;b.textContent=msg('ui.checking')
  const card=b.closest('[data-platform]')
  const expected=card?.dataset.bot||b.closest('#cloudGuide')?.dataset.bot||''
  try{await cloudModal(id,k==='cloud'?'state':k,expected)}
  catch(ex){
   if(!b.isConnected)return
   const context=memberContext()
   const ticket=$('#cloudGuide')?.ticket
   if(context&&ticket)memberFeedback(context.id,'failed',{ticket})
   if($('#cloudError'))$('#cloudError').textContent=ex.message;else error(ex)
  }
  finally{b.disabled=false;b.innerHTML=label}
  return
 }
 if(k==='close'){
  const dialog=b.closest('dialog')
  return dialog?.requestClose?dialog.requestClose():dialog?.close()
 }
 if(k==='guide')return guide()
 if(k==='channels')return await go('channels')
 if(k==='verify'||k==='members'){
  return perform(b,async()=>{
   await go(k==='verify'?'verify':'check')
   if(k==='members'&&id==='codex')$('#cxBinding')?.scrollIntoView({block:'nearest'})
   if(k==='members'&&id&&Object.hasOwn(providers,id.split(':')[0])){
    const target=await memberTarget(id)
    target?.scrollIntoView({block:'nearest'})
   }
  })
 }
 if(k==='switch')return $('#cxBoard').classList.toggle('choose')
 if(k==='copy'){
  const prompt=$('#cxPromptText')
  try{await copyGuide(b,prompt.value)}catch{prompt.select();b.textContent=msg('join.manualCopy')}
  return
 }
 if(['to-hermes','to-workbench','to-codex','to-dot','to-grok'].includes(k)){
  const target=b.closest('#cloudGuide,[data-platform]')?.dataset.bot
  if(floating)await closeFloat()
  await choiceQueue
  if(k==='to-grok'&&target)grokAgent=target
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
  cxModal(msg('ui.local_codex'),`<div id="cxManage" data-code="${esc(d.code)}"></div>
   <section id="cxManageMemory" aria-label="${msg('ui.cx_memory')}">
    <small role="status"></small>
    <div data-cx-memory-fields></div>
    <small data-cx-history-note aria-live="polite" hidden></small>
    <div data-cx-memory-help hidden><small></small>${refreshControl()}</div>
    <div class="memberActions">${deskButton('memory',msg('ui.cx_memory_save'),'softBtn',d.code)}</div>
    <p role="alert" class="bad" hidden></p>
   </section>`,'cxManageDialog')
  managePC(d)
  const modelPanel=$('#cxManage'),memoryPanel=$('#cxManageMemory')
  protectDraft(modelPanel.closest('dialog'),'[data-desk=close]',()=>
   !modelPanel.inert&&modelPanel.querySelector('select').value!==modelPanel.dataset.model||
   !memoryPanel.busy&&JSON.stringify(pcMemoryChoices(memoryPanel))!==memoryPanel.savedChoices)
  return
 }
 if(k==='memory'){
  if(d?.code!==id)throw Error(msg('join.changed'))
  const panel=$('#cxManageMemory'),problem=panel.querySelector('[role=alert]')
  const choices=pcMemoryChoices(panel)
  panel.busy=panel.querySelector('fieldset').disabled=b.disabled=true
  problem.hidden=true
  try{
   const saved=await desktopApi('memory',{code:id,...choices})
   if(!panel.isConnected)return
   if(saved.device?.code!==id)throw Error(msg('join.changed'))
   const checked=await syncDesk(true)
   if(panel.isConnected&&checked?.device?.code!==id)throw Error(msg('join.modelCheck'))
  }catch(ex){
   if(!panel.isConnected)return
   // Check the existing result first if the write may have succeeded.
   let checked
   if(!ex.status||ex.status>=500)checked=await syncDesk(true).catch(()=>null)
   if(!panel.isConnected)return
   const actual=checked?.device
   if(actual?.code!==id||actual.memory!==(choices.memory==='1')||
      choices.historyImport==='1'&&!actual.historyImport&&!actual.historyImported){
    problem.textContent=ex.message
    problem.hidden=false
   }
  }finally{
   panel.busy=panel.querySelector('fieldset').disabled=false
   if(overviewData?.device?.code===id)managePCMemory(overviewData.device)
   pcMemoryInput(panel)
  }
  return
 }
 if(k==='default-model'){
  const box=$('#cxManage'),model=$('#cxDefault').value
  if(d.code!==id||model&&!d.models?.includes(model))throw Error(msg('join.cxCatalog'))
  box.inert=true
  try{
   const saved=await desktopApi('default-model',{model,code:id})
   if(!box.isConnected)return
   if(saved.defaultModel!==model)throw Error(msg('api.connection_changed'))
   try{await syncDesk(true)}
   catch{if(box.isConnected)$('#cxModelNote').textContent=msg('join.modelCheck');return}
   if(box.isConnected)$('#cxModelNote').textContent=msg('join.modelSaved')
  }finally{box.inert=false}
  return
 }
 if(k==='follow'){
  const busy=cxCurrent(),input=$('#cxPrompt'),prompt=input.value.trim(),key=cxKey()
  if(!busy||!prompt||$('#cxFollow').hidden)return
  const draft=cxDrafts.get(key),epoch=sessionEpoch
  b.disabled=true;b.dataset.sending='1'
  try{
   await desktopApi('followup',{id:busy.id,code:d.code,mode:$('#cxFollow').value,prompt})
   if(epoch===sessionEpoch&&overviewData?.device?.code===d.code)settleDraft(key,draft)
   await syncDesk()
  }finally{b.dataset.sending='';showConversation()}
  return
 }
 if(k==='approve'){
  const box=b.closest('#cxBinding')
  const request=overviewData?.request
  if(request?.code!==id)throw Error(msg('join.changed'))
  const options=box.querySelector('.cxMemoryOptions'),choices=pcMemoryChoices(options),draft=box.memoryDraft
  options.disabled=true
  b.disabled=true
  const ticket=beginMember('codex')
  try{
   await desktopApi('approve',{code:id,...choices});approvedPC={code:id,ticket,epoch:sessionEpoch}
   if(box.memoryDraft===draft)delete box.memoryDraft
  }
  catch(ex){
   if(!b.isConnected)return
   if(ticket)memberFeedback('codex','failed',{ticket})
   let problem=b.parentElement.querySelector('[role=alert]')
   if(!problem){problem=document.createElement('small');problem.setAttribute('role','alert');b.before(problem)}
   problem.textContent=ex.message
   return
  }
  finally{b.disabled=options.disabled=false;pcMemoryInput(options)}
 }
 if(k==='forget'){
  const shown=$('#finish')?(await desktopApi('status')).device:d
  if(!b.isConnected||id!==shown?.code)throw Error(msg('join.changed'))
  const dialog=b.closest('dialog')
  if(!await askConfirm(msg('ui.disconnect_codex_chats_and_project_files_will'),shown.machine+' · '+msg('join.disconnect',{code:id})))return
  const current=await desktopApi('status')
  if(!b.isConnected||current.device?.code!==id||(!$('.roster')&&current.device.online))throw Error(msg('join.changed'))
  const busy=current.device.busy||current.tasks.some(t=>ongoing(t)||t.followups?.some(f=>f.state==='pending'))
  if(busy&&current.device.online)throw Error(msg('api.pending'))
  if(busy&&!await askConfirm(msg('join.abandon'),shown.machine+' · '+id,msg('ui.disconnect_2')))return
  if(!b.isConnected||!$('#finish')&&overviewData?.device?.code!==id)return
  b.disabled=true
  try{
   try{await desktopApi('forget',{code:id,...(busy?{abandon:'1'}:{})})}
   catch(e){
    // The status list excludes private team work, so only the server can confirm this conflict.
    if(busy||current.device.online||e.code!=='api.wait_task'||!b.isConnected)throw e
    if(!await askConfirm(msg('join.abandon'),shown.machine+' · '+id,msg('ui.disconnect_2'))||!b.isConnected)return
    await desktopApi('forget',{code:id,abandon:'1'})
   }
   dialog?.close()
  }
  finally{b.disabled=false}
  if($('#finish'))return await check()
 }
 if(k==='reconcile'||k==='cancel-followup'){
  b.disabled=true
  try{await desktopApi(k,{id,code:d.code});await syncDesk(true)}finally{b.disabled=false}
  return
 }
 if(k==='stop'){
  const t=cxCurrent()
  if(!t||!['assigning','queued','working'].includes(t.state))return
  await desktopApi('stop',{id:t.id,code:d.code})
 }
 if(k==='edit-send'){
  const key=cxKey(),saved=cxReceipts.get(key)
  if(saved&&await askConfirm(msg('join.reviewWarning'))&&b.isConnected&&cxReceipts.get(key)===saved){
   cxReceipts.delete(key);showConversation()
  }
  return
 }
 if(k==='send'||k==='check-send'){
  const receipt=cxReceipts.get(cxKey())
  const prompt=receipt?.data.prompt||$('#cxPrompt').value.trim()
  if(!prompt||pendingSend||!d||!!receipt!==(k==='check-send')||!receipt&&(cxCurrent()||cxHistoryState||!d.online))return
  const project=selectedRoot
  if(!project){projectPicker();return}
  pendingSend=true;showConversation()
  const dest=selectedThread,scope=selectedRoot,selection=historySeq
  try{
   const draftId=cxKey()
   const draft=receipt?receipt.draft:cxDrafts.get(draftId)
   const data=receipt?{...receipt.data,checkOnly:'1'}:{prompt,thread:dest,root:project,code:d.code,requestId:memberRequestId(),...sendOptions()}
   const epoch=sessionEpoch
   let task
   try{
    task=await desktopApi('send',data)
    if(!task?.id)throw Error(msg('join.cxUnconfirmed'))
   }
   catch(e){
    if(epoch!==sessionEpoch||d.code!==overviewData?.device?.code)return
    if(e.status<500&&e.code!=='api.paperclip_task')throw e
    if(!receipt)cxReceipts.set(draftId,{data,draft})
    await syncDesk(true)
    return
   }
   if(epoch!==sessionEpoch||d.code!==overviewData?.device?.code)return
   cxReceipts.delete(draftId)
   const settled=settleDraft(draftId,draft)
   if(settled&&selection===historySeq&&dest===selectedThread&&scope===selectedRoot)pendingThread=task.id
  }finally{pendingSend=false;showConversation()}
 }
 await syncDesk()

 }catch(ex){
  const dialog=b.closest('dialog')
  if(dialog?.open){
   let alert=dialog.querySelector('[data-desk-error]')
   if(!alert){alert=document.createElement('p');alert.dataset.deskError='';alert.setAttribute('role','alert');dialog.append(alert)}
   alert.textContent=ex.message
  }else if(b.isConnected)error(ex)
  showConversation()
 }

})




document.addEventListener('click',e=>{
 for(const box of document.querySelectorAll('.agentMenu[open]'))if(!box.querySelector('summary').contains(e.target))box.open=false
})
document.addEventListener('keydown',e=>{
 if(e.key==='Escape')for(const box of document.querySelectorAll('.agentMenu[open]')){box.open=false;box.querySelector('summary').focus()}
})

// Use the signed-in owner's outstanding invite and Paperclip's native consent.
function refreshPairLanguage(){
 const pair=$('#start .pairPage')
 if(!pair)return
 const label=msg('guide.authorize')
 pair.querySelector('h1').textContent=label
 document.title=label+' · 知衍 Cogniva'
 pair.querySelector('#grantPreview')?.setAttribute('aria-label',label)
 const placeholder=pair.querySelector('#pendingAgent option[disabled]')
 if(placeholder)placeholder.textContent=`— ${msg('ui.connect_members')} —`
 for(const el of pair.querySelectorAll('[data-pair-text]'))el.textContent=msg(el.dataset.pairText)
}
translations.push(refreshPairLanguage)

async function pairPage(id,prior=null){
 if(memberRestricted())return location.replace('/')
 const epoch=sessionEpoch
 let page=generation
 const current=()=>epoch===sessionEpoch&&page===generation
 const manual=()=>current()&&location.replace(location.pathname+'?manual=1')
 const base='/api/dot-mcp/requests/'+id
 const native=async(path,code)=>{
  const response=await fetch(base+path,{credentials:'omit',cache:'no-store',redirect:'error',
   ...(code?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({pairingCode:code})}:{})})
  if(!response.ok)throw Error(msg('guide.invalid'))
  return response.json()
 }
 const draw=content=>{
  frame(content,msg('guide.authorize'));page=generation
  $('#start .main').classList.add('pairPage')
  refreshPairLanguage()
 }
 const actions=`<button class="softBtn" id="manualPair" data-pair-text="guide.manual_pair" hidden></button><button class="softBtn" id="readAgain" data-pair-text="ui.check_again"></button>`
 const wire=()=>{
  $('#manualPair').onclick=manual
  $('#readAgain').onclick=()=>current()&&pairPage(id,prior)
 }
 draw('<p data-pair-text="ui.checking"></p>')
 try{
  const req=await native('')
  if(!current())return
  if(!req.agentConnection||req.id!==id||!req.redirectOrigin||!req.redirectOrigin.startsWith('https://'))return manual()
  const items=(await api('members/pending',{})).items
  if(!current())return
  if(!items.length||items.some(item=>item.kind!=='dot'&&item.kind!=='grok'))throw Error()
  function pendingLabel(item){
   const kind=item.kind==='dot'?'Dots':'Grok Bot',label=memberLabel(items,item)
   return !label||kind===label?kind:kind+' · '+label
  }
  const client=`<b>${esc(req.clientName)}</b><p>${esc(req.clientOrigin||req.redirectOrigin)}</p>
   ${req.clientOrigin&&req.clientOrigin!==req.redirectOrigin?`<small><span data-pair-text="guide.callback"></span> ${esc(req.redirectOrigin)}</small>`:''}`
  draw(`${client}<label><span data-pair-text="ui.connect_members"></span><select id="pendingAgent">${items.length>1||prior?'<option value="" disabled selected></option>':''}${items.map((item,i)=>`<option value="${i}">${esc(pendingLabel(item))}</option>`).join('')}</select></label>
   <div id="grantPreview" role="region"></div><div class="row actions">${actions}<button class="primary" id="grantApprove" data-pair-text="guide.allow" disabled></button></div>`)
  const select=$('#pendingAgent'),preview=$('#grantPreview'),approve=$('#grantApprove')
  wire()
  if(prior){
   const index=items.findIndex(item=>item.kind===prior.kind&&item.agent===prior.agent&&item.binding===prior.binding)
   select.value=index<0?'':String(index)
  }
  $('#readAgain').onclick=()=>current()&&pairPage(id,select.value===''?null:items[Number(select.value)])
  let grant,timer,seq=0
  const remaining=guide=>Date.parse(guide.expires)-Date.now()-15000
  const previewStatus=key=>{
   preview.textContent=key?msg(key):''
   if(key)preview.dataset.pairText=key
   else delete preview.dataset.pairText
  }
  const invalid=()=>{
   if(!current())return
   grant=null;approve.disabled=true;$('#manualPair').hidden=false;previewStatus('guide.invalid')
  }
  const show=async()=>{
   if(!current())return
   const n=++seq
   clearTimeout(timer)
   grant=null;approve.disabled=true;$('#manualPair').hidden=true
   previewStatus(select.value===''?'':'ui.checking')
   if(select.value==='')return
   try{
    const row=items[Number(select.value)]
    const guide=await api('members/guide',{provider:row.kind,bot:row.agent})
    if(!current()||n!==seq)return
    if(!(remaining(guide)>0)||!guide.code||guide.binding!==row.binding||guide.agent!==row.agent)throw Error()
    const info=await native('/dot-pairing/preview',guide.code)
    if(!current()||n!==seq)return
    const provider=row.kind==='grok'?'grok_bot':'openai_dot'
    if(!(remaining(guide)>0)||info.agent?.id!==row.agent||info.providerKind!==provider)throw Error()
    delete preview.dataset.pairText
    preview.innerHTML=`<p><b>${esc(info.company.name)} · ${esc(info.agent.name)}</b></p>
    <p>${esc(info.permissions)}</p><small>${esc(info.accessDuration)}</small>`
    preview.scrollTop=0
    preview.tabIndex=preview.scrollHeight>preview.clientHeight?0:-1
    grant=guide;approve.disabled=false;$('#manualPair').hidden=true
    timer=setTimeout(invalid,remaining(guide))
   }catch{if(n===seq)invalid()}
  }
  select.onchange=show
  approve.onclick=async()=>{
   if(!current()||!grant||approve.disabled)return
   clearTimeout(timer)
   if(!(remaining(grant)>0))return invalid()
   approve.disabled=select.disabled=$('#readAgain').disabled=$('#manualPair').disabled=true
   try{
    const dest=new URL((await native('/dot-pairing',grant.code)).redirectUrl)
    if(!current())return
    if(dest.protocol!=='https:'||dest.origin!==req.redirectOrigin)throw Error()
    location.replace(dest.href)
   }catch{if(current()){invalid();$('#readAgain').disabled=$('#manualPair').disabled=select.disabled=false}}
  }
  if(prior&&select.value==='')invalid()
  else await show()
 }catch{
  if(!current())return
  draw(`<p role="alert" data-pair-text="guide.invalid"></p><div class="row actions">${actions}</div>`)
  wire();$('#manualPair').hidden=false
 }
}
