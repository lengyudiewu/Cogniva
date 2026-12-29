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
close:'M5 5l14 14m0-14L5 19',menu:'M3 6h18M3 12h18M3 18h18',
copy:'M8 8h12v13H8zM4 16V3h12'
}
const icon=(id,size=19)=>`<svg width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[id]}"/></svg>`
const $=s=>document.querySelector(s)
const root=$('#root')
const brand=`<div class="brand">${logo}<b>知衍</b><span>Cogniva</span></div>`
const local=Intl.DateTimeFormat().resolvedOptions().timeZone
let names,favorites
function translateWorkspace(){
 names={web:msg('ui.cogniva_web'),database:msg('ui.workspace_database'),paperclip:msg('ui.paperclip_collaboration'),openviking:msg('ui.openviking_knowledge'),openbao:msg('ui.openbao_credentials')}
 if(state?.assistant?.active)names.assistant=msg('ui.server_assistant')
 favorites={'Asia/Shanghai':msg('ui.beijing'),'Asia/Seoul':msg('ui.seoul'),'Asia/Hong_Kong':msg('ui.hong_kong'),'Asia/Tokyo':msg('ui.tokyo'),'America/Los_Angeles':msg('ui.los_angeles'),'America/New_York':msg('ui.new_york'),'Europe/London':msg('ui.london'),'UTC':msg('ui.utc')}
}
translations.push(translateWorkspace)
let state,view='home',generation=0,zoneQueue=Promise.resolve()
translateWorkspace()
let expiryTimer,activityTimer,lastActivity=0,sessionEpoch=0,reconnectTimer,idleRequest
function clearReconnect(){
 clearTimeout(reconnectTimer);reconnectTimer=null
 $('#reconnect')?.remove()
}
function reconnect(){
 if(!state||reconnectTimer)return
 let note=$('#reconnect')
 if(note?.recovering)return
 if(!note){
  note=document.createElement('div')
  note.id='reconnect';note.setAttribute('role','status');note.textContent=msg('ui.reconnecting')
  document.body.append(note)
 }
 reconnectTimer=setTimeout(recover,5000)
}
async function recover(){
 const note=$('#reconnect'),epoch=sessionEpoch
 if(!state||!note||note.recovering)return
 clearTimeout(reconnectTimer);reconnectTimer=null
 note.recovering=true
 try{
  try{await api('session')}finally{note.recovering=false}
  if(!note.isConnected)return
  clearReconnect()
  if($('#siteStarting'))await load()
  else if($('#health'))await refresh()
  else if($('#installStatus'))await progress()
  else if($('#services'))await check()
  else if($('.channelList'))await pollChannels()
  else if($('#conversation')&&!$('.composer')&&!archive)await openChat()
 }catch(e){
  if(!state||epoch!==sessionEpoch)return
  if(e.reconnecting||e.status>=500&&$('#reconnect'))return reconnect()
  clearReconnect()
  error(e)
 }
}
window.addEventListener('online',recover)
window.addEventListener('offline',reconnect)
function scheduleExpiry(info){
 if(!info?.remaining)return
 if(state&&state.idle_minutes!==info.idle_minutes){
  state.idle_minutes=info.idle_minutes
  const idle=$('#idleMinutes')
  if(idle&&!idle.disabled)idle.value=info.idle_minutes
 }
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
 const current=idleRequest?.pending?Number(idleRequest.minutes):state.idle_minutes
 const options=[5,15,30,60,120,240,720].map(n=>`<option value="${n}" ${n===current?'selected':''}>${n<60?n:n/60} ${msg(n<60?'ui.minutes':n===60?'ui.hour':'ui.hours')}</option>`)
 return `<label for="idleMinutes">${msg('ui.idle_logout')}</label><select id="idleMinutes" ${idleRequest?.pending?'disabled':''}>${options.join('')}</select>`
}
// Plain HTTP lacks randomUUID but still exposes the browser's secure random source.
function requestId(){
 if(typeof crypto.randomUUID==='function')return crypto.randomUUID()
 const bytes=crypto.getRandomValues(new Uint8Array(16))
 bytes[6]=(bytes[6]&15)|64
 bytes[8]=(bytes[8]&63)|128
 return Array.from(bytes,(n,i)=>([4,6,8,10].includes(i)?'-':'')+n.toString(16).padStart(2,'0')).join('')
}
async function api(name,payload){
 const epoch=sessionEpoch
 const idleAtStart=idleRequest,idleWasPending=idleAtStart?.pending
 const read=!payload||['studio/status','studio/chat-list','studio/chat-read','codex/status','members/state'].includes(name)
 // Bound other reads without replaying POSTs that may refresh native state.
 const dialogRead=!!payload&&/^portal\/(task|approval|pending)$/.test(name)
 const timed=read||dialogRead||name==='activity'||name==='knowledge/settings'||
  /^portal\/(home|tasks|children|usage|search|activity|perspectives)$/.test(name)||
  /^(knowledge|cabinet)\/(list|read|history|revisions|jobs|report-status|document-search|recent-learning)$/.test(name)||
  /^plans\/(list|targets|receipts|history|answer)$/.test(name)||
  name==='knowledge/vector'&&['status','options','estimate'].includes(payload?.action)
 const options=payload?{method:'POST',headers:{'Accept-Language':locale,'Content-Type':'application/json','X-Cogniva':'1'},body:JSON.stringify(payload)}:{headers:{'Accept-Language':locale}}
 let res,data
 for(let attempt=0;attempt<2;attempt++){
  try{
   res=await fetch('/api/'+name,timed?{...options,signal:AbortSignal.timeout(20000)}:options)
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
  // The originating dialog owns its retry. A session probe cannot restore its contents.
  if(!dialogRead)reconnect()
  const failure=Error(msg('ui.cannot_reach_your_workspace_check_the_connection'))
  failure.unconfirmed=!read
  failure.reconnecting=read&&!!state
  if(res&&!res.ok)failure.status=res.status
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
 if(res.ok&&['state','session','activity','idle'].includes(name)){
  if(name==='idle'||idleAtStart===idleRequest&&!idleWasPending)scheduleExpiry(data)
  else if(name==='state')data.idle_minutes=state.idle_minutes
 }
 if(!res.ok){
  throw Object.assign(Error(data.error||msg('ui.action_failed_try_again')),{code:data.code,status:res.status})
 }
 return data
}
function error(e){
 if(e.reconnecting)return
 const bar=$('#error')
 if(bar){bar.classList.remove('success');bar.textContent=e instanceof TypeError?msg('ui.something_went_wrong_refresh_the_page'):e.message;bar.hidden=false;bar.scrollIntoView({block:'nearest'})}
}
function page(html,title){
 if(active())saveChatDraft()
 window.clearQuote?.()
 window.Library?.leave()
 window.Resources?.leave()
 window.Portal?.leave()
 window.Planner?.leave()
 closeDial()
 generation++;document.title=title+' · 知衍 Cogniva'
 if(floating&&!active())resetChat()
 const bubble=floating&&active()&&state.step==='home'&&$('#float .bubble')
 root.innerHTML=html
 if(bubble&&!$('.chatShell')&&($('#desk')||$('.setup')))carryBubble(bubble)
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
function setupSteps(step){
 const short=step>=3&&!cfg().active
 const labels=['assistant','profile','model','channels','members','check']
 return '<div class="steps">'+labels.map((key,i)=>short&&[1,3].includes(i)?'':
  `<span class="${i<step?'active':''}"${i===step-1?' aria-current="step"':''}>${msg('ui.'+key)}</span>`).join('')+'</div>'
}
function frame(content,title,step,scenic=true){
 page(`<div id="start" class="${scenic?'scenic':''}">${scenic?morningSky:''}<div class="wrap"><div class="art">${brand}${scenic?lakeLight:''}</div>
 <div class="flow ${step?'':'login'}">${step?`<div class="row subtle">${msg('ui.setup')}${logout}</div>`:''}
 ${step?'':languagePicker(true)}<div class="main">${step?setupSteps(step):''}
 <h1>${title}</h1>${content}<p id="error" role="alert" hidden></p></div>
 <small>知衍 Cogniva</small></div></div></div>`,title)
}
const pwd=(title,id,ac)=>`<label for="${id}">${title}</label><div class="pwd"><input id="${id}" name="${id}" type="password" autocomplete="${ac}" maxlength="256" required><button type="button" data-act="show" title="${msg('ui.show_password')}" aria-label="${msg('ui.show_password')}">${icon('eye')}</button></div>`
function login(){
 clearReconnect();sessionEpoch++;clearTimeout(expiryTimer);clearTimeout(activityTimer);activityTimer=null;lastActivity=0;idleRequest=null
 view='home';state=null;resetChat()
 window.MotionAvatar?.dispose()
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
const ipSite=host=>/^[.0-9]+$/.test(host)||host.includes(':')
// A dismissal belongs to this address and ends when its protocol changes.
const httpDismissalKey='cogniva.dismissedHttpSite'
let dismissedHttpSite=''
try{dismissedHttpSite=localStorage.getItem(httpDismissalKey)||''}catch{}
function rememberHttpDismissal(site){
 dismissedHttpSite=site
 try{
  if(site)localStorage.setItem(httpDismissalKey,site)
  else localStorage.removeItem(httpDismissalKey)
 }catch{} // Storage unavailable: keep the choice in this page.
}
const siteSecure=s=>s?.https??(s?.origin?s.origin.startsWith('https:'):true)
function siteUrl(s,domain=s.domain,secure=siteSecure(s)){
 const host=domain||s.address,port=secure?s.httpsPort:s.httpPort
 return (secure?'https://':'http://')+(host.includes(':')?'['+host+']':host)+(port&&Number(port)!==(secure?443:80)?':'+port:'')
}
function siteHint(s,https,mode,domain=s.domain){
 if(!https)return msg('ui.http_limited')
 if(mode==='import')return ''
 const host=domain||s.address
 if(mode==='keep'){
  if(host!==(s.domain||s.address)||!s.certificate||!siteSecure(s))return msg('ui.cert_check')
  if(s.certificate.manual)return msg('ui.cert_update')
 }
 return ''
}
function certificateHelp(s,host){
 if(!ipSite(host))return msg('ui.cert_domain_renew',{http:s.httpPort||80,https:s.httpsPort||443})
 return s.httpPort&&Number(s.httpPort)!==80?msg('ui.cert_forward',{port:s.httpPort}):msg('ui.cert_renew')
}
function siteImpact(s,next){
 if(next===(s.origin||siteUrl(s)))return ''
 const info=$('#siteImpact'),affected=info?.members||[]
 const warning=info?.incomplete?msg('ui.site_partial'):''
 if(!affected.length)return warning
 const names=affected.map(m=>m.name).join(locale==='en'?', ':'、')
 return [msg(next.startsWith('http:')?'ui.site_pause':'ui.site_impact',{names}),warning].filter(Boolean).join(' ')
}
function domainFields(){
 const s=state.site,https=siteSecure(s)
 return `<label for="domain">${msg('ui.site_domain')}</label>
 <input id="domain" name="domain" autocomplete="off" autocapitalize="none" inputmode="url" maxlength="253" placeholder="${esc(s.address)}" value="${esc(s.domain)}">
 <small class="siteHint">${msg(ipSite(s.address)?'ui.site_hint':'ui.site_existing',{address:esc(s.address)})}</small>
 <div class="siteProtocol"><label><input type="checkbox" id="siteHttps" aria-describedby="sitePreview certHint" ${https?'checked':''}> HTTPS</label>
 <span id="sitePreview">${esc(s.origin||siteUrl(s))}</span></div>
 <div id="certOptions" ${https?'':'hidden'}>
 <label for="certMode">${msg('ui.cert_mode')}</label>
 <select id="certMode"><option value="keep" ${https?'selected':''}>${msg('ui.cert_keep')}</option>
 <option value="auto" ${https?'':'selected'}>${msg('ui.cert_auto')}</option><option value="import">${msg('ui.cert_import')}</option></select>
 <div id="certImport" hidden>
 <button type="button" class="softBtn certButton" data-cert="open" aria-haspopup="dialog" aria-controls="certDialog" id="certSelection">${uploadMark()}${msg('ui.cert_select')}</button>
 <dialog id="certDialog" class="certDialog" aria-labelledby="certTitle">
  <div class="certHeader"><h2 id="certTitle">${msg('ui.cert_import')}</h2><button type="button" class="certIcon" data-cert="done" aria-label="${esc(msg('ui.close'))}">&times;</button></div>
  <div class="certBody">
   <div class="fieldHelpRow"><span>${msg('ui.cert_documents')}</span>${fieldHelp('certTypes',msg('ui.cert_hint'))}</div>
   <input id="certFiles" type="file" multiple hidden accept=".pem,.crt,.cer,.der,.key,.pfx,.p12,.p7b,.cert,.ca-bundle,.zip">
   <button type="button" class="certDrop" data-cert="browse">${uploadMark()}<span><b>${msg('ui.cert_drop')}</b><small>${msg('ui.cert_browse')}</small></span></button>
   <ul class="certList" id="certList" aria-label="${esc(msg('ui.cert_documents'))}"></ul>
   <p id="certNextStep" role="status" hidden></p>
   <p class="certNotice">${msg('ui.cert_update')}${https?'':' '+msg('ui.http_key')}</p>
   <p id="certMessage" role="alert" hidden></p>
   <div id="certLocked" hidden><label for="certPassword">${msg('ui.cert_password')}</label>
    <input id="certPassword" type="password" autocomplete="new-password"></div>
  </div>
  <div class="certFooter"><button type="button" class="primary" data-cert="done" data-cert-confirm disabled>${msg('ui.done')}</button></div>
 </dialog></div></div>
 <small class="siteHint" id="certHint">${esc(siteHint(s,https,https?'keep':'auto'))}</small>
 ${s.httpPort&&s.httpsPort&&(s.httpPort!==80||s.httpsPort!==443)?`<small class="siteHint">${msg('ui.site_ports',{http:s.httpPort,https:s.httpsPort})}</small>`:''}
 <div role="status" id="siteImpact" hidden></div>
 <div role="status" id="siteStatus"></div>`
}
function siteButton(){
 const field=$('#domain')
 if(!field||!$('#certMode'))return
 const s=state.site,name=field.value.trim().toLowerCase(),mode=$('#certMode'),https=$('#siteHttps').checked
 const next=siteUrl(s,name,https),impact=$('#siteImpact')
 $('#sitePreview').textContent=next
 if(impact){
  impact.textContent=siteImpact(s,next)
  impact.hidden=!impact.textContent
 }
 $('#certOptions').hidden=!https
 const keep=mode.querySelector('[value=keep]')
 if(keep){
  const wasDisabled=keep.disabled
  keep.disabled=!!name&&name!==s.address&&name!==s.domain
  if(wasDisabled&&!keep.disabled&&siteSecure(s))mode.value='keep'
  if(keep.disabled&&mode.value==='keep')mode.value='auto'
 }
 $('#certImport').hidden=!https||mode.value!=='import'
 $('#certHint').textContent=siteHint(s,https,mode.value,name)
 $('#siteStatus').textContent=''
 if($('#siteAction')){
  const continuing=!name&&ipSite(s.address)&&!s.domain&&https===siteSecure(s)&&(!https||mode.value==='keep')
  $('#siteAction').textContent=msg(continuing?'ui.use_ip':'ui.cert_continue')
 }
}
function uploadMark(){
 return '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 16V3m-5 5 5-5 5 5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/></svg>'
}
function fieldHelp(id,detail){
 return `<span class="fieldHelp"><button type="button" class="helpDot" aria-label="${esc(msg('ui.field_help'))}" aria-describedby="${esc(id)}">?</button><span id="${esc(id)}" class="helpText" role="tooltip">${esc(detail)}</span></span>`
}
document.addEventListener('pointerdown',e=>{
 document.querySelectorAll('.fieldHelp').forEach(help=>{
  if(!help.contains(e.target))delete help.dataset.tapped
 })
})
document.addEventListener('keydown',e=>{
 if(e.key==='Enter'&&e.target.id==='certPassword'&&e.target.closest('#certDialog[open]')){
  e.preventDefault()
  const dialog=e.target.closest('dialog')
  if(!dialog.querySelector('[data-cert-confirm]').disabled)dialog.close()
  return
 }
 const help=e.target.closest?.('.fieldHelp')
 if(e.key!=='Escape'||!help||help.dataset.tapped==='off')return
 e.preventDefault()
 help.dataset.tapped='off'
})
document.addEventListener('focusout',e=>{
 const help=e.target.closest?.('.fieldHelp')
 if(help&&!help.contains(e.relatedTarget))delete help.dataset.tapped
})
document.addEventListener('pointerout',e=>{
 const help=e.target.closest?.('.fieldHelp')
 if(e.pointerType==='mouse'&&help&&!help.contains(e.relatedTarget))delete help.dataset.tapped
})
function showCertDialog(form){
 const dialog=form.querySelector('#certDialog')
 if(dialog&&!dialog.open)dialog.showModal()
}
// Detect the file's role locally. OpenSSL verifies the pair, chain, expiry and host on save.
function certDerFields(bytes){
 const fields=[]
 for(let i=0;i<bytes.length;){
  if(i+2>bytes.length)return []
  const tag=bytes[i++]
  let length=bytes[i++]
  // Streamed PKCS#7 can end in an indefinite-length constructed field.
  if(length===128&&(tag&32)&&i+2<=bytes.length&&bytes.at(-2)===0&&bytes.at(-1)===0){
   fields.push({tag,body:bytes.subarray(i,-2)})
   break
  }
  if(length>=128){
   const width=length-128
   if(width<1||width>3||i+width>bytes.length)return []
   length=0
   for(let j=0;j<width;j++)length=length*256+bytes[i++]
  }
  if(i+length>bytes.length)return []
  fields.push({tag,body:bytes.subarray(i,i+length)})
  i+=length
 }
 return fields
}
function certSameBytes(left,right){
 return left.length===right.length&&left.every((byte,i)=>byte===right[i])
}
function certBinaryKind(bytes){
 const [outer,...tail]=certDerFields(bytes)
 if(outer?.tag!==48||tail.length)return ''
 const fields=certDerFields(outer.body)
 const signature=fields.map(field=>field.tag).join(',')
 if(signature==='48,48,3'){
  const ext=certDerFields(fields[0].body).find(field=>field.tag===163)
  const list=ext&&certDerFields(ext.body)[0]
  const extensions=list?certDerFields(list.body).map(item=>certDerFields(item.body)):[]
  const extension=id=>extensions.find(([oid])=>oid?.tag===6&&certSameBytes(oid.body,[85,29,id]))
  const value=extension(19)?.at(-1)
  const ca=value?.tag===4&&certDerFields(certDerFields(value.body)[0]?.body||[])[0]
  return ca?.tag===1&&ca.body[0]!==0&&!extension(17)?'chain':'certificate'
 }
 if(signature==='6,160'&&certSameBytes(fields[0].body,[42,134,72,134,247,13,1,7,2]))return 'pkcs7'
 if(fields[0]?.tag===2&&fields[0].body[0]===3&&fields[1]?.tag===48){
  const oid=certDerFields(fields[1].body)[0]
  if(oid?.tag===6&&oid.body.length===9&&certSameBytes(oid.body.subarray(0,8),[42,134,72,134,247,13,1,7]))return 'archive'
 }
 if(signature==='48,4'||signature.startsWith('2,48,4')||
    signature.startsWith('2,4')||fields.length>=6&&fields.every(field=>field.tag===2))return 'key'
 return ''
}
function certFileKind(bytes){
 if(bytes[0]===48)return certBinaryKind(bytes)
 const text=new TextDecoder().decode(bytes)
 let leaf=false,chain=false,key=false,pkcs7=false
 for(const [,label,body] of text.matchAll(/-----BEGIN (CERTIFICATE|PKCS7|(?:RSA |EC |ENCRYPTED |DSA )?PRIVATE KEY)-----([\s\S]*?)-----END \1-----/g)){
  if(label!=='CERTIFICATE'&&/^\s*Proc-Type: 4,ENCRYPTED\s/m.test(body)){key=true;continue}
  try{
   const der=Uint8Array.from(atob(body),c=>c.charCodeAt(0))
   const kind=certBinaryKind(der)
   if(label==='CERTIFICATE'){
    leaf||=kind==='certificate'
    chain||=kind==='chain'
   }else if(label==='PKCS7')pkcs7||=kind==='pkcs7'
   else key||=kind==='key'
  }catch{/* A malformed block cannot determine the file type. */}
 }
 if((leaf||pkcs7)&&key)return 'bundle'
 if(key)return 'key'
 if(leaf)return 'certificate'
 if(pkcs7)return 'pkcs7'
 return chain?'chain':''
}
const certEntries=form=>form.certDocuments||[]
function certNextMessage(form){
 if(form.certReading)return 'ui.cert_reading'
 const entries=certEntries(form)
 if(!entries.length)return ''
 const keys=entries.filter(({kind})=>['key','bundle'].includes(kind))
 const archives=entries.filter(({kind})=>kind==='archive')
 const archiveOf=entry=>entry?.source?.split(' / ',1)[0]
 const keyArchive=archiveOf(keys[0])
 // A ZIP may carry the same key in several encodings. OpenSSL compares the normalized keys on save.
 if(archives.length>1||keys.length>1&&(!keyArchive||keys.some(key=>archiveOf(key)!==keyArchive)))return 'ui.cert_multiple_keys'
 // A PKCS#12 file may contain only certificates. Allow a separate key and let OpenSSL inspect the bundle.
 if(archives.length)return ''
 if(!entries.some(({kind})=>['certificate','bundle','pkcs7'].includes(kind)))return 'ui.cert_add_certificate'
 if(!keys.length)return 'ui.cert_add_key'
 return ''
}
function certReady(form){return certEntries(form).length>0&&!certNextMessage(form)}
function certificateMessage(form,message=''){
 const status=form.querySelector('#certMessage')
 status.textContent=message
 status.hidden=!message
}
const certTypeLabel={
 certificate:'ui.cert_kind_certificate',chain:'ui.cert_kind_chain',key:'ui.cert_kind_key',
 bundle:'ui.cert_kind_bundle',archive:'ui.cert_kind_archive',pkcs7:'ui.cert_kind_pkcs7'
}
function renderCertFiles(form){
 const entries=certEntries(form),list=form.querySelector('#certList')
 list.innerHTML=entries.map(({file,kind,source},index)=>{
  const label=source&&entries.some((entry,i)=>i!==index&&entry.file.name===file.name)?source:file.name
  return `<li>
  <i class="certFileIcon">${icon('doc',17)}</i>
  <span class="certFileInfo"><b title="${esc(source||label)}">${esc(label)}</b><small>${msg(certTypeLabel[kind])}</small></span>
  <button type="button" class="certIcon" data-cert-remove="${index}" aria-label="${esc(msg('ui.cert_remove_file',{name:label}))}" title="${esc(msg('ui.cert_remove_title'))}">×</button>
  </li>`
 }).join('')
 list.onclick=e=>{
  const remove=e.target.closest('[data-cert-remove]')
  if(!remove||form.certReading)return
  const index=Number(remove.dataset.certRemove)
  form.certDocuments=entries.filter((_,i)=>i!==index)
  clearCertPassword(form)
  certificateMessage(form)
  renderCertFiles(form)
  const focus=list.children[index]||list.lastElementChild
  const target=focus?.querySelector('button')||form.querySelector('[data-cert=browse]')
  target.focus()
 }
 const message=certNextMessage(form),next=form.querySelector('#certNextStep')
 if(message==='ui.cert_multiple_keys')list.scrollTop=list.scrollHeight
 next.hidden=!message
 next.textContent=message?msg(message):''
 const selection=form.querySelector('#certSelection')
 selection.innerHTML=uploadMark()+esc(!entries.length?msg('ui.cert_select'):certReady(form)?msg('ui.cert_staged_set'):msg('ui.cert_incomplete'))
 form.querySelector('[data-cert-confirm]').disabled=!certReady(form)
 form.querySelector('[data-cert=browse]').disabled=Boolean(form.certReading)
}
function clearCertPassword(form){
 form.certIssue=''
 form.querySelector('#certPassword').value=''
 form.querySelector('#certLocked').hidden=true
}
const certLimits={count:12,single:262144,total:1048576}
async function addCertFiles(form,incoming){
 const files=Array.from(incoming)
 if(!files.length||form.certReading)return
 if(files.length>certLimits.count)return certificateMessage(form,msg('api.cert_format'))
 form.certReading=true
 certificateMessage(form)
 renderCertFiles(form)
 const entries=certEntries(form).slice(),rejected=[]
 let duplicate=false,problem='',problemFile=''
 async function stage(file,source){
  if(!file.size||file.size>certLimits.single)throw new RangeError()
  const bytes=new Uint8Array(await file.arrayBuffer()),kind=certFileKind(bytes)
  if(!kind)return false
  if(entries.some(entry=>certSameBytes(entry.bytes,bytes))){
   if(!source)duplicate=true
   return true
  }
  if(entries.length>=certLimits.count||entries.reduce((sum,e)=>sum+e.bytes.length,bytes.length)>certLimits.total)throw new RangeError()
  entries.push({file,kind,bytes,source})
  return true
 }
 for(const file of files){
  const zip=/\.zip$/i.test(file.name)
  const before=entries.length
  try{
   if(!zip){
    if(!await stage(file))rejected.push(file.name)
    continue
   }
   const {unpack}=await import('./cert-zip.js')
   let found=false
   for(const child of await unpack(file,certLimits)){
    if(await stage(child.file,file.name+' / '+child.source))found=true
   }
   if(!found){problem='ui.cert_zip_empty';problemFile=file.name}
   else if(entries.length===before)duplicate=true
  }catch(error){
   entries.length=before
   if(zip){problem=error instanceof RangeError?'ui.cert_zip_limit':'ui.cert_unzip';problemFile=file.name}
   else if(error instanceof RangeError){problem='api.cert_format';problemFile=file.name}
   else rejected.push(file.name)
  }
 }
 form.certReading=false
 if(!form.isConnected)return
 if(entries.length!==certEntries(form).length){
  form.certDocuments=entries
  clearCertPassword(form)
 }
 renderCertFiles(form)
 if(problem)certificateMessage(form,(files.length>1&&problemFile?problemFile+' · ':'')+msg(problem))
 else if(rejected.length)certificateMessage(form,msg('ui.cert_file_unknown',{files:rejected.join(', ')}))
 else if(duplicate)certificateMessage(form,msg('ui.cert_duplicate'))
}
document.addEventListener('click',e=>{
 const help=e.target.closest('.helpDot')?.closest('.fieldHelp')
 if(help)help.dataset.tapped=help.dataset.tapped==='on'?'off':'on'
 const button=e.target.closest('[data-cert]')
 if(!button)return
 const form=button.closest('form')
 if(button.dataset.cert==='open')showCertDialog(form)
 if(button.dataset.cert==='browse')form.querySelector('#certFiles').click()
 if(button.dataset.cert==='done')form.querySelector('#certDialog').close()
})
for(const kind of ['dragover','dragleave','drop']){
 root.addEventListener(kind,e=>{
  const dialog=e.target.closest('#certDialog[open]')
  if(!dialog)return
  const carriesFiles=e.dataTransfer.types.includes('Files')
  if(!carriesFiles)return
  e.preventDefault()
  if(kind==='dragleave'&&e.relatedTarget&&dialog.contains(e.relatedTarget))return
  const drop=dialog.querySelector('.certDrop')
  drop.classList.toggle('dragging',kind==='dragover')
  if(kind==='drop'&&!drop.disabled)addCertFiles(dialog.closest('form'),e.dataTransfer.files)
 })
}
root.addEventListener('input',e=>{if(e.target.id==='domain')siteButton()})
root.addEventListener('change',e=>{
 const el=e.target
 if(el.id==='certMode'||el.id==='siteHttps')siteButton()
 if(el.id==='certFiles'){
  addCertFiles(el.form,el.files)
  el.value=''
 }
 if(el.id==='certFormat'){
  $('#certLinks').replaceChildren()
  $('#exportLocked').hidden=!['pfx','p12'].includes(el.value)
  $('#privateHint').hidden=['crt','cer'].includes(el.value)
 }
})
async function openSiteSettings(){
 if(!state?.site)return false
 if(state.step==='home')return showPanel('server')
 if(state.step!=='check')return false
 siteSetup()
 return true
}
function siteSetup(){
 const members=state.step==='check'
 frame(`<form id="siteSetup">${members?'':zonePicker()}${domainFields()}
 <div class="row actions"><button type="button" class="exitInitial" data-act="${members?'siteBack':'out'}">${msg(members?'ui.back':'ui.sign_out')}</button>
 <button class="primary" type="submit"><span id="siteAction"></span> ${icon('arrow',16)}</button></div></form>`,msg(members?'ui.site_address':'ui.site_setup'))
 siteButton()
 if(members)scanSiteMembers()
 clock()
}
function certPanel(){
 const {domain,address,certificate}=state.site
 if(!siteSecure(state.site))return ''
 const date=certificate&&new Date(certificate.expires*1000).toLocaleString(locale,{timeZone:state.zone||local,timeZoneName:'short',hourCycle:'h23'})
 return `<p class="siteHint">${esc(domain||address)} · ${certificate?msg(certificate.manual?'ui.cert_manual':'ui.cert_managed',{date:esc(date)}):msg('api.cert_unavailable')}</p>
 <details class="change"><summary>${msg('ui.cert_export')}</summary>
 <form id="certExport"><label for="certFormat">${msg('ui.cert_format')}</label>
 <select id="certFormat"><option value="pem">${msg('ui.cert_reinstall')}</option>
 <option value="pair">${msg('ui.cert_pair')}</option><option value="crt">${msg('ui.cert_public')} (.crt)</option>
 <option value="cer">${msg('ui.cert_public')} (.cer)</option><optgroup label="${msg('ui.cert_other')}"><option value="pfx">PFX</option><option value="p12">P12</option></optgroup></select>
 <div id="exportLocked" hidden><label for="exportPassword">${msg('ui.cert_optional')}</label><input id="exportPassword" type="password" autocomplete="new-password"></div>
 <div id="privateHint"><small class="siteHint">${msg('ui.cert_private')}</small></div>
 <button type="submit" class="primary">${msg('ui.cert_export')}</button><div id="certLinks"></div></form></details>`
}
async function exportCert(form){
 const picker=$('#certFormat'),key=$('#exportPassword'),links=$('#certLinks')
 const site=state.site,format=picker.value,domain=site.domain||site.address
 const password=$('#exportLocked').hidden?'':key.value
 links.replaceChildren()
 picker.disabled=key.disabled=true
 let files
 try{
  const result=await api('site/export',{domain,format,password})
  if(!form.isConnected||picker.value!==format||state.site!==site)return
  files=result.files
  key.value=''
 }finally{picker.disabled=key.disabled=false}
 for(const [ext,content] of Object.entries(files)){
  const link=document.createElement('a')
  link.download=domain+'.'+ext;link.textContent=link.download
  link.href='data:application/octet-stream;base64,'+content
  if(format==='pair')links.append(link,document.createElement('br'))
  else link.click()
 }
}
function siteAddress(origin){
 const language=preferredLanguage
 return origin+(availableLanguages.includes(language)?'/'+siteLanguagePrefix+language:'')
}
function siteLink(origin){
 return '<a href="'+esc(siteAddress(origin))+'" target="_blank" rel="noopener noreferrer">'+esc(origin)+'</a>'
}
function pendingAddress(status){
 const site=state.site
 status.innerHTML=msg('ui.site_unverified')+' '+siteLink(site.origin||siteUrl(site))
}
function sitePanel(){
 if(!state.site)return ''
 const s=state.site,origin=s.origin||siteUrl(s)
 return `<section class="panel"><h2>${msg('ui.site_address')}</h2>
 <div class="siteAddressLine"><span class="muted">${esc(origin)}</span><button type="button" class="siteAddressCopy"
 data-act="copySite" data-address="${esc(origin)}" aria-label="${msg('ui.copy_site_address')}" title="${msg('ui.copy_site_address')}">${icon('copy',16)}</button>
 <small role="status" class="siteCopyFeedback"></small></div>
 <form id="siteSettings">${domainFields()}
 <button type="submit" class="primary">${msg('ui.site_apply')}</button></form>${certPanel()}</section>`
}
async function certPayload(form,domain){
 const https=$('#siteHttps').checked?'1':'0',mode=https==='1'?$('#certMode').value:'keep'
 if(mode!=='import')return {domain,https,mode}
 if(!certReady(form))throw Error(msg('api.cert_format'))
 const files=certEntries(form).map(({bytes})=>{
  let raw=''
  for(let i=0;i<bytes.length;i+=8192)raw+=String.fromCharCode(...bytes.subarray(i,i+8192))
  return btoa(raw)
 })
 return {domain,https,mode,files:JSON.stringify(files),password:form.querySelector('#certPassword').value}
}
async function bindSite(form){
 const setup=form.id==='siteSetup',members=setup&&state.step==='check'
 const s=state.site,input=$('#domain'),name=input.value.trim().toLowerCase()
 const domain=name===s.address?'':name,secure=$('#siteHttps').checked
 const next=siteUrl(s,domain,secure),change=next!==(s.origin||siteUrl(s))
 const zone=$('#zone')?.value,status=$('#siteStatus')
 const fields=[...form.querySelectorAll('input,select,button:not([type=submit])'),$('#language')].filter(Boolean)
 fields.forEach(el=>el.disabled=true)
 try{
  const info=$('#siteImpact')
  if(change&&info?.scan){
   if(info.incomplete||Date.now()-info.checkedAt>15000)scanSiteMembers()
   await info.scan
  }
  if(!form.isConnected)return
  const downgrade=!secure&&siteSecure(s),impact=siteImpact(s,next)
  if(downgrade||impact){
   const title=msg(downgrade?'ui.http_confirm':'ui.site_confirm')
   const detail=[next,downgrade?msg('ui.http_limited'):'',impact].filter(Boolean).join('\n')
   if(!await askConfirm(title,detail,msg(downgrade?'ui.http_switch':'ui.site_apply')))return
  }
  if(!form.isConnected)return
  if(secure&&$('#certMode').value==='import'&&!certReady(form)){
   showCertDialog(form)
   return
  }
  const keep=!change&&(!secure||$('#certMode').value==='keep')
  if(!keep||(!setup&&secure)){
   const payload=await certPayload(form,domain)
   if(!form.isConnected)return
   status.replaceChildren(msg(payload.mode==='import'?'ui.cert_check':'ui.site_check'),document.createElement('progress'))
   // The server saves the initial zone on publication, before revoking the old session.
   if(setup&&state.step==='choose'&&change)payload.zone=zone
   let site
   try{site=await api('site',payload)}
   catch(e){
    if(!change||!e.unconfirmed)throw e
    // Switching origins revokes this session, so the old URL cannot confirm success.
    clearReconnect()
    status.textContent=msg('ui.site_uncertain',{address:next})
    return
   }
   if(!state)return
   state.site=site
   const origin=site.origin||siteUrl(site)
   const moved=origin!==(s.origin||siteUrl(s))
   if(moved)rememberHttpDismissal('')
   if(site.verificationPending){
    pendingAddress(status)
    if(!setup)$('#certExport')?.closest('details')?.remove()
    status.className='siteUnverified'
    form.replaceWith(status)
    status.scrollIntoView({block:'nearest'})
    return
   }
   if(moved){
    status.textContent=msg('ui.site_open')
    form.replaceWith(status)
    if(origin===location.origin)return location.reload()
    location.replace(siteAddress(origin))
    return
   }
  }
  if(!form.isConnected)return
  if(members)return enrollment()
  if(setup){
   try{if(state.zone!==zone)await api('zone',{zone})}
   catch(e){
    if(keep||!form.isConnected)throw e
    siteSetup()
    $('#zone').value=zone
    clock()
    $('#siteStatus').textContent=msg('ui.site_zone_retry',{address:state.site.origin||siteUrl(state.site)})+' '+e.message
    return
   }
   if(!form.isConnected)return
   state.zone=zone
   return choose()
  }
  form.closest('section').outerHTML=sitePanel()
  scanSiteMembers()
  $('#siteStatus').textContent=msg('ui.site_ready')
 }catch(e){
  if(!form.isConnected)return
  if(secure&&$('#certMode').value==='auto'&&e.code==='api.domain_tls'){
   status.textContent=''
   await askConfirm(msg('ui.cert_failed'),e.message+'\n\n'+certificateHelp(s,domain||s.address),msg('ui.close'),false)
   return
  }
  status.textContent=e.message
  if(secure&&$('#certMode').value==='import'&&['api.cert_password','api.cert_pair','api.cert_verify','api.cert_missing','api.cert_format'].includes(e.code)){
   if(e.code==='api.cert_password')$('#certLocked').hidden=false
   form.certIssue=e.code
   certificateMessage(form,e.message)
   status.textContent=''
   showCertDialog(form)
  }
  if(change&&setup&&!members&&e.code==='api.domain_dns')status.textContent+=' '+msg('ui.site_current',{address:s.origin||siteUrl(s)})
 }finally{
  fields.forEach(el=>el.disabled=false)
  if(form.isConnected){
   form.querySelector('[data-cert-confirm]').disabled=!certReady(form)
   form.querySelector('[data-cert=browse]').disabled=Boolean(form.certReading)
   if(!$('#certLocked').hidden&&$('#certDialog')?.open)$('#certPassword').focus()
  }
 }
}
function choose(){
 const site=state.site
 if(site&&!state.zone)return siteSetup()
 const pickZone=!site||!state.zone
 frame(`${pickZone?`<p class="lead">${msg('ui.choose_your_time_zone_and_whether_to')}</p>${zonePicker()}`:''}
 ${assistantCard()}
 <div class="row actions">${act('skip',msg('ui.skip_for_now'))}${act('install',msg('ui.next')+icon('arrow',16),'primary')}</div>`,msg('ui.choose_assistant'),1)
 clock()
}
translations.push(()=>{
 const pending=$('#siteStatus.siteUnverified')
 if(!pending)return
 pendingAddress(pending)
 const title=$('#start h1')
 if(title)title.textContent=msg(state.step==='check'?'ui.site_address':'ui.site_setup')
})
const channelFailed=mode=>['failed','disconnected','error','stopped'].includes(mode)
function serviceRows(data={}){
 const rows={...names}
 if(cfg().active){
  rows.assistant=msg('ui.server_assistant')
  for(const k of Object.keys(cfg().channels||{}))rows['channel.'+k]=platforms[k]||esc(k)
 }else delete rows.assistant
 return Object.entries(rows).map(([key,title])=>{
 const ok=data[key]
 return `<div class="service"><span>${title}</span><span data-service="${esc(key)}" class="state ${ok===false?'bad':ok?'good':''}">${ok===false?msg('ui.unavailable'):ok?msg('ui.ready'):msg('ui.checking')}</span></div>`
 }).join('')
}
async function check(refreshing=false,attempt=0){
 const seq=++generation
 try{await checkServices(seq,refreshing,attempt)}
 catch(e){
  if(seq!==generation||!$('#checkText'))return
  $('#checkText').textContent=e.message
  if($('#finish'))$('[data-act=retry]').hidden=false
  for(const pill of document.querySelectorAll('#services .state:not(.good,.bad)'))pill.textContent=msg('ui.check_failed')
 }
}
// Inspect each existing identity without changing the bot selected in the member editor.
async function setupMembers(){
 async function inspect(kind,bot=''){
  try{
   const item=await api('members/state',{provider:kind,...(bot?{bot:bot.id}:{})})
   if(bot&&item.agent!==bot.id)throw Error(msg('api.connection_changed'))
   return {...item,kind}
  }catch(e){return {kind,agent:bot?.id,phase:'error',reason:e.message}}
 }
 const groups=await Promise.all(Object.keys(providers).map(async kind=>{
  const first=await inspect(kind)
  const bots=first.bots||[]
  const others=kind==='grok'?bots.filter(b=>b.id&&b.id!==first.agent):[]
  const items=[first,...await Promise.all(others.map(bot=>inspect(kind,bot)))]
  return items.map(item=>{
   const bot=bots.find(b=>b.id===item.agent)
   return bot?{...item,name:memberLabel(bots,bot)}:item
  })
 }))
 return groups.flat()
}
async function checkServices(seq,refreshing,attempt){
 if($('#returnChannel'))$('#returnChannel').hidden=true
 if($('#finish')){
  $('#finish').disabled=true
 }
 if(!refreshing){$('#services').innerHTML=serviceRows();$('#checkText').textContent=msg('ui.checking_services')}
 const result=await api('checks')
 if(seq!==generation||!result)return
 const s=cfg().active?await studio('status'):null
 if(seq!==generation||!$('#services'))return
 const channels=cfg().active?Object.keys(cfg().channels||{}):[]
 if(s&&(s.failed||!s.online||channels.some(k=>s.live?.[k]!=='connected')))result.assistant=false
 const pending=result.assistant===false
 const display={...result}
 let attention=false
 // Keep the final setup check disabled while Paperclip restarts.
 const restarting=$('#finish')&&result.paperclip===false
 const retryDelay=restarting&&[2000,4000,6000,8000][attempt]
 if(retryDelay)display.paperclip=null
 if(pending)display.assistant=s?.failed?false:s?.online?true:null
 if(s?.degraded)display.assistant=false
 for(const k of channels)display['channel.'+k]=!pending||s.live?.[k]==='connected'?true:channelFailed(s.live?.[k])?false:null
 $('#services').innerHTML=serviceRows(display)
 if(s?.degraded){
  const pill=$('#services .state[data-service=assistant]')
  if(pill)pill.textContent=s.stage||msg('ui.check_failed')
 }
 if($('#finish')){
  const validZone=state.zones.includes(state.zone)
  result.timezone=validZone
  $('#services').insertAdjacentHTML('beforeend',`<div class="service"><span>${msg('ui.time_zone')} <small>${esc(zoneLabel(state.zone))}</small></span><span class="state ${validZone?'good':'bad'}">${validZone?msg('ui.ready'):msg('ui.unavailable')}</span></div>`)
  const limited=memberRestricted()
  const desktop=limited?{}:await desktopApi('status').catch(()=>null)
  const {device,request}=desktop||{}
  if(seq!==generation||!$('#finish'))return
  const rows=$('#services')
  const readyState=`<span class="state good">${msg('ui.ready')}</span>`
  function member(label,pill,note,attentionFor=''){
   rows.insertAdjacentHTML('beforeend',`<div class="service joinCheck"><div>${label}${note?'<small>'+note+'</small>':''}</div>${pill}</div>`)
   if(attentionFor)rows.lastElementChild.dataset.receipt=attentionFor
   return rows.lastElementChild
  }
  if(!desktop){
   attention=true
   member(msg('ui.local_codex'),livePill(msg('ui.check_failed'),'pending'),'')
  }else if(device){
   result.desktop=!!device.online&&!device.reconnect
   const badge=result.desktop?readyState:livePill(msg(device.reconnect?'ui.site_pending':'ui.offline_2'),'bad')
   const disconnect=device.reconnect?deskButton('members',msg('ui.site_recover'),'link','codex'):device.online?'':deskButton('forget',msg('ui.disconnect_2'),'link',device.code)
   member(`<span class="identity">${cxMark}${esc(device.machine)}</span>`,badge,result.desktop?waitingDevice(request):pcScope(device)+disconnect+waitingDevice(request))
  }else if(!limited&&(request||waitingForPC)){
   attention=true
   member(msg('ui.local_codex'),livePill(msg(request?'ui.cx_pending':'ui.cx_no_signal'),'pending'),request?esc(request.machine)+' · '+esc(request.code)+'<br>'+pcScope(request)+deskButton('members',msg('ui.connect_members'),'link'):'')
  }
  const clouds=cloudMembersRestricted()?[]:await setupMembers()
  if(seq!==generation||!$('#finish'))return
  clouds.forEach(item=>{
   if(['local','new','disabled'].includes(item.phase))return
   const k=item.kind
   if(item.phase!=='ready')attention=true
   const note=item.phase!=='ready'?esc(item.reason||msg(item.phase==='reconnect'?'ui.site_recover':'join.pending'))+deskButton('members',msg('join.resume'),'link',k):''
   const pill=item.phase==='ready'?readyState:cloudPill(item.phase)
   const row=member(esc(item.name||providers[k].name),pill,note,item.phase!=='ready'?item.agent:'')
   if(k==='grok'&&item.agent&&item.phase!=='ready'){
    row.querySelector('[data-desk=members]').onclick=()=>{grokAgent=item.agent}
   }
  })

 }
 const passed=Object.keys(names).every(key=>result[key]===true)&&Object.values(result).every(Boolean)
 $('#checkText').textContent=passed?'':msg('ui.some_services_are_not_ready_retry_later')
 if($('#finish')){
  $('#finish').disabled=!passed
  $('[data-act=retry]').hidden=passed&&!attention&&!s?.degraded
  $('#returnChannel').hidden=!pending||!channels.length
 }
 if(restarting&&!retryDelay)return
 if(retryDelay){
  $('#checkText').textContent=msg('ui.checking_services')
  return tick(()=>check(true,attempt+1),retryDelay)
 }
 if(pending&&s){
  const waiting=channels.filter(k=>s.live?.[k]!=='connected').map(k=>platforms[k]||k)
  const failed=channels.filter(k=>display['channel.'+k]===false).map(k=>platforms[k]||k)
  const separator=locale==='en'?', ':'、'
  $('#checkText').textContent=s.failed?s.stage:failed.length?failed.join(separator)+msg('ui.reconnect_or_check_settings'):!s.online?msg('ui.starting_the_assistant_status_will_refresh_automatically'):
   waiting.length?msg('ui.waiting_for')+waiting.join(separator)+msg('ui.to_connect_go_back_to_check_access'):msg('ui.checking_services')
  if(!s.failed&&!failed.length){
   if(attempt<32)tick(()=>check(true,attempt+1),attempt<10?1200:5000)
   else $('#checkText').textContent=msg('ui.check_again_later')
  }
 }
}
function verify(){
 frame(`<p class="lead" id="checkText" role="status">${msg('ui.checking_your_workspace_and_services')}</p>
 <div id="services">${serviceRows()}</div>
 <div class="row retry"><button id="returnChannel" class="link" data-desk="channels" hidden>${msg('ui.manage_channels')}</button><button data-act="retry" class="link" hidden>${msg('ui.check_again')}</button></div>
 <div class="row actions"><button class="link" data-desk="members">${msg('ui.back')}</button><button id="finish" class="primary" data-act="finish" disabled>${msg('ui.enter_workspace')} ${icon('arrow',16)}</button></div>`,msg('ui.check_settings'),6)
 return check()
}
function overview(){return Portal.dashboard()}
function settings(){
 return `<div class="head"><h1>${msg('ui.settings')}</h1></div><div class="tabs">${Object.entries(workFeatures()).filter(([,f])=>f.tab).map(([k,f])=>`<button data-act="${k}" aria-pressed="${view===k}">${esc(f.tab)}</button>`).join('')}</div>`+
 (view==='backups'?Planner.page():view==='server'?`<div class="settingsGrid">${sitePanel()}<section class="panel"><div class="row"><h2>${msg('ui.core_services')}</h2><button class="link" data-act="retry">${msg('ui.check_again')}</button></div><p id="checkText" class="muted">${msg('ui.checking_2')}</p><div id="services">${serviceRows()}</div></section></div>`:
 `<div class="settingsGrid"><section class="panel"><h2>${msg('ui.my_workspace')}</h2>${languagePicker()}${zonePicker()}${idlePicker()}<details class="change"><summary>${msg('ui.change_password')}</summary><form id="pwdForm">${pwd(msg('ui.current_password'),'old','current-password')}${pwd(msg('ui.new_password_at_least_8_characters'),'new','new-password')}${pwd(msg('ui.confirm_password'),'confirm','new-password')}<button class="primary" type="submit">${msg('ui.save_and_sign_in_again')}</button></form></details></section>
 <div class="settingsStack">${studioSettings()}</div></div>`)
}
// Render, mount and expose each destination from the same definition.
// Child actions use the parent page's ordinary read and selection paths.
function workFeatures(){
 const hub=()=>{memberPage=0;return Portal.mount()}
 const service=()=>$('.dashboard .health')
 const features={
  home:{name:msg('ui.home'),nav:true,render:overview,mount:hub},
  chat:{name:msg('ui.chats'),nav:true,render:chatPage,mount:mountChat},
  team:{name:'Agent',nav:true,render:teamPage,mount:syncDesk,targets:typeof memberTargets==='function'?memberTargets():{},
   objectPage:id=>typeof memberPlatform==='function'&&memberPlatform(id)?'team':'office',locate:typeof memberTarget==='function'?memberTarget:Portal.member},
  schedule:{name:msg('ui.schedules'),nav:true,render:Planner.page,mount:Planner.mount,locate:Planner.locate},
  library:{name:msg('ui.knowledge'),nav:true,render:Library.page,mount:Library.mount,locate:Library.documentAt},
  resources:{name:msg('ui.resources'),icon:'folder',nav:true,render:()=>Resources.page(),mount:()=>Resources.mount()},
  lock:{name:msg('ui.credentials'),nav:true,render:Library.page,mount:Library.mount},
  office:{name:msg('hub.office'),parent:'home',render:Portal.office,mount:hub},
  settings:{name:msg('ui.settings'),tab:msg('ui.profile_assistant'),render:settings,mount:mountSettings},
  server:{name:msg('ui.settings_server'),tab:msg('ui.server'),render:settings,mount:check},
  backups:{name:msg('cal.backups'),tab:msg('cal.backups'),render:settings,mount:Planner.mount},
  services:{name:msg('ui.show_services'),parent:'home',inPlace:true,select:service},
  check:{name:msg('ui.recheck_services'),parent:'home',inPlace:true,select:()=>Portal.health()},
  usage:{name:msg('hub.usage'),parent:'home',inPlace:true,select:()=>Portal.usage()},
  customize:{name:msg('hub.custom'),parent:'home',inPlace:true,select:()=>Portal.customize()},
  pending:{name:msg('hub.attention'),parent:'home',inPlace:true,select:()=>Portal.pending()},
  approval:{name:msg('hub.approval'),parent:'home',inPlace:true,select:()=>Portal.pending(),locate:id=>Portal.approval(id)},
  task:{name:msg('hub.tasks'),recordName:msg('hub.record'),icon:'doc',parent:'home',select:()=>Portal.tasks(),locate:id=>Portal.detail(id)},
  report:{name:msg('lib.briefing'),icon:'book',parent:'library',select:Library.reports,locate:Library.reportAt},
  model:{name:msg('ui.model_settings'),icon:'sliders',open:openModelSettings,targets:modelTargets(),placement:'settings',
   section(){
    return `<section class="panel"><div class="row"><h2>${msg('ui.model')}</h2>${act('edit',this.name,'link','model')}</div>
    <small>${cfg().active?msg('ui.assistant_group')+' · ':''}${msg('ui.knowledge_group')}</small></section>`
   }},
  learning:{name:msg('lib.learning'),parent:'library',select:Library.jobs,inPlace:true},
  channels:{name:msg('ui.channels_2'),enabled:!!active(),targets:platforms,open:channelDestination}
 }
 return Object.fromEntries(Object.entries(features).filter(([,item])=>item.enabled!==false))
}
function workEntries(){
 return Object.entries(workFeatures()).flatMap(([target,{name,targets}])=>[
  {target,name},...Object.entries(targets||{}).filter(([id])=>!lockedMember(target,id)).map(([id,name])=>({target:target+':'+id,name}))
 ])
}
function workspace(){
 const features=workFeatures()
 if(!features[view]?.render)view='home'
 const item=features[view]
 const sections=view==='settings'?'':Object.values(features).filter(f=>f.placement===view).map(f=>f.section()).join('')
 const nav=Object.entries(features).filter(([,f])=>f.nav).map(([k,f])=>`<button title="${esc(f.name)}" data-act="${k}" class="nav ${k===view||k===item.parent?'selected':''}">${icon(f.icon||k)}<span>${esc(f.name)}</span></button>`).join('')
 page(`<div id="desk" class="${state.collapsed?'compact':''}"><button class="veil" data-act="menu" aria-label="${msg('ui.close_menu')}"></button><aside><div class="row">${brand}<button class="toggle" data-act="collapse" aria-label="${msg('ui.toggle_navigation')}">${icon('collapse')}</button></div>
 <nav>${Portal.searchButton()}${nav}</nav><div id="account">
 <button class="accountEntry" aria-expanded="false" aria-controls="popup" aria-label="${msg('ui.my_workspace')}" data-act="account"><i>${msg('ui.me')}</i><span>${msg('ui.my_workspace')}</span>${icon('expand',15)}</button>
 <div id="popup" hidden><button data-act="settings">${icon('settings')}${esc(features.settings.name)}</button>${logout}</div></div></aside>
 <main><button class="mobile" data-act="menu" aria-expanded="false" aria-label="${msg('ui.open_menu')}">${icon('menu')}</button><p id="error" role="alert" hidden></p>${item.render()}${sections}</main></div>`,item.name)
 clock()
 if(view==='home'||view==='server')scanSiteMembers()
 return mounted()
}
async function load(){
 state=await api('state')
 if(!state)return
 if(state.mustChangePassword){checkExpiry();return firstPassword()}
 if(state.site?.collaborationStarting){
  frame('<progress id="siteStarting" aria-label="'+esc(msg('ui.collaboration_starting'))+'"></progress>',msg('ui.collaboration_starting'))
  const progress=$('#siteStarting')
  let failed=false
  while(state?.site?.collaborationStarting){
   await new Promise(resolve=>setTimeout(resolve,2000))
   if(!progress.isConnected)return
   let next
   try{next=await api('state');failed=false}
   catch(e){
    if(!progress.isConnected||e.reconnecting)return
    if(!failed&&e.status===503){failed=true;continue}
    frame('<button class="primary wide" data-act="reload-site">'+msg('ui.check_again')+'</button>',msg('ui.cannot_reach_your_workspace_check_the_connection'))
    return
   }
   if(!progress.isConnected||!next)return
   state=next
  }
 }
 const request=location.pathname.match(/^\/dot-connect\/([\w-]{12,128})\/?$/)
 if(request)return pairPage(request[1])
 if(state.assistant.active)names.assistant=msg('ui.server_assistant');else delete names.assistant
 if(['install','profile','model','roles','channels'].includes(state.step))return setupView(state.step)
 if(state.step==='choose')return choose()
 if(state.step==='check')return enrollment()
 if(state.step==='verify')return verify()
 return workspace()
}
async function perform(button,fn){
 if(!button||button.disabled)return
 let rechecking=false
 button.disabled=true
 const el=$('#error');if(el)el.hidden=true
 const form=button.closest('form')
 const previous=form?.querySelector('[aria-invalid=true][aria-describedby=error]')
 if(previous)clearFieldError(previous)
 try{await fn()}catch(e){
  if(el&&!el.isConnected)return
  if(button.id==='finish'&&e.code==='api.not_ready'){
   rechecking=true
   return check()
  }
  const fieldId={'api.login_invalid':'password','api.password_wrong':'old','api.password_reused':'new','api.password_length':'new',mismatch:'confirm'}[e.code]
  const field=fieldId&&el&&form?.querySelector('.pwd #'+fieldId)
  if(field){
   field.closest('.pwd').after(el)
   field.setAttribute('aria-invalid','true')
   field.setAttribute('aria-describedby','error')
   field.oninput=()=>{clearFieldError(field);el.hidden=true}
   field.focus()
  }else if(el&&form&&['auth','initialPassword','pwdForm'].includes(form.id))form.append(el)
  error(e)
 }finally{if(button.isConnected&&!rechecking)button.disabled=false}
}
function clearFieldError(field){
 field.removeAttribute('aria-invalid')
 field.removeAttribute('aria-describedby')
 field.oninput=null
}
root.onsubmit=e=>{
 if(e.defaultPrevented||!['auth','initialPassword','pwdForm','siteSettings','siteSetup','certExport'].includes(e.target.id))return
 e.preventDefault()
 const data=Object.fromEntries(new FormData(e.target))
 perform(e.target.querySelector('[type=submit]'),async()=>{
  if(e.target.id==='certExport')return exportCert(e.target)
  if(['siteSetup','siteSettings'].includes(e.target.id))return bindSite(e.target)
  if(e.target.id==='auth'){
   try{await api('login',data)}
   catch(e){
    if(!e.unconfirmed)throw e
    await load()
    if(!state)throw e
    return
   }
   await load()
  }
  else{
   if(data.new!==data.confirm)throw Object.assign(Error(msg('ui.passwords_do_not_match')),{code:'mismatch'})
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
  if(idleRequest?.pending)return
  const request=idleRequest={minutes:e.target.value,pending:true}
  e.target.disabled=true
  api('idle',{minutes:request.minutes}).catch(e=>{if(idleRequest===request)error(e)}).finally(()=>{
   request.pending=false
   if(idleRequest!==request)return
   const field=$('#idleMinutes')
   if(field){field.value=state.idle_minutes;field.disabled=false}
  })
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
  const result=await api('zone',{zone})
  active.zone=zone
  if(result.assistantRev&&active.assistant){
   active.assistant.rev=result.assistantRev
   refreshChatOptions(result.assistantRev)
  }
  clock()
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
 if(act==='menu')return toggleSidebar(b.classList.contains('mobile'))
 if(act==='account'){$('#popup').hidden=!$('#popup').hidden;b.setAttribute('aria-expanded',String(!$('#popup').hidden));return}
 perform(b,async()=>{
  await zoneQueue
  if(act==='copySite'){
   const status=b.parentElement.querySelector('[role=status]')
   clearTimeout(b.copyTimer)
   try{await navigator.clipboard.writeText(b.dataset.address)}
   catch{
    b.innerHTML=icon('copy',16)
    const range=document.createRange(),selection=window.getSelection()
    range.selectNodeContents(b.previousElementSibling)
    selection.removeAllRanges()
    selection.addRange(range)
    status.textContent=msg('join.manualCopy')
    return
   }
   status.textContent=msg('ui.copied')
   b.innerHTML=icon('check',16)
   b.copyTimer=setTimeout(()=>{status.textContent='';b.innerHTML=icon('copy',16)},1600)
   return
  }
  if(act==='out'){
   if(unsavedPage()&&!await canLeave())return
   await choiceQueue;await api('logout',{});login();return
  }
  if(Object.hasOwn(workFeatures(),act)){closeMenu();toggleSidebar(false);return showPanel(act)}
  if(act==='collapse'){
   if(narrowDesk.matches)return toggleSidebar(false)
   const row=await api('sidebar',{collapsed:state.collapsed?'0':'1'});state.collapsed=row.collapsed;$('#desk').classList.toggle('compact',!!row.collapsed);return
  }
  if(act==='siteBack')return enrollment()
  if(act==='reload-site')return load()
  if(act==='back'&&cfg().active)return go('channels')
  if(act==='retry'){await check();return}
  if(act==='defer')await api('zone',{zone:$('#zone').value})
  await api(act,{})
  if(act==='finish')view='home'
  await load()
 })
}
function closeMenu(){if($('#popup')){$('#popup').hidden=true;$('[data-act=account]').setAttribute('aria-expanded','false')}}
const narrowDesk=matchMedia('(max-width:850px)')
function toggleSidebar(open){
 const desk=$('#desk')
 if(!desk||desk.classList.contains('open')===open)return
 const trigger=desk.querySelector('.mobile')
 desk.classList.toggle('open',open)
 desk.querySelector('main').inert=open
 trigger.setAttribute('aria-expanded',String(open))
 if(open)(desk.querySelector('aside nav .selected')||desk.querySelector('aside nav button'))?.focus()
 else if(narrowDesk.matches)trigger.focus()
}
narrowDesk.addEventListener('change',()=>toggleSidebar(false))
document.onkeydown=e=>{
 if(e.key!=='Escape'||document.querySelector('dialog[open]'))return
 const account=$('[data-act=account][aria-expanded=true]')
 if(account){closeMenu();account.focus({preventScroll:true})}
 toggleSidebar(false)
}
window.addEventListener('beforeunload',event=>{
 if(state&&unsavedPage()){event.preventDefault();event.returnValue=true}
})
window.addEventListener('pageshow',e=>{if(e.persisted)load().catch(error)})

function protectDraft(dialog,closeButtons,fields,close=()=>dialog.close()){
 const check=async event=>{
  if(event.defaultPrevented||event.type==='click'&&!event.target.closest(closeButtons))return
  const edited=typeof fields==='function'?fields():
   [...dialog.querySelectorAll(fields)].some(el=>!el.readOnly&&!el.disabled&&el.value!==el.defaultValue)
  if(!edited)return
  event.preventDefault()
  event.stopImmediatePropagation()
  if(await askConfirm(msg('ui.guide_discard'),'',msg('ui.guide_leave'))&&dialog.open)close(event)
 }
 dialog.addEventListener('cancel',check)
 dialog.addEventListener('click',check,true)
}
function askConfirm(title,detail='',label=msg('ui.confirm'),cancel=true){
 return new Promise(resolve=>{
  const dialog=document.createElement('dialog')
  dialog.className='confirmBox'
  dialog.setAttribute('aria-labelledby','questionTitle')
  dialog.innerHTML=`<form method="dialog"><h2 id="questionTitle">${esc(title)}</h2>${detail?`<p>${esc(detail)}</p>`:''}<div>${cancel?`<button autofocus class="softBtn" value="cancel">${msg('ui.cancel')}</button>`:''}<button class="primary" value="yes">${esc(label)}</button></div></form>`
  document.body.append(dialog)
  dialog.onclose=()=>{dialog.remove();resolve(dialog.returnValue==='yes')}
  dialog.showModal()
 })
}
const secretAttrs=`type="${CSS.supports('-webkit-text-security','disc')?'text':'password'}" class="secretField" autocomplete="new-password" spellcheck="false" autocapitalize="off" data-1p-ignore data-lpignore="true" data-bwignore`

// Embedding changes stay separate from extraction and chat credentials.
const vText=(key,args)=>msg('vector.'+key,args)
const vectorPending=s=>['queued','prepare','index','verify','starting'].includes(s.stage)
const vectorNotice=s=>!s.stage?msg('ui.unknown_2'):s.available===false&&s.model&&!vectorPending(s)?vText('bindingLost'):s.stage==='ready'?'':vText(s.stage)
const vectorApi=(action,args={})=>api('knowledge/vector',{action,...args})
function vectorRow(){
 return `<div class="roleItem" data-model-role="search"><div><b>${vText('title')}</b><small id="vectorStatus" role="status">${msg('ui.checking_2')}</small></div><button type="button" class="softBtn" data-vector-open>${vText('setup')}</button></div>`
}
async function refreshVector(){
 const status=$('#vectorStatus')
 if(!status)return
 try{
  const s=await vectorApi('status')
  if(!status.isConnected)return
  status.textContent=[s.local?vText('local'):s.model,vectorNotice(s)].filter(Boolean).join(' · ')
  if(vectorPending(s))setTimeout(()=>{if(status.isConnected)refreshVector()},2400)
 }catch(e){status.textContent=e.message}
}
document.addEventListener('click',e=>{
 if(!e.target.closest('[data-vector-open]'))return
 const duringSetup=state.step!=='home'
 const box=document.createElement('dialog')
 box.className='modelDialog vectorDialog'
 box.setAttribute('aria-labelledby','vectorHeading')
 box.innerHTML=modelDialogMarkup('vectorHeading',vText('title'),
  `<button class="toggle" type="button" aria-label="${msg('ui.close')}">×</button>`,
  '<div class="vectorBody"><progress></progress></div><p class="modelError" role="alert" hidden></p>')
 const body=box.querySelector('.vectorBody'),alert=box.querySelector('.modelError')
 let timer
 box.querySelector('.modelDialogHeader button').onclick=()=>box.close()
 box.onclose=()=>{clearTimeout(timer);box.remove();refreshVector()}
 document.body.append(box)
 box.showModal()
 function fail(e){
  if(!box.open)return
  body.querySelector('progress')?.remove()
  alert.textContent=e.message;alert.hidden=false
  alert.scrollIntoView({block:'nearest'})
 }
 function retryRead(e){
  if(!box.open)return
  fail(e)
  const refresh=document.createElement('button')
  refresh.type='button';refresh.className='primary';refresh.dataset.vectorRefresh='';refresh.textContent=vText('refresh')
  const form=body.querySelector('form')
  refresh.onclick=()=>readJob(form?'options':'status')
  if(form)form.append(refresh)
  else{
   body.querySelector('[role=status]')?.remove()
   refresh.textContent=msg('lib.readAgain')
   body.append(refresh)
  }
 }
 async function readJob(action){
  alert.hidden=true
  body.querySelector('[data-vector-refresh]')?.remove()
  try{await show(await vectorApi(action))}
  catch(e){retryRead(e)}
 }
 async function show(s){
  if(!box.open)return
  if(!vectorPending(s)&&!s.models)s=await vectorApi('options')
  if(!box.open)return
  const running=vectorPending(s)
  const notice=vectorNotice(s)
  const progressText=running&&duringSetup?vText('setup_progress'):vText(s.stage)
  const active=s.model?`<div class="vectorCurrent"><small>${vText(s.available===false?'indexed':'current')}</small><strong>${esc(s.model)} · ${vText('dim',{n:s.dim})}</strong><small>${esc(s.endpoint)}</small></div>`:''
  if(running){
   body.innerHTML=active+`<div role="status"><b>${progressText} ${!duringSetup&&s.stage==='index'?s.count+' / '+s.total:''}</b><progress ${!duringSetup&&s.stage==='index'?'value="'+s.count+'" max="'+s.total+'"':''}></progress>${duringSetup?'':`<small>${vText('background')}</small>`}</div>`
   timer=setTimeout(()=>readJob('status'),2200)
   return
  }
  body.innerHTML=active+(notice?`<p class="vectorNote" role="status">${esc(notice)}</p>`:'')
  if(s.stage==='unavailable')return
  const submitLabel=duringSetup?msg('ui.verify_and_save'):vText('accept')
  body.insertAdjacentHTML('beforeend',`<form class="studioForm" autocomplete="off">
  <label>${vText('model')}<select name="pick"><option value="local">${vText('local')}</option>
  ${s.models.map(m=>`<option value="${esc(m.key)}">${esc(m.name===m.id?m.id:m.name+' · '+m.id)}</option>`).join('')}
  <option value="new">${vText(duringSetup?'setup_api':'other')}</option></select></label>
  <small data-endpoint role="status" hidden></small>
  <div data-entry hidden>
   ${modelEndpointField('endpoint')}
   ${modelIdField('model',90)}
   ${modelKeyField('secret')}
  </div>
  <div data-switch hidden>
   ${duringSetup?'':`<p class="vectorNote"><span role="status" data-estimate></span> <button type="button" class="link" data-estimate-retry hidden>${msg('lib.retry')}</button> ${vText('preview')}</p>`}
   <div data-remote><small>${vText(duringSetup?'setup_notify':'notify')}</small><label class="aCheck"><input type="checkbox" name="allow" value="1">${vText('grant')}</label></div>
   <label>${msg('ui.current_password')}<input name="password" ${secretAttrs}></label>
  </div>
  <footer class="row actions"><button type="button" class="softBtn">${msg('ui.cancel')}</button><button type="submit" class="primary">${submitLabel}</button></footer></form>`)
  const form=body.querySelector('form'),pick=form.elements.pick,apply=form.querySelector('[type=submit]')
  if(!s.local){
   const m=s.available!==false&&s.models.find(m=>m.key===s.key&&m.id===s.model&&m.endpoint===s.endpoint)
   if(m)pick.value=m.key
   else {pick.add(new Option(s.model,'current',true,true),0);pick.value='current'}
  }
  const initial=pick.value
  const hint=form.querySelector('[data-estimate]'),retry=form.querySelector('[data-estimate-retry]')
  const endpoint=form.querySelector('[data-endpoint]')
  const selected=()=>s.models.find(m=>m.key===pick.value)
  async function estimate(){
   apply.disabled=true
   retry.hidden=true
   hint.textContent=vText('estimating')
   try{
    const r=await vectorApi('estimate')
    hint.textContent=vText(r.more?'atLeast':'estimate',{n:r.count})
   }catch{
    hint.textContent=vText('unknownSize')
    retry.hidden=false
   }finally{apply.disabled=false}
  }
  if(retry)retry.onclick=estimate
  function toggle(){
   const changed=pick.value!==initial
   if(changed&&hint&&!hint.textContent)estimate()
   const target=selected()
   endpoint.hidden=!target
   endpoint.textContent=target?[target.endpoint,vText('revision',{revision:target.revision})].join(' · '):''
   for(const [id,visible] of [['switch',changed],['entry',pick.value==='new'],['remote',changed&&pick.value!=='local']]){
    const area=form.querySelector('[data-'+id+']')
    area.hidden=!visible
    for(const input of area.querySelectorAll('input')){input.required=visible;input.disabled=!visible}
   }
   apply.hidden=!changed
   form.elements.allow.checked=false
   alert.hidden=true
  }
  form.querySelector('[data-entry]').oninput=()=>{form.elements.allow.checked=false}
  pick.onchange=toggle
  toggle()
  form.querySelector('footer [type=button]').onclick=()=>box.close()
  form.onsubmit=async ev=>{
   ev.preventDefault()
   if(apply.disabled||apply.hidden)return
   const data=Object.fromEntries(new FormData(form))
   const target=selected()
   if(target)data.revision=target.revision
   const fields=[...form.querySelectorAll('input:enabled,select,button:not([type=button])')]
   if(retry)fields.push(retry)
   for(const el of fields)el.disabled=true
   apply.textContent=vText('testing')
   alert.hidden=true
   try{await show(await vectorApi('change',data))}
   catch(e){
    if(!box.open)return
    if(e.code==='api.connection_changed'||!e.status||e.status>=500){
     // Look up the current binding or in-flight job. Never repeat a write on a lost response.
     apply.hidden=true
     retryRead(Error(vText(e.code==='api.connection_changed'?'changed':'unconfirmed')))
     return
    }
    fail(e)
    for(const el of fields)el.disabled=false
    apply.textContent=submitLabel
   }
  }
 }
 readJob('options')
})

async function trashSettings(area,trigger){
 const box=document.createElement('dialog')
 box.className='aModal'
 box.setAttribute('aria-labelledby','trashSettingsTitle')
 box.innerHTML=`<header><h2 id="trashSettingsTitle">${msg('retention.title')}</h2><button type="button" class="aBtn aIcon" aria-label="${msg('ui.close')}">${icon('close',16)}</button></header>
  <div class="aModalBody"><p role="status">${msg('ui.checking')}</p></div>`
 const body=box.querySelector('.aModalBody')
 box.querySelector('button').onclick=()=>box.close()
 box.addEventListener('close',()=>{box.remove();if(trigger.isConnected)trigger.focus()})
 document.body.append(box)
 box.showModal()
 const endpoint=area+'/retention'
 let policy
 try{policy=await api(endpoint,{})}
 catch(e){body.textContent=e.message;return}
 if(!box.open)return
 body.innerHTML=`<form>
  <label>${msg('retention.'+area)}<select name="days">${policy.choices.map(d=>`<option value="${d}" ${d===policy.days?'selected':''}>${d?msg('retention.days',{n:d}):msg('retention.off')}</option>`).join('')}</select></label>
  <p class="trashNote">${msg(area==='cabinet'?'retention.clearVault':'retention.clear')}</p>
  ${policy.failed?'<p class="bad">'+msg('retention.failed')+'</p>':''}
  <div role="alert" class="bad"></div>
  <footer><button type="button" class="aBtn">${msg('ui.cancel')}</button><button type="submit" class="aBtn isBlue">${msg('ui.save')}</button></footer>
 </form>`
 const form=body.querySelector('form'),days=form.elements.days
 const changed=()=>{form.querySelector('.trashNote').hidden=days.value==='0'}
 days.onchange=changed
 changed()
 form.querySelector('button').onclick=()=>box.close()
 form.onsubmit=async e=>{
  e.preventDefault()
  const save=form.querySelector('[type=submit]')
  days.disabled=save.disabled=true
  try{await api(endpoint,{days:days.value});box.close()}
  catch(err){form.querySelector('[role=alert]').textContent=err.message;days.disabled=save.disabled=false}
 }
}
