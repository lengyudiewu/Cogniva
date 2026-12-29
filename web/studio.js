'use strict'
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const studio=(path,d={})=>api('studio/'+path,d)
const cfg=()=>state?.assistant||{}
const active=()=>cfg().active&&cfg().profile&&cfg().model
let platforms={weixin:msg('ui.wechat'),feishu:msg('ui.feishu'),telegram:'Telegram'}
translations.push(()=>{platforms={weixin:msg('ui.wechat'),feishu:msg('ui.feishu'),telegram:'Telegram'}})
const act=(x,label,cls='link',value='')=>`<button type="button" class="${cls}" data-x="${x}" data-v="${esc(value)}">${label}</button>`
const field=(label,k,v='',ph='',type='text',required=true,maxLength='')=>`<label>${label}<input ${type==='password'?secretAttrs:`type="${type}" autocomplete="off"`} name="${k}"  value="${esc(v)}" placeholder="${esc(ph)}" ${required?'required':''} ${maxLength?`maxlength="${maxLength}"`:''}></label>`
const portrait=(p=cfg().profile)=>`<img class="portrait" alt="" src="${esc(p?.avatar||'/hermes.png')}">`
const workPortrait=(src=cfg().workAvatar)=>`<span class="workPortrait${src?' customPhoto':''}">${portrait({avatar:src})}<i>${icon('settings',12)}</i></span>`
const workLauncher=()=>`<button type="button" class="orb" data-x="float" aria-label="${esc(cfg().workName||msg('ui.role_workbench'))}">${workPortrait()}</button>`
const persona=()=>floating||chatMode==='workbench'?'workbench':'personal'
const chatPortrait=()=>persona()==='workbench'?workPortrait():portrait()
const chatName=()=>persona()==='workbench'?(cfg().workName||msg('ui.role_workbench')):(cfg().profile?.name||msg('ui.assistant'))
const heading=()=>`<div class="identity">${chatPortrait()}<b>${esc(chatName())}</b></div>`
const assistants=[{id:'hermes',name:'Hermes',description:'ui.chat_coordinate_tasks_and_deliver_updates'}]
function assistantCard(){
 return `<div role="radiogroup" aria-label="${msg('ui.server_assistant')}">${assistants.map((a,i)=>
  `<label class="option assistantChoice"><input type="radio" name="assistant" value="${a.id}" ${i===0?'checked':''}>${portrait()}<span><strong>${a.name}</strong><small>${msg(a.description)}</small></span></label>`).join('')}</div>`
}
function healthItems(data={}){
 const labels={database:msg('ui.database'),paperclip:'Paperclip',openviking:'OpenViking',openbao:'OpenBao',assistant:msg(Object.keys(cfg().channels||{}).length?'ui.assistant_channels_2':'ui.assistant')}
 return Object.entries(names).map(([key,title])=>{
  const ok=data[key],status=ok===false?msg('ui.unavailable'):ok?msg('ui.ready'):msg('ui.checking')
  return `<span class="state ${ok===false?'bad':ok?'good':''}" title="${title} · ${status}" aria-label="${title} · ${status}">${labels[key]||title}${ok===false?msg('ui.unavailable_2'):''}</span>`
 }).join('')
}
function healthCard(){
 return `<section class="health"><h2>${msg('ui.core_services')}</h2><div id="health">${healthItems()}</div>${act('refresh',msg('ui.check_again'),'softBtn')}</section>`
}
let memberPage=0
function teamRoster(){
 if(view==='home'&&Portal.members())return Portal.members()
 const people=Array.isArray(state?.members)?state.members.slice():[]
 people.push(...(state?.cloudMembers||[]))
 if(active())people.unshift({assistant:true,name:cfg().profile.name,avatar:cfg().profile.avatar,platform:'Hermes',model:cfg().model.id})
 return people
}
function memberTile(item){
 const name=esc(item.name),platform=item.platform==='本地'?msg('ui.local'):esc(item.platform)
 const role=item.role||({'本地':'codex','Grok Bot':'grok','Dots':'dot'})[item.platform]
 const photo=item.assistant||item.avatar?portrait(item):['codex','dot','grok'].includes(role)?memberPicture(role,role!=='codex'&&item.id?role+':'+item.id:''):`<span class="portrait monogram">${esc(item.name?.[0]||'A')}</span>`
 const detail=esc(item.task||item.model||msg('ui.no_tasks'))
 const status=item.assistant&&!item.status?("<span id=\"connection\" class=\"state wait\">"+msg('ui.checking')+"</span>"):
   `<span class="state ${item.status==='offline'?'bad':item.status==='busy'?'doing':item.status==='idle'?'idle':''}">${({busy:msg('ui.working'),idle:msg('ui.idle'),paused:msg('hub.paused'),waiting:msg('hub.waiting'),offline:msg('ui.offline')})[item.status]||msg('ui.unknown')}</span>`
 const content=`${photo}<span class="memberInfo">
 <span class="memberName"><b title="${name}">${name}</b>${platform&&platform!==name?`<small>${platform}</small>`:''}</span>
 <span class="memberDetail" title="${detail}">${detail}</span></span>${status}`
 const row=item.assistant
  ?`<button class="memberLine" type="button" data-x="chat" title="${msg('ui.open_chat')}" aria-label="${msg('ui.open_named_chat',{name})}">${content}</button>`
  :`<button class="memberLine" type="button" data-act="team" title="${msg('ui.members_and_tasks')}">${content}</button>`
 return `<article class="member">${row}</article>`
}
function teamCard(){
 const n=teamRoster().length
 return `<section class="team"><div class="row"><h2>Agent ${msg('ui.activity')}${n?'<small>'+n+'</small>':''}</h2>
 <div class="pages" hidden><span aria-live="polite"></span><button data-page="-1" aria-label="${msg('ui.previous_members')}">${icon('arrow',16)}</button><button data-page="1" aria-label="${msg('ui.next_members')}">${icon('arrow',16)}</button></div></div>
 ${n?`<div class="members"></div>`:`<div class="empty">${icon('team',30)}<strong>${msg('ui.no_members_connected')}</strong>${act('manage',msg('ui.set_up_assistant')+icon('arrow',15))}</div>`}</section>`
}
function drawMembers(delta=0){
 const list=$('.team .members')
 if(!list)return
 const people=teamRoster(),n=people.length
 const size=Portal.limit('team')
 list.style.setProperty('--rows',size)
 const pages=Math.ceil(n/size)
 memberPage=Math.min(pages-1,Math.max(0,memberPage+delta))
 const start=memberPage*size
 list.innerHTML=people.slice(start,start+size).map(memberTile).join('')
 const pager=$('.team .pages')
 pager.hidden=pages<2
 pager.querySelector('span').textContent=(memberPage+1)+' / '+pages
 pager.querySelector('[data-page="-1"]').disabled=memberPage===0
 pager.querySelector('[data-page="1"]').disabled=memberPage===pages-1
}
root.addEventListener('click',e=>{
 const b=e.target.closest('.pages [data-page]')
 if(b)drawMembers(Number(b.dataset.page))
})


// A workspace can already be live when assistant installation is interrupted.
const resumeAssistant=()=>act('edit',msg('ui.set_up_assistant_2'),'softBtn','install')
const assistantScopes={both:'ui.scope_both',personal:'ui.scope_personal',workbench:'ui.scope_workbench',off:'ui.off'}
const optionValues=()=>cfg().assistantOptions||{compression:'both',review:'both'}
const optionKey=value=>value.compression+','+value.review
function assistantOptions(){
 const current=optionValues()
 const setting=(key,label,hint)=>`<label for="assistant-${key}">${msg(label)}</label>
  <select id="assistant-${key}" name="${key}" aria-describedby="hint-${key}">${Object.entries(assistantScopes).map(([scope,title])=>
   `<option value="${scope}" ${scope===current[key]?'selected':''}>${msg(title)}</option>`).join('')}</select>
  <small id="hint-${key}">${msg(hint)}</small>`
 return `<details id="assistantOptions" class="change"><summary>${msg('ui.assistant_options')}</summary>
  <form data-form="assistantOptions">
   ${setting('compression','ui.auto_compress','ui.auto_compress_hint')}
   ${setting('review','ui.auto_review','ui.auto_review_hint')}
   <p class="muted">${msg('ui.assistant_options_hint')}</p>
   <div class="row"><button type="button" class="link" data-defaults>${msg('ui.reset')}</button>
    <button type="submit" class="primary" disabled>${msg('ui.save')}</button></div>
   <small role="status" aria-live="polite"></small>
  </form></details>`
}
function studioSettings(){
 const a=cfg(),features=workFeatures()
 return `<section class="panel"><div class="row"><h2>${msg('ui.server_assistant')}</h2>${a.active?'':act('install',msg('ui.enable_hermes'),'primary')}</div>
 ${a.active?`<div class="option">${a.profile?avatarButton('personal',portrait()):portrait()}<div><b>${esc(a.profile?.name||'Hermes')}</b><small id="connection">${msg('ui.checking_connection')}</small></div><div class="profileActions">${a.profile?act('edit',msg('ui.profile'),'softBtn','profile'):resumeAssistant()}${act('restart',refreshMark+msg('ui.restart'),'softBtn')}${act('disable',msg('ui.disable'),'softBtn bad')}</div></div>
 ${active()?`<div class="service"><span>${msg('ui.channels_2')} <small>${Object.keys(a.channels||{}).map(k=>platforms[k]).join('、')||msg('ui.web_only')}</small></span>${act('edit',msg('ui.manage_channels'),'link','channels')}</div>${assistantOptions()}`:''}
 `:''}</section>
 ${Object.values(features).filter(f=>f.placement==='settings').map(f=>f.section()).join('')}`
}
let modelInfo=null,ticker,probeToken=0,avatar='',workAvatar='',meta={},pendingStep=''
function tick(fn,delay=1700){
 clearTimeout(ticker)
 const seq=generation
 ticker=setTimeout(()=>{if(seq===generation)fn().catch(error)},delay)
}
async function refresh(){return Portal.refresh()}
function httpSite(){
 const site=state?.site
 return site&&!siteSecure(site)?site.origin||site.domain||site.address||'http':''
}
function mountAccessNotice(){
 const site=httpSite()
 if(!site&&dismissedHttpSite)rememberHttpDismissal('')
 if(view!=='home'||!site||site===dismissedHttpSite)return
 $('#desk main').insertAdjacentHTML('afterbegin',`<div class="httpNotice" role="note">
  <span>${msg('ui.http_notice')}</span>
  ${act('configureHttp',msg('ui.http_configure'),'link')}
  <button type="button" data-x="dismissHttp" aria-label="${msg('ui.close')}">×</button></div>`)
}
async function mounted(){
 mountAccessNotice()
 clearTimeout(ticker)
 ensureModelRoles()
 if(view!=='chat'&&active()&&!$('#float'))root.insertAdjacentHTML('beforeend',`<div id="float">${workLauncher()}</div>`)
 window.MotionAvatar?.sync()
 return workFeatures()[view].mount?.()
}
async function mountChat(){
 if($('#dotBoard'))return mountRemote(chatMode)
 if($('#cxBoard'))return syncDesk()
 if(active())await openChat()
}
const assistantStatusText=s=>s?.online?msg('ui.hermes_connected'):s?.stage||msg('ui.connection_failed')
async function mountSettings(){
 const connection=$('#connection')
 if(!connection)return
 const form=$('#assistantOptions form')
 if(!form){
  const s=await studio('status')
  connection.textContent=assistantStatusText(s)
  return
 }
 const {compression,review}=form.elements
 const defaults=form.querySelector('[data-defaults]'),save=form.querySelector('[type=submit]'),note=form.querySelector('[role=status]')
 const value=()=>({compression:compression.value,review:review.value})
 const changed=()=>optionKey(value())!==optionKey(optionValues())
 let request=0,message=''
 function update(){
  save.disabled=!changed()
  defaults.disabled=compression.value==='both'&&review.value==='both'
  note.textContent=changed()?msg('ui.options_unsaved'):message
 }
 form.onchange=update
 defaults.onclick=()=>{compression.value=review.value='both';update()}
 async function checkOptions(ticket){
  if(!form.isConnected||ticket!==request)return
  try{
   let s=await (chatConnection()?refreshChatOptions(cfg().rev):studio('status'))
   if(!form.isConnected||ticket!==request)return
   if(s&&!s.online&&!s.failed){
    connection.textContent=s.stage||msg('ui.connecting')
    message=msg('ui.options_wait')
    update()
    s=await refreshChatOptions(cfg().rev)
    if(!form.isConnected||ticket!==request)return
   }
   connection.textContent=assistantStatusText(s)
   message=msg(s?.online&&s.assistantOptions&&optionKey(s.assistantOptions)===optionKey(optionValues())?'ui.options_ready':'ui.options_unconfirmed')
  }catch(e){
   if(ticket!==request)return
   message=msg('ui.options_unconfirmed')
   connection.textContent=e.message
  }
  update()
 }
 form.onsubmit=async e=>{
  e.preventDefault();e.stopPropagation()
  if(save.disabled||!changed())return
  const owner=cfg(),data={...value(),previous:optionKey(optionValues())}
  const ticket=++request
  const language=$('#language')
  if(language)language.disabled=true
  save.disabled=defaults.disabled=compression.disabled=review.disabled=true
  note.textContent=msg('ui.options_saving')
  try{
   await zoneQueue
   if(!form.isConnected)return
   const result=await studio('assistant-options',data)
   Object.assign(owner,result)
   refreshChatOptions(result.rev)
   if(!form.isConnected)return
   // Navigation compares the current selection with the last saved defaults.
   for(const field of [compression,review]){
    for(const option of field.options)option.defaultSelected=option.value===result.assistantOptions[field.name]
   }
   message=msg('ui.options_wait')
   connection.textContent=msg('ui.connecting')
   update()
   checkOptions(ticket)
  }catch(ex){
   update()
   note.textContent=ex.message
  }finally{
   if(language)language.disabled=false
   compression.disabled=review.disabled=false
  }
 }
 update()
 checkOptions(++request)
}
async function latest(){state=await api('state');if(!state)throw Error(msg('ui.please_sign_in_again'))
 if(cfg().active)names.assistant=msg('ui.assistant_channels');else delete names.assistant}
