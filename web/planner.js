'use strict'
window.Planner=(()=>{
 const t=(k,data)=>msg('cal.'+k,data)
 const s=v=>esc(String(v??''))
 const call=(op,args={})=>api('plans/'+op,Object.fromEntries(Object.entries(args).map(([k,v])=>[k,String(v)])))
 const cmd=(key,title,glyph='',value='',cls='',attr='')=>`<button type="button" class="aBtn ${cls}" data-plan="${key}" data-v="${s(value)}" ${attr}>${glyph?icon(glyph,16):''}${s(title)}</button>`
 const sym=(key,title,glyph,value='',attr='')=>cmd(key,'',glyph,value,'aIcon',`title="${s(title)}" aria-label="${s(title)}" ${attr}`)
 const pick=(name,label,opts,value)=>`<select name="${name}" aria-label="${s(label)}">${opts.map(([v,l])=>`<option value="${s(v)}" ${String(v)===String(value)?'selected':''}>${s(l)}</option>`).join('')}</select>`
 const label=(name,field)=>`<label>${t(name)}${field}</label>`
 const progress=()=>`<div class="hWait" role="status"><i></i>${t('loading')}</div>`
 const blank=(text,act='',glyph='schedule')=>`<div class="calEmpty">${icon(glyph,28)}<p>${s(text)}</p>${act}</div>`
 const scopes=['knowledge','memory','history','compiled','resources','settings']
 const week=[1,2,3,4,5,6,7]
 const day=v=>new Intl.DateTimeFormat(locale,{timeZone:'UTC',weekday:'short'}).format(new Date(Date.UTC(2026,0,4+Number(v))))
 const date=(v,long=false)=>v&&Number.isFinite(new Date(v).getTime())?new Intl.DateTimeFormat(locale,{timeZone:S?.zone||state.zone,year:long?'numeric':undefined,month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(v)):'—'
 const occurred=r=>Number.isFinite(Date.parse(r.instant))?r.instant:r.created*1000
 const note=id=>id==='api.backup_vectors'?t('index'):id==='api.backup_omitted'?t('omitted'):t('review')
 const human=v=>v==null?'—':v<1024?v+' B':(v<1048576?(v/1024).toFixed(1)+' KB':(v/1048576).toFixed(1)+' MB')
 const text=k=>k==='partial'?msg('lib.partial'):Object.hasOwn(languagePacks[locale].messages,'cal.'+k)?t(k):t('unknown')
 const failed=k=>['unconfirmed','blocked','failed','detached'].includes(k)
 const status=k=>`<span class="calStatus ${failed(k)?'red':['busy','working','assigned','queued','sending'].includes(k)?'active':['done','sent','completed','scheduled'].includes(k)?'ok':''}">${text(k)}</span>`
 const running=r=>r.busy||r.requested||['assigned','working','queued'].includes(r.latest?.state)
 const stateOf=r=>running(r)?'busy':r.terminal?'terminal':r.state==='paused'?'paused':'scheduled'
 const category=r=>r.target.edition?'edition':r.target.kind
 const person=id=>S.people.find(p=>p.id===id)?.name||t(S.membersFailed||!S.membersLoaded?'unknown':'off')
 const author=r=>person(r.target.agent)
 const channel=()=>typeof platforms!=='undefined'&&platforms[S.channel]||S.channel
 const destination=r=>r.detached?t('changedChannel'):r.notify&&r.notify===S.notify?t('sendChannel',{channel:channel()}):t('quiet')
 const hasCopy=r=>r.kind==='backup'&&r.state==='done'&&r.bytes&&r.copyAvailable!==false
 const recordKind=r=>r.kind==='backup'?'backup':r.edition||r.document?'edition':r.edition===null?'unknown':'agent'
 const jobName=r=>r.target.kind==='compile'?msg('lib.'+r.target.source):r.name
 function kindName(r){
  if(r.target.kind==='compile')return 'OpenViking · '+t('compile')
  if(r.target.kind==='native')return msg(r.persona==='workbench'?'ui.role_workbench':'ui.personal')+' · '+t('native')
  return r.target.kind==='agent'?author(r)+' · '+t(category(r)):t(category(r))
 }
 const recordName=r=>r.name||t('manual')
 const sign=k=>`<i class="calSign ${k}">${icon(({backup:'archive',native:'schedule',agent:'team',edition:'doc',compile:'book'})[k],20)}</i>`
 const clock=v=>String(v).padStart(2,'0')
 const one=(v,z)=>Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:z,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(new Date(v)).map(x=>[x.type,x.value]))
 let S=null,modal=null,opener=null,refreshTimer=0,receiptTimer=0
 function timing(job){
  const a=job?.schedule||{}
  if(a.kind==='once'){
   const d=one(a.run_at,job.zone||S?.zone||state.zone)
   return {repeat:'once',time:d.hour+':'+d.minute,date:d.year+'-'+d.month+'-'+d.day}
  }
  const [,m,h,dom,dow]=/^(\d+) (\d+) (\*|\d+) \* (\*|[0-7](?:,[0-7])*)$/.exec(a.expr||'')||[]
  if(m!=null&&(dom==='*'||dow==='*')){
   const time=clock(h)+':'+clock(m)
   if(dow!=='*')return {repeat:'weekly',time,week:dow.split(',').map(n=>+n||7)}
   if(dom!=='*')return {repeat:'monthly',time,month:+dom}
   return {repeat:'daily',time}
  }
  if(a.kind==='cron'&&a.expr?.trim().split(/\s+/).length===5&&!job.target?.edition)
   return {repeat:'cron',time:'08:00',expression:a.expr}
  return {repeat:'daily',time:'08:00',custom:!!job}
 }
 function frequency(job){
  if(job?.target?.kind==='compile')return t(job.target.frequency==='weekly'?'weekly':'daily')
  const a=timing(job)
  if(a.repeat==='cron')return 'Cron · '+a.expression+(job.zone&&job.zone!==(S?.zone||state.zone)?' · '+job.zone:'')
  if(a.custom)return job.schedule?.minutes?t('interval',{n:job.schedule.minutes}):job.display||t('custom')
  if(a.repeat==='once')return date(job.schedule.run_at)
  const period=a.repeat==='weekly'?a.week.map(day).join(locale==='en'?', ':'、'):a.repeat==='monthly'?t('monthlyOn',{n:a.month}):t('daily')
  return period+' '+a.time+(job.zone&&job.zone!==(S?.zone||state.zone)?' · '+job.zone:'')
 }
 function close(){
  clearTimeout(receiptTimer)
  if(modal){const el=modal;modal=null;el.close();el.remove()}
  if(opener?.isConnected)opener.focus({preventScroll:true})
  opener=null
 }
 function leave(){clearTimeout(refreshTimer);close();S=null}
 function popup(title,body,cls=''){
  const previous=opener||document.activeElement
  close();opener=previous
  const el=modal=document.createElement('dialog')
  el.className='hDialog calDialog '+cls
  el.setAttribute('aria-label',title)
  el.innerHTML=`<div class="hDialogTop"><h2>${s(title)}</h2>${sym('close',t('close'),'close')}</div><div class="hDialogBody">${body}</div><p class="hAlert" role="alert" hidden></p>`
  el.onclose=()=>{if(el===modal)close()}
  el.onclick=clicked
  document.body.append(el);el.showModal()
  return el
 }
 function warn(e){
  const el=modal?.querySelector('.hAlert')||$('#planner .calError')
  if(el){el.textContent=e.message;el.hidden=false}
  else if(S)error(e)
 }
 function page(){
  const backup=view==='backups'
  return `<section id="planner" class="${backup?'calBackups':''}">
   <div class="calHead"><${backup?'h2':'h1'}>${backup?msg('move.exports'):t('title')}</${backup?'h2':'h1'}>
   <div class="calControls">${backup?cmd('timed',t('timed'),'schedule')+cmd('manual',t('startBackup'),'archive','','isBlue'):cmd('new',t('new'),'plus','','isBlue','disabled')}</div></div>
   ${backup?Migration.page():''}
   <div class="calNotice" hidden></div>
   <div class="calTools">${backup?`<p>${t('privacy')}</p>`:`<div class="calTabs">${['plans','past'].map(k=>cmd('tab',t(k),'',k)).join('')}</div><div class="calFilter">${pick('filter',t('filter'),['all','scheduled','busy','paused','terminal'].map(k=>[k,t(k)]),'all')}</div><div class="calKind" hidden>${pick('kindFilter',t('type'),[['',t('hAndA')],['agent',t('agentRuns')],['backup',t('backupRuns')]],'')}</div>`}${sym('refresh',t('refresh'),'refresh')}</div>
   <p class="hAlert calError" role="alert" hidden></p><div class="calList">${progress()}</div></section>`
 }
 function row(job){
  const id=job.id,k=stateOf(job),last=job.latest?.state||({ok:'done',error:'failed',failed:'failed'})[job.status]
  const native=job.target.kind==='compile'
  const attr=k==='busy'||job.unconfirmed||(!native&&!S.ready)?'disabled':''
  const controls=job.terminal?'':(job.needsReview?'':sym(k==='paused'?'resume':'pause',t(k==='paused'?'resume':'pause'),k==='paused'?'play':'pause',id,attr))+(native?'':sym('edit',t('edit'),'compose',id,attr))
  return `<div class="calGrid calRow" role="listitem">
   <button type="button" class="calName" data-plan="about" data-v="${s(id)}">${sign(category(job))}<span><b>${s(jobName(job))}</b><small>${s(kindName(job))}</small></span></button>
   <div class="calWhen"><span>${s(frequency(job))}</span><small>${s(k==='paused'||job.terminal?'':t('next')+' · '+date(job.next))}</small></div>
   <div>${status(job.needsReview?'unconfirmed':k)}${job.unconfirmed||job.pendingEdit?status('unconfirmed'):''}${job.target.detached?`<small>${s(t('changedChannel'))}</small>`:''}${native&&job.busy?`<small>${s(t(job.state))}</small>`:''}<small>${last?(job.terminal?date(job.last):t('previous')+' · '+text(last)):job.last?date(job.last):t('never')}</small></div>
   <div class="calControls">${controls}${cmd('about',t('details'),'',id,'',`aria-label="${s(t('about')+' · '+jobName(job))}"`)}</div></div>`
 }
 function rec(r){
  const title=recordName(r),isBackup=r.kind==='backup'
  return `<div class="calGrid calRow" role="listitem">
   <button type="button" class="calName" data-plan="record" data-v="${s(r.id)}">${sign(isBackup?'backup':recordKind(r)==='edition'?'edition':'agent')}<span><b>${s(title)}</b><small>${isBackup?(r.copyAvailable===false?t('copyGone'):human(r.bytes)):t(recordKind(r))}</small></span></button>
   <div class="calWhen">${s(date(occurred(r),true))}</div>
   <div>${status(r.state)}${r.delivery?`<small>${s(text(r.delivery))}</small>`:''}${r.detail?`<small class="calAttention" title="${s(msg(r.detail))}">${s(note(r.detail))}</small>`:''}</div>
   <div class="calControls">${hasCopy(r)?cmd('get',t('get'),'download',r.id):''}${cmd('record',t('details'),'',r.id,'',`aria-label="${s(t('runDetails')+' · '+title)}"`)}</div></div>`
 }
 function changeTab(){
  const past=S.tab==='past'
  for(const b of document.querySelectorAll('[data-plan=tab]'))b.setAttribute('aria-pressed',String(b.dataset.v===S.tab))
  const filter=$('#planner .calFilter')
  if(filter){filter.hidden=past;$('#planner .calKind').hidden=!past}
  const note=$('#planner .calNotice')
  note.hidden=true
  if(S.backup)return
  $('#planner [data-plan=new]').disabled=!S.loaded||!S.ready
  if(!S.loaded)return
  if(!S.ready||S.contact||S.limited||S.membersFailed){
   note.hidden=false
   note.innerHTML=!S.ready&&!S.unavailable?.includes('Hermes')?`<p>${t(active()?'offline':'inactive')}</p>${cmd('settings',msg('ui.settings'),'settings')}`:S.contact?`<p>${t('wx',{n:S.contact})}</p>`:''
   if(S.limited)note.insertAdjacentHTML('beforeend',`<p>${s(t('sourceUnavailable',{source:(S.unavailable||[]).join(' · ')}))}</p>`)
   if(S.membersFailed)note.insertAdjacentHTML('beforeend',`<p>${s(t('membersFailed'))}</p>`)
   if(S.limited||S.membersFailed)note.insertAdjacentHTML('beforeend',cmd('refresh',t('retry'),'refresh'))
  }
 }
 function render(){
  if(!S)return
  changeTab()
  const {tab,filter,items,jobs,num,size,more,total}=S
  const past=tab==='past'
  const rows=past?items:jobs
  const fields=['name',past?'when':'time',past?'result':'status','actions']
  const table=`<div class="calTable" role="list" aria-label="${t(tab)}">
   <div aria-hidden="true" class="calGrid calTitles">${fields.map(k=>`<span>${t(k)}</span>`).join('')}</div>
   ${rows.map(past?rec:row).join('')}</div>`
  const nav=Library.pager({page:num,size,data:{items:rows,total,more}},true)
  const content=(rows.length?table:blank(t(!past&&S.limited?'unknown':past?(S.backup?'noBackup':'noPast'):filter!=='all'?'noFilter':'none'),'',past?'history':'schedule'))+nav
  const el=$('#planner .calList')
  if(S.content!==content||!el?.children.length){
   S.content=content;el.innerHTML=content
   Library.bindPages(el,async (p,n)=>{
    const ctx=S
    S.num=p;S.size=n
    await refresh()
    if(ctx===S)$('#planner .calTools').scrollIntoView({block:'nearest'})
   })
  }
 }
 function loadMembers(ctx){
  if(ctx.memberRequest)return ctx.memberRequest
  ctx.memberRequest=call('targets').then(result=>{
   ctx.people=distinguish(result.members)
   ctx.unavailableMembers=result.unavailable
   ctx.membersFailed=false
   ctx.membersLoaded=true
  }).catch(()=>{
   ctx.people=[]
   ctx.membersFailed=true
   ctx.membersLoaded=false
  }).finally(()=>{ctx.memberRequest=null})
  return ctx.memberRequest
 }
 async function refresh(quiet=false){
  const ctx=S,version=++S.version
  const current=()=>S===ctx&&ctx.version===version
  const host=$('#planner .calList')
  clearTimeout(refreshTimer)
  if(!quiet){host.innerHTML=progress();ctx.content='';$('#planner .calError').hidden=true}
  const b=$('#planner .calTools [data-plan=refresh]')
  b.disabled=true
  try{
   if(S.tab==='past'){
    const result=await call('receipts',{size:S.size,page:S.num,kind:S.backup?'backup':S.kindFilter})
    if(!current())return
    S.zone=result.zone||S.zone||state.zone
    S.items=result.items;S.more=result.more;S.total=result.total;S.num=result.page
   }else{
    const data=await call('list',{page:S.num,size:S.size,filter:S.filter})
    if(!current())return
    S.jobs=data.jobs;S.num=data.page;S.more=data.more;S.total=data.total
    S.ready=data.ready;S.limited=!!data.limited;S.unavailable=data.unavailable;S.channel=data.channel;S.notify=data.notify
    S.zone=data.zone||state.zone;S.contact=data.contact;S.loaded=true
    if(S.jobs.some(j=>j.target.kind==='agent')){
     loadMembers(ctx).then(()=>{if(current())render()})
    }else{
     S.membersFailed=false;S.membersLoaded=false;S.people=[]
    }
   }
   $('#planner .calError').hidden=true;render()
  }catch(e){
   if(current()&&!quiet){
    if(ctx.tab==='plans'){
     ctx.loaded=false;ctx.ready=false
     changeTab()
    }
    host.innerHTML=blank(e.message,cmd('refresh',t('retry'),'refresh'),'refresh');ctx.content=''
   }
   else if(current())warn(e)
  }finally{
   if(current()){
    b.disabled=false
    const rapid=S.tab==='past'?S.items.some(r=>['assigned','working','queued'].includes(r.state)||['waiting','sending','contact'].includes(r.delivery)):S.jobs.some(running)
    const later=()=>{if(S!==ctx)return;if(!document.hidden&&!modal&&!$('dialog[open]')&&!host.contains(document.activeElement))refresh(true);else refreshTimer=setTimeout(later,5000)}
    refreshTimer=setTimeout(later,rapid?4200:45000)
   }
  }
 }

 const field=(name,value)=>`<div><dt>${t(name)}</dt><dd>${s(value)}</dd></div>`
 const foot=html=>`<div class="calFoot">${html}</div>`
 const links=r=>`${r?.issue?cmd('task',t('openTask'),'forward',r.issue):''}${r?.document?cmd('read',t('openArticle'),'doc',r.document):''}`
 const info=k=>k?`<p class="calNote">${s(msg(k))}</p>`:''
 function inventory(data){
  if(!data?.scopes)return ''
  const items=[field('backupTitle',data.scopes.filter(k=>scopes.includes(k)).map(k=>t(k)).join(' · '))]
  if(data.phase)items.push(field('stage',data.phase==='exporting'?t('exporting',{n:data.stored}):text(data.phase)))
  if(data.packages)items.push(field('packageCount',data.rebuild?t('rebuildCount',{n:data.rebuild,total:data.packages}):t('packed',{n:data.packages})))
  if(data.resourceFiles!=null)items.push(field('resourceFiles',data.resourceFiles))
  if(data.sessions!=null)items.push(field('codexArchives',data.sessions))
  if(data.omitted)items.push(field('skipped',data.omitted))
  return items.join('')
 }
 function recordBody(r){
  const get=hasCopy(r)?sym('discard',t('discard'),'trash',r.id)+cmd('get',t('get'),'download',r.id,'isBlue'):''
  return `<div class="calBlurb" aria-live="polite"><h3>${s(recordName(r))}</h3>${status(r.state)}</div>
   <dl>${field('when',date(occurred(r),true))}${field('type',t(recordKind(r)))}
   ${r.kind==='agent'?field('dest',r.delivery?text(r.delivery):t(['assigned','queued','working','in_review','blocked'].includes(r.state)?'pending':r.state==='done'?'quiet':'noDelivery')):''}
   ${r.modelIssue?field('reportModel',(S.people.find(p=>p.id===r.modelAgent)?.name||r.modelAgent)+' · '+r.selectedModel):''}
   ${inventory(r.inventory)}${r.bytes?field('file',human(r.bytes)+(r.copyAvailable===false?' · '+t('copyGone'):''))+field('hash',r.checksum):''}</dl>
   ${info(r.detail)}${foot((r.contributor&&r.modelIssue!==r.issue?cmd('task',t('contribution'),'forward',r.modelIssue):'')+links(r)+get)}`
 }
 function record(r){
  if(!r)return
  S.linked=r
  const el=popup(t('runDetails'),recordBody(r))
  el.dataset.receipt=r.id
  const object={type:'schedule',id:'receipt:'+r.id}
  if(active()){
   const link=document.createElement('button')
   link.type='button';link.className='aBtn';link.textContent=msg('ui.guide_ask')
   link.onclick=()=>{close();askAbout(object,recordName(r),valid=>locate(object.id,valid)).catch(error)}
   el.querySelector('.hDialogTop h2').after(link)
  }
  const pending=()=>['queued','working','assigned','in_review','blocked'].includes(r.state)||['waiting','sending','contact'].includes(r.delivery)
  const report=()=>{
   const phase=failed(r.state)||failed(r.delivery)?'failed':pending()?'waiting':
    r.state==='cancelled'?'cancelled':(!r.delivery||r.delivery==='sent')&&['done','completed'].includes(r.state)?'completed':'opened'
   if(phase!=='opened')workFeedback(object,phase)
  }
  const schedule=()=>{if(el===modal&&pending())receiptTimer=setTimeout(update,r.kind==='backup'?1400:['blocked','in_review'].includes(r.state)?18000:4400)}
  const update=async()=>{
   if(el!==modal)return
   if(document.hidden)return schedule()
   try{
    const data=await call('receipts',{receipt:r.id})
    if(el!==modal)return
    if(data.items[0]?.id!==r.id){
     el.querySelector('.hDialogBody').innerHTML=blank(t('missingReceipt'),cmd('nativeReceipt',t('retry'),'refresh',r.id))
     return
    }
    el.querySelector('.hAlert').hidden=true
    const next=data.items[0]
    if(JSON.stringify(r)!==JSON.stringify(next)){
     const button=el.contains(document.activeElement)&&document.activeElement.dataset.plan
     Object.assign(r,next);report()
     el.querySelector('.hDialogBody').innerHTML=recordBody(r)
     if(button)el.querySelector('[data-plan="'+button+'"]')?.focus({preventScroll:true})
     render()
    }
    schedule()
   }catch(error){
    if(el!==modal)return
    warn(error)
    if(!el.querySelector('[data-plan=nativeReceipt]'))el.querySelector('.hAlert').insertAdjacentHTML('beforeend',cmd('nativeReceipt',t('retry'),'refresh',r.id))
    schedule()
   }
  }
  report();schedule()
  return el
 }
 function about(j){
  const disabled=!S.ready||running(j)?'disabled':''
  const route=j.target
  const pause=j.state==='paused'?'resume':'pause'
  const el=popup(t('about'),`<div class="calBlurb"><h3>${s(j.name)}</h3>${status(j.needsReview?'unconfirmed':stateOf(j))}</div>
    <dl>${field('type',kindName(j))}${field('time',frequency(j))}
    ${j.terminal||j.state==='paused'?'':field('next',date(j.next,true))}${field('last',j.last?date(j.last,true):t('never'))}
    ${route.kind==='agent'?field('dest',destination(route)):''}
    ${route.partners?.length?field('member',route.partners.map(id=>person(id)).join(' · ')):''}
    ${Object.entries(route.models||{}).map(([id,model])=>field('reportModel',(person(id))+' · '+model)).join('')}
    ${route.scopes?field('backupTitle',route.scopes.map(k=>t(k)).join(' · ')):''}
    ${j.prompt?field('content',j.prompt):''}
    ${j.latest?field('outcome',text(j.latest.state)):''}</dl>
    <div class="calActions">${cmd('log',t('nativeLog'),'history',j.id)}${links(j.latest)}</div>
    ${j.needsReview?info('cal.reviewLegacy'):j.unconfirmed||j.pendingEdit?info('api.plan_unconfirmed'):''}
    ${foot(sym('remove',t('remove'),'trash',j.id,disabled)+(!j.terminal&&!j.unconfirmed?cmd('edit',t('edit'),'compose',j.id,'',disabled)+(j.needsReview?'':cmd(pause,t(pause),pause==='pause'?'pause':'play',j.id,'',disabled)+(pause==='pause'&&!j.pendingEdit?cmd('trigger',t('trigger'),'play',j.id,'isBlue',disabled):'')):''))}`)
  el.plan=j
 }
 async function logs(j,cursor=''){
  if(!cursor)popup(t('nativeLog'),`<h3>${s(j.name)}</h3><div class="calNative">${progress()}</div>`)
  const el=modal.querySelector('.calNative')
  let result
  try{result=await call('history',{id:j.id,cursor})}
  catch(e){
   if(el.isConnected&&!cursor)el.innerHTML=blank(e.message,cmd('log',t('retry'),'refresh',j.id))
   else if(el.isConnected)warn(e)
   return
  }
  if(!el.isConnected)return
  if(!cursor)el.replaceChildren()
  el.querySelector('[data-plan=log]')?.remove()
  if(!result.items.length&&!cursor)el.innerHTML=blank(t('noPast'),'','history')
  for(const r of result.items){
   const result=r.receipt?cmd('nativeReceipt',t('details'),'',r.receipt):
       j.target.kind==='native'&&r.status==='completed'?cmd('answer',t('runOutput'),'',j.id,'',`aria-expanded="false" data-execution="${s(r.id)}"`):''
   el.insertAdjacentHTML('beforeend',`<div class="calLogRow"><span>${s(date(r.scheduled_instant||r.claimed_at,true))}</span>${status(({success:'done',running:'busy',error:'failed'})[r.status]||r.status)}${result}</div>`)
  }
  if(result.more)el.insertAdjacentHTML('beforeend',cmd('log',t('moreRun'),'history',j.id,'',`data-before="${s(result.items.at(-1).claimed_at)}"`))
 }
 function verify(op,j){
  const hint=op==='remove'?'removeHint':j.schedule.kind==='once'?'triggerOnce':'triggerHint'
  const el=popup(t(op),`<h3>${s(j.name)}</h3><p>${t(hint)}</p>${op==='trigger'&&j.target.kind==='agent'?`<p>${s(destination(j.target))}</p>`:''}${foot(cmd('close',t('cancel'))+cmd('commit',t(op),'',j.id,op==='remove'?'calDanger':'isBlue',`data-op="${op}"`))}`,'hSmall')
  el.plan=j
  if(op==='trigger')el.request=requestId()
 }
 function checkbox(field,value,name,on=false){
  return `<label class="calCheck"><input type="checkbox" name="${field}" value="${s(value)}" ${on?'checked':''}>${s(name)}</label>`
 }
 const scopeFields=selected=>`<fieldset><legend>${t('backupTitle')}</legend><div class="calChecks">
  <button type="button" class="link" data-all>${msg('move.all')}</button>
  ${scopes.map(k=>checkbox('scopes',k,t(k),selected?selected.includes(k):k!=='settings')).join('')}</div></fieldset><small>${t('privacy')}</small>`
 function timeFields(j){
  const a=timing(j)
  const zone=j?.zone||S.zone||state.zone
  return `<div class="calDuo">${label('repeat',pick('repeat',t('repeat'),['once','daily','weekly','monthly','cron'].map(k=>[k,t(k)]),a.repeat))}
   <div data-clock>${DateTimeField.field('time','time',t('clock'),a.time,{required:true})}</div></div>
   <div data-repeat="once">${DateTimeField.field('date','date',t('date'),a.date,{required:true,zone})}</div>
   <div data-repeat="cron">${label('cronExpression',`<input type="text" class="calCron" name="expression" spellcheck="false" autocomplete="off" maxlength="128" placeholder="0 9 * * 1-5" value="${s(a.expression)}" required aria-describedby="cron-example cron-zone">`)}
   <small id="cron-example">${t('cronExample')}</small><small id="cron-zone">${s(t('cronZone',{zone}))}</small></div>
   <fieldset data-repeat="weekly"><legend>${t('week')}</legend><div class="calWeek">${week.map(n=>checkbox('week',n,day(n),a.week?.includes(n)??(n<=5))).join('')}</div></fieldset>
   <div data-repeat="monthly">${label('month',pick('month',t('month'),Array.from({length:31},(_,i)=>[i+1,t('monthlyOn',{n:i+1})]),a.month||1))}<small id="monthTip">${t('skip')}</small></div>
   ${a.custom?`<p class="calNote">${s(frequency(j))} · ${t('customTime')}</p>`:''}`
 }
 function distinguish(members){
  return members.map(m=>members.some(n=>n.id!==m.id&&n.name===m.name)?{...m,name:[m.name,m.role,m.id.slice(-6)].filter(Boolean).join(' · ')}:m)
 }
 function editor(j,kind,manual=false){
  const native=kind==='native',target=j?.target||{}
  let token=requestId(),submitted='',people=S.people
  const template=target.edition?'edition':kind
  const ctx=S
  function eligible(member,partner=false){
   if(!member)return false
   const binding=target.bindings?.[member.id]
   if(binding&&binding!==member.binding)return false
   if(member.available!==false)return true
   const retained=partner?target.partners?.includes(member.id):target.agent===member.id
   return retained&&(!member.binding||binding===member.binding)
  }
  function memberFields(current){
   if(!S.membersLoaded&&!S.membersFailed)return progress()
   if(S.membersFailed)return `<p class="calNote">${s(t('membersFailed'))}</p>${cmd('members',t('retry'),'refresh','','','data-members')}`
   const caption=m=>m.name+(m.available===false?' · '+t('memberOffline'):'')
   const owners=people.filter(m=>eligible(m)).map(m=>[m.id,caption(m)])
   const partners=people.filter(m=>eligible(m,true)).map(m=>({...m,name:caption(m)}))
   const missing=(current.partners||[]).filter(id=>!partners.some(p=>p.id===id)).map(id=>({name:t('off'),id}))
   const unavailable=current.agent&&!owners.some(m=>m[0]===current.agent)
   if(unavailable)owners.unshift([current.agent,t('off')])
   const choices=people.filter(m=>eligible(m)||eligible(m,true)).map(m=>{
    const savedModel=target.models?.[m.id]
    return m.available===false&&savedModel?{...m,models:[savedModel]}:m
   })
   return `${owners.length?label('owner',pick('agent',t('owner'),owners,current.agent)):`<p class="calNote">${S.unavailableMembers?msg('api.plan_member'):t('noMember')}</p>`}
     ${unavailable||missing.length||!owners.length?cmd('members',t('retry'),'refresh','','','data-members'):''}
     ${[...partners,...missing].some(m=>m.id!==current.agent)?`<fieldset><legend>${t('member')}</legend><div class="calChecks">${[...partners,...missing].map(r=>checkbox('partners',r.id,r.name,current.partners?.includes(r.id))).join('')}</div></fieldset>`:''}
     ${choices.filter(m=>m.models?.length).map(m=>{
      const title=m.name+' · '+t('reportModel')
      return `<label hidden data-model-for="${s(m.id)}">${s(title)}${pick('reportModel',title,[['',t('memberDefault')],...m.models.map(v=>[v,v])],current.models?.[m.id])}</label>`
     }).join('')}
     ${Object.entries(current.models||{}).filter(([id,v])=>v&&choices.some(m=>m.id===id&&!m.models?.includes(v))).map(([id,v])=>
       `<label data-stale-for="${s(id)}"><input type="checkbox" required> ${s(v)} · ${s(t('modelRemoved'))}</label>`).join('')}`
  }
  const title=t(manual?'startBackup':j?'edit':'new')
  const el=popup(title,`<form class="calForm" autocomplete="off">
   ${j?.needsReview?info('cal.reviewLegacy'):''}
   ${native?`<h3>${s(j.name)}</h3><small>${t('nativeTime')}</small>`:manual?'':`
    ${!j?`<div class="calTypes">${['agent','edition','backup'].map(k=>`<label><input type="radio" name="kind" value="${k}" ${template===k?'checked':''}><span>${icon(k==='agent'?'team':k==='edition'?'doc':'archive',17)}${t(k==='edition'?'research':k)}</span></label>`).join('')}</div>`:''}
    ${label('name',`<input type="text" name="name" maxlength="80" value="${s(j?.name||(kind==='backup'?t('scheduledBackup'):''))}" required>`)}
    <section data-type="agent">
     <div data-research class="calEdition" hidden><small>${t('publishTip')}</small></div>
     <div data-people>${memberFields(target)}</div>
     ${label('content',`<textarea name="prompt" rows="3" placeholder="${s(t('hint'))}" maxlength="13500" required>${s(j?.prompt)}</textarea>`)}
    </section>`}
    ${native?'':`<section data-type="backup">${scopeFields(target.scopes)}</section>`}
    ${manual?'':timeFields(j)}
    ${native&&j.zone&&j.zone!==S.zone?`<small>${s(t('fixedZone',{zone:j.zone}))}</small>`:''}
    ${!native&&!manual?`<div data-type="agent">${target.detached?`<small>${s(t('changedChannel'))}</small>`:''}
     ${S.notify?label('dest',pick('notify',t('dest'),[['',t('quiet')],[S.notify,t('sendChannel',{channel:channel()})]],target.notify)):`<small>${t('noChannel')}</small>`}
     <small data-delivery hidden></small></div>`:''}
    ${foot(cmd('close',t('cancel'))+`<button type="submit" class="aBtn isBlue">${t(manual?'startBackup':j?'save':'make')}</button>`)}
   </form>`)
  const form=el.querySelector('form')
  const research=()=> (form.elements.namedItem('kind')?.value||template)==='edition'
  const type=()=>research()?'agent':form.elements.namedItem('kind')?.value||kind
  const selected=k=>form.elements.namedItem(k)?.value||''
  const zone=S.zone||state.zone
  let autoName=!j
  const clearError=()=>{el.querySelector('.hAlert').hidden=true}
  form.oninput=e=>{
   if(e.target.name==='name')autoName=false
   clearError()
  }
  function sync(){
   clearError()
   const backup=type()==='backup'
   const cadence=form.elements.namedItem('repeat')
   if(cadence){
    const cron=cadence.querySelector('option[value=cron]')
    cron.disabled=cron.hidden=research()
    if(research()&&cadence.value==='cron')cadence.value='daily'
    form.querySelector('[data-clock]').hidden=cadence.value==='cron'
   }
   const intro=form.querySelector('[data-research]')
   if(intro){
    intro.hidden=!research()
    intro.querySelector('small').textContent=t(selected('repeat')==='daily'?'publishTip':'publishPeriodic')
   }
   const delivery=form.querySelector('[data-delivery]')
   if(delivery){
    delivery.hidden=!selected('notify')
    delivery.textContent=t(research()?'digestDelivery':'fullDelivery')
   }
   if(autoName&&form.elements.namedItem('name'))form.elements.namedItem('name').value=backup?t('scheduledBackup'):research()?t('edition'):''
   for(const a of form.querySelectorAll('[data-type]'))a.hidden=a.dataset.type!==type()
   for(const a of form.querySelectorAll('[data-repeat]'))a.hidden=a.dataset.repeat!==selected('repeat')
   for(const p of form.querySelectorAll('[name=partners]'))p.closest('label').hidden=p.value===selected('agent')
   const attending=new Set([selected('agent'),...Array.from(form.querySelectorAll('[name=partners]:checked'),p=>p.value)])
   for(const row of form.querySelectorAll('[data-model-for],[data-stale-for]')){
    row.hidden=!research()||!attending.has(row.dataset.modelFor||row.dataset.staleFor)
   }
   for(const e of form.querySelectorAll('input,textarea,select'))e.disabled=!!e.closest('[hidden]')
   const tip=form.querySelector('#monthTip')
   if(tip)tip.hidden=Number(selected('month'))<29
   const member=id=>people.find(m=>m.id===id)
   const unavailable=!eligible(member(selected('agent')))||Array.from(form.querySelectorAll('[name=partners]:checked:not(:disabled)'))
    .some(c=>!eligible(member(c.value),true))
   form.querySelector('[type=submit]').disabled=!native&&!backup&&(S.membersFailed||unavailable)
  }
  const all=form.querySelector('[data-all]')
  if(all)all.onclick=()=>{for(const field of form.querySelectorAll('[name=scopes]'))field.checked=true}
  async function updateMembers(){
   await loadMembers(ctx)
   if(el!==modal||ctx!==S)return
   const keepDraft=memberDraft()!==savedMembers
   if(selected('agent'))memberSelections={agent:selected('agent'),
    partners:Array.from(form.querySelectorAll('[name=partners]:checked'),p=>p.value),
    models:{...memberSelections.models,...Object.fromEntries(Array.from(form.querySelectorAll('[data-model-for]'),
     p=>[p.dataset.modelFor,p.querySelector('select').value]))}}
   people=S.people
   form.querySelector('[data-people]').innerHTML=memberFields(memberSelections)
   sync()
   if(!keepDraft)savedMembers=memberDraft()
   render()
  }
  form.onchange=sync;sync()
  const memberDraft=()=>JSON.stringify(Object.fromEntries(Object.entries(formPayload())
   .filter(([key])=>['agent','partners','models'].includes(key))))
  const otherDraft=()=>JSON.stringify(Object.fromEntries(Object.entries(formPayload())
   .filter(([key])=>!['agent','partners','models'].includes(key))))
  let savedMembers=memberDraft(),memberSelections=target
  const savedFields=otherDraft()
  protectDraft(el,'[data-plan=close]',()=>savedMembers!==memberDraft()||savedFields!==otherDraft(),close)
  if(!native&&!manual&&(!S.membersLoaded||S.memberRequest))updateMembers()
  el.onclick=async e=>{
   const b=e.target.closest('[data-members]')
   if(!b)return clicked(e)
   b.disabled=true
   try{await updateMembers()}
   finally{b.disabled=false}
  }
  function formPayload(){
   const fields=new FormData(form)
   const args=Object.fromEntries(fields)
   delete args.reportModel
   if(research()){
    args.edition='1'
    const choices=Array.from(form.querySelectorAll('[data-model-for] select:enabled'))
     .filter(e=>e.value).map(e=>[e.closest('label').dataset.modelFor,e.value])
    if(choices.length)args.models=JSON.stringify(Object.fromEntries(choices))
   }
   for(const k of ['week','scopes','partners'])args[k]=fields.getAll(k).join(',')
   return manual?{scopes:args.scopes}:{...args,id:j?.id||'',op:j?'edit':'create',lang:locale,kind:type(),zone,revision:j?.revision||''}
  }
  form.onsubmit=async e=>{
   e.preventDefault()
   const b=form.querySelector('button[type=submit]')
   if(el.dataset.submitted||b.disabled)return
   const payload=formPayload()
   const intent=JSON.stringify(payload)
   el.dataset.submitted='true';b.disabled=true
   form.inert=true
   try{
    if(submitted&&submitted!==intent){
     const previous=await call('resolve',{request:token})
     if(el!==modal)return
     if(previous.saved)throw Error(msg('api.plan_changed'))
     token=requestId()
    }
    submitted=intent
    await call(manual?'backup':'update',{...payload,request:token})
    if(modal!==el)return
    close()
    S.num=1;S.filter='all';if(!manual)S.tab='plans'
    const filter=$('#planner select[name=filter]')
    if(filter)filter.value='all'
    await refresh()
   }catch(err){
    if(el!==modal)return
    warn(err)
    if(err.code==='api.plan_cron'){
     form.inert=false
     form.elements.namedItem('expression')?.focus()
    }
    if(['api.plan_member','api.models_changed'].includes(err.code)&&!form.querySelector('[data-members]'))
     form.querySelector('[data-people]')?.insertAdjacentHTML('beforeend',cmd('members',t('retry'),'refresh','','','data-members'))
   }
   finally{delete el.dataset.submitted;form.inert=false;b.disabled=false}
  }
  form.querySelector('input[name=name]')?.focus()
 }

 function download(r){
  const el=popup(t('get'),`<form><h3>${s(recordName(r))} · ${human(r.bytes)}</h3>
   <small>${t('downloadTip')}</small>
   ${label('password',`<input type="password" autocomplete="current-password" name="password" required>`)}
   <div class="calReceive" hidden><span role="status"></span><progress max="100" aria-label="${t('receiving')}"></progress></div>
   ${foot(cmd('close',t('cancel'))+`<button class="aBtn isBlue" type="submit">${icon('download',16)}${t('get')}</button>`)}</form>`,'hSmall')
  const form=el.querySelector('form')
  form.onsubmit=async e=>{
   e.preventDefault()
   const button=form.querySelector('button[type=submit]')
   if(button.disabled)return
   button.disabled=true
   const password=form.elements.namedItem('password'),abort=new AbortController()
   const info=form.querySelector('.calReceive'),bar=info.querySelector('progress'),caption=info.querySelector('span')
   const alert=el.querySelector('.hAlert')
   form.insertBefore(alert,form.querySelector('.calFoot'))
   alert.hidden=true
   password.disabled=true
   bar.removeAttribute('value')
   caption.textContent=t('waitingFile')
   info.hidden=false
   const stop=()=>abort.abort()
   el.addEventListener('close',stop,{once:true})
   try{
    const req=fetch('/api/plans/download',{method:'POST',signal:abort.signal,headers:{'Accept-Language':locale,'X-Cogniva':'1','Content-Type':'application/json'},body:JSON.stringify({id:r.id,password:password.value})})
    password.value=''
    const res=await req
    if(el!==modal)return
    if(res.status===401){close();login();return}
    if(!res.ok||res.headers.get('Content-Type')!=='application/zip'){
     const data=await res.json().catch(()=>({}))
     throw Error(data.error||msg('api.backup_missing'))
    }
    // Report actual bytes delivered after the server has verified the file.
    // Use the browser's blob store, without buffering a second copy in JS.
    let loaded=0,pct=-1
    const measured=res.body&&typeof TransformStream==='function'?new Response(res.body.pipeThrough(
     new TransformStream({transform(chunk,controller){
      loaded+=chunk.byteLength
      const next=Math.min(100,Math.floor(loaded*100/r.bytes))
      if(next!==pct){
       pct=next
       bar.value=pct
       caption.textContent=t('receiving')+' · '+pct+'%  ('+human(loaded)+' / '+human(r.bytes)+')'
      }
      controller.enqueue(chunk)
     }}),{signal:abort.signal}),{headers:{'Content-Type':'application/zip'}}):res
    const file=await measured.blob()
    if(file.size!==r.bytes)throw Error(msg('api.backup_corrupt'))
    if(modal!==el)return
    const a=document.createElement('a')
    a.download='Cogniva-'+r.id+'.zip'
    a.href=URL.createObjectURL(file)
    a.click();setTimeout(()=>URL.revokeObjectURL(a.href),60000)
    close()
   }catch(e){
    if(el===modal&&!abort.signal.aborted){
     warn(e instanceof TypeError||e.name==='NetworkError'?Error(t('receiveFail')):e)
     password.disabled=false
     password.focus()
    }
   }finally{
    el.removeEventListener('close',stop)
    info.hidden=true
    button.disabled=false
    password.disabled=false
   }
  }
  form.elements.namedItem('password').focus()
 }
 async function go(next){
  return showPanel(next)
 }
 async function nativeAction(op,j){
  const {source}=j.target,ctx=S
  if(op==='openOutput'||op==='openCompile'){
   close()
   await go('library')
   if(view==='library')return op==='openOutput'?Library.output(source):Library.jobs()
   return
  }
  if(op==='pause'||op==='resume'){
   if(op==='resume'&&!await askConfirm(jobName(j),msg('lib.compileConsent'),t('resume')))return
   if(ctx!==S)return
   await api('knowledge/compile',{job:source,auto:op==='pause'?'0':'1'})
   if(ctx===S){close();await refresh(true)}
   return
  }
  if(op!=='about')return
  const pause=j.state==='paused'?'resume':'pause'
  const el=popup(t('about'),`<div class="calBlurb"><h3>${s(jobName(j))}</h3>${status(stateOf(j))}</div>
   <dl>${field('type',kindName(j))}${field('time',frequency(j))}${j.next?field('next',date(j.next,true)):''}</dl>
   <h4>${s(t('latestRuns'))}</h4><div class="calNative">${progress()}</div>
   ${foot(cmd(pause,t(pause),pause==='pause'?'pause':'play',j.id)+cmd('openCompile',msg('lib.compile'),'sliders',j.id)+cmd('openOutput',t('results'),'doc',j.id,'isBlue'))}`)
  let data
  try{data=(await api('knowledge/jobs',{})).jobs[source]}
  catch(e){
   if(el===modal)el.querySelector('.calNative').innerHTML=blank(e.message,cmd('about',t('retry'),'refresh',j.id))
   return
  }
  if(el!==modal)return
  el.querySelector('.calNative').innerHTML=(data?.runs||[]).slice(0,8).map(r=>{
   const count=Object.values(r.counts||{}).reduce((a,b)=>a+Number(b),0)
   const state=({pending:'queued',running:'busy',cancelling:'busy',canceled:'cancelled',error:'failed'})[r.status]||r.status
   return `<div><span>${s(date(r.time*1000,true))}</span>${state==='completed'?`<small>${s(msg('lib.outputs',{n:count}))}</small>`:''}${status(state)}</div>`
  }).join('')||blank(t('noPast'),'','history')
 }
 async function action(b){
  const {plan:op,v}=b.dataset
  const ctx=S
  const r=modal?.dataset.receipt===v&&ctx.linked?.id===v?ctx.linked:ctx.items.find(a=>a.id===v)
  const dialog=b.closest('dialog')
  const j=dialog?.plan?.id===v?dialog.plan:ctx.jobs.find(a=>a.id===v)
  if(j?.target?.kind==='compile')return nativeAction(op,j)
  switch(op){
   case 'close':return close()
   case 'refresh':return refresh()
   case 'settings':return go('settings')
   case 'new':return editor(null,'agent')
   case 'manual':return editor(null,'backup',true)
   case 'timed':
    await go('schedule')
    if(S?.ready&&view==='schedule')editor(null,'backup')
    return
   case 'edit':{
    const el=modal
    const info=await call('context')
    if(ctx!==S||el!==modal)return
    if(j.target.notify&&info.notify!==j.target.notify)throw Error(msg('api.plan_channel'))
    S.zone=info.zone;S.channel=info.channel;S.notify=info.notify
    render()
    return editor(j,j.target.kind)
   }
   case 'about':return about(j)
   case 'record':return record(r)
   case 'log':return logs(j,b.dataset.before)
   case 'nativeReceipt':{
    const el=modal
    const data=await call('receipts',{receipt:v})
    if(!el||modal!==el)return
    if(!data.items.length)throw Error(t('cleared'))
    S.linked=data.items[0]
    return record(S.linked)
   }
   case 'answer':{
    const row=b.closest('.calLogRow')
    const existing=row.querySelector('.calReply')
    if(existing){
     existing.remove()
     b.setAttribute('aria-expanded','false');b.textContent=t('runOutput')
     return
    }
    const data=await call('answer',{id:v,execution:b.dataset.execution})
    if(!row.isConnected)return
    const output=document.createElement('div')
    output.className='calReply'
    output.textContent=data.answer||t('noOutput')
    row.append(output);b.setAttribute('aria-expanded','true');b.textContent=t('hideOutput')
    return
   }
   case 'task':close();return Portal.detail(v,b,ctx.people)
   case 'read':close();return showPanel('report:'+v)
   case 'get':return download(r)
   case 'discard':{
    if(!hasCopy(r)||!await askConfirm(t('discard'),recordName(r)+' · '+date(occurred(r),true)+'\n'+t('discardHint'),msg('ui.delete')))return
    if(ctx!==S||dialog!==modal)return
    await call('discard',{id:v,checksum:r.checksum})
    if(ctx===S){
     r.copyAvailable=false
     if(dialog===modal)close()
     await refresh(true)
    }
    return
   }
   case 'trigger':case 'remove':return verify(op,j)
   case 'commit':case 'pause':case 'resume':
    await call('update',{op:b.dataset.op||op,id:v,revision:j?.revision||'',request:dialog?.request||''})
    if(S!==ctx)return
    if(b.closest('dialog')===modal)close()
    return refresh(true)
   case 'tab':
    if(S.tab===v)return
    S.tab=v;S.num=1;changeTab()
    return refresh()
  }
 }
 async function clicked(e){
  const el=e.target.closest('button[data-plan]')
  if(!el||el.disabled||!S||el.getAttribute('aria-busy'))return
  const ctx=S
  e.preventDefault()
  el.setAttribute('aria-busy','true')
  try{await action(el)}
  catch(err){if(ctx===S)warn(err)}
  finally{el.removeAttribute('aria-busy')}
 }
 async function mount(){
  const backup=view==='backups'
  S={tab:backup?'past':'plans',ready:false,backup,loaded:false,filter:'all',kindFilter:'',jobs:[],items:[],people:[],num:1,size:10,version:0}
  const host=$('#planner')
  if(backup)Migration.mount()
  host.onclick=clicked
  host.onchange=e=>{
   const {name,value}=e.target
   if(name==='filter'||name==='kindFilter')S[name]=value
   else return
   S.num=1
   refresh()
  }
  changeTab()
  await refresh()
 }
 function openReport(){
  if(view==='schedule'&&S?.ready&&!modal?.open)editor(null,'edition')
 }
 async function locate(id,valid){
  const ctx=S
  if(id.startsWith('receipt:')){
   const receipt=id.slice(8)
   if(!receipt)return
   const data=await call('receipts',{receipt})
   if(!valid()||ctx!==S||data.items[0]?.id!==receipt)return
   return record(data.items[0])
  }
  while(valid()&&S===ctx&&ctx.loaded){
   const row=[...document.querySelectorAll('#planner [data-plan=about]')].find(el=>el.dataset.v===id)
   if(row)return row
   if(!ctx.more||ctx.num*ctx.size>=ctx.total)return
   const next=++ctx.num
   ctx.loaded=false
   await refresh()
   if(ctx.num!==next)return
  }
 }
 function bookmark(){
  if(!S)return
  const {tab,filter,kindFilter,num,size}=S
  return async()=>{
   Object.assign(S,{tab,filter,kindFilter,num,size})
   for(const field of document.querySelectorAll('#planner select'))if(field.name in S)field.value=S[field.name]
   changeTab();await refresh()
  }
 }
 return {bookmark,locate,mount,page,leave,openReport}
})()
