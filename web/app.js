'use strict'
const logo='<img src="/cogniva.svg" width="31" height="32" alt="">'
const paths={
compose:'M12 4H6a3 3 0 0 0-3 3v11a3 3 0 0 0 3 3h11a3 3 0 0 0 3-3v-6M10 14l.7-3L19 2.7a1.6 1.6 0 0 1 2.3 2.3L13 13.3 10 14Z',
folder:'M3 6a2 2 0 0 1 2-2h5l3 3h6a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z',
pin:'m14 3 7 7m-9-5 7 7m-6-6-5 5H5l-1 1 8 8 1-1v-3l5-5M8 16l-5 5',
archive:'M3 4h18v4H3zM5 8v12h14V8m-10 4h6',
home:'M3 10 12 3l9 7v9a2 2 0 0 1-2 2h-4v-7H9v7H5a2 2 0 0 1-2-2Z',
chat:'M4 18a9 8.4 0 1 1 4 2L3 21Z M8 11h.2m3.8 0h.2m3.8 0h.2',
team:'M2.5 20v-1.5A5.5 5.5 0 0 1 8 13h2a5.5 5.5 0 0 1 5.5 5.5V20M12.4 7.4a3.4 3.4 0 1 1-6.8 0 3.4 3.4 0 0 1 6.8 0M16 4.2a3.3 3.3 0 0 1 0 6.35m1 2.8q4.5.8 4.5 6.65',
library:'M3 4v16M7.5 4v16M12 5v15m3-15 5 15',
lock:'M6 10h12q2 0 2 2v7q0 2-2 2H6q-2 0-2-2v-7q0-2 2-2M7 10V7a5 5 0 0 1 10 0v3m-5 4v3',
settings:'M10 2h4l.6 2.5L17 6l2.5-.7 2 3.4-1.8 1.9v2.8l1.8 1.9-2 3.4L17 18l-2.4 1.5L14 22h-4l-.6-2.5L7 18l-2.5.7-2-3.4 1.8-1.9v-2.8L2.5 8.7l2-3.4L7 6l2.4-1.5Z M15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0',
search:'M17.5 10.5a7 7 0 1 1-14 0 7 7 0 0 1 14 0M16 16l5 5',
collapse:'M4 3.5h16a1 1 0 0 1 1 1v15a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1v-15a1 1 0 0 1 1-1M9 4v16',
sliders:'M3 6h3m4 0h11M3 17h11m4 0h3M10.5 6A2.5 2.5 0 1 1 5.5 6a2.5 2.5 0 0 1 5 0ZM18.5 17a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Z',
schedule:'M4 5h16v16H4zM8 3v4m8-4v4M4 10h16m-8 3v3l2 1',
exit:'M10 4H4v16h6m-1-8h12m-5-5 5 5-5 5',
arrow:'M4 12h16m-6-6 6 6-6 6',check:'M5 12l4 4L19 6',clock:'M12 3a9 9 0 1 1 0 18 9 9 0 0 1 0-18m0 4v5l4 2',
server:'M3 4h18v7H3zM3 14h18v7H3zM6 7h2m-2 10h2',
eye:'M2 12Q12 -3 22 12Q12 27 2 12ZM9 12a3 3 0 1 1 6 0 3 3 0 0 1-6 0',
expand:'M5 9l7 7 7-7',trend:'m3 17 6-7 4 4 8-9m-6 0h6v6',
shield:'M12 2l8 4v6q0 6-8 10-8-4-8-10V6zM8 12l3 3 5-6',
close:'M5 5l14 14m0-14L5 19',menu:'M3 6h18M3 12h18M3 18h18'
}
const icon=(id,size=19)=>`<svg width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[id]}"/></svg>`
const $=s=>document.querySelector(s)
const root=$('#root')
const brand=`<div class="brand">${logo}<b>知衍</b><span>Cogniva</span></div>`
const local=Intl.DateTimeFormat().resolvedOptions().timeZone
let names={web:msg('ui.cogniva_web'),database:msg('ui.workspace_database'),paperclip:msg('ui.paperclip_collaboration'),openviking:msg('ui.openviking_knowledge'),openbao:msg('ui.openbao_credentials')}
translations.push(()=>{names={web:msg('ui.cogniva_web'),database:msg('ui.workspace_database'),paperclip:msg('ui.paperclip_collaboration'),openviking:msg('ui.openviking_knowledge'),openbao:msg('ui.openbao_credentials')}})
let favorites={'Asia/Shanghai':msg('ui.beijing'),'Asia/Seoul':msg('ui.seoul'),'Asia/Hong_Kong':msg('ui.hong_kong'),'Asia/Tokyo':msg('ui.tokyo'),'America/Los_Angeles':msg('ui.los_angeles'),'America/New_York':msg('ui.new_york'),'Europe/London':msg('ui.london'),'UTC':msg('ui.utc')}
translations.push(()=>{favorites={'Asia/Shanghai':msg('ui.beijing'),'Asia/Seoul':msg('ui.seoul'),'Asia/Hong_Kong':msg('ui.hong_kong'),'Asia/Tokyo':msg('ui.tokyo'),'America/Los_Angeles':msg('ui.los_angeles'),'America/New_York':msg('ui.new_york'),'Europe/London':msg('ui.london'),'UTC':msg('ui.utc')}})
let state,view='home',generation=0,zoneQueue=Promise.resolve()
let expiryTimer,activityTimer,lastActivity=0,sessionEpoch=0,reconnectTimer
function clearReconnect(){
 clearTimeout(reconnectTimer);reconnectTimer=null
 $('#reconnect')?.remove()
}
function reconnect(){
 if(!state||reconnectTimer)return
 if(!$('#reconnect')){
  const note=document.createElement('div')
  note.id='reconnect';note.setAttribute('role','status');note.textContent=msg('ui.reconnecting')
  document.body.append(note)
 }
 reconnectTimer=setTimeout(recover,5000)
}
async function recover(){
 if(!state||!$('#reconnect'))return
 clearTimeout(reconnectTimer)
 try{
  await api('session')
  clearReconnect()
  if($('#health'))await refresh()
  else if($('#installStatus'))await progress()
  else if($('#services'))await check()
  else if($('.channelList'))await pollChannels()
  else if($('#conversation')&&!$('.composer')&&!archive)await openChat()
 }catch(e){if(state){if(e.reconnecting){reconnectTimer=null;reconnect()}else error(e)}}
}
window.addEventListener('online',recover)
window.addEventListener('offline',reconnect)
function scheduleExpiry(info){
 if(!info?.remaining)return
 if(state)state.idle_minutes=info.idle_minutes
 clearTimeout(expiryTimer)
 expiryTimer=setTimeout(checkExpiry,info.remaining*1000+100)
}
async function checkExpiry(){
 if(!state)return
 try{await api('session')}catch{if(state)reconnect()}
}
function activity(event){
 if(!state||!event.isTrusted||document.hidden||activityTimer||!navigator.onLine)return
 const send=()=>{
  activityTimer=null
  if(!state)return
  lastActivity=Date.now()
  api('activity',{}).catch(()=>{})
 }
 if(Date.now()-lastActivity>=15000)send()
 else activityTimer=setTimeout(send,15000-(Date.now()-lastActivity))
}
for(const type of ['pointerdown','keydown','wheel','touchmove','input'])document.addEventListener(type,activity,{capture:true,passive:true})
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&state)checkExpiry()})
function idlePicker(){
 const options=[5,15,30,60,120,240,720].map(n=>`<option value="${n}" ${n===state.idle_minutes?'selected':''}>${n<60?n:n/60} ${msg(n<60?'ui.minutes':n===60?'ui.hour':'ui.hours')}</option>`)
 return `<label for="idleMinutes">${msg('ui.idle_logout')}</label><select id="idleMinutes">${options.join('')}</select>`
}
async function api(name,payload){
 const epoch=sessionEpoch
 const read=!payload||['studio/status','studio/chat-list','studio/chat-read','codex/status','members/state'].includes(name)
 const options=payload?{method:'POST',headers:{'Accept-Language':locale,'Content-Type':'application/json','X-Cogniva':'1'},body:JSON.stringify(payload)}:{headers:{'Accept-Language':locale}}
 let res,data
 for(let attempt=0;attempt<2;attempt++){
  try{
   res=await fetch('/api/'+name,read||name==='activity'?{...options,signal:AbortSignal.timeout(20000)}:options)
   if(res.status===401&&name!=='login')break
   data=await res.json()
   if(res.status!==502&&res.status!==504)break
  }catch{}
  if(epoch!==sessionEpoch)throw Error(msg('api.login_required'))
  if(read&&!attempt){
   await new Promise(resolve=>setTimeout(resolve,800))
   if(epoch!==sessionEpoch)throw Error(msg('api.login_required'))
   continue
  }
  reconnect()
  const failure=Error(msg('ui.cannot_reach_your_workspace_check_the_connection'))
  failure.reconnecting=read&&!!state
  throw failure
 }
 if(epoch!==sessionEpoch)throw Error(msg('api.login_required'))
 if(res.status===401&&name!=='login'){
  const expired=!!state
  if(expired){
   for(const dialog of document.querySelectorAll('dialog[open]'))dialog.close()
   login()
   error(Error(msg('api.login_required')))
  }else if(!$('#auth'))login()
  if(name==='state')return null
  throw Error(msg('api.login_required'))
 }
 if(res.ok&&['state','session','activity','idle'].includes(name))scheduleExpiry(data)
 if(!res.ok){
  throw Error(data.error||msg('ui.action_failed_try_again'))
 }
 return data
}
function error(e){
 if(e.reconnecting)return
 const bar=$('#error')
 if(bar){bar.classList.remove('success');bar.textContent=e instanceof TypeError?msg('ui.something_went_wrong_refresh_the_page'):e.message;bar.hidden=false;bar.scrollIntoView({block:'nearest'})}
}
function page(html,title){
 window.clearQuote?.()
 window.Library?.leave()
 window.Portal?.leave()
 window.Planner?.leave()
 closeDial()
 generation++;document.title=title+' · 知衍 Cogniva'
 root.innerHTML=html
 window.scrollTo(0,0)
}
const morningSky=`<div class="atmosphere" aria-hidden="true">
 <div class="daylight"></div>
 <div class="ridges"></div>
 <div class="mist"></div>
 <svg class="wind" viewBox="0 0 1800 960" preserveAspectRatio="none" fill="none" xmlns="http://www.w3.org/2000/svg">
  <path id="air" d="M-30 482C125 285 184 288 382 210C693 86 978 59 1218 161C1439 255 1607 401 1844 344"/>
  <use href="#air" stroke="white" stroke-width="1.3" opacity=".66"/>
  <use href="#air" class="glint" stroke="#fff" stroke-linecap="round" stroke-width="3" stroke-dasharray="32 2100"/>
  <path stroke="white" opacity=".44" stroke-width=".9" d="M-50 478C113 297 184 298 382 218C689 95 973 64 1211 163C1448 264 1632 389 1844 333"/>
 </svg>
</div>`
const lakeLight=`<svg class="reflection" aria-hidden="true" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1536" preserveAspectRatio="xMidYMid slice" fill="none">
 <defs>
  <radialGradient id="dawn"><stop stop-color="#fffde6" stop-opacity=".92"/><stop offset=".3" stop-color="#ffedca" stop-opacity=".68"/><stop offset="1" stop-color="#ffe9cb" stop-opacity="0"/></radialGradient>
  <radialGradient id="sparkle"><stop stop-color="white"/><stop offset=".2" stop-color="#fffacc" stop-opacity=".8"/><stop offset="1" stop-color="#ffe8c0" stop-opacity="0"/></radialGradient>
 </defs>
 <circle class="sun" cx="693" cy="673" r="125" fill="url(#dawn)"/>
 <path class="trail" d="M105 734 C-24 661 8 568 507 469" pathLength="100" stroke="#fff" stroke-linecap="round" stroke-width="6" stroke-dasharray="12 116"/>
 <g stroke-linecap="round" stroke="#fffbe7">
  <path class="wave" stroke-width="4" d="M589 1060h19m6 0h43m-28 9h18m-68 14h34m9 0h19m-90 15h13m51 18h24m-70 11h15m-3 30h34m-103 14h16m12 6h23"/>
  <path class="wave w2" stroke-width="4" d="M609 1056h57m-74 17h12m31 10h33m-89 16h58m-95 11h17m36 13h17m-61 30h19m-45 9h15m-23 24h12m-17 29h24"/>
  <path class="wave w3" stroke-width="3" d="M590 1079h32m-47 11h15m31 14h22m-85 15h28m-5 11h23m-54 12h15m-99 73h26m-182 3h14m-12 9h68m-153 22h32m-36 21h12"/>
 </g>
 <g fill="url(#sparkle)"><circle class="spark" cx="632" cy="1098" r="34"/><circle class="spark s2" cx="556" cy="1154" r="19"/><circle class="spark s3" cx="319" cy="1228" r="13"/></g>
</svg>`
function frame(content,title,step,scenic=true){
 page(`<div id="start" class="${scenic?'scenic':''}">${scenic?morningSky:''}<div class="wrap"><div class="art">${brand}${scenic?lakeLight:''}</div>
 <div class="flow ${step?'':'login'}">${step?`<div class="row subtle">${msg('ui.setup')}${logout}</div>`:''}
 ${step?'':languagePicker(true)}<div class="main">${step?`<div class="steps">${[msg('ui.assistant'),msg('ui.profile'),msg('ui.model'),msg('ui.aux_short'),msg('ui.channels'),msg('ui.members'),msg('ui.check')].map((name,i)=>`<span class="${i<(step>=4?step+1:step)?'active':''}">${name}</span>`).join('')}</div>`:''}
 <h1>${title}</h1>${content}<p id="error" role="alert" hidden></p></div>
 <small>知衍 Cogniva</small></div></div></div>`,title)
}
const pwd=(title,id,ac)=>`<label for="${id}">${title}</label><div class="pwd"><input id="${id}" name="${id}" type="password" autocomplete="${ac}" maxlength="256" required><button type="button" data-act="show" title="${msg('ui.show_password')}" aria-label="${msg('ui.show_password')}">${icon('eye')}</button></div>`
function login(){
 clearReconnect();sessionEpoch++;clearTimeout(expiryTimer);clearTimeout(activityTimer);activityTimer=null;lastActivity=0
 view='home';state=null;resetChat()
 frame(`<p class="lead">${msg('ui.your_private_ai_workspace')}</p>
 <form id="auth" method="post" autocomplete="on"><label for="username">${msg('ui.username')}</label><input id="username" name="username" autocomplete="username" required value="admin">
 ${pwd(msg('ui.password'),'password','current-password')}
 <button class="primary wide" type="submit">${msg('ui.sign_in')}</button></form>
`,msg('ui.sign_in_to_cogniva'),0,true)
 const pass=$('#password'),account=$('#username')
 pass.focus({preventScroll:true})
 // Passwords stay in the browser's credential store. Never query the server for a password.
 if(window.PasswordCredential&&navigator.credentials){
  navigator.credentials.get({password:true,mediation:'silent'}).then(saved=>{
   if(saved?.type==='password'&&pass.isConnected&&!pass.value&&account.value===saved.id)pass.value=saved.password
  }).catch(()=>{})
 }

}
let logout='<button data-act="out" class="link">'+icon('exit',16)+(msg('ui.sign_out')+"</button>")
translations.push(()=>{logout='<button data-act="out" class="link">'+icon('exit',16)+(msg('ui.sign_out')+"</button>")})
function firstPassword(){
 frame(`<p class="lead">${msg('ui.initial_hint')}</p>
 <form id="initialPassword" method="post">
 <input type="hidden" name="username" value="admin" autocomplete="username">
 ${pwd(msg('ui.new_password_at_least_8_characters'),'new','new-password')}
 ${pwd(msg('ui.confirm_password'),'confirm','new-password')}
 <div class="row actions"><button class="exitInitial" type="button" data-act="out">${msg('ui.sign_out')}</button>
 <button class="primary" type="submit">${msg('ui.save_continue')} ${icon('arrow',16)}</button></div>
 </form>`,msg('ui.initial_title'))
 $('#new').focus({preventScroll:true})
}
function zonePicker(){
 const list=[...new Set([local,...Object.keys(favorites),...state.zones])].filter(k=>state.zones.includes(k))
 const current=state.zone||local
 const available=new Set(Intl.supportedValuesOf?.('timeZone')||list)
 const keep=new Set([local,current,'UTC',...Object.keys(favorites)])
 const used=new Set(),labels=[]
 for(const k of list){
  if(!keep.has(k)&&!available.has(k)&&!/^Etc\/GMT[+-][1-9]/.test(k))continue
  const label=zoneLabel(k)
  const display=/^UTC[+-]/.test(label)&&!k.startsWith('Etc/')?label+' · '+k.replaceAll('_',' '):label
  labels.push([k,used.has(display)?display+' · '+k:display]);used.add(display)
 }
 return `<label for="zone">${msg('ui.workspace_time_zone')}</label><select id="zone">${labels.map(([k,label])=>`<option value="${esc(k)}" ${k===current?'selected':''}>${esc(label)}${k===local?msg('ui.recommended'):''}</option>`).join('')}</select><small id="clock"></small>`
}
let clockZone,clockFmt
function clock(){
 if(!$('#clock'))return
 const zone=$('#zone').value,now=new Date()
 try{
  if(clockZone!==zone){
   clockFmt=new Intl.DateTimeFormat(locale,{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23',timeZoneName:'longOffset'})
   clockZone=zone
  }
  const parts=Object.fromEntries(clockFmt.formatToParts(now).map(x=>[x.type,x.value]))
  const dt=msg('format.date',parts)
  $('#clock').textContent=`${msg('ui.local_time')} ${dt} ${parts.hour}:${parts.minute}:${parts.second} · ${parts.timeZoneName.replace('GMT','UTC')}`
 }catch{$('#clock').textContent=zoneLabel(zone)}
}
setInterval(clock,1000)
const ipSite=s=>/^[.0-9]+$/.test(s.address)
function domainFields(){
 const s=state.site
 return `<label for="domain">${msg('ui.site_domain')}</label>
 <input id="domain" name="domain" autocomplete="off" autocapitalize="none" inputmode="url" maxlength="253" placeholder="cogniva.example.org" value="${esc(s.domain)}">
 <small class="siteHint">${ipSite(s)?msg('ui.site_hint',{address:esc(s.address)}):msg('ui.site_existing',{address:esc(s.domain||s.address)})}</small>
 <div role="status" id="siteStatus" hidden></div>`
}
function siteButton(){
 if($('#siteAction'))$('#siteAction').textContent=msg($('#domain').value.trim()?'ui.apply_and_open':'ui.use_ip')
}
function siteSetup(){
 frame(`<form id="siteSetup">${zonePicker()}${domainFields()}
 <div class="row actions"><button type="button" class="exitInitial" data-act="out">${msg('ui.sign_out')}</button>
 <button class="primary" type="submit"><span id="siteAction"></span> ${icon('arrow',16)}</button></div></form>`,msg('ui.site_setup'))
 $('#domain').oninput=siteButton;siteButton()
 clock()
}
function sitePanel(){
 if(!state.site)return ''
 return `<section class="panel"><h2>${msg('ui.site_address')}</h2><p class="muted">${esc(location.origin)}</p>
 <form id="siteSettings">${domainFields()}
 <small class="siteHint">${msg('ui.site_reconnect')}</small>
 <button type="submit" class="primary">${msg('ui.site_apply')}</button></form></section>`
}
async function bindSite(form){
 const setup=form.id==='siteSetup',input=$('#domain'),name=input.value.trim().toLowerCase()
 const zone=$('#zone')?.value
 const status=$('#siteStatus')
 const picker=$('#language');if(picker)picker.disabled=true
 input.disabled=true
 if(setup)$('#zone').disabled=true
 try{
  if(!name&&!setup)throw Error(msg('api.domain_invalid'))
  if(name){
   status.hidden=false;status.replaceChildren(msg('ui.site_check'),document.createElement('progress'))
   const site=await api('site',{domain:name})
   if(!form.isConnected)return
   state.site=site
  }
  if(setup){await api('zone',{zone});state.zone=zone}
  if(name&&name!==location.hostname){
   status.hidden=false;status.textContent=msg('ui.site_open')
   location.replace('https://'+state.site.domain+'/')
  }else if(setup){choose()}
  else status.textContent=msg('ui.site_ready')
 }catch(e){status.hidden=true;throw e}
 finally{if(picker)picker.disabled=false;input.disabled=false;if(setup&&$('#zone'))$('#zone').disabled=false}
}
function choose(){
 const site=state.site
 if(site&&!state.zone&&!site.domain&&ipSite(site))return siteSetup()
 const pickZone=!site||!state.zone
 frame(`${site?.domain?'<p class="muted">'+esc(location.origin)+'</p>':''}
 <p class="lead">${msg(pickZone?'ui.choose_your_time_zone_and_whether_to':'ui.site_choose_assistant')}</p>${pickZone?zonePicker():''}
 <h3>${msg('ui.server_assistant')}</h3>${assistantCard()}
 ${vectorRow()}
 <div class="row actions"><button class="link" data-x="skip">${msg('ui.skip_for_now')}</button><button data-x="install" class="primary">${msg('ui.enable_hermes')} ${icon('arrow',16)}</button></div>`,msg('ui.set_up_your_workspace'),1)
 clock()
}
const channelFailed=mode=>['failed','disconnected','error','stopped'].includes(mode)
function serviceRows(data={}){
 const rows={...names}
 if(cfg().active){
  rows.assistant=msg('ui.server_assistant')
  for(const k of Object.keys(cfg().channels||{}))rows['channel.'+k]=platforms[k]||esc(k)
 }else delete rows.assistant
 return Object.entries(rows).map(([key,title])=>{
 const ok=data[key]
 return `<div class="service"><span>${title}</span><span class="state ${ok===false?'bad':ok?'good':''}">${ok===false?msg('ui.unavailable'):ok?msg('ui.ready'):msg('ui.checking')}</span></div>`
 }).join('')
}
async function check(refreshing=false){
 const seq=++generation
 if($('#finish'))$('#finish').disabled=true
 if(!refreshing){$('#services').innerHTML=serviceRows();$('#checkText').textContent=msg('ui.checking_services')}
 const result=await api('checks')
 if(seq!==generation||!result)return
 const pending=result.assistant===false
 const s=pending?await studio('status'):null
 if(seq!==generation||!$('#services'))return
 const channels=Object.keys(cfg().channels||{})
 const display={...result}
 if(pending)display.assistant=s.online?true:s.failed?false:null
 for(const k of channels)display['channel.'+k]=!pending||s.live?.[k]==='connected'?true:channelFailed(s.live?.[k])?false:null
 $('#services').innerHTML=serviceRows(display)
 let device,request,cloudReady=false
 if($('#finish')){
  const validZone=state.zones.includes(state.zone)
  result.timezone=validZone
  $('#services').insertAdjacentHTML('beforeend',`<div class="service"><span>${msg('ui.time_zone')} <small>${esc(zoneLabel(state.zone))}</small></span><span class="state ${validZone?'good':'bad'}">${validZone?msg('ui.ready'):msg('ui.unavailable')}</span></div>`)
  ;({device,request}=await desktopApi('status'))
  if(seq!==generation||!$('#finish'))return
  const rows=$('#services')
  function member(label,pill,note,agent){
   rows.insertAdjacentHTML('beforeend',`<div class="service joinCheck"><div>${label}<small>${note}</small></div>${pill}</div>`)
   if(agent)rows.lastElementChild.dataset.receipt=agent
  }
  if(device){
   result.desktop=device.online
   const badge=livePill(msg(device.online?'ui.connected':'ui.offline_2'),device.online?'good':'bad')
   const disconnect=device.online?'':deskButton('forget',msg('ui.disconnect_2'),'link',device.code)
   member(`<span class="identity">${cxMark}${esc(device.machine)}</span>`,badge,pcScope(device)+disconnect+waitingDevice(request),':codex')
  }else if(request||waitingForPC){
   member(msg('ui.local_codex'),livePill(msg(request?'ui.cx_pending':'ui.cx_no_signal'),'pending'),request?esc(request.machine)+' · '+esc(request.code)+'<br>'+pcScope(request)+deskButton('members',msg('ui.connect_members'),'link'):'')
  }
  const clouds=await Promise.all(Object.keys(providers).map(detect))
  if(seq!==generation||!$('#finish'))return
  cloudReady=clouds.some(item=>item.phase==='ready')
  clouds.forEach((item,i)=>{
   if(['local','new','disabled'].includes(item.phase))return
   const k=Object.keys(providers)[i]
   const note=item.phase!=='ready'?msg('join.pending'):k==='dot'?msg(item.offerDotTools?'join.offered':'join.dotReady'):msg('join.botReady')
   member(esc(item.name||providers[k].name),cloudPill(item.phase),note,item.agent)
  })
  if(rows.querySelector('[data-receipt]')){
   const button=document.createElement('button')
   button.type='button';button.className='link';button.textContent=msg('join.receipts')
   button.onclick=()=>checkReceipts(button)
   rows.append(button)
  }
 }
 const passed=Object.values(result).every(Boolean)
 $('#checkText').textContent=passed?'':msg('ui.some_services_are_not_ready_retry_later')
 if($('#finish')){
  $('#finish').disabled=!passed
  const choice=$('#reportSetup')
  choice.hidden=!(passed&&active()&&(device?.online&&device.allProjects&&device.team||cloudReady))
  if(choice.hidden)choice.querySelector('input').checked=false
 }
 if(pending){
  const waiting=channels.filter(k=>s.live?.[k]!=='connected').map(k=>platforms[k]||k)
  const failed=channels.filter(k=>display['channel.'+k]===false).map(k=>platforms[k]||k)
  $('#checkText').textContent=s.failed?s.stage:failed.length?failed.join('、')+msg('ui.reconnect_or_check_settings'):!s.online?msg('ui.starting_the_assistant_status_will_refresh_automatically'):
   waiting.length?msg('ui.waiting_for')+waiting.join('、')+msg('ui.to_connect_go_back_to_check_access'):msg('ui.checking_services')
  if(!s.failed&&!failed.length)tick(()=>check(true),s.online&&!waiting.length?100:1200)
 }
}
async function checkReceipts(button){
 button.disabled=true
 const rows=button.parentElement.querySelectorAll('[data-receipt]')
 try{
  const {items,people}=await api('portal/activity',{scope:'team',page:'1',size:'20'})
  if(!button.isConnected)return
  const pcs=people.filter(p=>p.name==='Codex')
  for(const row of rows){
   const id=row.dataset.receipt===':codex'?(pcs.length===1?pcs[0].id:null):row.dataset.receipt
   const task=id&&items.find(t=>t.agent===id)
   const result=task?msg('join.last',{number:task.number,status:issueStates()[task.status]||task.status}):msg(id?'join.noReceipt':'join.unverified')
   let line=row.querySelector('.joinReceipt')
   if(!line){
    line=document.createElement('small');line.className='joinReceipt'
    row.firstElementChild.append(line)
   }
   line.textContent=result
  }
  button.remove()
 }catch(e){if(button.isConnected){button.disabled=false;error(e)}}
}
function verify(){
 frame(`<p class="lead" id="checkText">${msg('ui.checking_your_workspace_and_services')}</p>
 <div id="services">${serviceRows()}</div>
 <small class="joinNote">${msg('join.noSend')}</small>
 <label id="reportSetup" hidden><input type="checkbox">${msg('cal.setupEdition')}</label>
 <div class="row retry"><button data-act="retry" class="link">${msg('ui.check_again')}</button></div>
 <div class="row actions"><button class="link" data-desk="members">${msg('ui.back')}</button><button id="finish" class="primary" data-act="finish" disabled>${msg('ui.enter_workspace')} ${icon('arrow',16)}</button></div>`,msg('ui.check_settings'),6)
 return check()
}
function overview(){return Portal.dashboard()}
function settings(){
 return `<div class="head"><h1>${msg('ui.settings')}</h1></div><div class="tabs"><button data-act="settings" aria-pressed="${view==='settings'}">${msg('ui.profile_assistant')}</button><button data-act="server" aria-pressed="${view==='server'}">${msg('ui.server')}</button><button data-act="backups" aria-pressed="${view==='backups'}">${msg('cal.backups')}</button></div>`+
 (view==='backups'?Planner.page():view==='server'?`${sitePanel()}<section class="panel"><div class="row"><h2>${msg('ui.core_services')}</h2><button class="link" data-act="retry">${msg('ui.check_again')}</button></div><p id="checkText" class="muted">${msg('ui.checking_2')}</p><div id="services">${serviceRows()}</div></section>`:
 `<section class="panel"><h2>${msg('ui.my_workspace')}</h2>${languagePicker()}${zonePicker()}${idlePicker()}${vectorRow()}<details class="change"><summary>${msg('ui.change_password')}</summary><form id="pwdForm">${pwd(msg('ui.current_password'),'old','current-password')}${pwd(msg('ui.new_password_at_least_8_characters'),'new','new-password')}${pwd(msg('ui.confirm_password'),'confirm','new-password')}<button class="primary" type="submit">${msg('ui.save_and_sign_in_again')}</button></form></details></section>
 ${studioSettings()}`)
}
function workspace(){
 const choices={home:msg('ui.home'),chat:msg('ui.chats'),team:'Agent',schedule:msg('ui.schedules'),library:msg('ui.knowledge'),lock:msg('ui.credentials')}
 const nav=Object.entries(choices).map(([k,v])=>`<button title="${v}" ${k==='team'?'data-act="team"':k==='home'?'data-act="home"':k==='chat'?'data-x="conversation"':'data-act="'+k+'"'} class="nav ${k===view||k==='home'&&view==='office'?'selected':''}">${icon(k)}<span>${v}</span></button>`).join('')
 page(`<div id="desk" class="${state.collapsed?'compact':''}"><button class="veil" data-act="menu" aria-label="${msg('ui.close_menu')}"></button><aside><div class="row">${brand}<button class="toggle" data-act="collapse" aria-label="${msg('ui.toggle_navigation')}">${icon('collapse')}</button></div>
 <nav>${Portal.searchButton()}${nav}</nav><div id="account"><div id="popup" hidden><button data-act="settings">${icon('settings')}${msg('ui.settings')}</button>${logout}</div>
 <button aria-expanded="false" aria-label="${msg('ui.my_workspace')}" data-act="account"><i>${msg('ui.me')}</i><span>${msg('ui.my_workspace')}</span>${icon('expand',15)}</button></div></aside>
 <main><button class="mobile" data-act="menu" aria-label="${msg('ui.open_menu')}">${icon('menu')}</button><p id="error" role="alert" hidden></p>${view==='home'?overview():view==='office'?Portal.office():view==='schedule'?Planner.page():view==='chat'?chatPage():view==='team'?teamPage():['library','lock'].includes(view)?Library.page():settings()}</main></div>`,view==='home'?msg('ui.overview'):view==='office'?msg('hub.office'):view==='chat'?msg('ui.chats'):view==='team'?'Agent':choices[view]||msg('ui.settings'))
 clock()
 return mounted()
}
async function load(){
 state=await api('state')
 if(!state)return
 if(state.mustChangePassword){checkExpiry();return firstPassword()}
 const request=location.pathname.match(/^\/dot-connect\/([\w-]{12,128})\/?$/)
 if(request)return pairPage(request[1])
 if(state.assistant.active)names.assistant=msg('ui.server_assistant');else delete names.assistant
 if(['install','profile','model','roles','channels'].includes(state.step))return setupView(state.step)
 if(state.step==='choose')return choose()
 if(state.step==='check')return enrollment()
 return workspace()
}
async function perform(button,fn){
 if(button.disabled)return
 button.disabled=true
 const el=$('#error');if(el)el.hidden=true
 const form=button.closest('form')
 try{await fn()}catch(e){
  const field=form?.querySelector('#domain,#confirm,#password')
  if(field?.isConnected&&el){(field.closest('.pwd')||field).after(el);field.setAttribute('aria-invalid','true');field.oninput=()=>{field.removeAttribute('aria-invalid');el.hidden=true}}
  error(e)
 }finally{if(button.isConnected)button.disabled=false}
}
root.onsubmit=e=>{
 e.preventDefault()
 if(e.target.dataset.form)return
 const data=Object.fromEntries(new FormData(e.target))
 perform(e.target.querySelector('[type=submit]'),async()=>{
  if(['siteSetup','siteSettings'].includes(e.target.id))return bindSite(e.target)
  if(e.target.id==='auth'){await api('login',data);await load()}
  else{
   if(data.new!==data.confirm)throw Error(msg('ui.passwords_do_not_match'))
   if(e.target.id==='initialPassword'){
    await api('password',data)
    return load()
   }
   await api('password',data);login();error(Error(msg('ui.password_updated_sign_in_again')));$('#error').classList.add('success')
  }
 })
}
root.onchange=e=>{
 if(e.target.id==='idleMinutes'){
  const field=e.target,old=state.idle_minutes
  field.disabled=true
  api('idle',{minutes:field.value}).catch(e=>{field.value=old;error(e)}).finally(()=>field.disabled=false)
  return
 }
 if(e.target.id!=='zone')return
 const zone=e.target.value,active=state;clock()
 if($('#siteSetup'))return
 zoneQueue=zoneQueue.then(async()=>{
  if(view==='settings'&&active.assistant?.active&&zone!==active.zone&&!(await askConfirm(msg('cal.zoneChange'),msg('cal.zoneHint')))){
   if($('#zone')){$('#zone').value=active.zone||local;clock()}
   return
  }
  await api('zone',{zone});active.zone=zone;clock()
 }).catch(e=>{error(e);if($('#zone')){$('#zone').value=active.zone||local;clock()}})
}
root.onclick=e=>{
 const b=e.target.closest('[data-act]'),act=b?.dataset.act
 if($('#popup')&&!e.target.closest('#account'))closeMenu()
 if(!act)return
 if(act==='show'){
  const el=b.previousElementSibling;el.type=el.type==='text'?'password':'text'
  b.title=el.type==='text'?msg('ui.hide_password'):msg('ui.show_password');b.setAttribute('aria-label',b.title);return
 }
 if(act==='menu'){$('#desk').classList.toggle('open');return}
 if(act==='account'){$('#popup').hidden=!$('#popup').hidden;b.setAttribute('aria-expanded',String(!$('#popup').hidden));return}
 perform(b,async()=>{
  await zoneQueue
  if(act==='out'){await choiceQueue;await api('logout',{});login();return}
  if(['home','team','settings','server','schedule','backups','library','lock'].includes(act)){if(floating)await closeFloat();else await choiceQueue;view=act;await workspace();return}
  if(act==='collapse'){
   if(matchMedia('(max-width:850px)').matches){$('#desk').classList.remove('open');return}
   const row=await api('sidebar',{collapsed:state.collapsed?'0':'1'});state.collapsed=row.collapsed;$('#desk').classList.toggle('compact',!!row.collapsed);return
  }
  if(act==='back'&&cfg().active)return go('channels')
  if(act==='retry'){await check();return}
  if(act==='defer')await api('zone',{zone:$('#zone').value})
  const report=act==='finish'&&$('#reportSetup:not([hidden]) input:checked')
  await api(act,{})
  if(report)view='schedule'
  await load()
  if(report&&view==='schedule'&&$('#planner'))Planner.openReport()
 })
}
function closeMenu(){if($('#popup')){$('#popup').hidden=true;$('[data-act=account]').setAttribute('aria-expanded','false')}}
document.onkeydown=e=>{if(e.key==='Escape'){closeMenu();$('#desk')?.classList.remove('open')}}
window.addEventListener('pageshow',e=>{if(e.persisted)load().catch(error)})

function askConfirm(title,detail='',label=msg('ui.confirm')){
 return new Promise(resolve=>{
  const dialog=document.createElement('dialog')
  dialog.className='confirmBox'
  dialog.setAttribute('aria-labelledby','questionTitle')
  dialog.innerHTML=`<form method="dialog"><h2 id="questionTitle">${esc(title)}</h2>${detail?`<p>${esc(detail)}</p>`:''}<div><button autofocus class="softBtn" value="cancel">${msg('ui.cancel')}</button><button class="primary" value="yes">${esc(label)}</button></div></form>`
  document.body.append(dialog)
  dialog.onclose=()=>{dialog.remove();resolve(dialog.returnValue==='yes')}
  dialog.showModal()
 })
}
const secretAttrs=`type="${CSS.supports('-webkit-text-security','disc')?'text':'password'}" class="secretField" autocomplete="new-password" spellcheck="false" autocapitalize="off" data-1p-ignore data-lpignore="true" data-bwignore`

// The same control is available before assistant setup and in Settings.
const vText=(key,args)=>msg('vector.'+key,args)
const vectorPending=s=>['queued','prepare','index','verify','starting'].includes(s.stage)
const vectorApi=(action,args={})=>api('knowledge/vector',{action,...args})
function vectorRow(){
 return `<div class="vectorRow"><span><b>${vText('title')}</b><small>${vText('hint')}</small></span><button type="button" class="aBtn" data-vector-open>${icon('sliders',16)} ${vText('setup')}</button></div>`
}
document.addEventListener('click',e=>{
 if(!e.target.closest('[data-vector-open]'))return
 const box=document.createElement('dialog')
 box.className='aModal vectorDialog'
 box.setAttribute('aria-labelledby','vectorHeading')
 box.innerHTML=`<header><h2 id="vectorHeading">${vText('title')}</h2><button class="aBtn" type="button" aria-label="${msg('ui.close')}">${icon('close')}</button></header><div class="aModalBody"><progress></progress></div><div class="aError" role="alert" hidden></div>`
 const body=box.querySelector('.aModalBody'),alert=box.querySelector('.aError')
 let timer
 box.querySelector('header button').onclick=()=>box.close()
 box.onclose=()=>{clearTimeout(timer);box.remove()}
 document.body.append(box)
 box.showModal()
 function fail(e){
  if(!box.open)return
  body.querySelector('progress')?.remove()
  alert.textContent=e.message;alert.hidden=false
 }
 async function show(s){
  if(!box.open)return
  const running=vectorPending(s)
  if(!running&&!s.models)s=await vectorApi('options')
  if(!box.open)return
  const active=s.model?`<div class="vectorCurrent"><small>${vText('current')}</small><strong>${esc(s.model)} · ${vText('dim',{n:s.dim})}</strong></div>`:''
  if(running){
   body.innerHTML=active+`<div role="status"><b>${vText(s.stage)} ${s.stage==='index'?s.count+' / '+s.total:''}</b><progress ${s.stage==='index'?'value="'+s.count+'" max="'+s.total+'"':''}></progress><small>${vText('background')}</small></div>`
   timer=setTimeout(()=>vectorApi('status').then(show).catch(fail),2200)
   return
  }
  body.innerHTML=active+(s.stage!=='ready'?`<p class="vectorNote" role="status">${vText(s.stage)}</p>`:'')
  if(s.stage==='unavailable')return
  body.insertAdjacentHTML('beforeend',`<form autocomplete="off">
  <label>${vText('model')}<select name="pick"><option value="local">${vText('local')}</option>
  ${s.models.map(m=>`<option value="${esc(m.key)}">${esc(m.name===m.id?m.id:m.name+' · '+m.id)}</option>`).join('')}
  <option value="new">${vText('other')}</option></select></label>
  <div data-entry hidden>
   <label>${vText('url')}<input name="endpoint" type="url" placeholder="https://api.example.com/v1" autocomplete="off"></label>
   <label>${vText('id')}<input name="model" maxlength="90" autocomplete="off"></label>
   <label>${msg('ui.api_key')}<input name="secret" ${secretAttrs}></label><small>${vText('store')}</small>
  </div>
  <div data-switch hidden>
   <p class="vectorNote"><span data-estimate></span>${vText('preview')}</p>
   <div data-remote><small>${vText('notify')}</small><label class="aCheck"><input type="checkbox" name="allow" value="1">${vText('grant')}</label></div>
   <label>${msg('ui.current_password')}<input name="password" ${secretAttrs}></label>
  </div>
  <footer><button type="button" class="aBtn">${msg('ui.close')}</button><button type="submit" class="aBtn isBlue">${vText('accept')}</button></footer></form>`)
  const form=body.querySelector('form'),pick=form.elements.pick,apply=form.querySelector('[type=submit]')
  if(!s.local){
   const m=s.models.find(m=>m.key===s.key)
   if(m)pick.value=m.key
   else {pick.add(new Option(s.model,'current',true,true),0);pick.value='current'}
  }
  const initial=pick.value
  let estimate
  function toggle(){
   if(!estimate&&pick.value!==initial){
    const hint=form.querySelector('[data-estimate]')
    hint.textContent=msg('ui.checking_2')+' '
    estimate=vectorApi('estimate').then(r=>{
     hint.textContent=vText('estimate',{n:(r.more?'≥ ':'')+r.count})+' · '
    }).catch(()=>{hint.textContent=''})
   }
   const changed=pick.value!==initial
   for(const [id,visible] of [['switch',changed],['entry',pick.value==='new'],['remote',changed&&pick.value!=='local']]){
    const area=form.querySelector('[data-'+id+']')
    area.hidden=!visible
    for(const input of area.querySelectorAll('input')){input.required=visible;input.disabled=!visible}
   }
   apply.hidden=!changed
   form.elements.allow.checked=false
   alert.hidden=true
  }
  pick.onchange=toggle
  toggle()
  form.querySelector('footer [type=button]').onclick=()=>box.close()
  form.onsubmit=async ev=>{
   ev.preventDefault()
   if(apply.disabled||apply.hidden)return
   const data=Object.fromEntries(new FormData(form))
   apply.disabled=pick.disabled=true
   apply.textContent=vText('testing')
   try{await show(await vectorApi('change',data))}
   catch(e){fail(e);apply.disabled=pick.disabled=false;apply.textContent=vText('accept')}
  }
 }
 vectorApi('options').then(show).catch(fail)
})