async function setupView(which,role='',valid=()=>true,nextState=state){
 if(which==='roles')which='model'
 if(which==='channels'&&!active()){
  if(!cfg().active)return state.step==='home'?workspace():choose()
  which=cfg().profile?'model':'install'
 }
 if(floating&&$('#start')&&state.step!=='home')await closeFloat()
 const seq=generation
 if(which==='profile')modelInfo=studio('info').catch(()=>null)
 if(which==='model'){
  const ready=await modelInfo
  modelInfo=null
  const info=ready?.catalog&&Object.keys(ready.catalog).length?ready:await studio('info')
  if(generation!==seq||!valid())return null
  const a=nextState.assistant
  if(role&&!Object.hasOwn(modelTargets(a,info.roles),role))return null
  meta=info
 }
 if(generation!==seq||!valid())return null
 state=nextState
 pendingStep=which
 modelRole='main'
 const wizard=state.step!=='home'
 const titles={profile:msg(wizard?'ui.meet_your_assistant':'ui.profile'),model:wizard?msg('ui.model_settings'):workFeatures().model?.name,channels:msg('ui.connect_channels'),install:msg('ui.install_hermes')}
 const tip={profile:msg('ui.shared_address'),model:cfg().active&&cfg().model?'':msg(cfg().active?'ui.models_tip':'ui.knowledge_tip'),channels:msg('ui.add_one_or_more_channels_or_use'),install:msg('ui.preparing_the_assistant_environment')}
 const body={profile:profileForm,model:modelPanel,channels:channelForm,install:progressForm}[which]()
 if(!wizard)showStudioSettings(titles[which],tip[which],body)
 else{
  page(`<div id="start" class="scenic">${morningSky}<div class="wrap"><div class="art">${brand}${lakeLight}</div><div class="flow setup">
  <div class="row subtle">${msg('ui.setup')}${logout}</div>
  <div class="main">${setupSteps(['install','profile','model','channels'].indexOf(which)+1)}
  <h1>${titles[which]}</h1><p class="lead" ${tip[which]?'':'hidden'}>${tip[which]}</p>${body}<p id="error" role="alert" hidden></p></div><small>知衍 Cogniva</small>
  </div></div></div>`,titles[which])
  $('.setup .actions')?.before($('#error'))
 }
 if(which==='install')return progress()
 if(which==='profile')initProfileForm()
 if(which==='model'){
  refreshModels()
  return modelTarget(role)
 }
 if(which==='channels'){
  // An existing control must never adopt a newer recipient from a background state read.
  $('#authPanel').bindings={...cfg().bindings}
  return pollChannels()
 }
}
function showStudioSettings(title,tip,html){
 let dialog=$('#studioSettingsDialog')
 const alert=$('#error')
 if(!dialog){
  dialog=document.createElement('dialog')
  dialog.id='studioSettingsDialog'
  dialog.dataset.studioSettings=''
  dialog.setAttribute('aria-labelledby','studioSettingsTitle')
  dialog.oncancel=e=>{e.preventDefault();closeStudioSettings().catch(error)}
  dialog.onclose=()=>removeStudioSettings(dialog)
  root.append(dialog)
 }
 alert?.remove()
 dialog.innerHTML=`<header class="row"><h2 id="studioSettingsTitle">${esc(title)}</h2>
 <button type="button" class="toggle" data-x="closeStudioSettings" aria-label="${msg('ui.close')}">${icon('close',18)}</button></header>
 <div class="studioSettingsBody"><p class="lead" ${tip?'':'hidden'}>${esc(tip)}</p>${html}</div>`
 if(alert){
  alert.hidden=true
  const content=dialog.querySelector('.studioSettingsBody')
  const actions=content.querySelector('.actions')
  if(actions)actions.before(alert)
  else content.append(alert)
 }
 if(!dialog.open)dialog.showModal()
 else dialog.querySelector('[data-x=closeStudioSettings]').focus()
}
function removeStudioSettings(dialog){
 if(!dialog.isConnected||dialog.open)return
 const note=dialog.querySelector('#error')
 if(note){
  note.hidden=true
  $('#desk main>.mobile')?.after(note)
 }
 dialog.dispatchEvent(new Event('studio-settings-closed'))
 dialog.remove()
}
async function closeStudioSettings(){
 const dialog=$('#studioSettingsDialog')
 if(!dialog?.open||$('#authPanel')?.dataset.busy)return
 if(dirtyForms(dialog.querySelectorAll('form'))&&!await canLeave())return
 if(!dialog.open)return
 dialog.close()
 removeStudioSettings(dialog)
}
function progressForm(){return `<div id="installStatus"></div><div class="row actions">${act('disable',msg('ui.skip_for_now'))}</div>`}
async function progress(){
 const box=$('#installStatus')
 if(!box||box.getAttribute('aria-busy')==='true')return
 box.setAttribute('aria-busy','true')
 if(!box.textContent)box.textContent=msg('ui.checking_2')
 let s
 try{s=await studio('status')}
 catch(e){
  if(!box.isConnected)return
  box.querySelector('.progressFailure')?.remove()
  box.insertAdjacentHTML('beforeend','<div class="progressFailure" role="alert">'+esc(e.message)+act('retryProgress',msg('ui.check_again'),'softBtn')+'</div>')
  return
 }finally{box.removeAttribute('aria-busy')}
 if(!box.isConnected)return
 $('#installStatus').innerHTML=`<div class="row"><b>${esc(s.stage)}</b>${s.progress}%</div><progress max="100" value="${s.progress}"></progress>${s.failed?act('retryInstall',msg('ui.reinstall'),'primary'):''}`
 if(s.failed)return
 if(s.installed)return go('profile')
 tick(progress,650)
}
async function go(step){
 if(state.step==='home'){await latest();return setupView(step)}
 await studio('go',{step});return load()
}
function formEnd(prev,label){
 return `<div class="row actions">${state.step!=='home'?act('edit',msg('ui.back'),'link',prev):act('closeStudioSettings',msg('ui.cancel'))}<button class="primary" type="submit">${label}</button></div>`
}
function editableAvatar(picture){
 return `${picture}<span class="photoEdit" aria-hidden="true">${icon('compose',12)}</span>`
}
function avatarButton(id,picture){
 const name=id==='personal'?msg('ui.personal'):id==='work'?msg('ui.role_workbench'):id.split(':')[0]
 return `<button type="button" class="avatarButton" data-x="chooseAvatar" data-v="${esc(id)}" aria-label="${esc(name)} · ${msg('ui.profile_picture')}">${editableAvatar(picture)}</button>`
}
function memberPicture(kind,id,editable=false){
 const key=id||(kind==='grok'&&grokAgent?'grok:'+grokAgent:state?.avatarIds?.[kind])
 const src=key&&state?.avatars?.[key]
 const picture=src?`<img class="${kind==='codex'?'cxMark':'providerMark'} customAvatar" src="${esc(src)}" alt="">`:kind==='codex'?cxMark:memberMark(kind)
 return editable&&key?avatarButton(key,picture):picture
}
function renderPhoto(who){
 const work=who==='work',src=work?workAvatar:avatar
 const slot=$('#photo-'+who),picture=work?workPortrait(src):portrait({avatar:src})
 if(!slot.firstElementChild)slot.innerHTML=avatarButton(who,picture)
 else slot.firstElementChild.innerHTML=editableAvatar(picture)
}
let draftPhotos={}
function profileForm(){
 draftPhotos={}
 const p=cfg().profile||{}
 avatar=p.avatar||''
 workAvatar=cfg().workAvatar||''
 const section=(who,key,value,styleKey,style,hint)=>`<div role="tabpanel" class="personaFields" id="profilePanel-${who}" aria-labelledby="profileTab-${who}" ${who==='work'?'hidden':''}>
  <div class="personaRow">
   <div class="photoSlot" id="photo-${who}"></div>
   <label>${msg('ui.assistant_name')}<input name="${key}" autocomplete="off" maxlength="28" value="${esc(value)}" placeholder="${msg('ui.name_your_assistant')}" ${key==='name'?'required':''}></label>
  </div>
  <label>${msg('ui.communication_and_responsibilities_optional')}<textarea autocomplete="off" name="${styleKey}" rows="3" maxlength="1600" placeholder="${esc(msg(hint))}">${esc(style)}</textarea></label>
 </div>`
 const personal=section('personal','name',p.name||'Hermes','style',p.style,'ui.for_example_start_with_the_answer_and')
 const work=section('work','workName',cfg().workName??msg('ui.role_workbench'),'workStyle',cfg().workStyle,'ui.workspace_default')
 return `<form autocomplete="off" data-form="profile" class="studioForm">
 ${field(msg('ui.your_name_optional'),'call',p.call,msg('ui.nickname'),'text',false)}
 <div class="personaTabs" role="tablist" aria-label="${esc(msg('ui.assistant_personalization'))}">
  <button type="button" role="tab" id="profileTab-personal" aria-controls="profilePanel-personal" aria-selected="true">${msg('ui.personal')}</button>
  <button type="button" role="tab" id="profileTab-work" aria-controls="profilePanel-work" aria-selected="false" tabindex="-1">${msg('ui.role_workbench')}</button>
 </div>
 ${personal}${work}
 ${formEnd('choose',state.step==='home'&&cfg().model?msg('ui.save'):msg('ui.next'))}</form>`
}
function initProfileForm(){
 renderPhoto('personal');renderPhoto('work')
 const form=$('[data-form=profile]')
 form.elements.call.maxLength=50
 const tabs=[...form.querySelectorAll('[role=tab]')]
 const select=tab=>{
  for(const button of tabs){
   const active=button===tab
   button.tabIndex=active?0:-1
   button.setAttribute('aria-selected',String(active))
   document.getElementById(button.getAttribute('aria-controls')).hidden=!active
  }
 }
 for(const [i,tab] of tabs.entries()){
  tab.onclick=()=>select(tab)
  tab.onkeydown=e=>{
   if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return
   e.preventDefault()
   const next=tabs[e.key==='Home'?0:e.key==='End'?tabs.length-1:(i+1)%tabs.length]
   select(next)
   next.focus()
  }
 }
 form.addEventListener('invalid',e=>{
  const panel=e.target.closest('[role=tabpanel]')
  if(panel?.hidden)select(tabs.find(tab=>tab.getAttribute('aria-controls')===panel.id))
 },true)
}
let loginNonce=''
function providerEntry(p){return meta.catalog?.[p]}
let modelRole='main'
const providerName=p=>p==='自定义'?msg('ui.custom'):p==='硅基流动'?msg('ui.siliconflow'):p
const roleLabel=k=>msg(k==='main'?'ui.main_model':k==='extract'?'ui.extraction_model':`ui.role_${k}`)
const roleModel=()=>modelRole==='main'?cfg().model:cfg().routes?.[modelRole]
// The workspace can be loaded directly without visiting setup first.
let rolesRequest
async function ensureModelRoles(){
 if(!active()||meta.roles)return
 const epoch=sessionEpoch
 rolesRequest??=studio('info')
 const request=rolesRequest
 try{
  const info=await request
  if(epoch===sessionEpoch&&!meta.roles&&Array.isArray(info.roles))meta.roles=info.roles
 }catch{} // Ordinary navigation remains available while studio is offline.
 finally{if(request===rolesRequest)rolesRequest=null}
}
function modelTargets(a=cfg(),roles=meta.roles||[]){
 const keys=a.active&&a.profile?['main',...(a.model?roles:[])]:[]
 return Object.fromEntries([...keys,'search','extract'].map(k=>[k,k==='search'?vText('title'):roleLabel(k)]))
}
function modelTarget(role){
 const panel=$('#modelPanel')
 if(!panel||!role)return panel
 const group=$('#extraModelRoles')
 const scope=group?.content.querySelector('[data-model-role="'+CSS.escape(role)+'"]')?openAuxModels():panel
 if(scope===panel&&$('.auxModels')?.open){const dialog=$('.auxModels');dialog.close();dialog.remove()}
 const row=[...scope.querySelectorAll('[data-model-role]')].find(el=>el.dataset.modelRole===role)
 if(!row)return null
 const button=row.querySelector('button')
 if(!button)return null
 panel.dataset.target=role
 button.focus({preventScroll:true})
 button.scrollIntoView({block:'center'})
 return button
}
async function openModelSettings(role='',valid=()=>true){
 if(!valid())return null
 if($('#modelPanel'))return modelTarget(role)
 const seq=generation,next=await api('state')
 if(!next||generation!==seq||!valid())return null
 return setupView('model',role,valid,next)
}
function modelPanel(){
 const a=cfg(),wizard=state.step!=='home'
 const targets=modelTargets()
 const item=k=>{
  const main=k==='main',m=main?a.model:a.routes?.[k]
  const follow=k==='workbench'&&!m||a.followRoles?.includes(k)
  const status=follow?msg('ui.follow_main')+' · '+(a.model?.id||msg('ui.not_configured')):
   m?(main?'':msg('ui.fixed_model')+' · ')+providerName(m.provider)+' · '+m.id:
   msg(main?'ui.not_configured':k==='fallback'?'ui.no_backup_model':'ui.native_auto')
  const action=act('role',msg(m?'ui.role_change':'ui.role_set'),main?'softBtn modelMainAction':'softBtn',k)
  return `<div class="roleItem" data-model-role="${esc(k)}"><div><b>${targets[k]}</b><small>${esc(status)}</small></div>${action}</div>`
 }
 const extra=Object.keys(targets).filter(k=>!['main','workbench','search','extract'].includes(k))
 const hermes=a.active&&!a.profile?resumeAssistant():targets.main?`<div class="modelSectionTitle">
 <h2>${msg('ui.assistant_group')}</h2>${extra.length?act('modelRoles',msg('ui.model_roles'),'softBtn'):''}</div>
 ${item('main')}${targets.workbench?item('workbench'):''}${extra.length?`<template id="extraModelRoles">${extra.map(item).join('')}</template>`:''}`:''
 const back=wizard?act('edit',msg('ui.back'),'link',a.active?'profile':'choose'):''
 const next=wizard?act('edit',msg('ui.next'),'primary',a.active?'channels':'check'):act('closeStudioSettings',msg('ui.done'),'primary')
 const usage=!wizard&&typeof Portal.usageSummary==='function'?`<section class="modelUsage"><div class="row"><b>${msg('ui.usage_week')}</b>${act('viewUsage',msg('ui.usage_open'))}</div><div id="usageSummary" role="status">${msg('ui.checking_2')}</div></section>`:''
 return `<div id="modelPanel">${usage}${hermes}<h2>${msg('ui.knowledge_group')}</h2>${vectorRow()}
 <div class="roleItem" data-model-role="extract"><div><b>${targets.extract}</b><small id="extractStatus" role="status">${msg('ui.checking_2')}</small></div>
 ${act('role',msg('ui.role_set'),'softBtn','extract')}</div>
 <div class="row actions">${back}${a.active&&!a.model?'':next}</div></div>`
}
function openAuxModels(){
 const current=$('.auxModels[open]')
 if(current)return current
 const d=document.createElement('dialog')
 d.className='roleModal auxModels'
 d.setAttribute('aria-labelledby','auxModelsTitle')
 d.innerHTML=`<div class="row"><h2 id="auxModelsTitle">${msg('ui.model_roles')}</h2><button type="button" class="toggle" aria-label="${msg('ui.close')}">×</button></div><div id="roles"></div>`
 d.querySelector('button').onclick=()=>d.close()
 d.querySelector('#roles').append($('#extraModelRoles').content.cloneNode(true))
 d.onclose=()=>d.remove()
 root.append(d)
 d.showModal()
 return d
}
async function refreshUsage(){
 const box=$('#usageSummary')
 if(!box)return
 box.setAttribute('aria-busy','true')
 try{
  const content=await Portal.usageSummary()
  if(!box.isConnected)return
  box.innerHTML=content
 }catch{
  box.innerHTML=esc(msg('ui.usage_retry'))+' '+act('refreshUsage',msg('ui.check_again'))
 }finally{box.removeAttribute('aria-busy')}
}
async function refreshModels(){
 refreshUsage()
 refreshVector()
 const status=$('#extractStatus')
 try{
  const info=await api('knowledge/settings',{})
  if(!status.isConnected)return
  status.dataset.mode=info.mode
  const mode=info.mode==='follow'&&cfg().active?'ui.follow_main':info.mode==='fixed'?'ui.fixed_model':'ui.not_configured'
  const note=info.incompatible?extractionWarning():info.paused&&mode!=='ui.not_configured'?msg('ui.extraction_paused'):''
  status.textContent=info.incompatible?note:[msg(mode),info.modelId,note].filter(Boolean).join(' · ')
  status.classList.toggle('modelWarning',!!note)
  status.closest('.roleItem').querySelector('button').textContent=msg(info.model?'ui.role_change':'ui.role_set')
 }catch(e){status.textContent=e.message}
}
function extractionWarning(){
 const signedIn=providerEntry(cfg().model?.native)?.mode==='device'
 return msg(signedIn?'ui.extraction_subscription':'ui.extraction_incompatible')
}
function modelDialogMarkup(heading,title,close,contents){
 return `<div class="row modelDialogHeader"><h2 id="${heading}">${title}</h2>${close}</div>
 <div class="pickModel">${contents}</div>`
}
function roleDialog(role,html){
 $('.roleModal:not([open])')?.onclose()
 const d=document.createElement('dialog')
 d.className='roleModal modelDialog'
 d.setAttribute('aria-labelledby','modelDialogTitle')
 d.innerHTML=modelDialogMarkup('modelDialogTitle',role==='main'?msg('ui.main_model_short'):roleLabel(role),act('roleBack','×','toggle'),html)
 d.querySelector('[data-x=roleBack]').setAttribute('aria-label',msg('ui.close'))
 root.append(d);modelRole=role
 d.append($('#error'))
 d.onclose=()=>{
  if(!d.isConnected)return
  cancelLogin().catch(error);modelRole='main'
  $('#modelPanel .actions').before($('#error'));d.remove()
 }
 d.oncancel=e=>{e.preventDefault();closeRoleDialog(d,role).catch(error)}
 d.showModal()
 return d
}
async function closeRoleDialog(d,role=modelRole){
 if(!d.open||d.discarding)return
 if(d.dataset.saving?d.savingChanged:d.modelChanged?.()){
  d.discarding=true
  try{if(!await canLeave())return}
  finally{d.discarding=false}
 }
 if(!d.open||!d.isConnected)return
 workFeedback({type:'model',id:role},'cancelled',{action:true})
 d.close()
}
async function chooseRole(role){
 if(role==='main')return editRole(roleDialog(role,''))
 if(role==='extract'){
  const panel=$('#modelPanel'),info=await api('knowledge/settings',{})
  if(!panel.isConnected||$('.roleModal:not(.auxModels)'))return
  const options=info.models.map(m=>[m.key,msg('ui.fixed_model')+' · '+[providerName(m.provider),m.name,m.label].filter(Boolean).join(' · ')])
  if(info.canFollow)options.unshift(['follow',msg('ui.follow_main')+' · '+cfg().model.id])
  options.push(['off',msg('ui.configure_later')])
  const selected=info.mode==='fixed'?info.model:info.mode
  if(info.mode==='follow'&&!info.canFollow&&cfg().active)options.unshift(['follow',msg('ui.follow_main')+' · '+msg(info.incompatible?'ui.extraction_unavailable':'ui.not_configured')])
  const d=roleDialog(role,`<label>${msg('ui.extraction_model')}<select id="extractChoice">${options.map(([k,v])=>
   `<option value="${esc(k)}" ${k===selected?'selected':''}>${esc(v)}</option>`).join('')}</select></label>
   ${info.incompatible?`<small>${extractionWarning()}</small>`:''}
   <small>${msg('ui.extraction_note')}</small>
   <div class="row">${act('roleNew',msg('ui.configure_new'),'softBtn')}${act('saveExtract',msg('ui.save'),'primary')}</div>`)
  const select=d.querySelector('select')
  if(!options.some(([k])=>k===selected))select.value='off'
  const original=select.value
  d.modelChanged=()=>select.value!==original
  const update=()=>{d.querySelector('[data-x=saveExtract]').disabled=select.value===selected||select.value==='follow'&&!info.canFollow}
  select.onchange=update
  update()
  return
 }
 const main=cfg().model,seen=new Set(),keyFor=m=>JSON.stringify([m.native,m.url,m.id,m.ref])
 const choices=Object.entries({main,...cfg().routes}).filter(([,m])=>{
  const id=keyFor(m)
  if(role==='fallback'&&m.id===main.id&&m.native===main.native&&m.url===main.url||seen.has(id))return false
  seen.add(id);return true
 })
 const configured=cfg().routes?.[role],configuredKey=configured&&keyFor(configured)
 const selected=choices.find(([,m])=>keyFor(m)===configuredKey)?.[0]
 const savedLabel=m=>esc(providerName(m.provider)+' · '+m.id+' · '+(cfg().refs?.[m.ref]?.label||msg('ui.sign_in_2')))
 const saved=choices.length===1
  ? `<div class="savedRoleModel"><small>${msg('ui.fixed_model')}</small><strong style="overflow-wrap:anywhere">${savedLabel(choices[0][1])}</strong><input type="hidden" id="reuse" value="${esc(choices[0][0])}"></div>`
  : choices.length?`<label>${msg('ui.fixed_model')}<select id="reuse">${choices.map(([key,m])=>`<option value="${esc(key)}" ${key===selected?'selected':''}>${savedLabel(m)}</option>`).join('')}</select></label>`:''
 const reset=role==='fallback'?'ui.clear_backup':role==='workbench'?'ui.follow_main':'ui.auto_restore'
 const d=roleDialog(role,`${saved}
 <div class="row">${act('roleNew',msg('ui.choose_service_model'),'softBtn')}${choices.length?act('reuse',msg('ui.use_model'),'primary'):''}</div>
 ${role!=='fallback'&&role!=='workbench'&&!cfg().followRoles?.includes(role)?act('followRole',msg('ui.follow_main'),'softBtn resetRole'):''}
 ${cfg().routes?.[role]?act('resetRole',msg(reset),'softBtn resetRole'):''}`)
 const select=d.querySelector('select')
 if(select){
  const original=select.value
  d.modelChanged=()=>select.value!==original
 }
 if(!choices.length&&!roleModel())editRole(d)
}
function editRole(d){
 d.querySelector('.pickModel').innerHTML=modelForm()
 d.querySelector('.actions').before($('#error'));initModel()
 const form=d.querySelector('form')
 const original=modelDraftValue(form)
 d.modelChanged=()=>modelDraftValue(form)!==original||
  [...form.drafts].some(([provider,draft])=>provider!==form.provider.value&&draft.changed)
 d.querySelector('select').focus()
}
let modelConnection
const chatConnection=()=>modelConnection?.rev===cfg().rev?modelConnection:null
function refreshChatOptions(rev){
 if(!rev||!active()||cfg().rev!==rev)return
 const current=chatConnection()
 if(current&&!current.failed)return current.ready
 const check=modelConnection={rev,failed:false}
 syncSend()
 const connection=$('#connection')
 if(connection)connection.textContent=msg('ui.connecting')
 check.ready=waitForAssistant(check)
 if(connection)check.ready.then(s=>{
  if(connection.isConnected&&cfg().rev===rev)
   connection.textContent=assistantStatusText(s)
 })
 return check.ready
}
async function waitForAssistant(check){
 const {rev}=check
 let status
 for(let attempt=0;attempt<=20;attempt++){
  if(attempt)await new Promise(resolve=>setTimeout(resolve,1800))
  if(check!==chatConnection()||!active())return
  try{
   status=await studio('status')
   if(status.failed)break
   if(status.rev!==rev||!status.online)continue
   const next=await api('state')
   if(check!==chatConnection())return
   if(next?.assistant?.rev!==rev)break
   state.chatOptions=next.chatOptions
   state.chatModels=next.chatModels
   modelConnection=null
   const box=$('.hermesDials')
   if(box&&!sending){box.innerHTML=assistantModelOptions();paintDials(box)}
   syncSend()
   return status
  }catch{}
 }
 if(check===chatConnection()){check.failed=true;syncSend()}
 return status?.failed?status:null
}
async function saveModel(button,data){
 const dialog=button.closest('.roleModal'),panel=$('#modelPanel')
 if(!dialog?.open||dialog.dataset.saving)return
 dialog.savingChanged=dialog.modelChanged?.()
 dialog.dataset.saving='1'
 const controls=[...dialog.querySelectorAll('input:enabled,select:enabled,button:enabled:not([data-x=roleBack])')]
 controls.forEach(el=>el.disabled=true)
 const live=()=>dialog.open&&dialog.isConnected&&button.isConnected&&panel.isConnected
 const before=cfg().knowledge
 let updated,capture
 try{
  const previous=cfg().model,providers=meta.providers||{}
  const provider=providerEntry(data.provider)
  const sameService=provider?previous?.native===data.provider:
   previous?.url===(providers[data.provider]||data.url?.trim().replace(/\/$/,''))
  const follows=!cfg().routes?.workbench||cfg().followRoles?.length||
   $('#extractStatus')?.dataset.mode==='follow'
  if(data.role==='main'&&previous&&follows&&
   !(sameService&&previous.id===data.model?.trim()&&(previous.ref||'')===(data.ref||'')&&!data.key)&&
   !await askConfirm(msg('ui.change_main_confirm'),msg('ui.assignments_tip'),msg('ui.save')))return
  if(!live())return
  if(before&&['main','extract'].includes(data.role)){
   capture=await api('knowledge/archive',{}).catch(()=>null)
   if(!live())return
  }
  updated=await trackedAction({type:'model',id:data.role},()=>studio('model',data))
 }catch(ex){
  if(!live())return
  button.closest('form')?.querySelector('.actions')?.before($('#error'))
  throw ex.unconfirmed?Error(msg('ui.model_refresh')):ex
 }finally{
  delete dialog.dataset.saving
  controls.forEach(el=>el.disabled=false)
 }
 if(!panel.isConnected)return
 if(!live()){
  if(!panel.querySelector('.modelWarning[data-refresh]'))panel.insertAdjacentHTML('afterbegin','<p class="modelWarning" data-refresh role="status">'+esc(msg('ui.model_refresh'))+'</p>')
  return
 }
 if(!updated.assistant)return load()
 rolesUpdated(updated)
 refreshChatOptions(updated.assistant.rev)
 const next=$('#modelPanel')
 if(capture?.enabled&&JSON.stringify(before)!==JSON.stringify(cfg().knowledge)){
  const result=await api('knowledge/archive',{}).catch(()=>null)
  if(result?.enabled===false&&next.isConnected)next.insertAdjacentHTML('afterbegin','<p class="modelWarning" role="status">'+esc(msg('ui.archive_paused_model'))+'</p>')
 }
}
function rolesUpdated(updated){
 Object.assign(state,updated)
 const role=modelRole,offset=$('#roles')?.scrollTop
 const lead=$('.setup .lead,#studioSettingsDialog .lead')
 if(lead&&cfg().active&&cfg().model)lead.hidden=true
 const d=$('.roleModal:not(.auxModels)')
 if(d){d.close();d.onclose()}
 const group=$('.auxModels')
 if(group){group.close();group.remove()}
 const bar=$('#error')
 $('#modelPanel').outerHTML=modelPanel()
 $('#modelPanel .actions').before(bar)
 refreshModels()
 if(offset&&$('#roles'))$('#roles').scrollTop=offset
 modelTarget(role)
}
function modelData(f){
 const data=Object.fromEntries(new FormData(f))
 if(data.ref)data.key=''
 if(!$('#modelList').hidden&&$('#modelList').value)data.model=$('#modelList').value
 return {...data,role:modelRole,...(modelRole==='extract'?{mode:'fixed'}:{})}
}
// The provider select has already changed when the previous provider's draft is captured.
const modelDraftValue=(form,provider=form.provider.value)=>JSON.stringify({...modelData(form),provider})
const modelEndpointField=name=>field(msg('ui.model_endpoint'),name,'','https://api.example.com/v1','url',false)
const modelIdField=(name,maxLength='')=>field(msg('ui.model_id'),name,'',msg('ui.enter_model_id'),'text',false,maxLength)
const modelKeyField=name=>field(msg('ui.api_key'),name,'','','password',false)
function modelForm(){
 const native=modelRole==='extract'?[]:Object.entries(meta.catalog||{})
 const groups=[[msg('ui.sign_in_2'),'device'],[msg('ui.api_key'),'key'],[msg('ui.external_setup_required'),'external']]
 const list=groups.map(([title,mode])=>{
  const opts=native.filter(([,v])=>v.mode===mode).sort((a,b)=>a[1].label.localeCompare(b[1].label))
  return opts.length?`<optgroup label="${title}">${opts.map(([key,v])=>`<option value="${esc(key)}">${esc(v.label)}</option>`).join('')}</optgroup>`:''
 }).join('')
 const compatible=Object.keys(meta.providers)
 return `<form autocomplete="off" data-form="model" class="studioForm">
 <small>${msg(modelRole==='extract'?'ui.extraction_note':'ui.model_test')}</small>
 <label>${msg('ui.provider')}<select name="provider">${list}<optgroup label="${msg('ui.compatible_endpoint')}">${compatible.map(k=>`<option value="${esc(k)}">${esc(providerName(k))}${Object.values(cfg().refs||{}).some(r=>r.url===meta.providers[k])?msg('ui.saved_endpoint'):''}</option>`).join('')}<option value="自定义">${msg('ui.custom')}</option></optgroup></select></label>
 <div id="endpoint">${modelEndpointField('url')}</div>
 <label id="listed">${msg('ui.model')}<select id="modelList"></select></label>
 <div id="manual">${modelIdField('model')}</div>
 <div id="accountAccess"></div>
 <div id="refPicker"></div><div id="addKey">${modelKeyField('key')}
 ${field(msg('ui.credential_name_optional'),'label','',msg('ui.personal_account'),'text',false)}</div>
 <div id="compatiblePicker"></div><div id="removeRef"></div><div class="row actions">${act('roleBack',msg('ui.cancel'),'softBtn')}<button type="submit" class="primary">${msg('ui.verify_and_save')}</button></div></form>`
}
function initModel(changed=false){
 const f=$('form[data-form=model]'),m=modelRole==='extract'?{}:roleModel()||cfg().model||{}
 if(!f)return
 if(!changed){
  // Drafts live only as long as this dialog. Never move a key between providers.
  f.drafts=new Map()
 }else{
  f.drafts.set(f.lastProvider,{manual:f.model.value,list:$('#modelList').value,ref:f.ref?.value,
   key:f.key.value,label:f.label.value,original:f.providerDraftStart,
   changed:modelDraftValue(f,f.lastProvider)!==f.providerDraftStart})
 }
 // The fetched list belongs to the previous provider and credential.
 f.listedCredential=''
 if(!changed)f.provider.value=m.native||m.provider||(modelRole!=='extract'&&meta.catalog?.deepseek?'deepseek':'DeepSeek')
 if(!f.provider.value)f.provider.value='自定义'
 const p=f.provider.value, entry=providerEntry(p),mode=entry?.mode||'key'
 const models=entry?.models||[],saved=(m.native||m.provider)===p?m.id:''
 f.lastProvider=p
 const draft=f.drafts.get(p)
 f.key.value=draft?.key||'';f.label.value=draft?.label||''
 if(!changed&&p==='自定义')f.url.value=m.url||''
 const list=$('#modelList')
 list.innerHTML=models.map(id=>`<option value="${esc(id)}">${esc(id)}</option>`).join('')+("<option value=\"\">"+msg('ui.enter_model_id_manually')+"</option>")
 list.hidden=$('#listed').hidden=!models.length
 list.value=saved?(models.includes(saved)?saved:''):models[0]||''
 if(draft)list.value=draft.list
 f.model.value=draft?.manual??saved
 selectModel()
 $('#accountAccess').innerHTML=mode==='device'?`<div class="authBox"><span>${msg('ui.use_your_provider_account')}</span>${act('signin',msg('ui.sign_in_3'))}</div><div id="loginStep" role="status"></div>`:mode==='external'?`<p class="authBox">${msg('ui.complete_in_hermes_on_your_server')} ${esc(entry.label)} · ${p==='bedrock'?msg('ui.aws_authentication'):p==='vertex'?msg('ui.google_cloud_authentication'):p==='moa'?msg('ui.multi_model_setup'):msg('ui.external_sign_in')} ${msg('ui.then_return_to_verify')}</p>`:''
 updateRefs()
 if(f.ref&&draft?.ref!==undefined&&[...f.ref.options].some(o=>o.value===draft.ref)){
  f.ref.value=draft.ref
  showKey(f)
 }
 f.providerDraftStart=draft?.original??modelDraftValue(f)
}
function selectModel(){
 const input=$('[name=model]'),list=$('#modelList')
 input.disabled=$('#manual').hidden=!!list.value
 input.required=!input.disabled
}
function updateRefs(){
 const f=$('form[data-form=model]'),p=f.provider.value
 $('#endpoint').hidden=p!=='自定义'
 f.url.disabled=p!=='自定义';f.url.required=!f.url.disabled
 const entry=providerEntry(p),useKey=!entry||entry.mode==='key'
 const refs=Object.entries(cfg().refs||{}).filter(([,v])=>useKey&&(entry?v.native===p:v.url===(meta.providers[p]||f.url.value.trim().replace(/\/$/,''))))
 f.lastRef=''
 $('#refPicker').innerHTML=refs.length?`<label>${msg('ui.select_credential')}<select name="ref">${refs.map(([k,v])=>`<option value="${esc(k)}" ${k===(roleModel()||cfg().model)?.ref?'selected':''}>${esc(v.label)}</option>`).join('')}<option value="">＋ ${msg('ui.new_credential')}</option></select></label>`:''
 showKey(f)
}
function showKey(f){
 const ref=f.ref?.value||'',entry=providerEntry(f.provider.value)
 if(ref)f.lastRef=ref
 const hide=!!ref||!!entry&&entry.mode!=='key'
 $('#addKey').hidden=hide;f.key.required=!hide;f.key.disabled=hide;f.label.disabled=hide
 if(f.listedCredential&&f.listedCredential!==ref){
  const list=$('#modelList')
  list.replaceChildren(new Option(msg('ui.enter_model_id_manually'),''))
  list.hidden=$('#listed').hidden=true
  f.listedCredential=''
  selectModel()
 }
 $('#compatiblePicker').innerHTML=ref&&!entry?act('listCompatible',msg('ui.list_compatible_models'),'softBtn'):''
 $('#removeRef').innerHTML=!ref&&f.ref?act('cancelKey',msg('ui.cancel_new_key')):ref&&![cfg().model,cfg().knowledge,...Object.values(cfg().routes||{})].some(m=>m?.ref===ref)?act('forget',msg('ui.remove_credential'),'link',ref):''
}
async function listCompatible(button){
 const form=button.form,ref=form.ref?.value
 if(!ref)return
 button.disabled=true
 try{
  const {models}=await studio('compatible-models',{ref})
  if(!button.isConnected||form.ref?.value!==ref)return
  const previous=form.model.value,list=$('#modelList')
  form.listedCredential=ref
  list.replaceChildren(...models.map(id=>new Option(id,id)),new Option(msg('ui.enter_model_id_manually'),''))
  list.hidden=$('#listed').hidden=!models.length
  list.value=models.includes(previous)?previous:''
  selectModel()
  if(models.length)list.focus()
 }finally{button.disabled=false}
}
async function cancelLogin(){
 const nonce=loginNonce;loginNonce=''
 if($('#loginStep')){
  $('#loginStep').replaceChildren()
  $('form[data-form=model] [type=submit]').disabled=false
 }
 if(nonce)await studio('device-cancel',{nonce})
}
async function signIn(){
 const box=$('#loginStep'),provider=$('[name=provider]').value
 if(!box)return
 await cancelLogin()
 const submit=$('form[data-form=model] [type=submit]')
 submit.disabled=true
 box.textContent=msg('ui.getting_sign_in_link')
 let r
 try{r=await studio('device',{provider})}catch(e){box.textContent='';submit.disabled=false;throw e}
 if(!box.isConnected){await studio('device-cancel',{nonce:r.nonce});return}
 if(r.state==='approved'){submit.disabled=false;box.textContent=msg('ui.authorized_verify_your_model');return}
 loginNonce=r.nonce
 box.innerHTML=`<p>${msg('ui.enter_on_the_sign_in_page')} <b>${esc(r.code)}</b></p><div class="row"><a href="${esc(r.url)}" target="_blank" rel="noreferrer">${msg('ui.open_sign_in_page')} ↗</a>${act('cancelLogin',msg('ui.cancel_2'))}</div>`
 async function poll(){
  if(loginNonce!==r.nonce)return
  if(!box.isConnected)return cancelLogin()
  let result
  try{result=await studio('device-status',{nonce:r.nonce})}
  catch{
   if(loginNonce!==r.nonce||!box.isConnected)return
   const message=document.createElement('div'),retry=document.createElement('button')
   retry.type='button'
   retry.className='link'
   retry.textContent=msg('ui.check_again')
   retry.addEventListener('click',()=>{message.remove();poll().catch(error)},{once:true})
   message.append(msg('ui.authorization_check_failed'),' ',retry)
   box.append(message)
   return
  }
  if(loginNonce!==r.nonce)return
  if(result.state==='pending')return setTimeout(()=>poll().catch(error),2000)
  loginNonce=''
  submit.disabled=false
  box.textContent=result.state==='approved'?msg('ui.authorized_verify_your_model'):msg('ui.authorization_expired_or_incomplete_sign_in_again')
 }
 setTimeout(()=>poll().catch(error),1800)
}

