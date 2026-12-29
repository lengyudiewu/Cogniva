'use strict'
const remoteChats=new Map()
let remoteFreshBot=''
const memberMark=k=>`<img alt="" class="providerMark ${k}" src="/${k==='grok'?'grok':'openai'}.svg">`
function remotePage(k){
 const dotMark=memberPicture(k),name=providers[k].name
 const searchLabel=msg(k==='grok'?'ui.grok_search':'ui.dot_search')
 const prompt=msg(k==='grok'?'ui.grok_prompt':'ui.dot_prompt')
 return `<div class="cxPage"><div class="cxWorkspace" id="dotBoard">
 <div class="cxRail"><div class="row"><h2>${msg('ui.chats')}</h2><button type="button" id="dotBack" class="cxSwitch softBtn">${msg('ui.back_to_chats')}</button></div>${chatTabs()}
 <div id="botMenu" hidden></div>
 <button class="cxNew" id="dotNew">${icon('compose',17)}${msg('ui.new_chat')}</button>
 <label class="cxSearch">${icon('search',17)}<input id="dotSearch" type="search" placeholder="${searchLabel}" aria-label="${searchLabel}"></label>
 <div class="row" id="dotGroups" hidden><small>${msg('ui.my_groups')}</small><button id="dotFolder" type="button" class="link">${msg('ui.new_group')}</button></div>
 <div id="dotList"></div><button id="dotArchive" class="link remoteArchive" type="button" aria-pressed="false" hidden>${icon('archive',16)}${msg('ui.archived')}</button></div>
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
  if(k==='grok'&&remoteFreshBot===bot){remoteFreshBot='';chat.selected=''}
  board.resumeChat=()=>{input.value=dotDrafts.get(chat.selected)||'';loadRemote()}
  input.value=dotDrafts.get(chat.selected)||''
 }
 const board=$('#dotBoard'),log=$('#dotLog'),list=$('#dotList'),form=$('#dotForm'),input=$('#dotText'),send=$('#dotSend')
 const warning=$('#dotWarning'),search=$('#dotSearch'),refresh=$('#dotRefresh'),create=$('#dotNew')
 const archiveButton=$('#dotArchive'),groups=$('#dotGroups'),folderButton=$('#dotFolder')
 const request=(op,data)=>cloudApi(op,k,{...data,bot,binding})
 const status=s=>issueStates()[s]||s
 let seq=0,timer,rows=[],folders=[],pages=1,more=false,ready=false,changed=false,last='',archived=false
 let listVersion=0,listFlight=null,listError=''
 function updateMenu(info){
  const next=botPicker(info)
  if(menu.dataset.current!==next){menu.innerHTML=next;menu.hidden=!next;menu.dataset.current=next}
 }
 function buttons(){
  const pending=!!chat?.pending,unknown=chat?.uncertain.get(chat.selected)
  create.disabled=pending||!ready
  archiveButton.disabled=folderButton.disabled=pending||changed
  refresh.disabled=pending||changed
  send.disabled=pending||!ready||form.hidden||!input.value.trim()||!!unknown
  input.readOnly=pending||!!unknown||changed
  if(unknown&&ready){
   input.value=unknown.request.prompt
   warning.hidden=false
   if(!warning.querySelector('#dotCheck'))warning.innerHTML='<span></span> <button type="button" class="softBtn" id="dotCheck">'+msg('join.cloudCheck')+'</button> <button type="button" class="link" id="dotEdit">'+msg('join.reviewed')+'</button>'
   const label=warning.querySelector('span'),text=unknown.error+' '+msg('join.cloudUnknown')
   if(label.textContent!==text)label.textContent=text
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
  changed=true;ready=false;seq++;invalidateList();clearTimeout(timer)
  rows=[];folders=[];more=false;last=''
  list.replaceChildren();log.replaceChildren();input.value='';form.hidden=true
  $('#dotTitle').textContent=name;$('#dotStatus').textContent=''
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
  const filtered=rows.filter(t=>!!t.archived===archived&&(t.title+' '+(t.number||'')).toLowerCase().includes(q))
  const row=t=>`<div class="remoteRow"><button type="button" data-task="${esc(t.id)}" aria-pressed="${t.id===chat.selected}"><span>${esc(t.title)}</span><small>${esc(archived?dateStr(t.archived):status(t.status))}</small></button><button type="button" class="link" data-organize="${esc(t.id)}" aria-label="${esc(msg(archived?'ui.restore':'ui.chat_more')+' · '+t.title)}" ${ready?'':'disabled'}>${archived?msg('ui.restore'):'•••'}</button></div>`
  const folded=new Set([...list.querySelectorAll('details:not([open])')].map(d=>d.dataset.folder))
  const html=(archived?filtered.map(row).join(''):[...folders,''].map(folder=>{
   const items=filtered.filter(t=>(t.folder||'')===folder)
   if(!items.length&&(!folder||q))return ''
   return `<details data-folder="${esc(folder)}" ${q||!folded.has(folder)?'open':''}><summary>${icon('expand',13)}${icon('folder',16)}${esc(folder||msg('ui.ungrouped'))}</summary>${items.map(row).join('')||'<small>'+msg('ui.no_chats_yet')+'</small>'}</details>`
  }).join(''))||'<small>'+msg(q?'ui.no_matching_chats':'ui.no_chats_yet_2')+'</small>'
  const next=html+(listError
   ?'<p class="cxReadError"><span>'+esc(listError)+'</span><button class="softBtn" id="dotListRetry">'+msg('ui.check_again')+'</button></p>'
   :more?'<button class="softBtn" id="dotMore">'+msg('ui.dot_more')+'</button>':'')
  if(list.dataset.render!==next){list.innerHTML=next;list.dataset.render=next}
 }
 function invalidateList(){
  listVersion++;listFlight=null
 }
 function loadList(fresh){
  if(listFlight&&!fresh)return listFlight
  const n=++listVersion,total=pages
  const valid=()=>board.isConnected&&!changed&&n===listVersion
  const work=async()=>{
   try{
    const items=[]
    let nextFolders=[],nextMore=false
    for(let i=0;i<total;i++){
     const page=await request('list',{offset:String(i*50)})
     if(!valid())return
     if(i===0)nextFolders=page.folders||[]
     items.push(...page.items);nextMore=page.more
     if(!nextMore)break
    }
    rows=items;folders=nextFolders;more=nextMore;listError=''
   }catch(e){
    if(!valid())return
    if(identityChanged(e))return reselect()
    listError=e.message
   }finally{
    if(valid()){listFlight=null;renderList();buttons()}
   }
  }
  return listFlight=work()
 }
 function layout(op,data,button,done){
  button.disabled=true
  return request(op,data).then(()=>{
   if(board.isConnected&&!changed){done?.();return loadRemote({fresh:true})}
  }).catch(e=>{
   if(!board.isConnected)return
   if(identityChanged(e))return reselect()
   const host=button.closest('dialog')?.querySelector('[role=alert]')||warning
   host.textContent=e.message;host.hidden=false
  }).finally(()=>{if(button.isConnected)button.disabled=false})
 }
 function organize(id,b){
  const row=rows.find(r=>r.id===id)
  if(!row||!ready)return
  function afterArchive(){if(chat.selected===id){chat.selected='';input.value=dotDrafts.get('')||''}}
  if(archived)return layout('chat-archive',{id,enabled:'0'},b,afterArchive)
  cxModal(msg('ui.chat_more'),`<label>${msg('ui.move_to')}<select id="remoteFolder">${['',...folders].map(name=>`<option value="${esc(name)}" ${name===(row.folder||'')?'selected':''}>${esc(name||msg('ui.ungrouped'))}</option>`).join('')}</select></label>
   <p role="alert" hidden></p><div class="row actions"><button type="button" class="link" id="remoteHide">${msg('ui.archive')}</button><button type="button" class="primary" id="remoteMove">${msg('ui.save')}</button></div>`)
  const dialog=$('#cxDialog'),hide=$('#remoteHide'),move=$('#remoteMove')
  const picker=$('#remoteFolder'),initial=picker.value
  protectDraft(dialog,'[data-desk=close]',()=>picker.value!==initial)
  hide.onclick=()=>layout('chat-archive',{id,enabled:'1'},hide,()=>{dialog.close();afterArchive()})
  move.onclick=()=>layout('chat-move',{id,folder:picker.value},move,()=>dialog.close())
 }
 function choose(id,fresh=false){
  if(!chat||chat.pending||changed)return
  chat.selected=id;input.value=dotDrafts.get(id)||''
  board.classList.remove('choose');last='';renderList()
  $('#dotTitle').textContent=rows.find(r=>r.id===id)?.title||name
  $('#dotStatus').textContent=''
  form.hidden=true;log.innerHTML=cxLoading(msg('ui.loading_chat'));buttons()
  return loadRemote({list:fresh,fresh})
 }
 async function loadRemote({list:includeList=true,fresh=false}={}){
  if(changed)return
  const n=++seq
  const valid=()=>board.isConnected&&n===seq
  clearTimeout(timer);refresh.disabled=true
  let bindingChecked=false
  try{
   const info=await request('state')
   if(!valid())return
   if(info.phase==='error'&&!info.cleanup){
    if(k==='grok'&&info.bots)updateMenu({...info,agent:bot||info.agent})
    throw Error(info.reason==='api.paperclip_read'?msg(info.reason):info.reason||msg('ui.check_failed'))
   }
   if(bot&&info.agent!==bot||binding&&binding!==info.binding)return reselect()
   if(!chat||!bot||!binding&&info.binding)bind(info)
   const id=chat.selected
   if(k==='grok'&&info.name)form.querySelector('small').textContent=info.name+' · Grok Bot'
   const dotMark=memberPicture(k,info.agent?k+':'+info.agent:null)
   if(info.agent&&state.avatarIds&&state.avatarIds[k]!==k+':'+info.agent){
    state.avatarIds[k]=k+':'+info.agent
    board.querySelector('.cxTop .providerMark').outerHTML=dotMark
   }
   updateMenu(info)
   ready=!!bot&&!!binding&&info.phase==='ready'
   const known=ready||['subscribe','expired','rejected','verify','recovery','checking','routine'].includes(info.phase)
   groups.hidden=!ready||archived
   archiveButton.hidden=!known
   if(!known){
    invalidateList();rows=[];folders=[];more=false;listError='';renderList();form.hidden=true;last=''
    $('#dotTitle').textContent=info.name||name;$('#dotStatus').textContent=memberPhase[info.phase]||''
    log.innerHTML=`<div class="cxWelcome">${dotMark}<h2>${msg('ui.not_connected')}</h2><p>${msg('ui.chat_connect_hint')}</p>${deskButton('cloud',msg('ui.connect'),'softBtn accent',k)}</div>`
    warning.hidden=true;return
   }
   bindingChecked=true
   const reading=id?request('read',{id}):null
   if(includeList)loadList(fresh)
   const item=reading?await reading:null
   if(!valid())return
   $('#dotTitle').textContent=item?.title||info.name||name
   $('#dotStatus').textContent=item?[k==='grok'?info.name:'',item.number,status(item.status)].filter(Boolean).join(' · '):providers[k].host+' · '+name
   const content=item?item.messages.map(m=>`<div class="${m.mine?'cxMine':'cxReply'}">${m.mine?'':dotMark}<p>${esc(m.text)}</p></div>`).join(''):
    `<div class="cxWelcome">${dotMark}<h2>${msg(k==='grok'?'ui.grok_empty':'ui.dot_empty')}</h2></div>`
   form.hidden=!ready||archived||!!item?.archived
   warning.hidden=ready&&!chat.uncertain.has(id)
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
   if(!bindingChecked)invalidateList()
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
 create.onclick=()=>{
  const picker=menu.querySelector('.botPicker')
  const fresh=()=>{archived=false;archiveButton.setAttribute('aria-pressed','false');choose('')}
  if(!picker)return fresh()
  cxModal(msg('ui.new_chat'),`<label>${msg('ui.bot_name')}<select id="dotNewBot">${picker.innerHTML}</select></label><div class="row actions"><button class="primary" type="button" id="dotNewConfirm">${msg('ui.new_chat')}</button></div>`)
  $('#dotNewBot').value=bot
  $('#dotNewConfirm').onclick=()=>{
   const next=$('#dotNewBot').value
   $('#cxDialog').close()
   if(next===bot)return fresh()
   remoteFreshBot=grokAgent=next
   Promise.resolve(workspace()).finally(()=>{if(remoteFreshBot===next)remoteFreshBot=''})
  }
 }
 folderButton.onclick=()=>{
  cxModal(msg('ui.new_group_2'),`<form id="remoteFolderForm"><label>${msg('ui.new_group_2')}<input name="name" maxlength="44" required></label><p role="alert" hidden></p><div class="row actions"><button class="primary">${msg('ui.save')}</button></div></form>`)
  const form=$('#remoteFolderForm'),dialog=form.closest('dialog')
  protectDraft(dialog,'[data-desk=close]','[name=name]')
  form.onsubmit=e=>{
   e.preventDefault()
   const folder=form.elements.name.value.trim()
   if(folder)layout('chat-folder',{folder},e.submitter,()=>{if(dialog.open)dialog.close()})
  }
 }
 archiveButton.onclick=()=>{
  archived=!archived
  archiveButton.setAttribute('aria-pressed',String(archived))
  choose('')
 }
 refresh.onclick=()=>loadRemote({fresh:true})
 search.oninput=renderList
 list.onclick=e=>{
  const b=e.target.closest('button')
  if(!b||!chat||chat.pending)return
  if(b.id==='dotMore'){b.disabled=true;pages++;loadRemote({fresh:true}).finally(()=>b.disabled=false)}
  else if(b.id==='dotListRetry')loadRemote({fresh:true})
  else if(b.dataset.organize)organize(b.dataset.organize,b)
  else if(b.dataset.task)choose(b.dataset.task)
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
   choose(out.id,true)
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


