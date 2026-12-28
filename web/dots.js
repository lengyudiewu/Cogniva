'use strict'
const remoteChats=new Map()
const memberMark=k=>`<img alt="" class="providerMark ${k}" src="/${k==='grok'?'grok':'openai'}.svg">`
function remotePage(k){
 const dotMark=memberPicture(k),name=providers[k].name
 const searchLabel=msg(k==='grok'?'ui.grok_search':'ui.dot_search')
 const prompt=msg(k==='grok'?'ui.grok_prompt':'ui.dot_prompt')
 return `<div class="cxPage"><div class="cxWorkspace" id="dotBoard">
 <div class="cxRail"><div class="row"><h2>${msg('ui.chats')}</h2><button type="button" id="dotBack" class="cxSwitch softBtn">${msg('ui.back')}</button></div>${chatTabs()}
 <div id="botMenu" hidden></div>
 <button class="cxNew" id="dotNew">${icon('compose',17)}${msg('ui.new_chat')}</button>
 <label class="cxSearch">${icon('search',17)}<input id="dotSearch" type="search" placeholder="${searchLabel}" aria-label="${searchLabel}"></label>
 <div id="dotList"></div></div>
 <div class="dotTalk"><div class="cxTop">
 <button class="cxSwitch" aria-label="${msg('ui.chats')}">${icon('collapse')}</button>${dotMark}
 <div><h2 id="dotTitle">${name}</h2><small id="dotStatus"></small></div>
 <button class="toggle" id="dotRefresh" aria-label="${msg('ui.refresh_chat')}">${refreshMark}</button></div>
 <div id="dotWarning" role="alert" hidden></div><div id="dotLog" role="log" aria-live="polite">${cxLoading(msg('ui.loading_chat'))}</div>
 <form autocomplete="off" class="cxFoot" id="dotForm" hidden><div class="cxInput"><textarea rows="2" id="dotText" maxlength="16000" aria-label="${prompt}" placeholder="${prompt}"></textarea>
 <div class="row"><small>${name} · Paperclip</small><button id="dotSend" aria-label="${msg('ui.send')}" disabled>↑</button></div></div></form>
 </div></div></div>`
}
async function mountRemote(k){
 const name=providers[k].name
 const menu=$('#botMenu')
 let bot=k==='grok'?grokAgent:'',binding='',chat,dotDrafts
 function bind(info){
  if(bot&&info.agent!==bot||binding&&info.binding!==binding)throw Error(msg('api.connection_changed'))
  bot=info.agent||'';binding=info.binding||''
  if(k==='grok')grokAgent=bot
  const key=JSON.stringify([k,bot,binding])
  if(!remoteChats.has(key))remoteChats.set(key,{selected:'',drafts:new Map(),uncertain:new Map(),pending:false})
  board.chat=chat=remoteChats.get(key);dotDrafts=chat.drafts
  board.resumeChat=()=>{input.value=dotDrafts.get(chat.selected)||'';loadRemote()}
  input.value=dotDrafts.get(chat.selected)||''
 }
 const board=$('#dotBoard'),log=$('#dotLog'),list=$('#dotList'),form=$('#dotForm'),input=$('#dotText'),send=$('#dotSend')
 const warning=$('#dotWarning'),search=$('#dotSearch'),refresh=$('#dotRefresh'),create=$('#dotNew')
 const request=(op,data)=>cloudApi(op,k,{...data,bot,binding})
 const status=s=>issueStates()[s]||s
 let seq=0,timer,rows=[],pages=1,more=false,ready=false,changed=false,last=''
 function buttons(){
  const pending=!!chat?.pending,unknown=chat?.uncertain.get(chat.selected)
  create.disabled=pending||!ready
  refresh.disabled=pending||changed
  send.disabled=pending||!ready||!input.value.trim()||!!unknown
  input.readOnly=pending||!!unknown||changed
  if(unknown&&ready){
   input.value=unknown.request.prompt
   warning.hidden=false
   warning.innerHTML='<span>'+esc(unknown.error)+' '+msg('join.cloudUnknown')+'</span> <button class="softBtn" id="dotCheck">'+msg('join.cloudCheck')+'</button> <button class="link" id="dotEdit">'+msg('join.reviewed')+'</button>'
   const check=$('#dotCheck')
   check.disabled=pending
   check.onclick=()=>transmit(unknown.request,true)
   const edit=$('#dotEdit')
   edit.disabled=pending
   edit.onclick=async()=>{
    if(!await askConfirm(msg('join.reviewWarning'))||!edit.isConnected||chat.pending)return
    chat.uncertain.delete(chat.selected);warning.hidden=true;buttons();input.focus()
   }
  }
 }
 const identityChanged=e=>['api.connection_changed','api.dot_changed','api.grok_changed'].includes(e.code)
 function reselect(){
  changed=true;ready=false;clearTimeout(timer)
  list.inert=menu.inert=search.disabled=true
  warning.hidden=false
  warning.innerHTML=msg('api.connection_changed')+' <button type="button" class="softBtn" id="dotReselect">'+msg('join.chooseAgain')+'</button>'
  $('#dotReselect').onclick=async()=>{
   if(k==='grok')grokAgent=''
   try{await showPanel('team')}
   finally{if(k==='grok'&&board.isConnected)grokAgent=bot}
  }
  buttons()
 }
 function renderList(){
  const q=search.value.trim().toLowerCase()
  const filtered=rows.filter(t=>(t.title+' '+t.number).toLowerCase().includes(q))
  const html=filtered.map(t=>`<button data-task="${esc(t.id)}" aria-pressed="${t.id===chat.selected}"><span>${esc(t.title)}</span><small>${esc(t.number||'')} · ${esc(status(t.status))}</small></button>`).join('')||
   '<small>'+msg(q?'ui.no_projects_or_chats_found':'ui.no_chats_yet_2')+'</small>'
  const next=html+(more?'<button class="softBtn" id="dotMore">'+msg('ui.dot_more')+'</button>':'')
  if(list.dataset.render!==next){list.innerHTML=next;list.dataset.render=next}
 }
 function choose(id){
  if(!chat||chat.pending)return
  chat.selected=id;input.value=dotDrafts.get(id)||''
  board.classList.remove('choose');last='';renderList()
  $('#dotTitle').textContent=rows.find(r=>r.id===id)?.title||name
  $('#dotStatus').textContent=''
  form.hidden=true;log.innerHTML=cxLoading(msg('ui.loading_chat'))
  loadRemote()
 }
 async function loadRemote(){
  if(changed)return
  const n=++seq
  const valid=()=>board.isConnected&&n===seq
  clearTimeout(timer);refresh.disabled=true
  try{
   const info=await request('state')
   if(!valid())return
   if(info.phase==='error'&&!info.cleanup)throw Error(info.reason||msg('ui.check_failed'))
   if(bot&&info.agent!==bot||binding&&binding!==info.binding)return reselect()
   if(!chat||!bot||!binding&&info.binding)bind(info)
   const id=chat.selected
   if(k==='grok'&&info.name)form.querySelector('small').textContent=info.name+' · Grok Bot'
   const dotMark=memberPicture(k,info.agent?k+':'+info.agent:null)
   if(info.agent&&state.avatarIds&&state.avatarIds[k]!==k+':'+info.agent){
    state.avatarIds[k]=k+':'+info.agent
    board.querySelector('.cxTop .providerMark').outerHTML=dotMark
   }
   const itemsMenu=botPicker(info)
   if(menu.dataset.current!==itemsMenu){menu.innerHTML=itemsMenu;menu.hidden=!itemsMenu;menu.dataset.current=itemsMenu}
   ready=!!bot&&!!binding&&info.phase==='ready'
   const known=ready||['subscribe','expired','rejected','verify','recovery','checking','routine'].includes(info.phase)
   if(!known){
    rows=[];more=false;renderList();form.hidden=true;last=''
    $('#dotTitle').textContent=info.name||name;$('#dotStatus').textContent=memberPhase[info.phase]||''
    log.innerHTML=`<div class="cxWelcome">${dotMark}<h2>${msg(k==='grok'?'ui.grok_connect':'ui.dot_connect')}</h2>${deskButton('cloud',msg('ui.instructions'),'softBtn accent',k)}</div>`
    warning.hidden=true;return
   }
   const items=[]
   for(let i=0;i<pages;i++){
    const page=await request('list',{offset:String(i*50)})
    if(!valid())return
    items.push(...page.items);more=page.more
    if(!more)break
   }
   rows=items;renderList()
   const item=id?await request('read',{id}):null
   if(!valid())return
   $('#dotTitle').textContent=item?.title||info.name||name
   $('#dotStatus').textContent=item?[k==='grok'?info.name:'',item.number,status(item.status)].filter(Boolean).join(' · '):providers[k].host+' · '+name
   const content=item?item.messages.map(m=>`<div class="${m.mine?'cxMine':'cxReply'}">${m.mine?'':dotMark}<p>${esc(m.text)}</p></div>`).join(''):
    `<div class="cxWelcome">${dotMark}<h2>${msg(k==='grok'?'ui.grok_empty':'ui.dot_empty')}</h2></div>`
   form.hidden=!ready
   warning.hidden=ready
   if(!ready)warning.innerHTML=cloudPill(info.phase)+deskButton('cloud',msg('ui.instructions'),'softBtn',k)
   if(last!==content){
    const bottom=!last||log.scrollHeight-log.clientHeight-log.scrollTop<75
    log.innerHTML=content;last=content
    if(bottom)log.scrollTop=log.scrollHeight
   }
  }catch(e){
   if(!valid())return
   if(identityChanged(e))return reselect()
   ready=false
   warning.textContent=e.message;warning.hidden=false
   if(!last){log.replaceChildren();form.hidden=true}
  }finally{
   if(valid()){
    buttons()
    const busy=rows.some(r=>['todo','in_progress'].includes(r.status))
    if(!changed&&!chat?.pending&&(ready||!warning.hidden))timer=setTimeout(()=>{if(valid()&&!document.hidden)loadRemote()},busy?4000:20000)
   }
  }
 }
  board.querySelector('.dotTalk .cxSwitch').onclick=()=>{board.classList.add('choose');$('#dotBack').focus()}
  $('#dotBack').onclick=()=>{board.classList.remove('choose');board.querySelector('.dotTalk .cxSwitch').focus()}
 create.onclick=()=>choose('')
 refresh.onclick=()=>loadRemote()
 search.oninput=renderList
 list.onclick=e=>{
  const b=e.target.closest('button')
  if(!b||!chat||chat.pending)return
  if(b.id==='dotMore'){b.disabled=true;pages++;loadRemote().finally(()=>b.disabled=false)}
  else choose(b.dataset.task)
 }
 input.oninput=()=>{if(!input.readOnly)dotDrafts.set(chat.selected,input.value);buttons()}
 input.onkeydown=e=>{
  if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();if(!send.disabled)form.requestSubmit()}
 }
 form.onsubmit=async e=>{
  e.preventDefault();e.stopPropagation()
  if(send.disabled||!ready||!board.isConnected)return
  return transmit({id:chat.selected,prompt:input.value.trim(),requestId:memberRequestId()},false)
 }
 async function transmit(data,checkOnly){
  const original=chat.uncertain.get(data.id)?.request
  if(checkOnly?original!==data||!data.requestId:original)return
  if(!ready||chat.pending||chat.selected!==data.id||!board.isConnected)return
  chat.pending=true;buttons();seq++;clearTimeout(timer)
  const {id}=data
  try{
   const out=await request('send',checkOnly?{...data,checkOnly:'1'}:data)
   if(!out.id||id&&out.id!==id)throw Error(msg('api.connection_changed'))
   dotDrafts.delete(id);chat.uncertain.delete(id);chat.pending=false
   if(!board.isConnected)return
   choose(out.id)
  }catch(ex){
   chat.pending=false
   const rejected=[400,403,404,422].includes(ex.status)&&ex.code!=='api.member_unconfirmed'
   if(checkOnly||!rejected)chat.uncertain.set(id,{request:data,error:ex.message})
   if(!board.isConnected)return
   if(identityChanged(ex))return reselect()
   warning.textContent=ex.message;warning.hidden=false;buttons()
  }finally{
   if(!board.isConnected&&$('#dotBoard')?.chat===chat)$('#dotBoard').resumeChat()
  }
 }
 buttons()
 return loadRemote()
}
document.addEventListener('visibilitychange',()=>{if(!document.hidden)$('#dotRefresh')?.click()})