function channelForm(){
 const opts=Object.keys(cfg().channels||{})
 return `<div class="channelList">${Object.entries(platforms).map(([k,v])=>`<div class="service"><span><span class="channelTitle">${v}<i id="dot-${k}" role="img" class="dot ${opts.includes(k)?'wait':'off'}" aria-label="${opts.includes(k)?msg('ui.connecting'):msg('ui.not_connected')}" title="${opts.includes(k)?msg('ui.connecting'):msg('ui.not_connected')}"></i></span><small id="ch-${k}">${esc(cfg().channels?.[k]||({weixin:msg('ui.scan_to_sign_in'),feishu:msg('ui.custom_app_persistent_connection'),telegram:'Bot Token'})[k])}</small></span>
 <span>${opts.includes(k)?act('unlink',msg('ui.disconnect'),'link',k):''}${act('bind',opts.includes(k)?msg('ui.reconnect'):msg('ui.connect'),'link',k)}</span></div>`).join('')}</div>
 <p id="channelNotice" role="status" hidden></p><div id="authPanel"></div>
 ${opts.length?`<section class="homeTargets"><b>${msg('ui.home_channels')}</b><small>${msg('ui.home_help')}</small>
 ${opts.map(k=>`<label>${platforms[k]}<input type="checkbox" role="switch" data-home="${k}" ${cfg().homes?.[k]?'checked':''}></label>`).join('')}</section>`:''}
 <label ${opts.length?'':'hidden'}>${msg('ui.send_notifications_to')}<select id="notify"><option value="">${msg('ui.web_only')}</option>${opts.map(k=>`<option value="${k}" ${cfg().notify===k?'selected':''}>${platforms[k]}</option>`).join('')}</select></label>
 <div id="testSend" ${cfg().notify?'':'hidden'}><small id="sendResult" role="status" hidden></small>${act('preview',msg('ui.preview_and_send_a_test'),'softBtn')}</div>
 <div class="row actions channelActions">${state.step==='home'?'':act('edit',msg('ui.back'),'link','model')}${act('done',msg(state.step==='home'?'ui.done':'ui.next'),'primary')}</div>`
}
const bindingFor=platform=>$('#authPanel')?.bindings?.[platform]||''
function gateChannels(){
 const panel=$('#authPanel')
 if(!panel)return
 const editing=!!panel.dataset.platform||!!panel.dataset.recheck,busy=!!panel.dataset.busy
 for(const el of document.querySelectorAll('.channelList .service button,.homeTargets input,#notify,.channelActions [data-x=edit],.setup .subtle [data-x=manage]'))el.disabled=editing||busy
 for(const el of panel.querySelectorAll('input,button'))el.disabled=busy||!!panel.dataset.recheck&&el.dataset.x!=='reloadChannels'

 const done=$('[data-x=done]'),preview=$('[data-x=preview]')
 if(!done)return
 done.disabled=editing||busy||!!$('.channelList .dot:not(.off):not(.good)')
 if(preview&&!preview.dataset.pending)preview.disabled=done.disabled||!cfg().notify
}
function channelRecheck(panel,saved){
 panel.dataset.recheck=saved?'saved':'unknown'
 if(saved){panel.replaceChildren();delete panel.dataset.platform}
 panel.querySelector('.channelRecheck')?.remove()
 const label=msg(saved?'ui.channel_saved_refresh':'ui.channel_unconfirmed')
 panel.insertAdjacentHTML('beforeend','<div class="channelRecheck" role="status">'+esc(label)+act('reloadChannels',msg('ui.check_again'))+'</div>')
 gateChannels()
}
function channelRejected(ex){
 return ex.status?ex.status>=400&&ex.status<500&&ex.status!==408:!!ex.code
}
async function channelAction(fn,write=false){
 const panel=$('#authPanel')
 if(!panel||panel.dataset.busy||panel.dataset.recheck)return
 panel.dataset.busy='1';gateChannels()
 try{return await fn(panel)}
 catch(ex){
  if(!panel.isConnected)return
  if(write&&!channelRejected(ex)){
   channelRecheck(panel,false)
   return
  }
  if(ex.code==='api.connection_changed'||!ex.code){
   panel.querySelector('.channelRecheck')?.remove()
   panel.insertAdjacentHTML('beforeend','<div class="channelRecheck" role="status">'+esc(msg('ui.channel_recheck'))+act('reloadChannels',msg('ui.check_again'))+'</div>')
  }
  throw ex
 }finally{delete panel.dataset.busy;gateChannels()}
}
const channelChecks=new WeakSet()
function checkBinding(id){
 const feedback=workFeedback({type:'channels',id},'waiting',{action:true})
 if(feedback)channelChecks.add(feedback)
}
async function pollChannels(){
 gateChannels()
 const box=$('#channelNotice')
 if(!box||!Object.keys(cfg().channels||{}).length)return
 const seq=box.seq=(box.seq||0)+1
 let s
 try{s=await studio('status')}catch{
  if(!box.isConnected)return
  s={lost:true}
 }
 if(!box.isConnected||seq!==box.seq)return
 box.hidden=!s.lost&&!s.failed&&!s.degraded
 box.textContent=s.lost?msg('ui.cannot_check_channel_status_retrying'):s.failed||s.degraded?s.stage:''
 for(const [k,name] of Object.entries(cfg().channels||{})){
  const dot=$('#dot-'+k)
  if(!dot||$('#authPanel')?.dataset.platform===k)continue
  const home=$('[data-home='+k+']')
  if(home&&!home.disabled&&s.homes?.[k]===true&&cfg().homes?.[k]===undefined)home.checked=true
  const mode=s.live?.[k]
  const status=s.lost?'unknown':s.failed||channelFailed(mode)?'bad':mode==='connected'?'good':'wait'
  const label={unknown:msg('ui.unknown_2'),bad:msg('ui.connection_failed'),good:msg('ui.connected'),wait:msg('ui.connecting')}[status]
  dot.className='dot '+status;dot.title=label;dot.setAttribute('aria-label',label)
  const line=$('#ch-'+k)
  const text=name+' · '+label
  const pending=guides.get(workChatId())?.feedback
  if(!$('#authPanel')?.dataset.platform&&pending?.id===k&&channelChecks.has(pending)&&['good','bad'].includes(status))
   workFeedback({type:'channels',id:k},status==='good'?'completed':'failed')
  if(line.dataset.status===text&&!line.querySelector('button:disabled'))continue
  line.dataset.status=text
  line.textContent=text
  if(status==='bad'||status==='unknown')line.insertAdjacentHTML('beforeend',act('probe-channel',msg('ui.check_again'),'link',k))
 }
 gateChannels();tick(pollChannels,$(".channelList .dot.wait")?950:4000)
}
function resetBind(){
 const panel=$('#authPanel'),k=panel?.dataset.platform
 if(!k)return
 const dot=$('#dot-'+k)
 if(dot&&!cfg().channels?.[k]){dot.className='dot off';dot.title=msg('ui.not_connected');dot.setAttribute('aria-label',msg('ui.not_connected'))}
 panel.replaceChildren();delete panel.dataset.platform;gateChannels()
}
async function cancelBind(){
 const box=$('#authPanel'),id=box?.dataset.platform
 if(!id||box.dataset.busy)return false
 probeToken++
 box.qrObserver?.disconnect()
 const nonce=box.qrNonce
 if(nonce){
  const result=await channelAction(()=>studio('qr-cancel',{nonce}))
  if(!box.isConnected)return false
  box.qrNonce=''
  if(result?.bound){await showChannels();return false}
 }
 workFeedback({type:'channels',id},'cancelled')
 resetBind()
 if(cfg().channels?.[id])await pollChannels()
 return box.isConnected
}
async function bind(k){
 const box=$('#authPanel')
 if(box.dataset.platform&&!await cancelBind())return
 const t=++probeToken,binding=bindingFor(k)
 checkBinding(k)
 resetBind()
 box.dataset.platform=k;gateChannels()
 $('#ch-'+k).closest('.service').after(box)
 const close=act('cancelBind',msg('ui.cancel'))
 const dot=$('#dot-'+k)
 dot.className='dot wait';dot.title=msg('ui.connecting');dot.setAttribute('aria-label',msg('ui.connecting'))
 if(k!=='weixin'){
  box.innerHTML=`<form autocomplete="off" data-form="bind" class="studioForm"><input type="hidden" name="platform" value="${k}">
  ${k==='feishu'?field(msg('ui.app_id'),'app','','cli_…'):''}${field(k==='feishu'?'App Secret':'Bot Token','token','','','password')}
  ${field(k==='feishu'?msg('ui.your_open_id'):msg('ui.your_numeric_telegram_id'),'user','',msg('ui.only_messages_from_this_user'))}
  <div class="row">${close}<button class="primary">${msg('ui.verify_and_connect')}</button></div></form>`
  return
 }
 box.innerHTML=msg('ui.getting_wechat_qr_code')+' '+close
 const retry=e=>{
  if(t!==probeToken||!box.isConnected)return
  workFeedback({type:'channels',id:k},'failed')
  dot.className='dot bad';dot.title=msg('ui.connection_failed');dot.setAttribute('aria-label',dot.title)
  box.innerHTML=`<p class="bad" role="alert">${esc(e.message)}</p>${act('bind',msg('ui.refresh_code'),'softBtn',k)} ${close}`
 }
 let q
 try{q=await studio('qr')}catch(e){return retry(e)}
 if(!box.isConnected||t!==probeToken){
  if(q.nonce)await studio('qr-cancel',{nonce:q.nonce}).catch(()=>{})
  return
 }
 box.qrNonce=q.nonce
 const observer=new MutationObserver(()=>{
  if(box.isConnected&&t===probeToken)return
  observer.disconnect()
  if(!box.isConnected&&box.qrNonce===q.nonce){
   box.qrNonce=''
   studio('qr-cancel',{nonce:q.nonce}).catch(()=>{})
  }
 })
 box.qrObserver=observer
 observer.observe(root,{childList:true})
 box.innerHTML=`<div class="row"><img class="qr" alt="${msg('ui.wechat_qr_code')}" src="data:image/png;base64,${q.png}"><div><strong id="wxState">${msg('ui.scan_with_wechat')}</strong><small>${msg('ui.confirm_on_your_phone_avoid_accounts_already')}</small>${act('bind',msg('ui.refresh_code'),'link','weixin')} ${close}</div></div>`
 async function scan(){
  if(!box.isConnected||t!==probeToken)return
  const r=await studio('bind',{platform:k,binding,nonce:q.nonce})
  if(!box.isConnected||t!==probeToken)return
  if(!r.waiting){box.qrNonce='';observer.disconnect();return showChannels()}
  if(r.scanned)$('#wxState').textContent=msg('ui.confirm_on_your_phone')
  setTimeout(()=>scan().catch(retry),700)
 }
 setTimeout(()=>scan().catch(retry),200)
}
async function showChannels(saved=true){
 const panel=$('#authPanel')
 if(!panel)return
 let next
 try{next=await api('state')}
 catch{
  if(panel.isConnected)channelRecheck(panel,saved)
  return
 }
 if(next&&panel.isConnected){state=next;return setupView('channels')}
}
// Only an explicit text selection can cross from a reader into the composer.
// The inserted quote stays editable and is never submitted automatically.
let quoteHandle=null
function clearQuote(){
 quoteHandle?.remove()
 quoteHandle=null
}
function offerQuote(){
 clearQuote()
 const selection=getSelection()
 if(!active()||!selection||selection.isCollapsed||!selection.rangeCount||!$('#float'))return
 const element=node=>node?.nodeType===1?node:node?.parentElement
 const source=element(selection.anchorNode)?.closest('#assetDesk .aBody,.hDialog .hTaskText')
 if(!source||!source.contains(selection.focusNode)||source.closest('dialog:not([open])')||
   source.matches('.aBody')&&view!=='library')return
 const range=selection.getRangeAt(0),rect=range.getBoundingClientRect()
 const text=selection.toString().trim()
 if(!text||rect.bottom<0||rect.top>innerHeight||!(rect.width&&rect.height))return
 const dialog=source.closest('dialog')
 const button=quoteHandle=document.createElement('button')
 button.type='button';button.className='quoteHandle'
 button.innerHTML=icon('chat',15)+esc(msg('lib.quote'))
 ;(dialog||document.body).append(button)
 button.style.left=Math.round(Math.max(8,Math.min(innerWidth-button.offsetWidth-8,(rect.left+rect.right-button.offsetWidth)/2)))+'px'
 button.style.top=Math.round(rect.top>button.offsetHeight+10?rect.top-button.offsetHeight-6:Math.min(innerHeight-button.offsetHeight-6,rect.bottom+6))+'px'
 button.onpointerdown=e=>e.preventDefault()
 button.onclick=async()=>{
  try{
   if(!source.isConnected)return
   const quote=text.split(/\r?\n/).map(line=>'> '+line).join('\n')+'\n\n'
   const box=$('.bubble .composer textarea')
   if(quote.length+(box?.value.length||0)+2>30000){
    button.textContent=msg('lib.quoteLong')
    button.style.left=Math.min(button.offsetLeft,innerWidth-button.offsetWidth-8)+'px'
    return
   }
   if(!floating)await chatAction('float')
   if(floating)hideRecent(false)
   const input=$('.bubble .composer textarea')
   if(!input||!source.isConnected)return
   clearQuote();selection.removeAllRanges()
   if(dialog)dialog.close()
   input.value+=(input.value.trim()?'\n\n':'')+quote
   input.dispatchEvent(new Event('input',{bubbles:true}))
   input.focus()
   input.setSelectionRange(input.value.length,input.value.length)
   input.scrollTop=input.scrollHeight
  }catch(e){error(e)}
 }
}
document.addEventListener('selectionchange',offerQuote)
document.addEventListener('scroll',clearQuote,true)
document.addEventListener('keydown',e=>{if(e.key==='Escape')clearQuote()})
window.addEventListener('resize',clearQuote)
function assistantPage(){
 const key=$('.setup')?pendingStep:view
 const name=workFeatures()[key]?.name||document.title
 const sections=[]
 const captions=new Set(Object.values(languagePacks[locale].messages))
 const labels=workFeatures().team?.targets||{}
 const w=innerWidth,h=innerHeight
 const position=el=>{
  const r=el.getBoundingClientRect()
  return [Math.round(100*r.left/w),Math.round(100*r.top/h),Math.round(100*r.right/w),Math.round(100*r.bottom/h)]
 }
 for(const panel of document.querySelectorAll('.dashboard>section,main section.panel,.roster .memberBox,main .tabs,.aTop,.aFolders,.aBar .aViews,.aTabs,.calHead,.calTabs,.hHead,.recentWork>.row')){
  const heading=panel.querySelector('h1,h2,small')
  if(!panel.getClientRects().length)continue
  const title=panel.matches('.tabs')?name:panel.matches('.memberBox')?labels[panel.dataset.platform]||(panel.querySelector('#cxBinding')?'Codex':'Hermes'):panel.getAttribute('aria-label')||(panel.matches('.calTabs,.aTabs')?name:heading?.textContent)
  if(!captions.has(title)&&title!==name&&!Object.values(labels).includes(title))continue
  const data={title,rect:position(panel)}
  const controls=[...panel.querySelectorAll('button:not([disabled])')].filter(el=>el.getClientRects().length&&!el.closest('.member,.pwd,.hLines,.hChart,.hBillButton,.memberState')).map(el=>el.textContent.trim()||el.getAttribute('aria-label')).filter(Boolean)
  if(controls.length)data.controls=controls.filter(label=>captions.has(label)&&label.length<=32).slice(0,5)
  sections.push(data)
  if(sections.length>=8)break
 }
 const actions=pageActions()
 const bubble=$('.bubble')
 const reference=topicSelection.get($('.composer'))
 const object=reference?.object||currentObject(),{previous,feedback}=guides.get(current)||{}
 const descriptions=httpSite()?{server:msg('ui.http_guidance')}:cloudMembersRestricted()?{team:msg('api.paperclip_url')}:undefined
 const info=JSON.stringify({actions,descriptions,view:key,name,lang:locale,object,previous,feedback,overlay:bubble?position(bubble):null,sections})
 return {name,info,object,reference}
}

