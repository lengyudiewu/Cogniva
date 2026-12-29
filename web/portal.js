'use strict'
window.Portal=(()=>{
 const t=(k,p)=>msg('hub.'+k,p)
 const s=v=>esc(String(v??''))
 const act=(k,label,glyph='',value='',cls='',extra='')=>`<button type="button" data-hub="${k}" data-value="${s(value)}" class="aBtn ${cls}" ${extra}>${glyph?icon(glyph,16):''}${s(label)}</button>`
 const sym=(name,title,glyph=name,value='',cls='')=>act(name,'',glyph,value,'aIcon '+cls,`aria-label="${s(title)}" title="${s(title)}"`)
 const pick=(name,label,options,selected)=>`<select data-hsel="${name}" aria-label="${s(label)}">${options.map(([value,name])=>`<option value="${s(value)}" ${String(selected)===String(value)?'selected':''}>${s(name)}</option>`).join('')}</select>`
 const call=(name,data={})=>api('portal/'+name,Object.fromEntries(Object.entries(data).map(([k,v])=>[k,String(v)])))
 const money=v=>new Intl.NumberFormat(locale,{style:'currency',currency:'CNY',currencyDisplay:'narrowSymbol',maximumFractionDigits:v>0&&v<.01?5:2}).format(v)
 const cost=(g,k='fee')=>g.unpriced&&!g.priced&&!g[k]?'—':(g.estimated?'≈':'')+money(g[k])
 const count=n=>new Intl.NumberFormat(locale).format(n)
 const short=n=>new Intl.NumberFormat(locale,{notation:n>=100000?'compact':'standard',maximumFractionDigits:1}).format(n)
 const date=(v,full=false)=>!v?'':new Intl.DateTimeFormat(locale,{timeZone:state.zone,month:'numeric',day:'numeric',...(full?{hour:'2-digit',minute:'2-digit',hourCycle:'h23'}:{})}).format(new Date(v))
 const dayLabel=d=>new Intl.DateTimeFormat(locale,{timeZone:'UTC',month:'numeric',day:'numeric'}).format(new Date(d+'T12:00:00Z'))
 const status=k=>Object.hasOwn(languagePacks[locale].messages,'hub.'+k)?t(k):t('unknown')
 const empty=(text,mark='book',extra='')=>`<div class="empty">${icon(mark,22)}<span>${s(text)}</span>${extra}</div>`
 const busy=()=>`<div class="hWait" role="status"><i></i>${t('loading')}</div>`
 const fail=(e,action='refresh')=>empty(e.message||t('pendingData'),'refresh',act(action,t('retry'),'refresh'))
 const defaults=()=>({cards:['health','trend','team','usage','results','attention'],counts:{},sizes:{},seats:[],paused:false})
 let dash=null,bill=null,layout=defaults(),draft=null,seq=0,timer=0,billTimer=0,roomResize=null,focus='',viewTab='all',dragSource='',pendingSwap=false
 let modal=null,seen=[],cursors='',hasEarlier=false,profileTab='observations',speaker='',profileMissing=false
 let searchMap=[],typingTimer,taskPage=1,taskSize=10,taskDay='',filter='',owner='',rateDays=7,group='model',searchSeq=0,officeFrom='home'
 let motion=false,billError=null,homeError=null,healthSeq=0,billSeq=0,saving=false
 const dirty=()=>!!draft&&(modal?.querySelector('form')?.panelChanged?.()||draft.cards.join()!==layout.cards.join()||draft.cards.some(k=>
  (draft.sizes[k]||'auto')!==(layout.sizes[k]||'auto')||(draft.counts[k]||4)!==(layout.counts[k]||4)))
 function customize(){
  if(!dash||!$('.hDash')||saving||homeError)return null
  draft??=structuredClone(layout)
  renderHome()
  return $('.hHead [data-hub=save]')
 }
 function retry(body,e,action){
  if(!body.isConnected)return
  body.innerHTML=fail(e,'retry')
  body.querySelector('[data-hub=retry]').onclick=event=>{event.stopPropagation();body.innerHTML=busy();action()}
  return body
 }
 Object.assign(paths,{
  room:'M3 21h18M5 21V4l10-2v19m0-13h4v13M8 8h.2M12 8h.2M8 12h.2M12 12h.2M8 16h.2M12 16h.2',
  play:'M6 3v18l15-9Z',pause:'M8 4v16m8-16v16',
  grid4:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  drag:'M9 5h.2M15 5h.2M9 12h.2M15 12h.2M9 19h.2M15 19h.2',
  swap:'M4 7h16l-5-5M20 17H4l5 5',history:'M3 4v6h6M4 10a9 9 0 1 1 0 6M12 7v6l3 2',
  owner:'M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4 21v-2a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v2Z'
 })
 function close(){
  clearTimeout(typingTimer);searchSeq++
  if(modal){modal.close();modal.remove();modal=null}
 }
 function leave(){
  close();seq++;healthSeq++;billSeq++;saving=pendingSwap=false;clearTimeout(timer);clearTimeout(billTimer);clearTimeout(typingTimer)
  PixelOffice.stop();roomResize?.disconnect();roomResize=null
  draft=null;dash=null;bill=null;billError=homeError=null;layout=defaults();seen=[];searchMap=[];cursors='';focus='';dragSource=''
 }
 function dialog(title,body,cls='',prev=''){
  close()
  const el=modal=document.createElement('dialog')
  el.className='hDialog '+cls
  el.setAttribute('aria-label',title)
  el.innerHTML=`<div class="hDialogTop">${prev?sym(prev,t('back'),'prev'):''}<h2>${s(title)}</h2>${sym('close',t('close'))}</div><div class="hDialogBody">${body}</div><p role="alert" class="hAlert" hidden></p>`
  el.onclose=()=>{if(modal===el)close()}
  el.onclick=e=>{
   if(e.target!==el)return
   const r=el.getBoundingClientRect()
   if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)el.querySelector('[data-hub=close]')?.click()
  }
  el.onchange=e=>change(e.target).catch(warn)
  document.body.append(el);el.showModal()
  return el.querySelector('.hDialogBody')
 }
 function warn(e){
  if(modal){
   const a=modal.querySelector('.hAlert');a.textContent=e.message;a.hidden=false
  }else error(e)
 }
 const profileBtn=()=>act('profile',t('portrait'),'owner','','treeItem')
 const officeBtn=()=>act('office',t('office'),'room')
 const searchButton=()=>`<button class="nav hQuick" data-hub="search" title="${t('search')}">${icon('search',17)}<span>${t('search')}</span><kbd>Ctrl K</kbd></button>`
 const limit=k=>+(draft||layout).counts[k]||4
 function members(){
  if(!dash)return null
  return dash.people.map(m=>({...m,assistant:m.role==='hermes',avatar:m.role==='hermes'?cfg().profile?.avatar:'',
   task:m.phase==='reconnect'?msg('ui.site_pending'):m.description,platform:({codex:'本地',dot:'Dots',grok:'Grok Bot',hermes:'Hermes'})[m.role]}))
 }
 function dashboard(){
  return `<div class="head hHead"><h1 tabindex="-1">${msg('ui.overview')}</h1><div class="hubControls">${officeBtn()}${act('edit',t('custom'),'grid4','','','disabled')}</div></div>
   <div class="hHomeAlert hAlert" hidden><span role="alert"></span>${act('refresh',t('retry'),'refresh')}</div>
   <div class="grid dashboard hDash">${healthCard()}<section class="trend">${busy()}</section>${teamCard()}<section class="usage hCost">${busy()}</section>
    <section class="summary" data-card="results"><h2>${t('results')}</h2>${busy()}</section><section class="summary" data-card="attention"><h2>${t('attention')}</h2>${busy()}</section></div>`
 }
 function showHomeError(e){
  homeError=e
  const box=$('.hHomeAlert')
  const retryFocused=box.contains(document.activeElement)
  const message=box.querySelector('[role=alert]')
  const label=e?[t(dash?'homeStale':'homeUnavailable'),e.message].filter(Boolean).join(' '):''
  if(message.textContent!==label)message.textContent=label
  box.hidden=!e
  $('.hDash').classList.toggle('hInitialFailure',!!e&&!dash)
  const edit=$('.hHead [data-hub=edit]')
  if(edit)edit.disabled=!!e||!dash
  if(!e&&retryFocused) $('.hHead h1').focus()
 }
 function chart(m){
  const label=t('trend')
  if(!m.trend)return '<h2>'+label+'</h2>'+empty(t('pendingData'),'trend')
  const top=Math.max(1,...m.trend),sum=m.trend.reduce((a,b)=>a+b,0)
  const points=m.trend.map((v,i)=>[8+i*64,91-v/top*74])
  const path='M'+points.map(p=>p.join(',')).join('L')
  return `<div class="row"><h2>${label}</h2>${sym('tasks',t('showJobs'),'forward')}</div>
  <div class="hNumbers"><span><strong>${count(sum)}</strong>${t('totalDone')}</span><span><strong>${count(m.running)}</strong>${t('inHand')}</span><span><strong>${count(m.joint)}</strong>${t('joint')}</span></div>
  <div class="hChart"><svg viewBox="0 0 400 105" preserveAspectRatio="none" aria-hidden="true">
   <defs><linearGradient id="hBlue" x1="0" x2="0" y1="0" y2="1"><stop stop-color="#557eff" stop-opacity=".25"/><stop stop-color="#557eff" offset="1" stop-opacity="0"/></linearGradient></defs>
   <path d="M8 17h384M8 54h384M8 91h384" fill="none" stroke="#d9e4fa" stroke-dasharray="4 4" vector-effect="non-scaling-stroke"/>
   <path d="${path} L392 104 H8 Z" fill="url(#hBlue)"/><path d="${path}" fill="none" stroke="#3964ee" stroke-width="2.3" stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg>
   ${points.map(([x,y],i)=>`<button data-xpos="${x/4}" data-ypos="${y/1.05}" data-hub="tasks" data-day="${dash.days[i]}" data-value="done" aria-label="${dayLabel(dash.days[i])} · ${t('completed',{n:m.trend[i]})}"><i></i><span>${dayLabel(dash.days[i])} · ${t('completed',{n:m.trend[i]})}</span></button>`).join('')}</div>
   <div class="hDays">${dash.days.map(d=>'<small>'+dayLabel(d)+'</small>').join('')}</div>`
 }
 function counts(rows){
  const value={input:0,output:0,share:0,metered:0,total:0,cached:0,
   estimated:rows.some(r=>r.estimated),unpriced:rows.some(r=>r.unpriced),
   priced:rows.some(r=>r.agent!=='plan'&&(r.priced||!r.unpriced)),
   usageUnknown:rows.some(r=>r.usageUnknown),usageKnown:rows.some(r=>r.agent!=='plan'&&!r.usageUnknown)}
  for(const r of rows)for(const k of ['input','output','share','metered','cached']){
   if(k!=='metered'||!r.included)value[k]+=r[k]||0
  }
  value.total=value.input+value.output;value.fee=value.share+value.metered
  return value
 }
 function aggregate(rows,kind){
  const map=new Map()
  for(const r of rows){
   const key=kind==='agent'&&r.agentId?r.agentId:kind==='model'&&r.agent!=='plan'&&/^unknown$/i.test(r.model)?'':r[kind]||''
   if(!map.has(key))map.set(key,[])
   map.get(key).push(r)
  }
  return Array.from(map,([key,parts])=>({key,...counts(parts)})).sort((a,b)=>kind==='day'?b.key.localeCompare(a.key):b.total-a.total||b.fee-a.fee)
 }
 function sourceNotes(data){
  return Object.entries(data.sources||{}).map(([role,item])=>{
   const key=['ok','pending','disabled','error','stale'].includes(item.state)?item.state:'missing'
   return {gap:!['ok','disabled'].includes(key),text:[status(role),t(key+'Source'),date(item.lastSuccess*1000,true)].filter(Boolean).join(' · ')}
  })
 }
 async function usageSummary(){
  return usage(await call('usage',{days:7}),true)
 }
 function usage(data=bill,embed=false){
  const bill=data
  if(!bill)return billError?fail(billError):busy()
  const totals=counts(bill.rows),models=aggregate(bill.rows.filter(r=>r.agent!=='plan'),'model')
  const named=models.filter(g=>g.key)
  const total=totals.total
  const gaps=sourceNotes(bill).filter(item=>item.gap)
  const partial=bill.missing.length>0||bill.legacyDays||gaps.length
  const blank=!total&&!totals.usageKnown&&(partial||totals.usageUnknown)
  const label=partial?'partial7':totals.unpriced&&(totals.fee||totals.priced)?'known7':'cost7'
  const note=[...gaps.map(item=>item.text),totals.unpriced?t('meterGap'):'',totals.usageUnknown?t('tokenGap'):'',bill.missing.length?t('partial')+' · '+bill.missing.join(' · '):'',bill.legacyDays?t('legacyDays'):''].filter(Boolean).join(' · ')
  const contents=`
    <span><small>${t(label)}</small><strong>${partial&&!totals.priced&&!totals.fee?'—':cost(totals)}</strong></span>
    <span><small>${t('tokens')}</small><strong title="${blank?t('noUsage'):count(total)}">${blank?'—':short(total)}</strong></span>
    <span class="hTopModel"><small>${t(named.length<models.length?'namedModels':'models')}${models.length?' · '+named.length:''}</small>
    ${models.length?`<b title="${s(named[0]?.key||t('unclear'))}">${s(named[0]?.key||t('noModel'))}</b>
      <span class="hBars">${models.filter(g=>g.total).map(({key,total:n})=>`<i data-width="${100*n/total}" title="${s(key||t('unclear'))} · ${(100*n/total).toFixed(1)}%"></i>`).join('')}</span>`:`<b>${t(blank?'pendingData':'noData')}</b>`}</span>`
  if(embed)return '<div class="hBillButton hEmbed">'+contents+'</div>'+(note?'<small class="hNotice">'+s(note)+'</small>':'')
  return '<button class="hBillButton" data-hub="usage" aria-label="'+s([t('breakdown'),note].filter(Boolean).join(' · '))+'" title="'+s(note)+'">'+contents+icon('next',15)+'</button>'
 }
 const personLabel=k=>dash?.people.find(p=>p.id===k)?.name||''
 const pill=statusKey=>`<span class="hPill ${s(statusKey)}">${status(statusKey)}</span>`
 function peopleText(task){
  const src=task.creator||personLabel(task.src),dst=task.assignee||personLabel(task.agent)
  return src&&dst&&task.agent!==task.src?src+' → '+dst:dst||src
 }
 const statusOptions=()=>['all','todo','in_progress','in_review','done','blocked','backlog','cancelled'].map(v=>[v,v==='all'?t('allStates'):t(v)])
 function teamLog(){
  return `<section class="recentWork"><div class="row"><h2>${msg('ui.activity_2')}</h2>
   <div class="hubControls">
    <select id="cxScope" aria-label="${msg('ui.filter_activity')}">${['all','self','team','scheduled'].map((k,i)=>`<option value="${k}">${[msg('ui.all_activity'),t('solo'),t('handoff'),t('scheduled')][i]}</option>`).join('')}</select>
    ${pick('byState',t('status'),statusOptions(),'all')}<div class="hActor"></div>
   </div></div><div id="cxLogBody" aria-live="polite">${busy()}</div></section>`
 }
 window.memberBookmark=()=>{
  const pg=$('#cxLogBody')?.paging
  if(view!=='team'||!pg)return
  const page=pg.page,size=pg.size,stack=pg.stack.slice()
  const values=['#cxScope','[data-hsel=byState]','[data-hsel=who]'].map(q=>[q,$(q)?.value])
  return async valid=>{
   const host=$('#cxLogBody')
   if(!valid()||!host?.paging)return
   for(const [q,value] of values){
    const el=$(q)
    if(el&&Array.from(el.options).some(o=>o.value===value))el.value=value
   }
   Object.assign(host.paging,{page,size,stack:stack.slice(),previous:''})
   await activity()
  }
 }
 async function activity(reset=false){
  const host=$('#cxLogBody')
  if(!host)return
  const card=host.closest('.recentWork')
  if(!host.paging)host.paging={size:10,request:0}
  const pg=host.paging
  if(reset||!pg.page){pg.page=1;pg.stack=[0];pg.previous=''}
  const token=++pg.request
  const scope=$('#cxScope').value,state=card.querySelector('[data-hsel=byState]').value,who=card.querySelector('[data-hsel=who]')?.value||''
  try{
   if(!pg.previous){host.setAttribute('aria-busy','true')}
   const data=await call('activity',{scope,page:pg.page,size:pg.size,cursor:pg.stack.at(-1),status:state==='all'?'':state,agent:who})
   if(!host.isConnected||token!==pg.request)return
   const signature=JSON.stringify([pg.page,pg.size,data])
   if(pg.previous===signature)return
   pg.previous=signature
   const memberNode=card.querySelector('.hActor')
   if(memberNode.dataset.list!==JSON.stringify(data.people)){
    memberNode.dataset.list=JSON.stringify(data.people)
    memberNode.innerHTML=data.people.length>1?pick('who',t('relatedAgent'),[['',t('showAll')],...data.people.map(m=>[m.id,m.name])],who):''
   }
   const older=!!data.cursor,newer=pg.stack.length>1
   host.innerHTML=`<div class="hLines">${data.items.map(r=>line(r)).join('')||empty(t('noTasks'),'team')}</div>
     ${Library.pager({page:pg.page,size:pg.size,data},true)}
     ${older||newer?`<div class="hubControls hBatches">${newer?act('recent-batch',t('newer'),'prev'):''}${older?act('older-batch',t('older'),'next',data.cursor):''}</div>`:''}`
   Library.bindPages(host,(page,size)=>{pg.page=page;pg.size=size;activity().then(()=>card.scrollIntoView({block:'start'}))})
  }catch(e){
   if(host.isConnected&&token===pg.request){host.innerHTML=fail(e,'refresh-activity');pg.previous=''}
  }finally{if(token===pg.request)host.removeAttribute('aria-busy')}
 }
 document.addEventListener('change',e=>{
  if(e.target.closest('.recentWork .hubControls')&&e.target.matches('select'))activity(true)
 })
 function line(task,small=false){
  return `<button class="hLine" data-hub="task" data-value="${s(task.id)}">
   <span class="hIcon ${task.status==='done'?'teal':''}">${icon(task.status==='done'?'verify':'doc',16)}</span>
   <span><b>${s(task.title)}</b>${small?'':`<small>${s([task.number,peopleText(task),task.scheduled?t('scheduled'):'',date(task.at,true)].filter(Boolean).join(' · '))}</small>`}</span>
   ${small?`<small>${date(task.at)}</small>`:pill(task.status)}</button>`
 }
 const review=r=>act('approval',t('approval')+' · '+r.type,'doc',r.id,'hReview')
 function pendingGap(missing,partial){
  const gaps=(missing||[]).map(k=>t(k==='approvals'?'approval':'tasks'))
  const label=gaps.length?t('dataGap')+' · '+gaps.join(' · '):partial?t('pendingLimit'):''
  return label?'<small class="hNotice" role="status">'+s(label)+'</small>':''
 }
 function inbox(k){
  const attention=k==='attention',metrics=dash.metrics
  const rows=metrics[k]||[],reviews=attention?metrics.approvals||[]:[]
  const amount=attention?(metrics.pendingCount??rows.length+reviews.length):rows.length
  const gap=attention?pendingGap(metrics.pendingMissing??(!metrics.approvals&&dash.missing.includes('Paperclip')?['approvals']:[]),metrics.pendingPartial):''
  const top=`<div class="row"><h2>${t(k)}${attention&&amount?' <small>'+(gap?'≥ ':'')+count(amount)+'</small>':''}</h2>${attention?sym('pending',t('more'),'forward'):'<div class="aTools">'+act('briefing',msg('lib.briefing'),'doc')+sym('tasks',t('more'),'forward','done')+'</div>'}</div>`+gap
  if(!attention&&!metrics.trend)return top+empty(t('pendingData'))
  if(!amount)return gap?top:top+empty(msg(attention?'ui.youre_all_caught_up':'ui.results_will_appear_here_as_tasks_finish'),attention?'check':'library')
  return top+`<div class="hLines">${[...reviews.map(review),...rows.map(r=>line(r,true))].slice(0,limit(k)).join('')}</div>`
 }
 async function pending(page=1,size=10,stack=[0],body=dialog(t('attention'),busy(),'hMedium')){
  body.back=()=>pending(page,size,stack)
  try{
   const data=await call('pending',{page,size,cursor:stack.at(-1)})
   if(!body.isConnected)return
   const gap=pendingGap(data.missing,data.partial)
   const rows=data.items.map(r=>r.kind==='approval'?review(r):line(r)).join('')
   body.innerHTML=gap+'<div class="hLines">'+(rows||(gap?'':empty(msg('ui.youre_all_caught_up'),'check')))+'</div>'+
    Library.pager({page,size,data},true)+'<div class="hubControls">'+(stack.length>1?act('newer',t('newer'),'prev'):'')+
    (!data.more&&data.cursor?act('older',t('older'),'next'):'')+'</div>'
   Library.bindPages(body,(p,n)=>pending(p,n,stack))
   body.querySelector('[data-hub=newer]')?.addEventListener('click',()=>pending(1,size,stack.slice(0,-1)))
   body.querySelector('[data-hub=older]')?.addEventListener('click',()=>pending(1,size,[...stack,data.cursor]))
   return body
  }catch(e){return retry(body,e,()=>pending(page,size,stack,body))}
 }
 function place(){
  document.querySelectorAll('.hChart [data-xpos]').forEach(b=>{
   b.style.setProperty('--x',b.dataset.xpos+'%');b.style.setProperty('--y',b.dataset.ypos+'%')
  })
  document.querySelectorAll('.hBars i').forEach(b=>b.style.width=b.dataset.width+'%')
 }
 function renderHome(){
  const host=$('.hDash');if(!host)return
  const cfg=draft||layout
  const saved=$('#health')?.innerHTML
  const custom=cfg.cards.join()!=defaults().cards.join()||Object.keys(cfg.sizes).length
  host.classList.toggle('hCustom',!!custom)
  host.classList.toggle('hEditing',!!draft)
  const viewCard=k=>{
   let contents
   if(k==='health')contents=healthCard()
   else if(k==='team')contents=!dash.people.length&&dash.missing.includes('Paperclip')?
    '<section class="team"><h2>'+t('team')+'</h2>'+empty(t('pendingData'),'team',act('refresh',t('retry'),'refresh'))+'</section>':teamCard()
   else if(k==='trend')contents='<section class="trend">'+chart(dash.metrics)+'</section>'
   else if(k==='usage')contents='<section class="usage hCost">'+usage()+'</section>'
   else contents='<section class="summary">'+inbox(k)+'</section>'
   return contents.replace('<section ',`<section data-card="${k}" data-width="${cfg.sizes[k]||'auto'}" ${draft?'draggable="true"':''} `).replace('</section>',(draft?`<div class="hEditBar"><i>${icon('drag',17)}</i><b>${t(k)}</b>${sym('panel',t('editCard'),'sliders',k)}</div><button class="hResizer" aria-label="${t('size')}" data-hub="panel" data-value="${k}"></button>`:'')+'</section>')
  }
  host.innerHTML=cfg.cards.map(viewCard).join('')
  if(saved&&$('#health'))$('#health').innerHTML=saved
  drawMembers()
  if(draft)host.querySelectorAll('[data-card]>:not(.hEditBar,.hResizer)').forEach(el=>el.inert=true)
  $('.hHead .hubControls').innerHTML=(dash.partial||dash.missing.length?`<small>${t('partial')}</small>`:'')+(draft?
    act('reset',t('reset'),'refresh')+act('cancel',t('cancel'))+act('save',t('save'),'verify','','isBlue'):
    officeBtn()+act('edit',t('custom'),'grid4'))
  host.oncontextmenu=e=>{
   const c=e.target.closest('[data-card]')
   if(!c||!dash||saving||homeError)return
   e.preventDefault()
   if(!draft){draft=structuredClone(layout);renderHome()}
   editPanel(c.dataset.card)
  }
  place();bindCardDrag(host)
 }

 function shift(card,target){
  const arr=draft.cards,i=arr.indexOf(card),j=arr.indexOf(target)
  if(i!==j&&i>=0&&j>=0){arr.splice(i,1);arr.splice(j,0,card);renderHome()}
 }
 function bindCardDrag(host){
  host.ondragstart=e=>{
   if(!draft||e.target.closest('.hResizer')){e.preventDefault();return}
   dragSource=e.target.closest('[data-card]')?.dataset.card
   if(dragSource)e.dataTransfer.setData('text/plain',dragSource)
  }
  host.ondragover=e=>{
   if(dragSource&&draft){
    e.preventDefault()
    const target=e.target.closest('[data-card]')
    host.querySelectorAll('[data-card]').forEach(c=>c.classList.toggle('hDrop',target===c&&target.dataset.card!==dragSource))
   }
  }
  host.ondragend=()=>{dragSource='';host.querySelectorAll('.hDrop').forEach(c=>c.classList.remove('hDrop'))}
  host.ondrop=e=>{if(!dragSource||!draft)return;e.preventDefault();const c=e.target.closest('[data-card]');if(c)shift(dragSource,c.dataset.card);dragSource=''}
  host.onpointerdown=e=>{
   const b=e.target.closest('.hResizer')
   if(!draft||!b||e.button!==0)return
   const card=b.closest('[data-card]'),k=card.dataset.card
   const x=e.clientX,y=e.clientY
   card.draggable=false;b.setPointerCapture(e.pointerId)
   b.onpointermove=z=>{if(b.hasPointerCapture(z.pointerId)){card.style.outline='2px solid #7295ee'}}
   b.onpointercancel=()=>{card.style.outline='';card.draggable=true}
   b.onpointerup=z=>{
    card.style.outline='';card.draggable=true
    if(Math.hypot(z.clientX-x,z.clientY-y)<15)return
    draft.sizes[k]=z.clientY-y>54?'large':z.clientX-x>45?'wide':z.clientX-x< -45?'half':'auto'
    if(draft.sizes[k]==='auto')delete draft.sizes[k]
    renderHome()
   }
  }
 }
 function editPanel(k){
  if(!draft)return
  const pos=draft.cards.indexOf(k)
  const body=dialog(t(k),`<form class="hEditor">
   <label>${t('size')}${pick('width',t('size'),['auto','half','wide','large'].map(v=>[v,t(v)]),draft.sizes[k]||'auto')}</label>
   ${['team','results','attention'].includes(k)?`<label>${t('count')}<input name="count" type="number" min="1" max="20" value="${limit(k)}" required></label>`:''}
   <div class="hubControls">${act('earlier',t('up'),'prev',k,'',pos===0?'disabled':'')}${act('later',t('down'),'next',k,'',pos===5?'disabled':'')}<button class="aBtn isBlue" type="submit">${t('save')}</button></div>
   </form>`,'hSmall')
  const form=body.querySelector('form')
  form.panelChanged=()=>form.querySelector('select').value!==(draft.sizes[k]||'auto')||
   !!form.elements.count&&+form.elements.count.value!==limit(k)
  protectDraft(body.closest('dialog'),'[data-hub=close]',form.panelChanged,close)
  form.applyPanel=()=>{
   if(!form.reportValidity())return false
   const width=form.querySelector('select').value
   if(width==='auto')delete draft.sizes[k];else draft.sizes[k]=width
   if(form.elements.count)draft.counts[k]=+form.elements.count.value
   return true
  }
  form.onsubmit=e=>{
   e.preventDefault();e.stopPropagation()
   if(form.applyPanel()){close();renderHome()}
  }
 }
 function bills(rows,opts){
  const total=counts(rows)
  const table=aggregate(rows,group)
  const sources=sourceNotes(opts)
  const partial=opts.missing.length>0||opts.legacyDays||sources.some(item=>item.gap)
  const amount=total.unpriced&&!total.priced&&!total.fee?t('noPrice'):partial&&!total.priced&&!total.fee?'—':cost(total)
  const tokens=(g,k)=>g.usageUnknown&&!g.usageKnown?'—':count(g[k])
  function heading(g){
   if(group==='day')return dayLabel(g.key)
   if(group!=='agent')return g.key||t('unclear')
   const names=opts.names||{},name=names[g.key]
   if(!name)return status(g.key)
   return Object.values(names).filter(v=>v===name).length>1?name+' · '+g.key.slice(0,8):name
  }
  return `<div class="hubControls hSplit">
   <div class="hTabs">${['model','agent','day'].map(k=>act('group',t(k),'',k,'',`aria-pressed="${k===group}"`)).join('')}</div>
   ${pick('days',t('usage'),[1,7,30].map(v=>[v,v===1?t('today'):t('days',{n:v})]),rateDays)}${act('plans',t('rates'),'settings')}</div>
   <div class="hTotals">${[['tokens',partial&&!total.usageKnown?'—':tokens(total,'total')],['incoming',partial&&!total.priced&&!total.metered?'—':cost(total,'metered')],['share',money(total.share)],[partial||total.unpriced&&(total.fee||total.priced)?'knownCost':'total',amount]].map(([k,label])=>`<div><small>${t(k)}</small><b>${label}</b></div>`).join('')}</div>
   ${opts.missing.length?`<p class="hNotice">${t('partial')} · ${s(opts.missing.join(' · '))}</p>`:''}
    ${sources.length?'<p class="hNotice">'+sources.map(item=>s(item.text)).join('<br>')+'</p>':''}
    ${rows.some(r=>r.included)?'<p class="hNotice">'+t('included')+'</p>':''}
   ${total.unpriced?`<p class="hNotice">${t('meterGap')}</p>`:''}
   ${total.usageUnknown?`<p class="hNotice">${t('tokenGap')}</p>`:''}
   ${opts.legacyDays?`<p class="hNotice">${t('legacyDays')}</p>`: ''}
   ${!table.length?empty(t(partial?'pendingData':'noData'),'trend'):`<div class="hScroll"><table><thead><tr>${[group,'input','output','incoming','share','sum'].map(k=>'<th>'+t(k)+'</th>').join('')}</tr></thead><tbody>
    ${table.map(g=>`<tr><td>${s(heading(g))}<small>${total.total&&(!g.usageUnknown||g.usageKnown)?(100*g.total/total.total).toFixed(1)+'%':''}</small></td>
     <td data-caption="${s(t('input'))}">${tokens(g,'input')}${g.cached?'<small class="hCached">'+t('cachedInput',{n:count(g.cached)})+'</small>':''}</td><td data-caption="${s(t('output'))}">${tokens(g,'output')}</td><td data-caption="${s(t('incoming'))}">${cost(g,'metered')}</td><td data-caption="${s(t('share'))}">${money(g.share)}</td><td>${cost(g)}</td></tr>`).join('')}
   </tbody></table></div>`}${total.estimated?'<p class="hNotice">'+t('estimatedCost')+'</p>':''}`
 }
 let expanded=null
 async function breakdown(reset=true,saved=false){
  if(reset){rateDays=7;group='model'}
  const body=dialog(t('breakdown'),busy(),'hWide')
  try{
   const result=await call('usage',{days:rateDays})
   if(!body.isConnected)return
   body.innerHTML=bills(result.rows,result)
   expanded=result
   return body
  }catch(e){
   return retry(body,saved?Error(t('ratesSaved')+' '+e.message):e,()=>breakdown(false,saved))
  }
 }
 function plan(p={}){
  return `<fieldset class="hPlan"><div class="hFields">
   <label>${t('label')}<input name="label" maxlength="48" required autocomplete="off" value="${s(p.label)}"></label>
   <label>${t('monthly')}<input name="fee" required type="number" min=".01" max="9999999" step=".01" value="${s(p.fee)}"></label>
   ${DateTimeField.field('date','start',t('begin'),p.start||expanded.days.at(-1).slice(0,8)+'01',{required:true,zone:state.zone})}
   ${DateTimeField.field('date','end',t('end'),p.end,{zone:state.zone})}</div>
   <div class="hSplit"><b>${t('include')}</b>${sym('removePlan',t('remove'),'trash')}</div>
   <div class="hChecks">${['hermes','workbench','codex','dot','grok','knowledge'].map(k=>`<label><input name="member" type="checkbox" value="${k}" ${p.members?.includes(k)?'checked':''}>${t(k)}</label>`).join('')}</div></fieldset>`
 }
 function plans(){
  const body=dialog(t('rates'),`<form class="hEditor"><label>${t('currency')}<input name="exchange" type="number" value="${expanded.rates.exchange}" step=".0001" required min=".0001" max="10000"></label>
   <div id="hPlans">${expanded.rates.plans.map(plan).join('')}</div>
   <p class="hNotice">${t('allocate')}</p>
   <div class="hubControls">${act('newPlan',t('newPlan'),'plus')}<button class="aBtn isBlue" type="submit">${t('save')}</button></div></form>`,'hMedium','breakdown')
  const form=body.querySelector('form')
  const prices=()=>({exchange:+form.elements.exchange.value,plans:[...form.querySelectorAll('fieldset')].map(f=>({
    label:f.elements.label.value.trim(),fee:+f.elements.fee.value,start:f.elements.start.value,end:f.elements.end.value,
    members:[...f.querySelectorAll('[name=member]:checked')].map(r=>r.value)
  }))})
  const initial=JSON.stringify(prices())
  protectDraft(body.closest('dialog'),'[data-hub=close],[data-hub=breakdown]',
   ()=>!form.inert&&JSON.stringify(prices())!==initial,
   event=>event.type==='click'&&event.target.closest('[data-hub=breakdown]')?breakdown(false):close())
  form.onsubmit=async e=>{
   e.preventDefault();e.stopPropagation()
   if(form.inert)return
   form.inert=true
   try{
    await call('prices',{value:JSON.stringify(prices())})
    if($('.hCost'))updateBill()
    if(body.isConnected)await breakdown(false,true)
   }catch(err){if(body.isConnected)warn(err)}
   finally{form.inert=false}
  }
 }
 async function listTasks(reset=false,offset=0){
  if(reset)taskPage=1
  const receipt=dialog(t('tasks')+(taskDay?' · '+dayLabel(taskDay):''),`<div class="hubControls hSplit">
    ${taskDay?act('tasks',t('showJobs'),'history'):pick('filter',t('status'),['all','todo','in_progress','in_review','done','blocked','backlog','cancelled'].map(v=>[v,t(v)]),filter||'all')}
    ${dash?.people.length?pick('agent',t('memberPerspective'),[['',t('showAll')],...dash.people.map(m=>[m.id,m.name])],owner):''}</div>
    <div id="hList">${busy()}</div>`,'hMedium')
  let data
  try{data=await call('tasks',{page:taskPage,size:taskSize,agent:owner,status:filter,day:taskDay})}
  catch(e){retry(receipt.querySelector('#hList'),e,()=>listTasks(false,offset));return}
  if(!receipt.isConnected)return
  const list=receipt.querySelector('#hList')
  list.innerHTML=`${data.partial?`<small>${t('partial')}</small>`:''}<div class="hLines">${data.items.map(r=>line(r)).join('')||empty(t('noTasks'))}</div>
   ${Library.pager({page:taskPage,size:taskSize,data},true)}`
  Library.bindPages(list,(p,n)=>{taskPage=p;taskSize=n;listTasks().catch(warn)})
  receipt.scrollTop=offset
 }
 async function approval(id,back,body=dialog(t('approval'),busy(),'hMedium',back?'pending-back':'')){
  body.back=back
  try{
   const row=await call('approval',{id})
   if(!body.isConnected)return
   if(row.id&&row.id!==id)throw Error(msg('ui.target_missing'))
   const canDecide=row.status==='pending'&&row.updatedAt&&row.id===id&&(row.summary||row.items.length)&&!row.itemsMissing
   const summary=[row.kind,row.summary,personLabel(row.agent),date(row.time,true),id].filter(Boolean).join(' · ')
   body.innerHTML=`<article class="hText"><div class="hSplit"><small>${s(summary)}</small>${pill(row.status)}</div>
    <h2>${s(row.kind)}</h2>${row.itemsMissing?'<p class="hNotice">'+t('partial')+' · '+t('tasks')+'</p>':''}
    <div class="hLines">${row.items.map(r=>line(r)).join('')}</div>
    ${canDecide?'<div class="hubControls">'+act('reject',t('rejectItem'))+act('approve',t('approveItem'),'verify','','isBlue')+'</div>':row.status==='pending'?'<p class="hNotice">'+t('approvalIn')+'</p>':''}</article>`
   body.decide=async decision=>{
    const label=t(decision+'Item')
    if(!await askConfirm(label+' · '+row.kind,summary,label)||!body.isConnected)return
    body.inert=true
    try{
     const result=await api('members/approval',{id,decision,updatedAt:row.updatedAt,confirm:'1'})
     if(result.id!==id||result.status!==(decision==='approve'?'approved':'rejected'))throw Error(t('decisionUnknown'))
     if(body.isConnected)body.innerHTML='<p role="status">'+s(status(result.status))+'</p>'
     if(view==='home')refresh()
    }catch(e){retry(body,Error(t('decisionUnknown')+' '+e.message),()=>approval(id,back,body))}
    finally{body.inert=false}
   }
   return body
  }catch(e){return retry(body,e,()=>approval(id,back,body))}
 }
 async function detail(id,b,people=[],trail,reuse){
  const via=b?.closest('.hDialogBody')?.trail
  const chain=trail||{back:via?.back||b?.closest('.hDialogBody')?.back,offset:via?.offset??b?.closest('.hDialogBody')?.scrollTop,list:!!b?.closest('#hList')||!!via?.list,ids:(via?.ids||[]).slice(-16)}
  const parent=chain.ids.length?'task-back':chain.list?'tasks-back':chain.back?'pending-back':''
  const body=reuse||dialog(t('record'),busy(),'hMedium',parent)
  body.trail={...chain,ids:[...chain.ids,id]}
  body.back=chain.back
  let task
  try{
   task=await call('task',{id})
   if(!body.isConnected)return
   if(task.id!==id)throw Error(msg('ui.target_missing'))
  }catch(e){
   if(!body.isConnected)return
   return retry(body,e,()=>detail(id,b,people,chain,body))
  }
  body.dataset.task=id
  if(active()){
   const ask=document.createElement('button')
   ask.type='button';ask.className='aBtn';ask.textContent=msg('ui.guide_ask')
   ask.onclick=()=>{
    const top=body.scrollTop,query={taskPage,taskSize,taskDay,filter,owner}
    close()
    askAbout({type:'task',id},task.number||task.title,async valid=>{
     if(!valid())return
     ;({taskPage,taskSize,taskDay,filter,owner}=query)
     const target=await detail(id,null,people,chain)
     if(valid()&&target?.isConnected)target.scrollTop=top
    }).catch(error)
   }
   body.closest('dialog').querySelector('.hDialogTop h2').after(ask)
  }
  const creator=task.creator||personLabel(task.src)||(task.src?t('unlinked'):t('ownerTask'))
  const handler=task.assignee||personLabel(task.agent)||(task.agent?t('unlinked'):task.owner?t('ownerTask'):t('actorUnknown'))
  const kin=task.ancestor?'<h3>'+t('parent')+'</h3>'+line(task.ancestor):''
  const replies=task.messages.map(r=>{
   const author=r.name||personLabel(r.agent)||people.find(p=>p.id===r.agent)?.name||(r.agent?t('unlinked'):t('ownerTask'))
   const value=task.document&&r.agent===task.agent?r.body.split(/\r?\n---[ \t]*\r?\n/,1)[0]:r.body
   return `<div><small>${s(author)} · ${date(r.at,true)}</small><p class="hTaskText">${s(value)}</p></div>`
  }).join('')
  body.innerHTML=`<article class="hText"><div class="hSplit"><small>${s(task.number)} · ${date(task.at,true)}</small>${pill(task.status)}</div>
   <h2 class="hTaskText">${s(task.title)}</h2>
   ${task.src&&task.src===task.agent?`<div class="hHand hSolo"><span><small>${t('solo')}</small>${s(handler)}</span></div>`:
     `<div class="hHand"><span><small>${t('origin')}</small>${s(creator)}</span><b>${icon('next',15)}</b><span><small>${t('assigned')}</small>${s(handler)}</span></div>`}
   ${task.body&&task.body!==task.title?`<p class="hTaskText">${s(task.body)}</p>`:''}
   <div class="hSplit">${replies?'<h3>'+t('latest')+'</h3>':''}
    ${task.document&&!b?.closest('.aArticle')?act('readEdition',msg('cal.openArticle'),'book',task.document,'tint'):''}</div>
   ${replies}${kin}<div class="hChildren"></div></article>`
  const target=body.querySelector('.hChildren')
  let childrenSeq=0
  function children(data,page,size){
   if(!target.isConnected)return
   target.innerHTML=data.items===null?'<small>'+t('busyLater')+'</small>':data.items.length?`<h3>${t('children')}</h3><div class="hLines">${data.items.map(r=>line(r)).join('')}</div>${Library.pager({page,size,data},true)}`:''
   Library.bindPages(target,async(p,n)=>{
    const seq=++childrenSeq
    const live=()=>target.isConnected&&seq===childrenSeq
    try{
     const next=await call('children',{id,page:p,size:n})
     if(live()){children(next,p,n);target.scrollIntoView({block:'nearest'})}
    }catch(e){if(live())warn(e)}
   })
  }
  children({items:task.children,more:task.more},1,10)
  return body
 }

 function office(){
  return `<div class="head hHead"><h1>${t('office')}</h1><div class="hubControls">${act('return',officeFrom==='team'?'Agent':t('summary'),'prev')}</div></div>
   <div class="hOffice"><section><div id="hRoomHead" class="hSplit"><h2>${t('showAll')}</h2></div>
    <div class="hFloor"><div id="hScene">${busy()}</div></div></section><section id="hActivity">${busy()}</section></div>`
 }
 function scene(){
  const node=$('#hScene')
  if(!node||!dash)return
  PixelOffice.stop()
  const people=dash.people
  const spec=PixelOffice.layout(people.length,node.clientWidth<550)
  const {W,H,seats,cols}=spec
  const ids=people.map(p=>p.id).slice().sort()
  const stations=[{name:t('boss'),id:'boss'},...people]
  const workers=stations.map((p,index)=>({id:index?ids.indexOf(p.id):-1,busy:p.status==='busy',away:['offline','paused','unknown'].includes(p.status)}))
  const buttons=stations.map((p,i)=>{
   const line=i?p.phase==='reconnect'?msg('ui.site_pending'):status(p.status):t('portrait')
   const title=p.name+' · '+line
   return `<button class="hSeat ${i?'':'hBoss'} ${s(p.status)}" data-hub="${i?'focus':'profile'}" data-value="${s(p.id)}" aria-label="${s(title)}" title="${s(title)}"
      aria-pressed="${focus===p.id}" draggable="${!!i}">
     <span>${i?'<i></i>':icon('owner',14)}<b>${s(p.name)}</b>${i?`<small>${s(line)}</small>`:''}</span></button>`
  }).join('')
  node.style.aspectRatio=W+'/'+H
  node.innerHTML='<canvas aria-hidden="true"></canvas>'+buttons
  node.querySelectorAll('.hSeat').forEach((b,i)=>{
   const [x,y]=seats[i]
   Object.assign(b.style,{left:x/W*100+'%',top:(y+43)/H*100+'%',width:(100/cols-3)+'%',height:104/H*100+'%'})
  })
  node.ondragstart=e=>{
   const slot=e.target.closest('.hSeat')
   if(!slot||slot.classList.contains('hBoss'))return e.preventDefault()
   dragSource=slot.dataset.value;e.dataTransfer.setData('text/plain',dragSource)
  }
  node.ondragover=e=>{
   const target=e.target.closest('.hSeat')
   if(dragSource&&target&&!target.classList.contains('hBoss')){
    e.preventDefault();node.querySelectorAll('.hSeat').forEach(b=>b.classList.toggle('hDrop',b===target))
   }
  }
  node.ondragend=()=>{dragSource='';node.querySelectorAll('.hSeat').forEach(b=>b.classList.remove('hDrop'))}
  node.ondrop=e=>{
   const target=e.target.closest('.hSeat')
   if(target&&dragSource){e.preventDefault();swap(dragSource,target.dataset.value).catch(warn);dragSource=''}
  }
  PixelOffice.paintRoom(node.querySelector('canvas'),workers,spec,motion)
 }
 function feed(){
  const box=$('#hActivity')
  if(!box||!dash)return
  const m=dash.people.find(p=>p.id===focus)
  const list=dash.activity.filter(r=>!m||(viewTab==='cooperation'?r.src&&r.agent&&r.src!==r.agent&&(r.src===m.id||r.agent===m.id):r.agent===m.id))
  const head=m?`<div class="hSplit"><h2>${s(m.name)}</h2><div class="hubControls">${act('byAuthor',t(m.role==='grok'?'grokWork':'byAuthor'),'book',m.role)}${sym('clear',t('showAll'),'close')}</div></div>
    <div class="hSplit hMemberStatus">${m.phase==='reconnect'?livePill(msg('ui.site_pending'),'pending'):pill(m.status)}${m.last?`<small>${t('lastSeen')} ${date(m.last,true)}</small>`:''}${dash.people.length>1?act('swap',t('switch'),'swap'):''}</div>
    <div class="hTabs">${['mine','cooperation'].map(k=>act('activityTab',t(k),'',k,'',`aria-pressed="${viewTab===k}"`)).join('')}</div>`:
    `<div class="hSplit"><h2>${t('activity')}</h2>${sym('tasks',t('tasks'),'forward')}</div>`
  const info=dash.activityLimited?'<div class="hSplit"><small>'+t('latestSample',{n:dash.activity.length})+'</small>'+act('full-activity',t('more'),'forward',m?.id||'')+'</div>':''
  const html=head+info+`<div class="hFeed hLines">${list.map(r=>line(r)).join('')||empty(t(dash.missing.length?'pendingData':dash.people.length?'noTasks':'emptyTasks'),'team')}</div>`
  if(box.previous!==html){
   const pos=box.querySelector('.hFeed')?.scrollTop||0
   const before=box.contains(document.activeElement)&&document.activeElement.dataset
   box.innerHTML=box.previous=html
   if(box.feedKey===focus+viewTab)box.querySelector('.hFeed').scrollTop=pos
   box.feedKey=focus+viewTab
   if(before)Array.from(box.querySelectorAll('button')).find(b=>b.dataset.hub===before.hub&&b.dataset.value===before.value)?.focus({preventScroll:true})
  }
  document.querySelectorAll('.hSeat').forEach(b=>b.setAttribute('aria-pressed',String(focus===b.dataset.value)))
 }
 function roomHead(){
  const head=$('#hRoomHead'),html=`<h2>${t('seats',{n:dash.people.length})}</h2>
   <div class="hubControls">${act('motion',t(motion?'play':'stop'),motion?'play':'pause')}${sym('refresh',t('refresh'),'refresh')}</div>`
  if(head.previous!==html)head.innerHTML=head.previous=html
 }
 function officeDraw(updateCanvas){
  roomHead();feed()
  if(updateCanvas)scene()
  if(!roomResize){
   let previous=$('#hScene').clientWidth
   roomResize=new ResizeObserver(()=>{
    const node=$('#hScene')
    if(node&&(node.clientWidth<550)!==(previous<550)){previous=node.clientWidth;scene()}
   })
   roomResize.observe($('#hScene'))
  }
 }
 function layoutError(region,e){
  if(!region.isConnected)return
  const heading=region.parentElement.querySelector('.hHead')
  if(!heading)return
  heading.querySelector('.hLayoutError')?.remove()
  if(!e)return
  const message=document.createElement('small')
  message.className='hLayoutError';message.setAttribute('role','alert')
  message.textContent=e.message;heading.append(message)
 }
 async function seating(order,paused){
  if(pendingSwap||!dash)return
  const region=$('.hOffice')
  layoutError(region)
  pendingSwap=region.inert=true
  const current=seq
  try{
   const saved=await call('layout',{scope:'seats',value:JSON.stringify({seats:order,paused})})
   if(current!==seq||!dash)return
   layout=dash.layout=saved
   const rank=new Map(saved.seats.map((id,i)=>[id,i]))
   dash.people.sort((a,b)=>(rank.get(a.id)??1e6)-(rank.get(b.id)??1e6))
   motion=saved.paused;officeDraw(true)
  }catch(e){
   if(region.isConnected){pendingSwap=false;await refresh();layoutError(region,e)}
  }finally{if(region.isConnected)pendingSwap=region.inert=false}
 }
 async function swap(a,b){
  if(!dash||pendingSwap||a===b)return
  const ids=dash.people.map(m=>m.id),i=ids.indexOf(a),j=ids.indexOf(b)
  if(Math.min(i,j)<0)return
  ;[ids[i],ids[j]]=[ids[j],ids[i]]
  return seating(ids,motion)
 }
 function chooseDesk(){
  dialog(t('switch'),`<div class="hSwaps">${dash.people.filter(p=>p.id!==focus).map(p=>act('swapWith',t('seatTo',{name:p.name}),'swap',p.id)).join('')}</div>`,'hSmall')
 }
 function profile(){
  seen=[];speaker='';hasEarlier=false;profileTab='observations';cursors='';profileMissing=false
  dialog(t('portrait'),busy(),'hProfile')
  return earlier()
 }
 async function earlier(saved=false){
  const body=modal.querySelector('.hDialogBody')
  let res
  try{res=await call('perspectives',{cursors})}
  catch(e){
   if(!body.isConnected)return
   if(seen.length)warn(e)
   else retry(body,saved?Error(t('correctionSaved')+' '+e.message):e,()=>earlier(saved))
   return
  }
  if(!body.isConnected)return
  const known=new Set(seen.map(x=>x.uri))
  seen.push(...res.items.filter(x=>!known.has(x.uri)))
  hasEarlier=res.more;cursors=res.cursors;profileMissing=profileMissing||res.missing.length>0
  paintProfile()
 }
 function paintProfile(){
  const body=modal.querySelector('.hDialogBody')
  const topics=new Map(),speakers=new Set()
  for(const r of seen){
   if(r.role!=='owner')speakers.add(r.role)
   if(!topics.has(r.topic))topics.set(r.topic,[])
   topics.get(r.topic).push(r)
  }
  const tabs=['observations','views','conflict','timeline']
  let list=[]
  if(profileTab==='timeline')list=seen
  if(profileTab==='views')list=seen.filter(x=>x.role!=='owner'&&(!speaker||x.role===speaker))
  if(profileTab==='observations'){
   for(const group of topics.values())list.push(group.find(r=>r.kind==='correction')||group[0])
  }
  if(profileTab==='conflict'){
   for(const group of topics.values())if(group.some(r=>r.kind==='different'))list.push(...group)
  }
  const evidence=r=>r.kind==='correction'&&r.evidence.startsWith('viking://')?seen.find(v=>v.uri===r.evidence)?.body||'':r.evidence
  const row=r=>`<article class="hPoint"><small><b>${status(r.role)}</b> · ${s(date(r.time,true))}${r.kind==='preference'?'':' · '+status(r.kind)}</small>
    <h3>${s(r.topic)}</h3><p>${s(r.body)}</p>
    ${evidence(r)?`<div class="hEvidence">${t('reason')}　${s(evidence(r))}</div>`:''}
    ${r.kind==='correction'?'':act('correct',t('edit'),'compose',seen.indexOf(r),'hCorrect')}</article>`
  body.innerHTML=`<div class="hTabs">${tabs.map(k=>act('profile-tab',t(k),'',k,'',`aria-pressed="${k===profileTab}"`)).join('')}</div>
   ${profileTab==='views'?pick('speaker',t('memberPerspective'),[['',t('showAll')],...[...speakers].map(k=>[k,status(k)])],speaker):''}
   ${profileMissing?`<p class="hNotice">${t('partial')}</p>`:''}
   <div class="hProfileList ${profileTab==='timeline'?'hTimeline':''}">${list.map(row).join('')||empty(t('emptyProfile'),'owner')}</div>
   ${hasEarlier?act('earlier-records',t('load'),'history','','hCentered'):''}`
 }
 function resumeProfile(){
  dialog(t('portrait'),'','hProfile');paintProfile()
 }
 function correction(index){
  const original=seen[index]
  const body=dialog(t('edit'),`<form class="hEditor">
    <div><strong>${s(original.topic)}</strong><p>${s(original.body)}</p></div>
    <label>${t('newOpinion')}<textarea rows="5" maxlength="2000" required autofocus></textarea></label>
    <p class="hNotice">${t('preserve')}</p>
    <div class="hubControls">${act('resume',t('cancel'))}<button class="aBtn isBlue" type="submit">${t('save')}</button></div>
    </form>`,'hMedium','resume')
  const origin=body.closest('dialog')
  origin.onclick=null
  origin.querySelector('[data-hub=close]').dataset.hub='resume'
  protectDraft(origin,'[data-hub=resume]','textarea',resumeProfile)
  origin.addEventListener('cancel',event=>{
   if(event.defaultPrevented)return
   event.preventDefault()
   resumeProfile()
  })
  body.querySelector('form').onsubmit=async e=>{
   e.preventDefault();e.stopPropagation()
   const form=e.target
   const current=()=>origin===modal&&origin.open&&body.isConnected
   if(form.inert)return
   form.inert=true;origin.querySelector('.hAlert').hidden=true
   try{
    await call('correct',{topic:original.topic,text:form.querySelector('textarea').value,evidence:original.uri})
   }catch(err){
    if(current())warn(err)
    return
   }finally{form.inert=false}
   if(!current())return
   profileTab='timeline';seen=[];cursors='';profileMissing=false
   dialog(t('portrait'),busy(),'hProfile')
   await earlier(true)
  }
 }

 function search(){
  const body=dialog(t('search'),`<div class="hSearchInput">${icon('search',19)}<input autofocus type="search" maxlength="150" placeholder="${t('searchTip')}" autocomplete="off"><button data-hub="saved" class="aBtn" aria-pressed="false">${icon('star',16)}${t('star')}</button></div><div class="hFound"></div>`,'hSearch')
  const input=body.querySelector('input')
  const panel=body.querySelector('.hFound')
  input.oninput=()=>{
   const stars=body.querySelector('[data-hub=saved]').getAttribute('aria-pressed')==='true'
   clearTimeout(typingTimer);searchSeq++;panel.innerHTML=busy()
   typingTimer=setTimeout(()=>results(input.value.trim(),stars).catch(warn),260)
  }
  body.onkeydown=e=>{
   const options=[...panel.querySelectorAll('button')]
   if(e.isComposing||e.keyCode===229)return
   if(e.key==='Enter'&&e.target===input&&options.length){e.preventDefault();return (panel.querySelector('.hHit')||options[0]).click()}
   if(!['ArrowDown','ArrowUp'].includes(e.key)||!options.length)return
   e.preventDefault()
   const next=options.indexOf(e.target)+(e.key==='ArrowDown'?1:-1)
   if(next<0||next>=options.length)input.focus()
   else options[next].focus()
  }
  return results('',false)
 }
 async function results(q,stars,retrying=false){
  const box=modal?.querySelector('.hFound')
  if(!box)return
  const id=++searchSeq
  clearTimeout(typingTimer)
  const holder=modal.querySelector('[data-hub=saved]')
  holder.setAttribute('aria-pressed',String(stars))
  modal.querySelector('.hSearchInput input').placeholder=t(stars?'findSaved':'searchTip')
  let info={}
  const more=(type,items)=>stars&&info[type]>items.length?act('all-saved',t('allSaved',{n:info[type]}),'forward',type,'hShowAll'):''
  const group=(type,items,label,glyph)=>!items?.length?'':`<h3>${t(label)}${more(type,items)}</h3>${items.map(r=>{
   const index=searchMap.push({type,r})-1
   const name=r.name||r.title||r.number||r.id
   const persona=r.persona||'personal'
   const sameTitle=type==='chats'&&items.some(other=>other.title===name&&(other.persona||'personal')!==persona)
   const alias=type==='people'&&r.name!==r.platform?' · '+r.platform:sameTitle?' · '+t(persona==='workbench'?'workbench':'personal'):''
   const origin=type==='library'?Library.archiveSource(r,items):''
   return act('open-found',origin?origin+' · '+name:name+alias,glyph||r.target,index,'hHit')
  }).join('')}`
  if(!retrying){
   searchMap=[]
   box.innerHTML=`<div data-search-quick></div><div data-search-results>${busy()}</div>`
   box.scrollTop=0
  }
  const quick=box.querySelector('[data-search-quick]')
  const resultsBox=box.querySelector('[data-search-results]')
  if(retrying)resultsBox.innerHTML=busy()
  if(!stars&&!retrying){
   await ensureModelRoles()
   if(id!==searchSeq||!box.isConnected)return
   quick.innerHTML=group('go',workEntries().filter(it=>it.name.toLowerCase().includes(q.toLowerCase())),'quick','forward')
  }
  if(stars){
   const lists=await Promise.allSettled([api('knowledge/list',{role:'owner',shelf:'stars',query:q,size:'10'}),api('cabinet/list',{filter:'stars',query:q,size:'10'})])
   info={knowledge:lists[0].value?.items,credentials:lists[1].value?.items,missing:[],
         library:lists[0].value?.total,lock:lists[1].value?.total}
   if(lists[0].status==='rejected')info.missing.push('OpenViking')
   if(lists[1].status==='rejected')info.missing.push('OpenBao')
  }else if(q){
   try{info=await call('search',{q})}
   catch(e){
    if(id===searchSeq&&box.isConnected)resultsBox.innerHTML=`<div role="alert">${fail(e,'search-retry')}</div>`
    return
   }
  }
  if(id!==searchSeq||!box.isConnected)return
  const found=group('people',info.people,'personFound','team')+group('chats',info.chats,'conversation','chat')+
   group('sessions',info.sessions,'codex','book')+group('library',info.archives,'codexArchives','book')+group('tasks',info.tasks,'tasks','doc')+
   group('library',info.knowledge,'knowledge','book')+group('lock',info.credentials,'credentials','lock')
  resultsBox.innerHTML=(found||(!quick.childElementCount?empty(t(info.missing?.length?'pendingData':'nothing'),'search'):''))+
   (info.missing?.length?`<small>${t('partial')} · ${s(info.missing.join(' · '))}</small>`:'')
 }
 async function navigate(dest){
  if(dest!=='chat')return showPanel(dest)
  view=dest;await workspace()
 }
 async function openFound(index){
  if(!searchMap[index])return
  const {type,r}=searchMap[index]
  close()
  if(type==='go')return showPanel(r.target)
  if(type==='people')return showPanel('team:'+r.id)
  if(type==='tasks')return showPanel('task:'+r.id)
  if(type==='library'||type==='lock'){
   if(await navigate(type))return Library.locate(r)
   return
  }
  if(type==='chats'&&!active())return warn(Error(t('enableChat')))
  if(type==='sessions'&&memberRestricted())return warn(Error(msg('api.member_https')))
  if((dirty()||unsavedPage())&&!await canLeave())return
  if(floating)await closeFloat();else await choiceQueue
  if(type==='chats'){
   current=mainId=r.id;thread=null;chatMode=r.persona==='workbench'?'workbench':'hermes';archive=false
   return navigate('chat')
  }
  chatMode='codex';await navigate('chat')
  if($('#cxBoard')){
   const found=overviewData?.device?.threads.find(item=>item.id===r.id&&item.root===r.root&&!item.archived)
   if(!found)return warn(Error(msg('ui.target_missing')))
   selectedRoot=found.root;await selectConversation(found.id)
  }
 }
 async function change(b){
  const v=b.value
  switch(b.dataset.hsel){
   case 'agent':owner=v;return listTasks(true)
   case 'filter':filter=v==='all'?'':v;return listTasks(true)
   case 'days':rateDays=+v;return breakdown(false)
   case 'speaker':speaker=v;return paintProfile()
  }
 }
 async function action(k,v,b){
  switch(k){
   case 'close':return close()
   case 'refresh':return refresh()
   case 'return':return navigate(officeFrom)
   case 'office':return navigate('office')
   case 'usage':return breakdown()
   case 'breakdown':return breakdown(false)
   case 'group':group=v;modal.querySelector('.hDialogBody').innerHTML=bills(expanded.rows,expanded);return
   case 'plans':return plans()
   case 'newPlan':$('#hPlans').insertAdjacentHTML('beforeend',plan());$('#hPlans fieldset:last-child input')?.focus();return
   case 'removePlan':b.closest('fieldset').remove();return
   case 'full-activity':{
    if(await navigate('team')){
     const selector=$('[data-hsel=who]')
     if(v&&selector){selector.value=v;await activity(true)}
     $('.recentWork')?.scrollIntoView({block:'start'})
    }
    return
   }
   case 'refresh-activity':return activity()
   case 'older-batch':case 'recent-batch':{
    const pg=$('#cxLogBody').paging
    if(k==='older-batch')pg.stack.push(+v)
    else if(pg.stack.length>1)pg.stack.pop()
    pg.page=1;pg.previous='';return activity()
   }
   case 'task':return detail(v,b)
   case 'byAuthor':
    close();await navigate('library')
    if(view==='library')await Library.fromMember(v)
    return
   case 'briefing':close();return showPanel('report')
   case 'readEdition':close();return showPanel('report:'+v)
   case 'tasks':filter=v;taskDay=b.dataset.day||'';owner='';return listTasks(true)
   case 'tasks-back':return listTasks(false,modal.querySelector('.hDialogBody').trail?.offset)
   case 'task-back':{
    const {ids,list,offset,back}=modal.querySelector('.hDialogBody').trail
    return detail(ids.at(-2),null,[],{list,offset,back,ids:ids.slice(0,-2)})
   }
   case 'pending':return pending()
   case 'pending-back':return b.closest('dialog').querySelector('.hDialogBody').back()
   case 'approval':return approval(v,b.closest('.hDialogBody')?.back)
   case 'approve':case 'reject':return b.closest('.hDialogBody').decide(k)
   case 'edit':return customize()
   case 'panel':return editPanel(v)
   case 'earlier':case 'later':if(!b.form.applyPanel())return;shift(v,draft.cards[draft.cards.indexOf(v)+(k==='earlier'?-1:1)]);return editPanel(v)
   case 'cancel':layoutError($('.hDash'));draft=null;return renderHome()
   case 'reset':draft={...defaults(),seats:layout.seats,paused:layout.paused};return renderHome()
   case 'save':{
    const host=$('.hDash'),actions=$('.hHead .hubControls'),snapshot=draft
    if(!snapshot||saving)return
    layoutError(host)
    host.inert=actions.inert=saving=true
    try{
     const saved=await call('layout',{value:JSON.stringify(snapshot)})
     if(host.isConnected&&snapshot===draft){draft=null;layout=dash.layout=saved;renderHome()}
    }catch(e){layoutError(host,e)}
    finally{if(host.isConnected)host.inert=actions.inert=saving=false}
    return
   }
   case 'focus':focus=focus===v?'':v;viewTab='mine';return feed()
   case 'clear':focus='';return feed()
   case 'motion':return seating(dash.people.map(p=>p.id),!motion)
   case 'swap':return chooseDesk()
   case 'swapWith':close();return swap(focus,v)
   case 'activityTab':viewTab=v;return feed()
   case 'profile':return profile()
   case 'profile-tab':profileTab=v;return paintProfile()
   case 'correct':return correction(+v)
   case 'resume':return resumeProfile()
   case 'earlier-records':return earlier()
   case 'search':return search()
   case 'search-retry':{
    const input=modal.querySelector('.hSearchInput input')
    if(document.activeElement===b)input.focus({preventScroll:true})
    return results(input.value.trim(),false,true)
   }
   case 'saved':return results(modal.querySelector('input').value.trim(),b.getAttribute('aria-pressed')!=='true')
   case 'all-saved':{
    const q=modal.querySelector('.hSearchInput input').value.trim()
    close();await navigate(v)
    if(view===v)return Library.saved(q)
    return
   }
   case 'open-found':return openFound(+v)
  }
 }
 document.addEventListener('click',async e=>{
  const b=e.target.closest('button[data-hub]')
  if(!b||b.disabled||b.getAttribute('aria-busy')==='true')return
  e.preventDefault()
  b.setAttribute('aria-busy','true')
  try{await action(b.dataset.hub,b.dataset.value||'',b)}
  catch(e){warn(e)}
  finally{b.removeAttribute('aria-busy')}
 })
 document.addEventListener('keydown',e=>{
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&$('#desk')&&!document.querySelector('dialog[open]')){
   e.preventDefault();search().catch(warn)
  }
 })
 async function health(){
  const token=++healthSeq
  const current=()=>token===healthSeq&&$('#health')
  try{
   const r=await api('checks')
   if(!current())return null
   $('#health').innerHTML=healthItems(r)
   return $('.dashboard .health')
  }catch(e){
   if(current()){
    const host=$('#health')
    host.innerHTML=healthItems()
    for(const item of host.querySelectorAll('.state')){
     item.title=item.textContent+' · '+t('unknown')
     item.setAttribute('aria-label',item.title)
    }
    host.insertAdjacentHTML('beforeend','<small role="alert">'+s(e.message)+'</small>')
   }
   throw e
  }
 }
 async function updateBill(){
  const token=++billSeq
  try{
   const result=await call('usage',{days:7})
   if(token!==billSeq)return
   bill=result;billError=null
  }catch(e){
   if(token!==billSeq)return
   bill=null;billError=e
  }
  if($('.hCost')&&!draft){$('.hCost').innerHTML=usage();place()}
 }
 async function refresh(){
  if(pendingSwap||draft||!['office','home'].includes(view))return
  const epoch=++seq,currentView=view
  clearTimeout(timer)
  const alive=()=>epoch===seq&&currentView===view
  const loading=view==='home'?Promise.allSettled([health(),updateBill()]):null
  try{
   const data=await call('home')
   if(!alive()||draft||pendingSwap||dragSource)return
   const paused=data.layout.paused
   const updated=!dash||dash.layout.paused!==paused||JSON.stringify(dash.people)!==JSON.stringify(data.people)
   if(!dash||dash.layout.paused!==paused)motion=paused||(!dash&&motion)
   const repaint=!dash||updated||
    ['days','missing','partial','metrics','layout'].some(k=>JSON.stringify(dash[k])!==JSON.stringify(data[k]))
   dash=data;layout=data.layout
   if(currentView==='office'){
    if(focus&&!data.people.some(p=>p.id===focus))focus=''
    officeDraw(updated)
   }else{
    if(repaint)renderHome()
    showHomeError(null)
   }
  }catch(e){
   if(alive()&&!draft&&!pendingSwap){
    if(currentView==='office'){
     const box=$('#hActivity')
     box.previous='';box.innerHTML=fail(e)
     if(!dash)$('#hScene').replaceChildren()
    }else showHomeError(e)
   }
  }finally{
   await loading
   if(alive())timer=setTimeout(()=>{if(!document.hidden&&!draft&&!pendingSwap)refresh().catch(warn);else later()},16000)
  }
 }
 function later(){timer=setTimeout(()=>{if(!document.hidden&&!draft)refresh().catch(warn);else later()},12000)}
 async function mount(){
  if(view==='home')drawMembers()
  motion=matchMedia('(prefers-reduced-motion: reduce)').matches
  await refresh()
 }
 function enteringOffice(source){
  officeFrom=source==='team'?'team':'home'
 }
 function member(id){
  if(!dash?.people.some(p=>p.id===id))return null
  focus=id;viewTab='mine';feed()
  const seat=$('.hSeat[aria-pressed=true]')
  if(seat?.dataset.value!==id)return null
  seat.scrollIntoView({block:'nearest',inline:'center'})
  return innerWidth<880?$('#hActivity'):seat
 }
 async function tasks(){
  filter=taskDay=owner=''
  await listTasks(true)
  return $('#hList')
 }
 return {usageSummary,usage:breakdown,customize,dirty,pending,approval,health,enteringOffice,tasks,member,detail,activity,teamLog,dashboard,office,searchButton,officeBtn,profileBtn,limit,members,mount,refresh,leave}
})()
