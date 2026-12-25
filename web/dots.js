'use strict'
const remoteChats=new Map()
const memberMark=k=>`<img alt="" class="providerMark ${k}" src="/${k==='grok'?'grok':'openai'}.svg">`
function remotePage(k){
 const dotMark=memberMark(k),name=providers[k].name
 const searchLabel=msg(k==='grok'?'ui.grok_search':'ui.dot_search')
 const prompt=msg(k==='grok'?'ui.grok_prompt':'ui.dot_prompt')
 return `<div class="cxPage"><div class="cxWorkspace" id="dotBoard">
 <div class="cxRail"><div class="row"><h2>${msg('ui.chats')}</h2></div>${chatTabs()}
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
 const dotMark=memberMark(k),name=providers[k].name
 const menu=$('#botMenu')
 if(k==='grok'&&!grokAgent){
  const first=await cloudApi('state',k).catch(()=>null)
  if(!menu.isConnected)return
  grokAgent=first?.agent||''
 }
 const bot=k==='grok'?grokAgent:'',key=bot||k
 if(!remoteChats.has(key))remoteChats.set(key,{selected:'',drafts:new Map()})
 const chat=remoteChats.get(key),dotDrafts=chat.drafts
 const board=$('#dotBoard'),log=$('#dotLog'),list=$('#dotList'),form=$('#dotForm'),input=$('#dotText'),send=$('#dotSend')
 const warning=$('#dotWarning'),search=$('#dotSearch'),refresh=$('#dotRefresh'),create=$('#dotNew')
 const request=(op,data)=>cloudApi(op,k,{...data,bot})
 const status=s=>issueStates()[s]||s
 let seq=0,timer,rows=[],pages=1,more=false,pending=false,ready=false,last=''
 function buttons(){
  create.disabled=pending||!ready
  send.disabled=pending||!ready||!input.value.trim()
  input.readOnly=pending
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
  if(pending)return
  chat.selected=id;input.value=dotDrafts.get(id)||''
  board.classList.remove('choose');last='';renderList()
  $('#dotTitle').textContent=rows.find(r=>r.id===id)?.title||name
  $('#dotStatus').textContent=''
  form.hidden=true;log.innerHTML=cxLoading(msg('ui.loading_chat'))
  loadRemote()
 }
 async function loadRemote(){
  const n=++seq,id=chat.selected
  const valid=()=>board.isConnected&&n===seq
  clearTimeout(timer);refresh.disabled=true
  try{
   const info=await request('state')
   if(!valid())return
   if(k==='grok'&&!bot&&info.agent){grokAgent=info.agent;return workspace()}
   if(k==='grok'&&info.name)form.querySelector('small').textContent=info.name+' · Grok Bot'
   const itemsMenu=botPicker(info)
   if(menu.dataset.current!==itemsMenu){menu.innerHTML=itemsMenu;menu.hidden=!itemsMenu;menu.dataset.current=itemsMenu}
   ready=info.phase==='ready'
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
   if(!id)ready=false
   warning.textContent=e.message;warning.hidden=false
   if(!last){log.replaceChildren();form.hidden=true}
  }finally{
   if(valid()){
    refresh.disabled=false;buttons()
    const busy=rows.some(r=>['todo','in_progress'].includes(r.status))
    if(ready||!warning.hidden)timer=setTimeout(()=>{if(valid()&&!document.hidden)loadRemote()},busy?4000:20000)
   }
  }
 }
 board.querySelector('.cxSwitch').onclick=()=>board.classList.add('choose')
 create.onclick=()=>choose('')
 refresh.onclick=()=>loadRemote()
 search.oninput=renderList
 list.onclick=e=>{
  const b=e.target.closest('button')
  if(!b||pending)return
  if(b.id==='dotMore'){b.disabled=true;pages++;loadRemote().finally(()=>b.disabled=false)}
  else choose(b.dataset.task)
 }
 input.value=dotDrafts.get(chat.selected)||''
 input.oninput=()=>{dotDrafts.set(chat.selected,input.value);buttons()}
 input.onkeydown=e=>{
  if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();if(!send.disabled)form.requestSubmit()}
 }
 form.onsubmit=async e=>{
  e.preventDefault();e.stopPropagation()
  if(send.disabled)return
  pending=true;buttons();seq++;clearTimeout(timer);refresh.disabled=true
  const id=chat.selected,prompt=input.value.trim()
  try{
   const out=await request('send',{id,prompt})
   dotDrafts.delete(id);pending=false
   if(!board.isConnected){chat.selected=out.id;return}
   choose(out.id)
  }catch(ex){
   if(!board.isConnected)return
   pending=false;refresh.disabled=false;buttons();send.disabled=true
   warning.textContent=ex.message+' '+msg('ui.dot_uncertain');warning.hidden=false
  }
 }
 buttons()
 return loadRemote()
}
document.addEventListener('visibilitychange',()=>{if(!document.hidden)$('#dotRefresh')?.click()})