let current='',thread=null,allChats={items:[],folders:[]},choiceQueue=Promise.resolve(),archive=false,sending='',sentText='',floating=false
let chatSeq=0,sendingPersona=''
let chatMode='',mainId='',floatId=''
const hermesChoices=new Map()
// Keep drafts in this session, with the conversation that owns them.
const chatDrafts=new Map()
const draftKey=(id=current,who=persona())=>who+':'+id
function readDraft(f=$('#conversation .composer')){
 if(!f)return
 const value=f.querySelector('textarea').value
 const saved=chatDrafts.get(draftKey(f.dataset.id,f.dataset.persona))
 return {value,topic:topicSelection.get(f),turn:saved?.turn,unconfirmed:saved?.unconfirmed,
  rejection:saved&&(saved.unconfirmed||saved.value===value)?saved.rejection:null}
}
function restoreDraft(draft){
 const f=$('#conversation .composer')
 if(!f||!draft)return
 f.querySelector('textarea').value=draft.value
 if(draft.topic)setTopic(f,draft.topic)
}
function saveChatDraft(){
 const form=$('#conversation .composer')
 if(!form)return
 const key=draftKey(form.dataset.id,form.dataset.persona),draft=readDraft(form)
 if(draft.value||draft.topic||draft.unconfirmed)chatDrafts.set(key,draft)
 else chatDrafts.delete(key)
}
function chatBlocked(){
 return !!(sending||thread?.pending||$('#conversation[aria-busy=true]')||$('#conversation .chatRecovery[data-block]'))
}
function chatNotice(box,label,retryId,block=false){
 box.querySelector('.chatRecovery')?.remove()
 const notice=document.createElement('div')
 notice.className='chatRecovery'
 if(block)notice.dataset.block='1'
 notice.setAttribute('role','status')
 notice.textContent=label
 if(retryId!==undefined)notice.insertAdjacentHTML('beforeend',act('reloadChat',msg('ui.refresh_chat'),'link',retryId))
 box.prepend(notice)
}
function syncSend(){
 const form=$('#conversation .composer')
 if(!form)return
 const send=form.querySelector('[type=submit]'),connection=chatConnection()
 const label=connection?msg(connection.failed?'ui.retry_connection':'ui.connecting'):''
 send.disabled=chatBlocked()||!!connection&&!connection.failed
 send.classList.toggle('connection',!!connection)
 send.setAttribute('aria-busy',String(!!connection&&!connection.failed))
 send.textContent=label||'↑'
 send.setAttribute('aria-label',label||msg('ui.send'))
 const dials=form.querySelector('.hermesDials')
 if(connection&&dials.contains(visibleDial?.button))closeDial()
 dials.inert=!!connection
 const notice=$('#conversation .otherReply')
 if(sending&&sending!==current){
  if(!notice)form.insertAdjacentHTML('beforebegin','<div class="otherReply" role="status">'+esc(msg('ui.other_chat_wait'))+act('returnSending',msg('ui.other_chat_return'),'link',sending)+'</div>')
 }else if(notice){
  notice.remove()
  const box=form.querySelector('.hermesDials')
  if(box){box.innerHTML=assistantModelOptions();paintDials(box)}
 }
}
const hermesKey=()=>current||(floating?'float':persona())
function assistantModels(){return `<div class="hermesDials">${assistantModelOptions()}</div>`}
function assistantModelOptions(){
 const all=Object.entries(state.profileModels||{}),who=persona()
 const def=all.find(([,m])=>m[who])?.[0]||''
 const base=state.profileModels?.[def]?.id||cfg().model?.id||msg('ui.default_model')
 const models=[['',base+' · '+msg('ui.default_model')]]
 for(const [key,m] of all)if(key!==def){
  const same=all.some(([other,v])=>key!==other&&m.id===v.id&&m.provider===v.provider)
  models.push([key,m.id+' · '+m.provider+(same?' · '+(cfg().refs?.[m.ref]?.label||''):'')])
 }
 if(cfg().model?.native)for(const m of state.chatModels||[]){
  if(!all.some(([,v])=>m===v.id))models.push([m,m])
 }
 const choice=hermesChoices.get(hermesKey())||{}
 const selected=models.some(([id])=>id===choice.model)?choice.model:''
 const caps=state.chatOptions?.[selected||def]||{}
 const select=(id,label,rows,value)=>`<select id="hermes${id}" aria-label="${esc(label)}" ${sending||rows.length<2?'disabled':''}>${rows.map(([v,k])=>`<option value="${esc(v)}" ${value===v?'selected':''}>${esc(k)}</option>`).join('')}</select>`
 return `
 ${select('Model',msg('ui.hermes_model'),models,selected)}
 ${caps.efforts?.length?select('Effort',msg('ui.reasoning_effort'),[['',msg('ui.default_effort')],...caps.efforts.filter(e=>e!=='none').map(e=>[e,effortLabel[e]||e])],choice.effort):''}
 ${caps.tiers?.length?select('Speed',msg('ui.speed'),[['',msg('ui.default_speed')],['default',tierLabel.default],...caps.tiers.map(e=>[e,tierLabel[e]||e])],choice.speed):''}`
}
function changeHermes(id){
 const choice={model:$('#hermesModel').value}
 if(id!=='hermesModel'){choice.effort=$('#hermesEffort')?.value||'';choice.speed=$('#hermesSpeed')?.value||''}
 if(current){
  const chat=current,box=$('#conversation')
  choiceQueue=choiceQueue.catch(()=>{}).then(async()=>{
   try{
    await studio('chat-choice',{id:chat,...choice})
    if(box.isConnected&&current===chat&&thread){
     thread.choice=choice
     initialChoices.delete(box.querySelector('.composer'))
    }
   }catch(ex){
    if(!box.isConnected||current!==chat)return
    if(hermesChoices.get(chat)===choice){
     hermesChoices.set(chat,thread?.choice||{})
     closeDial()
     $('.hermesDials').innerHTML=assistantModelOptions()
     paintDials($('.hermesDials'))
    }
    error(ex)
   }
  })
 }
 hermesChoices.set(hermesKey(),choice)
 if(id==='hermesModel'){
  const box=$('.hermesDials'),button=box.querySelector('.dialButton')
  box.innerHTML=assistantModelOptions()
  if(button)box.append(button)
 }
 paintDials($('.hermesDials'))
 if(!visibleDial)$('.hermesDials .dialButton')?.focus({preventScroll:true})
}
async function closeFloat(){
 if(!floating)return
 await choiceQueue
 saveChatDraft()
 chatSeq++;floatId=current;current=mainId;thread=null;floating=false
 if($('#start'))$('#float')?.remove()
 else if($('#float'))$('#float').innerHTML=workLauncher()
 window.MotionAvatar?.sync()
}
function resetChat(){modelConnection=null;rolesRequest=null;meta={};backSteps=[];guides.clear();located=null;modelInfo=null;remoteChats.clear();grokAgent="";hermesChoices.clear();collapsedSections.clear();closeDial();cxRead.clear();waitingForPC=false;chatSeq++;chatMode=mainId=floatId='';cxModels.clear();cxEfforts.clear();cxSpeeds.clear();cxDrafts.clear();openGroups.clear();groupInit=false;cxHistory=[];cxHistoryState='';overviewData=null;selectedThread=selectedRoot=pendingThread='';historySeq++;clearTimeout(deskTimer);current='';thread=null;allChats={items:[],folders:[]};archive=false;floating=false;chatDrafts.clear();clearTimeout(ticker);sending=sentText=''}
function chatPage(){
 if(!chatMode||!current&&!active()&&['hermes','workbench'].includes(chatMode))chatMode=active()?'hermes':'codex'
 if(chatMode==='codex')return codexPage()
 if(chatMode==='dot'||chatMode==='grok')return remotePage(chatMode)
 if(!active())return `<div class="chatShell"><div class="rail"><h2>${msg('ui.chats')}</h2>${chatTabs()}</div><div class="talk"><div class="welcome">${chatTabs()}<h2>${msg('ui.hermes_is_disabled')}</h2>${act('manage',msg('ui.open_settings'),'primary')}</div></div></div>`
 return `<div class="chatShell"><div class="rail"><div class="row"><h2>${archive?msg('ui.archived'):msg('ui.chats')}</h2>${act('rail','×','fold')}</div>
 ${chatTabs()}${archive?'':`<button class="new" data-x="new">${icon('compose',17)+msg('ui.new_chat')}</button>`}
 <input autocomplete="off" type="search" id="filter" aria-label="${msg('ui.search_chats')}" placeholder="${msg('ui.search_chats')}">
 ${archive?'':`<div class="row"><small>${msg('ui.my_groups')}</small>${act('folder',msg('ui.new_group'))}</div>`}
 <div id="threads"></div><button type="button" data-x="archiveList" class="archive" aria-pressed="${archive}">${icon('archive',16)}<span>${msg('ui.archived')}</span></button></div>
 <div class="talk"><div class="talkTop">${act('rail',icon('collapse'),'toggle')}${heading()}</div><div id="conversation"></div></div></div>`
}
function groupRows(){
 const box=$('#threads')
 if(!box)return
 const q=$('#filter').value.toLowerCase()
 const folded=new Set([...box.querySelectorAll('details:not([open])')].map(x=>x.dataset.group))
 let parts=''
 for(const folder of [...(archive?[]:[null]),...allChats.folders,'']){
  const key=folder===null?'pinned':'folder:'+folder
  const label=folder===null?msg('ui.pinned'):folder||msg('ui.ungrouped')
  const items=allChats.items.filter(c=>!!c.archived===archive&&(archive||!c.pin?c.folder:null)===folder&&(c.title||'').toLowerCase().includes(q))
  if(!items.length&&(archive||q||folder===null))continue
  parts+=`<details data-group="${esc(key)}" ${!q&&folded.has(key)?'':'open'}><summary>${icon('expand',13)}${icon(folder===null?'pin':'folder',17)}<span>${esc(label)}</span></summary>`
  for(const c of items){
   const tip=(c.folder||msg('ui.ungrouped'))+' · '+(c.title||msg('ui.untitled'))+msg('ui.created')+dateStr(c.created)
   parts+=`<div class="thread ${current===c.id?'here':''}">
   <button data-x="select" data-v="${c.id}" title="${esc(tip)}"><span>${esc(c.title||msg('ui.untitled'))}${c.pending?' · '+msg('ui.chat_pending'):''}</span>${archive?`<small>${msg('ui.archived_2')} ${dateStr(c.archived)}</small>`:''}</button>
   ${archive?act('archive',msg('ui.restore'),'mini',c.id)+act('delete',msg('ui.delete'),'mini',c.id):act('archive',icon('archive',16),'mini quick',c.id)+act('more','•••','mini',c.id)}</div>`
  }
  parts+=(items.length?'':("<small>"+msg('ui.no_chats_yet')+"</small>"))+'</details>'
 }
 box.innerHTML=parts||("<small>"+msg('ui.no_matching_chats')+"</small>")
 for(const b of box.querySelectorAll('.mini')){
  const title=b.closest('.thread').querySelector('[data-x=select] span').textContent
  const label=b.classList.contains('quick')?msg('ui.archive'):b.dataset.x==='more'?msg('ui.chat_more'):b.textContent
  b.title=label+' · '+title;b.setAttribute('aria-label',b.title)
  if(b.dataset.x==='more')b.setAttribute('aria-expanded','false')
 }
 syncRail()
}
function dateStr(t){return new Date(t*1000).toLocaleString(locale,{timeZone:state.zone,hourCycle:'h23'})}
function syncRail(){
 const open=!!$('.chatShell .rail')?.getClientRects().length
 for(const b of document.querySelectorAll('.chatShell [data-x=rail]')){
  b.setAttribute('aria-label',msg('ui.chats'))
  b.setAttribute('aria-expanded',String(open))
 }
}
matchMedia('(max-width:980px)').addEventListener('change',syncRail)
function removeMenu(){
 $('#more')?.remove()
 $('[data-x=more][aria-expanded=true]')?.setAttribute('aria-expanded','false')
}
function more(b,id){
 removeMenu()
 b.setAttribute('aria-expanded','true')
 const c=allChats.items.find(v=>v.id===id)
 b.parentElement.insertAdjacentHTML('afterend',`<div id="more">${act('pin',c.pin?msg('ui.unpin'):msg('ui.pinned'),'',id)}${act('rename',msg('ui.rename'),'',id)}
 <label>${msg('ui.move_to')}<select data-chat="${id}">${['',...allChats.folders].map(k=>`<option value="${esc(k)}" ${k===c.folder?'selected':''}>${esc(k||msg('ui.ungrouped'))}</option>`).join('')}</select></label>
 ${act('delete',msg('ui.delete'),'danger',id)}</div>`)
 $('#more').scrollIntoView({block:'nearest'})
}
function composer(unconfirmed){
 const waiting=!!current&&sending===current
 const turns=thread?.messages||[]
 let body=turns.map((t,i)=>`<div class="mine">${esc(t.question)}</div><div class="reply">${chatPortrait()}<div>${assistantReply(t.answer,i)}</div></div>`).join('')

 if(unconfirmed)body+='<div class="mine">'+esc(unconfirmed)+'</div>'
 if(waiting)body+=`<div class="mine">${esc(sentText)}</div><div class="reply">${chatPortrait()}<div>${msg('ui.replying')}</div></div>`
 if(archive&&!current)return '<div class="history"></div>'
 if(!body&&!floating)body=`<div class="welcome">${chatPortrait()}<h1>${msg('ui.whats_on_your_mind')}</h1></div>`
 const hint=archive?'ui.archived_restore_to_continue':''
 return `<div class="history"><div>${body}</div></div>${hint?("<small>"+msg(hint)+"</small>"):`<form autocomplete="off" data-form="say" data-persona="${persona()}" data-id="${esc(current)}" class="composer">
 <textarea autocomplete="off" name="question" rows="2" maxlength="30000" aria-label="${msg('ui.message')}" placeholder="${msg('ui.whats_on_your_mind')}"></textarea><div class="row">${assistantModels()}<button type="submit" aria-label="${msg('ui.send')}" ${sending?'disabled':''}>↑</button></div></form>`}`
}
function drawChat(draft){
 if(!$('#conversation'))return
 const input=$('#conversation .composer textarea')
 const cursor=input&&document.activeElement===input&&input.form.dataset.id===current?
  [input.selectionStart,input.selectionEnd,input.selectionDirection]:null
 const pending=draft?.turn===thread?.messages?.length?draft:null
 closeDial();$('#conversation').innerHTML=composer(pending?.unconfirmed);paintDials($('.hermesDials'))
 if(thread?.pending)chatNotice($('#conversation'),msg('ui.chat_pending'),current,true)
 else if(pending?.rejection)chatNotice($('#conversation'),pending.rejection)
 else if(pending?.unconfirmed)chatNotice($('#conversation'),msg('ui.chat_missing_turn'),current)
 restoreDraft(draft)
 const next=$('#conversation .composer textarea')
 if(cursor&&next){
  next.focus({preventScroll:true})
  next.setSelectionRange(...cursor)
 }
 syncSend()
 window.MotionAvatar?.sync(!!current&&sending===current)
 const h=$('.history');if(thread?.messages?.length)h.scrollTop=h.scrollHeight
}
function listedChats(chats){
 const items=new Map(chats.items.map(c=>[c.id,c]))
 const first=[]
 for(const row of chats.pending||[]){
  if(items.has(row.id))items.get(row.id).pending=true
  else first.push(row)
 }
 return {...chats,items:[...first,...chats.items]}
}
async function openChat(id=current,received=false){
 const box=$('#conversation')
 if(!box)return false
 const seq=++chatSeq,who=persona()
 const title=id!==current&&allChats.items.find(c=>c.id===id)?.title
 const label=title?title.slice(0,100)+' · ':''
 if(received)box.dataset.awaitingRead='1'
 const valid=()=>seq===chatSeq&&box.isConnected&&who===persona()
 box.setAttribute('aria-busy','true')
 chatNotice(box,label+msg('ui.loading_chat'));syncSend()
 try{
  const chats=listedChats(await studio('chat-list',{persona:who}))
  if(!valid())return false
  const data=id?await studio('chat-read',{id,persona:who}):null
  if(!valid())return false
  const row=data?.chat||chats.items.find(c=>c.id===id)
  if(id&&(row?.id!==id||!!row.archived!==archive||data.persona&&data.persona!==who))throw Error(msg('api.chat_missing'))
  saveChatDraft()
  const draft=chatDrafts.get(draftKey(id))
  const listed=chats.items.find(c=>c.id===id)
  if(listed&&typeof data?.pending==='boolean')listed.pending=data.pending
  delete box.dataset.awaitingRead
  allChats=chats
  current=id;thread=data
  if(data?.choice)hermesChoices.set(id,data.choice)
  groupRows();drawChat(draft)
  return true
 }catch(ex){
  if(!valid())return false
  const waiting=!!box.dataset.awaitingRead
  chatNotice(box,label+msg(waiting&&id===current?'ui.chat_received':'ui.chat_load_error')+' '+ex.message,id,waiting||!box.querySelector('.composer'))
  return false
 }finally{
  if(valid()){box.removeAttribute('aria-busy');syncSend()}
 }
}
const initialChoices=new WeakSet()
async function startChat(form){
 if(!current){
  const key=hermesKey(),who=persona()
  const {id}=await studio('chat-new',{persona:who})
  if(!form.isConnected||who!==persona())return false
  // Creation and choice are separate writes. Reuse the created chat if choice fails.
  const pref=hermesChoices.get(key)
  chatDrafts.delete(draftKey())
  current=form.dataset.id=id
  thread={messages:[],choice:{}}
  if(pref){
   hermesChoices.set(id,pref)
   hermesChoices.delete(key)
   initialChoices.add(form)
  }
 }
 if(initialChoices.has(form)){
  const id=current,pref=hermesChoices.get(id)
  try{await studio('chat-choice',{id,...pref})}
  catch(e){
   if(form.isConnected&&current===id)chatNotice(form.closest('#conversation'),e.message)
   return false
  }
  if(!form.isConnected||current!==id)return false
  thread.choice=pref
  initialChoices.delete(form)
 }
 return true
}
async function jump(fresh=false,promote=false,confirmed=false){
 const target=floating||fresh&&chatMode==='workbench'?'workbench':'hermes'
 const previous=promote||fresh&&(floating||view==='chat'&&chatMode===target)?$('#conversation'):null
 const blank=fresh&&previous&&!current?readDraft():null
 const pageDirty=!confirmed&&(floating||view!=='chat')&&unsavedPage()
 if((pageDirty||blank?.value.trim()||blank?.topic)&&!await canLeave())return
 if(fresh)backSteps=[]
 if(floating&&!promote&&!fresh)await closeFloat()
 else await choiceQueue
 if(blank){
  chatDrafts.delete(draftKey(''))
  previous.replaceChildren()
 }
 if(floating){
  floatId='';mainId=current;floating=false
 }
 if(fresh||(!promote&&chatMode!==target)){current='';thread=null;hermesChoices.delete(target==='workbench'?'workbench':'personal')}
 chatMode=target;archive=false;view='chat'
 const loading=workspace(),box=$('#conversation')
 await loading
 if(box?.isConnected)box.querySelector('.composer textarea')?.focus()
}
function lockedMember(key,id){
 if(key!=='team'||!id)return false
 const platform=id.split(':',1)[0]
 return platform==='codex'?memberRestricted():Object.hasOwn(providers,platform)&&cloudMembersRestricted()
}
function pageActions(){
 return Object.fromEntries(workEntries().map(({target,name})=>[target,name]))
}
// Session-local references only. No form values, transcripts or provider responses.
const guides=new Map(),topicSelection=new WeakMap()
async function askAbout(object,caption,restore){
 if(!active())return
 if(!floating)await chatAction('float')
 const form=$('.bubble .composer')
 if(!form)return
 setTopic(form,{object,caption,restore})
 form.querySelector('textarea').focus()
}
function setTopic(form,{object,caption,restore}){
 topicSelection.set(form,{object,caption,restore})
 form.querySelector('.stepTopic')?.remove()
 const chip=document.createElement('button')
 chip.type='button';chip.className='stepTopic'
 chip.textContent=caption+' ×'
 chip.title=msg('ui.cancel')
 chip.onclick=()=>{topicSelection.delete(form);chip.remove()}
 form.prepend(chip)
}
function guideFor(id){
 if(!guides.has(id))guides.set(id,{})
 return guides.get(id)
}
function redrawStep(id,index){
 if(current!==id||persona()!=='workbench')return
 const row=$('.history')?.querySelectorAll('.reply>div')[index]
 if(row&&thread?.messages[index])row.innerHTML=assistantReply(thread.messages[index].answer,index)
 return row
}
function workChatId(){
 return floating||view==='chat'&&persona()==='workbench'?current:floatId
}
function workFeedback({type,id},state,{action=false,from,ticket,chat=workChatId()}={}){
 const guide=guides.get(chat),prior=guide?.feedback
 if(!prior||prior.type!==type||ticket&&ticket!==prior)return
 if(!['waiting','completed','failed','cancelled'].includes(state))return
 if(type==='team'){
  // Reading a member or painting a status card is never a user action.
  const begin=action&&state==='waiting'&&id
  const resolve=begin&&from&&prior.id===from&&id.startsWith(from+':')
  if(!begin&&(!ticket||!memberActions.has(prior)))return
  if(prior.id&&prior.id!==id&&!resolve)return
  if(!begin&&state==='waiting')return prior
  if(begin)guide.previous={type,id}
 }else if(prior.id?prior.id!==id:id&&!action)return
 guide.feedback={type,id:id||undefined,state}
 if(type==='team'&&state==='waiting')memberActions.add(guide.feedback)
 redrawStep(chat,guide.index)
 return guide.feedback
}
const memberActions=new WeakSet()
async function trackedAction(object,action){
 const chat=workChatId(),pending=workFeedback(object,'waiting',{action:true})
 const settle=state=>{
  if(pending&&workChatId()===chat&&guides.get(chat)?.feedback===pending)workFeedback(object,state,{ticket:pending})
 }
 try{
  const result=await action()
  settle('completed')
  return result
 }catch(e){settle('failed');throw e}
}
function stepResult(guide,value,index,state){
 const {key:type,id}=destination(value)
 if(!type)return
 Object.assign(guide,{value,index,feedback:{type,id:id||undefined,state}})
 if(state==='opened'&&id)guide.previous={type,id}
}
const stepLabels={
 waiting:'ui.guide_waiting',completed:'ui.guide_completed',failed:'ui.guide_failed',
 cancelled:'ui.guide_cancelled',stale:'ui.guide_stale',unavailable:'ui.guide_unavailable'
}
function stepCard(value,label,index){
 const {item,key}=destination(value)
 const guide=guides.get(current)
 const state=guide?.index===index&&guide.value===value?guide.feedback?.state:''
 const glyph=item.icon||(Object.hasOwn(paths,key)?key:item.parent||'settings')
 const caption=state==='opened'?msg('ui.page_opened',{name:label}):state==='stale'&&unsavedPage()?msg('ui.guide_unsaved'):state?msg(stepLabels[state]):''
 const main=act('pageAction',icon(glyph,18)+'<span>'+esc(label)+'</span>'+icon('arrow',15),'softBtn pageAction',value)
 const status=caption?`<span role="status" class="navResult" data-state="${state}">${esc(caption)}</span>`:''
 const controls=state&&index===thread?.messages.length-1?`<span class="stepActions">${act('guideNext',msg('ui.guide_next'))}${act('guideStop',msg('ui.guide_stop'))}</span>`:''
 return `<span class="workStep">${main}${status}${controls}</span>`
}
const marker=/\[\[(cogniva|navigate):([a-zA-Z][a-zA-Z0-9_-]*(?::[^\]\r\n]{1,1536})?)\]\]/g
function destination(value){
 const colon=value.indexOf(':')
 const key=colon<0?value:value.slice(0,colon)
 let id=colon<0?'':value.slice(colon+1)
 if(id.includes('%')&&!id.includes('://'))try{id=decodeURIComponent(id)}catch{return {}}
 if(lockedMember(key,id))return {key,id,item:null}
 const features=workFeatures()
 const item=Object.hasOwn(features,key)?features[key]:null
 // Object pages also resolve dynamic identifiers through their own locator.
 if(id&&item?.targets&&!item.locate&&!Object.hasOwn(item.targets,id))return {}
 return {key,id,item}
}
function automaticTarget(answer){
 const text=String(answer||'').trim(),tags=[...text.matchAll(marker)]
 const [tag]=tags
 return tags.length===1&&tag[1]==='navigate'&&text.endsWith(tag[0])?tag[2]:''
}
function assistantReply(text,index){
 if(persona()!=='workbench')return esc(text??'')
 const buttons=new Map()
 const answer=String(text??'').replace(marker,(tag,mode,value,offset,source)=>{
  const {item,id}=destination(value)
  if(!item)return msg('ui.unavailable')
  const target=id.split(':',1)[0]
  const label=item.targets&&Object.hasOwn(item.targets,target)?item.targets[target]:id&&item.recordName||item.name
  if(archive)return label
  buttons.set(value,{label,id})
  // Keep the sentence readable if a model uses an action as an inline noun.
  return mode==='cogniva'&&/[^\s。！？.!?：:]\s*$/u.test(source.slice(0,offset).split('\n').pop())?label:''
 })
 const links=[...buttons].map(([value,{label,id}])=>{
  const duplicate=id&&[...buttons.values()].some(b=>b.label===label&&b.id!==id)
  return stepCard(value,duplicate?label+' · '+id:label,index)
 })
 return esc(answer.replace(/\n(?:[ \t]*\n){2,}/g,'\n\n').trim())+links.join('')
}
function carryBubble(bubble){
 if(!$('#float'))root.insertAdjacentHTML('beforeend','<div id="float"></div>')
 $('#float').replaceChildren(bubble)
}
let intent=0,backSteps=[],located=null
// Any intervening user action makes an automatic instruction a manual link.
for(const event of ['click','input','change','wheel','touchmove','keydown','pointerdown'])document.addEventListener(event,()=>intent++,{capture:true,passive:true})
function currentObject(){
 const memberRef=window.memberContext?.()
 if(memberRef)return {type:memberRef.type,id:memberRef.id}
 const receipt=$('dialog[open][data-receipt]')?.dataset.receipt
 if(receipt)return {type:'schedule',id:'receipt:'+receipt}
 const role=$('#modelPanel')?.dataset.target
 if(role)return {type:'model',id:role}
 const task=$('dialog[open] .hDialogBody[data-task]')?.dataset.task
 if(task)return {type:'task',id:task}
 const member=$('.hSeat[aria-pressed=true]')?.dataset.value
 if(member)return {type:'team',id:member}
 if(view==='library'&&$('#assetDesk'))return Library.current()
 if(located?.node.isConnected&&located.node.matches('.hDialogBody')&&located.node.querySelector('[data-hub=retry]'))return null
 if(located?.node.isConnected&&view!=='office'&&!located.node.closest('dialog:not([open])'))return located.object
 return null
}
function dirtyForms(forms){
 return [...forms].some(form=>{
  if(form.matches('.composer,#aSearch,[role=search]'))return false
  if(form.dataset.form==='profile'&&(avatar!==(cfg().profile?.avatar||'')||workAvatar!==(cfg().workAvatar||'')))return true
  return [...form.elements].some(el=>{
   if(el.matches('button,[type=hidden],[type=submit],[type=search]'))return false
   if(el.matches('input[type=file][data-staged]'))return true
   if(el.matches('select'))return [...el.options].some(o=>o.defaultSelected)?
    [...el.options].some(o=>o.defaultSelected!==o.selected):el.selectedIndex>0
   return el.matches('[type=checkbox],[type=radio]')?el.checked!==el.defaultChecked:
    el.matches('input,textarea')&&el.value!==el.defaultValue
  })
 })
}
function unsavedPage(){
 return !!window.Portal?.dirty?.()||dirtyForms(document.querySelectorAll('main form,.setup form,#studioSettingsDialog form'))
}
function editingPage(){return !!$('dialog[open]')||unsavedPage()}
async function canLeave(){
 const page=generation
 return await askConfirm(msg('ui.guide_discard'),'',msg('ui.guide_leave'))&&page===generation
}
function pageStamp(){return JSON.stringify([generation,intent,chatMode,floating,currentObject()])}
async function channelDestination(id,valid){
 if(id&&!Object.hasOwn(platforms,id))return
 const next=await api('state')
 if(!next||!valid())return
 state=next
 if(!active()){await workspace();return}
 await setupView('channels')
 if(id)return document.getElementById('dot-'+id)?.closest('.service')
 return $('#notify')?.closest('[hidden]')?$('.channelList'):$('#notify')
}
function rememberPage(){
 const key=$('.setup')?pendingStep:view
 const object=currentObject()
 const origin=generation,source=guides.get(current)?.source
 const value=object&&!['library','schedule'].includes(key)?object.type+':'+object.id:key
 const top=scrollY,main=$('main')?.scrollTop,restore=Library.bookmark()||Planner.bookmark()||window.memberBookmark?.()
 return {value,restore:async valid=>{
  if(restore)await restore(valid)
  if(!valid())return
  if(main&&$('main'))$('main').scrollTop=main
  window.scrollTo(0,top)
  if(source?.generation===origin)await source.restore(valid)
 }}
}
function returnControl(){
 const button=$('[data-x=pageBack]')
 if(button)button.hidden=!backSteps.length
}
function navigationError(){
 const box=$('.bubble .history>div')
 if(!box)return error(Error(msg('ui.target_missing')))
 box.querySelector('.navFailure')?.remove()
 box.insertAdjacentHTML('beforeend',`<div role="alert" class="navFailure">${esc(msg('ui.target_missing'))}</div>`)
 box.parentNode.scrollTop=box.parentNode.scrollHeight
}
async function showPanel(value,fromReply=false,back=null){
 const {key,id,item}=destination(value)
 if(!item||id&&!item.locate&&!item.open){navigationError();return false}
 if(unsavedPage()&&!await canLeave())return false
 const ticket=++intent,start=generation,chat=workChatId()
 const valid=()=>ticket===intent
 const keepSource=fromReply||(!back&&item.open&&$('#desk')&&view==='library')
 const previous=keepSource?rememberPage():null
 const priorModal=$('dialog:modal')
 const fromChat=view==='chat'&&!!$('.chatShell')&&!floating&&fromReply
 const dest=id&&item.objectPage?item.objectPage(id):item.render?key:item.parent
 const draft=fromChat&&readDraft()
 await choiceQueue.catch(()=>{})
 if(!valid()||generation!==start)return false
 if(dest==='chat'){
  if(floating&&(back||fromReply)){await jump(false,true,true);return view==='chat'&&!!$('#conversation')}
  if(floating)await closeFloat()
  if(view==='chat'&&$('.chatShell'))return true
 }
 let target
 try{
  if(item.open)target=await item.open(id,()=>valid()&&start===generation)
  else{
   if(view!==dest||!$('#desk')||id||item.select&&!item.inPlace){
    if(dest==='office')Portal.enteringOffice(view)
    view=dest
    const loading=workspace(),render=generation
    await loading
    if(!valid()||generation!==render)return false
   }
   const owner=generation
   target=id?await item.locate(id,valid):item.select?await item.select():$('#desk main')
   if(owner!==generation&&['pending','approval','task'].includes(key))return false
  }
 }catch(ex){
  if(valid()){
   if(fromReply&&key==='check')workFeedback({type:key},'failed',{chat})
   error(ex)
  }
  return false
 }finally{
  if(fromChat&&persona()==='workbench'&&!$('.chatShell')&&active()&&($('#desk')||$('.setup'))&&!$('#float .bubble')){
   mainId=floatId=current;floating=true;archive=false
   mountBubble();drawChat(draft)
  }
 }
 if(!valid())return false
 if(previous&&start!==generation){
  const backButton=$('.setup .subtle [data-x=manage]')
  if(backButton)backButton.textContent=msg('ui.back')
  backSteps.push(previous)
  if(backSteps.length>10)backSteps.shift()
 }else if(!back&&!fromReply&&!item.open)backSteps=[]
 returnControl()
 const modal=target?.closest('dialog:modal')||$('dialog:modal')
 // A native detail dialog owns its read error and retry. Never invent a missing item on top.
 if(!target&&modal&&modal!==priorModal&&['pending','approval','task'].includes(key))
  target=modal.querySelector('[data-hub=retry]')?.closest('.hDialogBody')
 if(!target?.isConnected||target.closest('[hidden],[inert]')||!target.getClientRects().length||getComputedStyle(target).visibility!=='visible'||modal&&!modal.contains(target)||target.matches(':disabled')){
  navigationError();return false
 }
 located=id?{node:target,object:{type:key,id}}:null
 if(back)await back.restore(valid)
 else if(id||item.select||item.open&&!modal){
  target.scrollIntoView({block:'center',inline:'nearest'})
  if(target.tabIndex<0)target.tabIndex=-1
  target.focus({preventScroll:true})
  if(!target.contains(document.activeElement)){navigationError();return false}
  if(!matchMedia('(prefers-reduced-motion: reduce)').matches)target.animate([{outline:'3px solid #416cf9'},{outline:'3px solid transparent'}],{duration:2200})
 }
 return valid()
}
function mountBubble(){
 if(!$('#float'))root.insertAdjacentHTML('beforeend','<div id="float"></div>')
 const controls=[['pageBack','←','back'],['recentChats',icon('clock',18),'history'],['new','＋','new_chat_2'],['expand-chat','↗','open_in_chats'],['min','×','collapse']]
 $('#float').innerHTML=`<div class="bubble"><div class="row">${heading()}<div>${controls.map(([k,mark])=>act(k,mark,'toggle')).join('')}</div></div>
 <section id="recentChats" hidden><header class="row"><h2>${msg('ui.history')}</h2>${act('closeRecent',msg('ui.back_to_chats'),'link')}</header>
 <div class="recentSearch">${icon('search',16)}<input type="search" autocomplete="off" id="recentFilter" placeholder="${msg('ui.search_chats')}" aria-label="${msg('ui.search_chats')}"></div>
 <div id="recentItems" aria-live="polite"></div></section><div id="conversation"></div></div>`
 $('.bubble').querySelectorAll('.toggle').forEach((el,i)=>{
  el.title=msg('ui.'+controls[i][2]);el.setAttribute('aria-label',el.title)
 })
 returnControl()
 const toggle=$('[data-x=recentChats]')
 toggle.setAttribute('aria-controls','recentChats')
 toggle.setAttribute('aria-expanded','false')
 $('.bubble').onkeydown=e=>{
  if(e.key==='Escape'&&!$('#recentChats').hidden){
   e.preventDefault();hideRecent()
  }
 }
}
function hideRecent(focus=true){
 const panel=$('#recentChats')
 panel.hidden=true
 panel.recentState=null
 $('[data-x=recentChats]').setAttribute('aria-expanded','false')
 $('#conversation').hidden=false
 if(focus)$('[data-x=recentChats]')?.focus()
}
function renderRecent({items,failure}){
 const query=$('#recentFilter').value.trim().toLowerCase()
 const fmt=new Intl.DateTimeFormat(locale,{timeZone:state.zone,month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23'})
 $('#recentItems').innerHTML=items.filter(c=>!c.archived&&
   [c.title,c.folder].some(v=>(v||'').toLowerCase().includes(query))).map(c=>{
  const active=c.id===current
  const name=(c.title||msg('ui.untitled'))+(c.pending?' · '+msg('ui.chat_pending'):'')
  const stamp=fmt.format(1000*(c.updated||c.created))
  return `<button type="button" data-x="resumeRecent" data-v="${esc(c.id)}" aria-current="${active}" title="${esc(name)}">
   <span>${icon(c.pin?'pin':'chat',16)}<b>${esc(name)}</b>${active?icon('check',16):''}</span>
   <small><span>${esc(c.folder||'')}</span><time>${esc(stamp)}</time></small></button>
   ${failure?.id===c.id?`<div class="chatRecovery" role="status">${esc(failure.message)}${act('retryRecentChat',msg('lib.retry'),'link',c.id)}</div>`:''}`
 }).join('')||`<p>${msg(query?'ui.no_matching_chats':'ui.no_chats_yet')}</p>`
}
async function toggleRecent(b){
 const panel=$('#recentChats'),input=$('#recentFilter')
 if(!panel.hidden)return hideRecent()
 closeDial()
 $('#conversation').hidden=true
 panel.hidden=false
 const recent=panel.recentState={items:[],failure:null,readSeq:0}
 b.setAttribute('aria-expanded','true')
 input.value='';input.oninput=null
 $('#recentItems').textContent=msg('ui.loading_chat')
 if(matchMedia('(pointer:fine)').matches)input.focus()
 try{
  const {items}=listedChats(await studio('chat-list',{persona:'workbench'}))
  if(!panel.isConnected||panel.recentState!==recent)return
  recent.items=items
  input.oninput=()=>renderRecent(recent)
  renderRecent(recent)
 }catch(e){
  if(!panel.isConnected||panel.recentState!==recent)return
  $('#recentItems').innerHTML=`<p role="alert">${esc(e.message)}</p>${act('retryRecent',msg('lib.retry'),'softBtn')}`
 }
}
async function resumeRecent(id){
 if(current===id)return hideRecent()
 const panel=$('#recentChats'),recent=panel.recentState,seq=++recent.readSeq
 const live=()=>panel.isConnected&&panel.recentState===recent&&seq===recent.readSeq
 let data
 try{
  data=await studio('chat-read',{persona:'workbench',id})
  if(!live())return
  if(data.chat?.id!==id||data.persona&&data.persona!=='workbench')throw Error(msg('api.chat_missing'))
 }catch(e){
  if(!live())return
  recent.failure={id,message:e.message||msg('ui.chat_load_error')}
  renderRecent(recent)
  $('#recentItems [data-x=retryRecentChat]')?.focus()
  return
 }
 if(data.chat.archived){hideRecent(false);return toggleRecent($('[data-x=recentChats]'))}
 backSteps=[];returnControl()
 chatSeq++
 saveChatDraft()
 const box=$('#conversation'),draft=chatDrafts.get(draftKey(id))
 box.removeAttribute('aria-busy')
 delete box.dataset.awaitingRead
 thread=data;floatId=current=id
 hermesChoices.set(id,data.choice||{})
 hideRecent(false);drawChat(draft);$('.composer textarea')?.focus()
}
async function navigateReply(value,id,index=thread?.messages.length-1,blocked=''){
 if(current!==id||persona()!=='workbench'||!(index>=0))return
 const guide=guideFor(id)
 const update=state=>{
  stepResult(guide,value,index,state)
  const row=redrawStep(id,index)
  // Lock only this navigation, not subsequent business status updates.
  if(state==='waiting'&&row)for(const button of row.querySelectorAll('.pageAction')){
   if(button.dataset.v===value)button.disabled=true
  }
 }
 if(blocked){update(blocked==='unsaved'?'stale':blocked);return}
 const dirty=unsavedPage()
 update('waiting')
 const pending=guide.feedback
 const opened=await showPanel(value,true)
 if(current!==id||guides.get(id)!==guide||guide.value!==value||guide.index!==index)return
 if(guide.feedback!==pending){
  if(opened&&guide.feedback?.id)guide.previous={type:guide.feedback.type,id:guide.feedback.id}
  return
 }
 if(opened&&value==='check'&&workFeatures().check?.inPlace)update('completed')
 else update(opened?'opened':dirty&&unsavedPage()?'cancelled':'unavailable')
}
async function chatAction(k,id,b){
 if(k==='guideNext'){
  const input=$('.composer textarea')
  if(input&&!input.value)input.value=msg('ui.guide_prompt')
  input?.focus()
  return
 }
 if(k==='guideStop'){
  const guide=guides.get(current)
  guides.delete(current)
  if(guide)redrawStep(current,guide.index)
  return
 }
 if(k==='pageBack'){
  const step=backSteps.at(-1)
  if(step&&await showPanel(step.value,false,step))backSteps.pop()
  returnControl();return
 }
 if(k==='pageAction')return navigateReply(id,current,[...$('.history').querySelectorAll('.reply')].indexOf(b.closest('.reply')))
 if(k==='rail'){$('.chatShell').classList.toggle('flip');syncRail();return}
 if(k==='closeRecent')return hideRecent()
 if(k==='retryRecent'){
  hideRecent(false)
  return toggleRecent($('[data-x=recentChats]'))
 }
 if(k==='returnSending'){
  if(!id||id!==sending)return
  if(persona()===sendingPersona)return openChat(id)
  if(floating&&unsavedPage()&&!await canLeave())return
  if(id!==sending||!b.isConnected)return
  if(floating)await closeFloat()
  chatMode=sendingPersona==='workbench'?'workbench':'hermes'
  current=id;thread=null;view='chat';archive=false
  return workspace()
 }
 if(k==='reloadChat'){
  if(await openChat(id)&&!floating&&floatId===id)floatId=''
  return
 }
 if(k==='float'){
  await choiceQueue.catch(()=>{})
  mainId=current;current=floatId;thread=null;floating=true;archive=false
  mountBubble()
  await openChat();$('.composer textarea')?.focus();return
 }
 if(k==='recentChats')return toggleRecent(b)
 if(k==='resumeRecent'||k==='retryRecentChat')return resumeRecent(id)
 if(k==='min')return closeFloat()
 if(k==='expand-chat')return jump(false,true)
 if(k==='new'||k==='chat')return jump(k==='new')
 if(k==='more')return more(b,id)
 await choiceQueue
 if(!b?.isConnected)return
 if(k==='select'){
  $('.chatShell').classList.remove('flip');syncRail()
  if(await openChat(id)&&id===floatId)floatId=''
  return
 }
 else if(k==='archiveList'){
  archive=!archive;current='';thread=null
  const loading=workspace()
  if(matchMedia('(max-width:980px)').matches)$('.chatShell').classList.add('flip')
  syncRail()
  $('[data-x=archiveList]').focus()
  return loading
 }
 else if(k==='folder'||k==='rename'){
   const placeholder=k==='folder'?msg('ui.new_group_2'):msg('ui.rename_chat')
   const edit=k==='rename'?allChats.items.find(r=>r.id===id).title:''
   const box=k==='folder'?$('#threads'):b.closest('#more')||$('#threads')
   const editing=box.querySelector(':scope > form')
   if(editing)return editing.querySelector('input').focus()
   box.insertAdjacentHTML('afterbegin',`<form autocomplete="off" data-form="${k}" data-id="${id}" class="inline"><input name="title" required maxlength="${k==='folder'?44:100}" placeholder="${placeholder}" value="${esc(edit)}"><button>${msg('ui.save')}</button></form>`)
   const form=box.querySelector('form')
   form.onkeydown=e=>{
    if(e.key==='Escape'){form.remove();b.focus()}
   }
   form.querySelector('input').select()
   return
 }else{
   if(k==='delete'&&!await askConfirm(msg('ui.delete_this_chat_extracted_knowledge_will_remain')))return
   const row=allChats.items.find(c=>c.id===id)
   if(!row)return
   const change=k==='archive'||k==='pin'?{enabled:row[k==='archive'?'archived':'pin']?'0':'1'}:{}
   await studio('chat-'+k,{id,...change})
   if(!$('#conversation')||!b.isConnected)return
   if(k==='delete'){guides.delete(id);chatDrafts.delete(draftKey(id))}
   if(current===id&&k!=='pin'){
    if(k==='archive')saveChatDraft()
    $('#conversation').replaceChildren()
    current='';thread=null
   }
 }
 await openChat()
}
async function manage(){
 const prior=cfg().rev
 await latest()
 if(cfg().rev!==prior)refreshChatOptions(cfg().rev)
 if(backSteps.length&&$('.setup'))return chatAction('pageBack')
 if(view!=='team'||!$('.setup'))view='settings'
 return workspace()
}
async function runX(b){
 const k=b.dataset.x,id=b.dataset.v
 if(k==='configureHttp')return await window.openSiteSettings()
 if(k==='dismissHttp'){rememberHttpDismissal(httpSite());b.closest('.httpNotice')?.remove();return}
 if(k==='refresh')return refresh()
 if(k==='retryProgress')return progress()
 if(k==='refreshUsage')return refreshUsage()
 if(k==='viewUsage')return Portal.usage()
 if(k==='modelRoles')return openAuxModels()
 if(k==='listCompatible')return listCompatible(b)
 if(k==='closeStudioSettings')return closeStudioSettings()
 if(k==='cancelKey'){
  const f=b.closest('form')
  f.ref.value=f.lastRef
  f.key.value=f.label.value=''
  showKey(f);f.ref.focus()
  return
 }
 if(k==='manage')return manage()
 if(k==='edit'){
   if(state.step==='home'&&!['install','profile','choose'].includes(id))return showPanel(id)
   if(floating&&state.step!=='home')await closeFloat()
   if(id==='install')return setupView('install')
   if(id==='choose'){
    const profile=$('.setup form[data-form=profile]')
    if(profile&&dirtyForms([profile])&&!await canLeave())return
    return go('choose')
   }
   if(id==='model'&&cfg().active&&!cfg().profile)return setupView('profile')
   if(id==='channels'&&!cfg().model)return setupView(cfg().profile?'model':'profile')
   return go(id)
 }
 if(k==='skip'||k==='install'||k==='retryInstall'){
   await zoneQueue
   if($('#zone'))await api('zone',{zone:$('#zone').value})
   if(k==='skip'){if(cfg().active)await studio('disable');await api('defer',{});return load()}
   const assistant=$('[name=assistant]:checked')?.value||'hermes'
   await studio('install',{assistant});await latest();return setupView('install')
 }
 if(k==='disable'){
   if(!await askConfirm(msg('ui.disable_the_assistant_and_channels_settings_and')))return
   await studio('disable');resetChat();return load()
 }
 if(k==='restart'){await studio('restart');return manage()}
 if(k==='chooseAvatar')return photoDialog(id)
 if(k==='role'){
  modelTarget(id)
  return chooseRole(id)
 }
 if(k==='roleNew')return editRole($('.roleModal:not(.auxModels)'))
 if(k==='roleBack')return closeRoleDialog(b.closest('dialog'))
 if(['reuse','resetRole','followRole','saveExtract'].includes(k)){
  const choice=$('#extractChoice')?.value
  const change=k==='saveExtract'?(['follow','off'].includes(choice)?{mode:choice}:{mode:'fixed',reuse:choice}):
   k==='reuse'?{reuse:$('#reuse').value}:k==='followRole'?{follow:'1'}:{reset:'1'}
  return saveModel(b,{role:modelRole,...change})
 }
 if(k==='signin')return signIn()
 if(k==='cancelLogin')return cancelLogin()
 if(k==='probe-channel'){
  checkBinding(id)
  b.textContent=msg('ui.checking')
  return pollChannels()
 }
 if(k==='bind')return bind(id)
 if(k==='cancelBind'){
  const forms=$('#authPanel')?.querySelectorAll('form')
  if(forms&&dirtyForms(forms)&&!await canLeave())return
  if(b.isConnected)return cancelBind()
 }
 if(k==='reloadChannels'){
  if($('#authPanel form')&&unsavedPage()&&!await canLeave())return
  return showChannels($('#authPanel').dataset.recheck==='saved')
 }
 if(k==='unlink'){
   const binding=bindingFor(id)
   if(!await askConfirm(msg('ui.disconnect')+platforms[id]+msg('ui.and_remove_local_authorization'))||!b.isConnected)return
   return channelAction(async panel=>{
    await trackedAction({type:'channels',id},()=>studio('unlink',{platform:id,binding}))
    if(panel.isConnected)return showChannels()
   },true)
 }
 if(k==='forget'){
   if(!await askConfirm(msg('ui.remove_this_credential_from_openbao')))return
   const form=b.closest('form')
   if(!form?.isConnected)return
   await studio('forget',{ref:id})
   const next=await api('state')
   if(next&&b.isConnected&&form.isConnected){cfg().refs=next.assistant.refs;updateRefs()}
   return
 }
 if(k==='preview'){
  const text=msg('ui.cogniva_connected_this_is_a_test_notification')
  const platform=cfg().notify,binding=bindingFor(platform)
  if(!platform||$('#notify').value!==platform)return
  const preview=platform==='weixin'?text+'\n\n'+msg('ui.wx_intro'):text
  if(!await askConfirm(msg('ui.send_to')+platforms[platform]+(locale==='zh-CN'?'？':'?'),preview,msg('ui.send'))||!b.isConnected)return
  return channelAction(async panel=>{
   const result=$('#sendResult')
   result.hidden=true;result.classList.remove('pending')
   b.dataset.pending='1';b.textContent=msg('ui.working_2')
   try{
    await studio('deliver',{text,platform,binding})
    if(!panel.isConnected)return
    result.hidden=false
    result.textContent=msg(platform==='weixin'?'ui.wx_accepted':'ui.sent_to',{channel:platforms[platform]})
    b.textContent=msg('ui.test_again')
   }catch(e){
    if(!panel.isConnected)return
    if(!channelRejected(e)){
     result.hidden=false
     result.classList.add('pending')
     result.textContent=msg('ui.send_uncertain')
     b.textContent=msg('ui.test_again')
     return
    }
    b.textContent=msg('ui.preview_and_send_a_test');$('#testSend').append($('#error'));throw e
   }finally{delete b.dataset.pending}
  })
 }
 if(k==='done')return state.step==='home'?closeStudioSettings():go('check')
 return chatAction(k,id,b)
}
function photoDialog(who){
 const draft=$('[data-form=profile]')
 const initial=draft?(who==='work'?workAvatar:avatar):who==='work'?cfg().workAvatar:who==='personal'?cfg().profile?.avatar:state.avatars?.[who]
 const kind=who.split(':')[0]
 const fallback=kind==='codex'?'/codex.png':kind==='dot'?'/openai.svg':kind==='grok'?'/grok.svg':'/hermes.png'
 const options=state.avatarOptions||[]
 const motion=src=>src.startsWith('/motion-')
 const labels={builtin:msg('ui.avatar_builtin'),motion:msg('ui.avatar_motion'),upload:msg('ui.avatar_upload')}
 const tabs=Object.keys(labels)
 let selected=initial||'',tab=motion(selected)?'motion':'builtin'

 const dialog=document.createElement('dialog')
 dialog.className='cropper'
 dialog.setAttribute('aria-labelledby','photoTitle')
 dialog.innerHTML=`<div class="row"><h2 id="photoTitle">${msg('ui.profile_picture')}</h2><button aria-label="${msg('ui.close')}" data-close>×</button></div>
 <div class="avatarHeader"><img data-motion-preview class="avatarPreview portrait" src="${esc(selected||fallback)}" alt=""><button type="button" class="link" data-reset>${msg('ui.reset')}</button></div>
 <div class="avatarTabs">${tabs.map(t=>`<button type="button" data-tab="${t}">${labels[t]}</button>`).join('')}</div>
 <div class="avatarGrid"></div>
 <div class="avatarUpload">
 <button type="button" class="dropZone"><svg width="38" height="38" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M4 16v3q0 2 2 2h12q2 0 2-2v-3M12 16V3M6 9l6-6 6 6"/></svg>
 <b>${msg('ui.drop_an_image_here_or_click_to')}</b><small>JPG、PNG、WebP · ${msg('ui.up_to_10_mb')}</small></button>
 <div class="cropArea" hidden><div class="stage"><canvas width="640" height="640" tabindex="0" aria-label="${msg('ui.drag_or_use_arrow_keys_to_adjust')}"></canvas></div>
 <small>${msg('ui.drag_to_reposition')}</small>
 <div class="row zoom"><span>−</span><input aria-label="${msg('ui.zoom')}" type="range" min="1" max="4" step=".01" value="1"><span>＋</span></div></div>
 </div><p role="alert" hidden></p><div class="row"><button class="link" data-pick hidden>${msg('ui.choose_another')}</button><button class="link" data-close>${msg('ui.cancel')}</button><button class="primary" disabled>${msg('ui.use_picture')}</button></div>`
 document.body.append(dialog)
 const find=q=>dialog.querySelector(q),canvas=find('.cropArea canvas'),ctx=canvas.getContext('2d')
 const range=find('[type=range]'),drop=find('.dropZone'),err=find('p'),ok=find('.primary')
 let photoSource,bmp,offsetX=0,offsetY=0,drag,ver=0
 const preview=find('.avatarPreview'),grid=find('.avatarGrid')
 function previewAvatar(src){
  preview.src=src||fallback
  if(dialog.open)window.MotionAvatar?.sync()
 }
 function display(){
  const uploading=tab==='upload'
  find('.avatarUpload').hidden=!uploading
  find('[data-pick]').hidden=!uploading||!bmp
  grid.hidden=uploading
  for(const b of dialog.querySelectorAll('[data-tab]'))b.setAttribute('aria-pressed',b.dataset.tab===tab)
  if(!uploading){
   grid.innerHTML=options.filter(src=>motion(src)===(tab==='motion')).map((src,i)=>
    `<button type="button" aria-pressed="${src===selected}" aria-label="${labels[tab]} ${i+1}" data-src="${esc(src)}"><img alt="" src="${esc(src)}"></button>`).join('')
  }
  preview.hidden=uploading&&!!bmp
  previewAvatar(selected)
  find('[data-reset]').disabled=!selected&&!uploading
  ok.disabled=uploading?!bmp:selected===(initial||'')
  err.hidden=true
 }
 for(const b of dialog.querySelectorAll('[data-tab]'))b.onclick=()=>{ver++;tab=b.dataset.tab;display()}
 grid.onclick=e=>{
  const b=e.target.closest('[data-src]')
  if(!b)return
  selected=b.dataset.src
  previewAvatar(selected)
  for(const item of grid.children)item.setAttribute('aria-pressed',item===b)
  ok.disabled=selected===initial
  find('[data-reset]').disabled=false
 }
 find('[data-reset]').onclick=()=>{ver++;selected='';tab='builtin';display()}
 display()
 function draw(){
  const scale=640/Math.min(bmp.width,bmp.height)*Number(range.value)
  const x=(bmp.width*scale-640)/2,y=(bmp.height*scale-640)/2
  offsetX=Math.min(x,Math.max(-x,offsetX));offsetY=Math.min(y,Math.max(-y,offsetY))
  ctx.clearRect(0,0,640,640)
  ctx.drawImage(bmp,offsetX-x,offsetY-y,640+2*x,640+2*y)
 }
 async function read(f,source){
  if(!f)return
  const req=++ver
  err.hidden=true;ok.disabled=true
  try{
   if(!['image/jpeg','image/png','image/webp'].includes(f.type)||f.size>10485760)throw Error()
   const next=await createImageBitmap(f)
   if(!dialog.open||req!==ver){next.close();return}
   photoSource=source;bmp?.close();bmp=next;offsetX=offsetY=0;range.value=1;draw()
   drop.hidden=true;find('.cropArea').hidden=false;find('[data-pick]').hidden=false
   tab='upload';display();canvas.focus()
  }catch{if(req===ver){ok.disabled=tab==='upload'?!bmp:selected===initial;err.hidden=false;err.textContent=msg('ui.use_a_valid_jpg_png_or_webp')}}
 }
 dialog.querySelectorAll('[data-close]').forEach(b=>b.onclick=()=>dialog.close())
 dialog.onclose=()=>{bmp?.close();dialog.remove();window.MotionAvatar?.sync()}
 const choose=(files=[])=>ResourceAPI.chooseImage(dialog,read,files)
 drop.onclick=find('[data-pick]').onclick=()=>choose()
 dialog.ondragover=e=>{
  if(!e.dataTransfer.types.includes('Files'))return
  e.preventDefault();drop.classList.add('over')
 }
 dialog.ondragleave=()=>drop.classList.remove('over')
 dialog.ondrop=e=>{
  if(!e.dataTransfer.files.length)return
  e.preventDefault();drop.classList.remove('over');choose([...e.dataTransfer.files])
 }
 canvas.onpointerdown=e=>{canvas.setPointerCapture(e.pointerId);drag=e}
 canvas.onlostpointercapture=()=>{drag=null}
 canvas.onpointermove=e=>{
  if(!drag||e.pointerId!==drag.pointerId)return
  offsetX+=(e.clientX-drag.clientX)*640/canvas.clientWidth
  offsetY+=(e.clientY-drag.clientY)*640/canvas.clientWidth
  drag=e;draw()
 }
 canvas.onkeydown=e=>{
  if(!e.key.startsWith('Arrow'))return
  e.preventDefault()
  offsetX+=({ArrowRight:10,ArrowLeft:-10}[e.key]||0)
  offsetY+=({ArrowDown:10,ArrowUp:-10}[e.key]||0);draw()
 }
 range.oninput=draw
 ok.onclick=async()=>{
  let src=selected
  if(tab==='upload'){
   if(!bmp)return
   const out=document.createElement('canvas')
   out.width=out.height=320
   out.getContext('2d').drawImage(canvas,0,0,320,320)
   src=out.toDataURL('image/webp',.89)
   if(src.length>=240000)src=out.toDataURL('image/jpeg',.8)
  }
  if(draft){
   if(!draft.isConnected)return dialog.close()
   if(tab==='upload')draftPhotos[who+'Resource']=photoSource
   else delete draftPhotos[who+'Resource']
   if(who==='work')workAvatar=src;else avatar=src
   renderPhoto(who)
  }else{
   const controls=dialog.querySelectorAll('button,input')
   controls.forEach(b=>b.disabled=true)
   dialog.oncancel=e=>e.preventDefault()
   try{
    const epoch=sessionEpoch
    await studio('avatar',{id:who,avatar:src,...(tab==='upload'?{resource:photoSource}:{})})
    if(epoch!==sessionEpoch||!dialog.open||!state)return
    if(who==='personal')cfg().profile.avatar=src
    else if(who==='work')cfg().workAvatar=src
    else (state.avatars??={})[who]=src
    for(const node of root.querySelectorAll('.avatarButton')){
     if(node.dataset.v===who)node.innerHTML=editableAvatar(who==='personal'?portrait():who==='work'?workPortrait():memberPicture(kind,who))
    }
   }catch(e){
    controls.forEach(b=>b.disabled=false)
    dialog.oncancel=null
    display();err.hidden=false;err.textContent=e.message
    return
   }
  }
  dialog.close()
 }
 dialog.showModal()
 window.MotionAvatar?.sync()
}

root.addEventListener('click',e=>{
 const b=e.target.closest('[data-x]')
 if(!e.target.closest('#more'))removeMenu()
 if(b)perform(b,()=>runX(b)).finally(()=>{if(b.isConnected&&$('#channelNotice'))gateChannels()})
})
root.addEventListener('input',e=>{
 if(e.target.id==='filter')groupRows()
})
root.addEventListener('change',async e=>{
 const f=e.target
 try{
 if(f.name==='provider'&&f.form?.dataset.form==='model'){const pending=cancelLogin();initModel(true);await pending}
 if(f.name==='url'&&f.form?.dataset.form==='model'){f.form.key.value='';updateRefs()}
 if(f.name==='ref'&&f.form?.dataset.form==='model')showKey(f.form)
 if(f.id==='modelList')selectModel()
 if(['hermesModel','hermesEffort','hermesSpeed'].includes(f.id))changeHermes(f.id)
 if(f.dataset.home)await channelAction(async panel=>{
  const platform=f.dataset.home
  try{
   await trackedAction({type:'channels',id:platform},()=>studio('home',{platform,binding:bindingFor(platform),enabled:f.checked?'1':'0'}))
  }catch(ex){if(channelRejected(ex))f.checked=!f.checked;throw ex}
  if(panel.isConnected)await showChannels()
 },true)
 if(f.id==='notify')await channelAction(async panel=>{
  const platform=f.value
  try{
   await trackedAction({type:'channels',id:platform},()=>studio('notify',{platform,binding:bindingFor(platform)}))
   if(!panel.isConnected)return
   cfg().notify=platform
   $('#sendResult').hidden=true;$('#testSend').hidden=!platform
   $('[data-x=preview]').textContent=msg('ui.preview_and_send_a_test')
  }catch(ex){if(channelRejected(ex))f.value=cfg().notify||'';throw ex}
 },true)
 if(f.dataset.chat){
  const id=f.dataset.chat,prior=allChats.items.find(c=>c.id===id)?.folder||''
  f.disabled=true
  try{await studio('chat-move',{id,value:f.value})}
  catch(ex){f.value=prior;throw ex}
  finally{f.disabled=false}
  if(f.isConnected)await openChat()
 }
 }catch(ex){error(ex)}
})
root.addEventListener('keydown',e=>{
 if(e.target.matches('.composer textarea')&&e.key==='Enter'&&!e.shiftKey&&!e.isComposing){
  e.preventDefault();if(!sending)e.target.form.requestSubmit()
 }
})
root.addEventListener('submit',e=>{
 const f=e.target,k=f.dataset.form
 if(!k)return
 e.preventDefault()
 if(k==='say'&&chatConnection()){
  if(chatConnection().failed)refreshChatOptions(cfg().rev)
  return
 }
 const data=Object.fromEntries(new FormData(f))
 const b=f.querySelector('button:not([type=button])')
 const submitting=perform(b,async()=>{
  if(k==='profile'||k==='model'){
   if(k==='profile')Object.assign(data,{avatar,workAvatar,...draftPhotos})
   const label=b.textContent
   if(k==='model'){
    Object.assign(data,modelData(f))
    b.textContent=msg('ui.verifying')
    try{return await saveModel(b,data)}finally{b.textContent=label}
   }
   const pageId=generation
   const updated=await studio(k,data)
   if(pageId!==generation||!f.isConnected)return
   if(!updated.assistant)return load()
   if(state.step==='home'&&updated.assistant.model)return manage()
   Object.assign(state,updated)
   if(state.step!=='home')state.step='model'
   return setupView('model')
  }
  if(k==='bind'){
   const label=b.textContent
   b.textContent=msg('ui.checking')
   f.querySelector('[role=alert]')?.remove()
   checkBinding(data.platform)
   try{
    await channelAction(async panel=>{
     await studio('bind',{...data,binding:bindingFor(data.platform)})
     if(f.isConnected&&panel.isConnected)await showChannels()
    },true)
   }catch(err){
    if(!f.isConnected)return
    workFeedback({type:'channels',id:data.platform},'failed')
    const dot=$('#dot-'+data.platform)
    if(dot){dot.className='dot bad';dot.title=msg('ui.connection_failed');dot.setAttribute('aria-label',msg('ui.connection_failed'))}
    const problem=document.createElement('p')
    problem.className='bad';problem.setAttribute('role','alert');problem.textContent=err.message
    b.parentElement.before(problem)
    return
   }finally{
    b.textContent=label
   }
   return
  }
  if(k==='folder'||k==='rename'){
   await studio('chat-'+k,{id:f.dataset.id,value:data.title,name:data.title})
   if(f.isConnected){f.remove();return openChat()}
  }
  if(k==='say'&&data.question.trim()&&!chatBlocked()&&f.dataset.id===current&&f.isConnected){
   const origin=pageStamp(),epoch=sessionEpoch,selected=hermesChoices.get(hermesKey())
   const reference=topicSelection.get(f),sourcePage=generation
   const implicit=persona()==='workbench'&&!reference
   const source=implicit&&JSON.stringify(currentObject())
   const changed=()=>reference!==topicSelection.get(f)||implicit&&(generation!==sourcePage||JSON.stringify(currentObject())!==source)
   const confirmTarget=()=>{
    if(!changed())return true
    chatNotice(f.closest('#conversation'),msg('ui.object_changed'))
    return false
   }
   if(persona()==='workbench'&&!meta.roles)await ensureModelRoles()
   await choiceQueue
   if(!f.isConnected||f.dataset.id!==current||chatBlocked()||epoch!==sessionEpoch||selected!==hermesChoices.get(hermesKey())||!confirmTarget())return
   const model=$('#hermesModel')?.value||'',effort=$('#hermesEffort')?.value||'',speed=$('#hermesSpeed')?.value||'',context=persona()==='workbench'?assistantPage():null
   if(!current||initialChoices.has(f)){
    const starting=choiceQueue.then(()=>startChat(f))
    choiceQueue=starting.catch(()=>{})
    if(!await starting||selected!==hermesChoices.get(hermesKey()))return
   }
   if(!f.isConnected||f.dataset.id!==current||chatBlocked()||!current||epoch!==sessionEpoch||!confirmTarget())return
   const id=current
   if(context?.object){
    const guide=guideFor(id)
    if(context.reference||!guide.previous||!guide.value)guide.previous=context.object
    if(context.reference)guide.source={generation,restore:context.reference.restore}
   }
   const turn=thread?.messages?.length||0
   const original=readDraft()
   if(original.value===data.question)original.value=''
   const key=draftKey()
   chatDrafts.delete(key)
   sending=id;sendingPersona=persona();sentText=data.question
   drawChat({value:original.value})
   let reply
   try{reply=await studio('chat-say',{id,persona:persona(),model,effort,speed,value:data.question,page:context?.info||''})}
   catch(ex){
    if(epoch!==sessionEpoch)return
    sending=sentText=''
    const uncertain=!ex.code||ex.code==='api.reply_pending'
    // Keep failed text and any newer draft with the conversation that sent it.
    const visible=current===id&&$('#conversation')
    const draft=(visible?readDraft():chatDrafts.get(key))||{value:''}
    if(uncertain||draft.value)draft.unconfirmed=data.question
    else draft.value=data.question
    if(!draft.topic)draft.topic=original.topic
    draft.turn=turn
    if(!uncertain)draft.rejection=ex.message
    chatDrafts.set(key,draft)
    if(visible){
     if(uncertain)thread={...thread,messages:thread?.messages||[],pending:true}
     drawChat(draft)
    }else syncSend()
    return
   }
   if(epoch!==sessionEpoch)return
   sending=sentText=''
   syncSend()
   const target=context&&automaticTarget(reply?.answer)
   if(target&&epoch===sessionEpoch&&(current!==id||!$('#conversation')))stepResult(guideFor(id),target,turn,'stale')
   if(current===id&&$('#conversation')){
    const box=$('#conversation')
    const loading=box.getAttribute('aria-busy')==='true'
    thread={...thread,messages:[...(thread?.messages||[]),{question:data.question,answer:reply.answer}]}
    drawChat(readDraft())
    if(loading){chatNotice(box,msg('ui.loading_chat'));return}
    if(!await openChat(id,true)||current!==id)return
    if(target&&thread?.messages.length===turn+1&&thread.messages[turn]?.answer===reply.answer)
     await navigateReply(target,id,thread.messages.length-1,unsavedPage()?'unsaved':editingPage()||origin!==pageStamp()?'stale':'')
   }
  }
 })
 if(k==='bind')submitting.finally(gateChannels)
})
window.addEventListener('DOMContentLoaded',()=>load().catch(e=>{login();error(e)}),{once:true})
