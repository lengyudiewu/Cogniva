'use strict'
// The library and cabinet share navigation, dialogs and pagination. Their content never
// crosses storage boundaries. Only the user can quote a selection in a message. There is no automatic document or credential context.
window.Library=(()=>{
 Object.assign(paths,{
   book:'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14',
   plus:'M12 4v16M4 12h16',minus:'M4 12h16',list:'M8 6h13M8 12h13M8 18h13M3 6h.2M3 12h.2M3 18h.2',
   star:'m12 2 3 6.5 7 .9-5.1 5 .9 7.1-5.8-3.3-6.3 3.3 1.2-7.1-5.1-5 7.1-.9z',
   net:'M15 5a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM8 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0Zm14 0a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM10.4 7.6 6.5 15M13.6 7.6l4 7.4M8 18h8',
   doc:'M6 3h8l5 5v13H5V3Zm7 0v6h6M8 13h8m-8 4h6',
   maximize:'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5',
   key:'M14 13a6 6 0 1 0-3-3l-8 8v3h4v-3h3v-3h2l2-2ZM17 6h.1',
   trash:'M4 6h16M9 3h6M6 6l1 15h10l1-15M10 10v7m4-7v7',
   download:'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5', copy:'M8 8h12v13H8zM4 16V3h12',
   prev:'M15 5 8 12l7 7',next:'M9 5l7 7-7 7',forward:'M7 17 17 7M7 7h10v10',
   verify:'m4 12 5 5L20 6',refresh:'M20 10a8 8 0 1 0 0 5m0-11v6h-6'
 })
 const t=(key,props)=>msg('lib.'+key,props)
 const known=key=>key==='expires'?t('expiryOrder'):Object.hasOwn(languagePacks[locale].messages,'lib.'+key)?t(key):key
 const safe=v=>esc(String(v??''))
 const button=(act,txt,glyph='',cls='',value='',extra='')=>`<button type="button" class="aBtn ${cls}" data-lib="${act}" data-val="${safe(value)}" ${extra}>${glyph?icon(glyph,16):''}${safe(txt)}</button>`
 const symbol=(a,key,ic,v='',cls='')=>button(a,'',ic,'aIcon '+cls,v,`aria-label="${safe(t(key))}" title="${safe(t(key))}"`)
 const pick=(k,items,current,label=k)=>`<select data-pick="${k}" aria-label="${safe(t(label))}">${items.map(i=>{const [v,s]=Array.isArray(i)?i:[i,known(i)];return `<option value="${safe(v)}" ${v===current?'selected':''}>${safe(s)}</option>`}).join('')}</select>`
 function filePickerMarkup({accept='',multiple=false}={}){
  return `<div class="aFilePicker" data-file-picker>
   <input type="file" hidden accept="${safe(accept)}" ${multiple?'multiple':''}>
   <button type="button" class="aFileDrop" data-file-browse>${icon('download',19)}<span>${t('dropFiles')}</span></button>
   <ul data-file-list aria-live="polite" hidden></ul>
   <p class="aFileIssue" role="alert" hidden></p>
  </div>`
 }
 function mountFilePicker(node,{validate,onChange}={}){
  const input=node.querySelector('input'),browse=node.querySelector('[data-file-browse]')
  const choice=browse.querySelector('span'),list=node.querySelector('[data-file-list]'),alert=node.querySelector('.aFileIssue')
  const unit=bytes=>new Intl.NumberFormat(locale,{style:'unit',unit:bytes>=1048576?'megabyte':bytes>=1024?'kilobyte':'byte',maximumFractionDigits:1})
   .format(bytes/(bytes>=1048576?1048576:bytes>=1024?1024:1))
  let files=[],caption=t('fileSelected')
  function render(){
   choice.textContent=files.length&&!input.multiple?t('replaceFile'):t('dropFiles')
   list.hidden=!files.length
   list.innerHTML=files.map((file,i)=>`<li>${icon('doc',17)}<div><strong>${safe(file.name)}</strong>
    <small>${safe(unit(file.size))} · ${safe(caption)}</small></div><button type="button" class="aBtn aIcon" data-file-remove="${i}"
    aria-label="${safe(t('removeFile',{name:file.name}))}" title="${safe(t('removeSelection'))}">${icon('close',16)}</button></li>`).join('')
  }
  function replace(next){
   files=next
   input.toggleAttribute('data-staged',!!files.length)
   caption=t('fileSelected')
   alert.hidden=true
   render()
  }
  function add(incoming){
   const next=[...incoming]
   if(!next.length||node.inert)return
   const warning=!input.multiple&&next.length!==1?t('pickSingle'):
    next.some(file=>!file.size)?t('fileSelectionError'):next.map(file=>validate?.(file)).find(Boolean)
   if(warning){alert.textContent=warning;alert.hidden=false;return}
   replace(input.multiple?[...files,...next.filter(file=>!files.some(old=>
    old.name===file.name&&old.size===file.size&&old.lastModified===file.lastModified))]:next)
   onChange?.(files)
  }
  browse.onclick=()=>input.click()
  input.onchange=()=>{const selected=[...input.files];input.value='';add(selected)}
  list.onclick=e=>{
   const remove=e.target.closest('[data-file-remove]')
   if(!remove||node.inert)return
   replace(files.filter((_,i)=>i!==Number(remove.dataset.fileRemove)))
   onChange?.(files)
   browse.focus()
  }
  node.ondragover=e=>{if(e.dataTransfer.types.includes('Files')){e.preventDefault();browse.classList.add('isDragging')}}
  node.ondragleave=e=>{if(!node.contains(e.relatedTarget))browse.classList.remove('isDragging')}
  node.ondrop=e=>{
   if(!e.dataTransfer.files.length)return
   e.preventDefault()
   browse.classList.remove('isDragging')
   add(e.dataTransfer.files)
  }
  return {files:()=>files.slice(),replace,status:text=>{caption=text;render()}}
 }
 const title=row=>row.kind==='session'?(row.title||t('session')):row.folder?known(row.title):
  row.uri?.includes('/compiled/briefing/')&&/^index$/i.test(row.title)?t('briefing'):row.title
 function archiveSource(row,items){
  if(row.kind!=='session'||row.role!=='archive')return ''
  const match=/^(.*\/sessions\/)(cx-|import__codex__)([^/]+)$/.exec(row.uri)
  if(!match)return ''
  const live=match[2]==='cx-'
  const other=match[1]+(live?'import__codex__':'cx-')+match[3]
  return items.some(r=>r.uri===other)?t(live?'liveCopy':'historyCopy'):''
 }
 const kinds=['reference','knowledge','report','experience']
 const profiles=['personal','workbench','archive']
 const learners=['hermes','codex','dot','grok']
 const roots=['all','library','notes','stars','briefing','wiki','analysis','graph','skills']
 const derived=['briefing','wiki','analysis','graph']
 const documentIcons={reference:'doc',knowledge:'trend',report:'book',experience:'book',memory:'chat',session:'archive',entity:'team',skill:'sliders'}
 const runState=value=>known(({error:'failed',canceled:'cancelled'})[value]||value)
 const renderTime=(when,full=false)=>{
  if(!when)return ''
  const date=new Date(when)
  if(isNaN(+date))return ''
  return date.toLocaleString(locale,{timeZone:state.zone||undefined,year:full?'numeric':undefined,month:'short',day:'numeric',...(full?{hour:'2-digit',minute:'2-digit',hourCycle:'h23'}:{})})
 }
 const spinner=()=>`<div class="aLoading" role="status"><i></i>${t('loading')}</div>`
 window.addEventListener('resize',()=>{
  if(!S||!host?.isConnected)return
  const narrow=innerWidth<=840
  if(narrow!==S.narrow){
   S.narrow=narrow
   S.hidden=innerWidth<1210
   S.reading=false
   if(!S.graph&&!S.loading&&!S.retryRead)draw()
   else host.classList.toggle('aMobileArticle',narrow&&!S.graph)
  }else revealFilter()
 })
 let S,host,listEpoch=0,readEpoch=0,noticeTimer,pollTimer,graph=null,modal=null
 const send=(name,payload={})=>api((S.lock?'cabinet/':'knowledge/')+name,Object.fromEntries(Object.entries(payload).map(([k,v])=>[k,''+v])))
 function leave(){
  clearTimeout(pollTimer);clearTimeout(noticeTimer)
  readEpoch++;listEpoch++
  graph?.destroy();graph=null
  modal?.close()
  S=null;host=null
 }
 function page(){
  return '<div id="assetDesk"></div>'
 }
 async function mount(){
  host=$('#assetDesk')
  if(!host)return
  const vault=view==='lock'
  S={lock:vault,role:'owner',author:'',shelf:'all',filter:'all',kind:'',sort:'newest',query:'',folder:'',trail:[],
     page:1,size:20,hidden:innerWidth<1210,narrow:innerWidth<=840,graph:false,focus:'',selected:null,reading:false,detail:null,trailDoc:[],treeExpanded:new Map()}
  host.onclick=click
  host.onchange=change
  host.onsubmit=e=>{e.preventDefault();e.stopPropagation(); const form=e.target
   if(form.id==='aSearch'){S.query=form.query.value.trim();refresh(true)}

  }
  host.oninput=e=>{if(e.target.name==='query'&&!e.target.value&&S.query){S.query='';refresh(true)}}
  await refresh()
 }
 function notice(text){
  if(!host)return
  const box=host.querySelector('.aNotice')
  if(!box)return
  clearTimeout(noticeTimer)
  box.textContent=text;box.hidden=false
  noticeTimer=setTimeout(()=>box.hidden=true,3200)
 }
 function blank(heading,description='',cta='',ic='book'){
  return `<div class="aEmpty"><i>${icon(ic,25)}</i><strong>${safe(heading)}</strong>${description?`<p>${safe(description)}</p>`:''}${cta}</div>`
 }
 function dialog(name,html,style=''){
  modal?.close()
  const el=document.createElement('dialog')
  modal=el;el.className='aModal '+style
  el.setAttribute('aria-labelledby','aHeading')
  el.innerHTML=`<header><h2 id="aHeading">${safe(name)}</h2>${symbol('dismiss','close','close')}</header><div class="aModalBody">${html}</div><div class="aError" role="alert" hidden></div>`
  el.querySelector('[data-lib=dismiss]').onclick=()=>el.close()
  el.addEventListener('close',()=>{if(modal===el){modal=null;clearTimeout(pollTimer)}el.replaceChildren();el.remove()},{once:true})
  document.body.append(el)
  el.showModal()
  return el
 }
 function problem(el,e){
  if(!el?.isConnected)return
  const b=el.querySelector('.aError')
  if(!b)return error(e)
  b.textContent=e?.message||t('error');b.hidden=false
 }
 async function run(el,b,callback){
  if(b?.disabled)return
  const err=el?.querySelector('.aError')
  if(err)err.hidden=true
  if(b){b.disabled=true;b.setAttribute('aria-busy','true')}
  try{await callback()}catch(e){problem(el,e)}
  finally{if(b&&b.isConnected){b.disabled=false;b.removeAttribute('aria-busy')}}
 }
 function formDialog(name,fields,onSave,style='',save='save',protectChanges=true){
  const box=dialog(name,`<form autocomplete="off">${fields}<footer>${button('cancel',t('cancel'))}<button class="aBtn isBlue" type="submit">${t(save)}</button></footer></form>`,style)
  const form=box.querySelector('form')
  if(protectChanges)protectDraft(box,'[data-lib=cancel],[data-lib=dismiss]',()=>!form.hasAttribute('data-saved')&&dirtyForms([form]))
  box.querySelector('[data-lib=cancel]').onclick=()=>box.close()
  form.onsubmit=e=>{
   e.preventDefault()
   const data=Object.fromEntries(new FormData(e.target))
   run(box,e.submitter||box.querySelector('[type=submit]'),async()=>{await onSave(data,box);box.close()})
  }
  return box
 }
 function shelfLabel(k,role=S.role){return t(k==='memory'&&role==='owner'?'ownerMemory':k==='library'?'libraryOnly':k)}
 function roleLabel(role){
  const assistant=state.assistant
  const name=role==='personal'?assistant?.profile?.name:role==='workbench'?assistant?.workName:''
  const label=t(role)
  return name&&name!==label?`${label} · ${name}`:label
 }
 function sideGroup(keys,role){
  return keys.map(k=>{
   const v=role+':'+k
   const selected=S.lock?S.filter===k:S.shelf===k&&S.role===role
   const glyph=S.lock?secretIcon(k):({all:'library',library:'folder',notes:'team',stars:'star',sessions:'archive',peers:'team',briefing:'doc',wiki:'book',analysis:'trend',notebook:'book',memory:'chat',skills:'sliders',graph:'net'}[k])
   return button('shelf',S.lock?vLabel(k):shelfLabel(k,role),glyph,'treeItem '+(selected?'aSelected':''),v,`aria-pressed="${selected}"`)
  }).join('')
 }
 function treeBranch(key,label,entries,selected=false,section=false,provider=''){
  const open=S.treeExpanded.get(key)??selected
  return `<details class="${section?'aTreeSection':'aTreeMember'}" data-branch="${key}" ${open?'open':''}>
   <summary>${icon('expand',14)}<span>${safe(label)}</span>${provider?`<small>${safe(provider)}</small>`:''}</summary>${entries}</details>`
 }
 function side(){
  if(S.hidden||S.graph)return ''
  let inner
  if(S.lock){
   inner=sideGroup(['all','stars'],'owner')+`<h3>${t('category')}</h3>`+sideGroup(Object.keys(S.data?.types||{}),'owner')+`<div class="aBottom">${sideGroup(['trash'],'owner')}</div>`
  }else{
   const tasks=learners.map(role=>treeBranch(role,t(role),sideGroup(['notebook','memory','peers','skills','sessions'],role),S.role===role)).join('')
   const chats=profiles.map(role=>treeBranch(role,roleLabel(role).replace(/ · Hermes$/,''),sideGroup(
    role==='archive'?['sessions','memory','peers']:['memory','peers','skills','sessions'],role),
    role===S.role,false,role==='archive'?'':'Hermes')).join('')
   inner=sideGroup(['all','stars','library','memory','notes','skills'],'owner')+Portal.profileBtn()+
    treeBranch('compiled',t('compiled'),sideGroup(derived,'owner'),derived.includes(S.shelf),true)+
    treeBranch('taskSpaces',t('taskSpaces'),tasks,learners.includes(S.role),true)+
    treeBranch('chatSpaces',t('chatSpaces'),chats,profiles.includes(S.role),true)
  }
  return `<div class="aFolders" aria-label="${t('category')}">${inner}</div>`
 }
 function top(){
  const skill=S.shelf==='skills'&&S.role==='owner'&&!S.graph
  const actions=S.lock?button('add',t('add'),'plus','isBlue','',S.data?'':'disabled'):button('import',t('capture'),'archive')+button('compile',t('compile'),'sliders')+(skill?button('register',t('register'),'plus','isBlue'):button('add',t('new'),'plus','isBlue'))
  return `<header class="aTop"><h1>${t(S.lock?'lock':'library')}</h1><div class="aTools">${actions}</div></header>
   <div class="aNotice" role="status" hidden></div><div class="aError" role="alert" hidden></div>`
 }
 function bar(){
  const key=S.hidden?'show':'toggle'
  const search=S.lock?'searchSecret':S.shelf==='stars'?'searchSaved':S.shelf==='sessions'?'searchSessions':'search'
  const query=!S.graph
  const viewButtons=S.lock?'':`<div class="aViews" aria-label="${t('views')}">${['entries','network'].map((key,i)=>button('view',t(key),i?'net':'list',S.graph===!!i?'aSelected':'',key,`aria-pressed="${S.graph===!!i}"`)).join('')}</div>`
  const style=S.lock?['newest','oldest','name','expires']:['newest','oldest','name']
  const caption=S.lock?vLabel(S.filter):shelfLabel(S.shelf)
  const compact=S.graph?'':symbol('folders',key,'collapse')
  return `<div class="aBar">${compact}<b class="aCaption">${S.graph?t('graph'):safe(caption)}</b>
   ${S.lock&&S.filter==='trash'?symbol('retention','retention','settings'):''}
   ${query?`<form id="aSearch" role="search">${icon('search',16)}<input type="search" name="query" value="${safe(S.query)}" placeholder="${t(search)}" aria-label="${t(search)}" maxlength="600" autocomplete="off"></form>`:''}
   <div class="aTools">${S.graph||S.query||S.shelf==='stars'?'':pick('sort',style,S.sort,'sort')}${viewButtons}</div></div>`
 }
 function revealFilter(){
  const tabs=host.querySelector('.aLineFilters .aTabs')
  if(tabs&&tabs.scrollWidth>tabs.clientWidth)
   tabs.querySelector('.aSelected')?.scrollIntoView({block:'nearest',inline:'nearest',container:'nearest'})
 }
 function tabs(){
  if(S.graph||S.lock)return ''
  if(S.shelf==='stars')return ''
  if(!['all','notes','library'].includes(S.shelf)){
   return `<div class="aTrail">${S.role!=='owner'?safe(t(learners.includes(S.role)?'taskSpaces':'chatSpaces'))+' / '+safe(roleLabel(S.role))+' / ':''}${button('folder',shelfLabel(S.shelf),'','',-1)}${S.trail.map((r,i)=>icon('next',13)+button('folder',title(r),'','',i)).join('')}</div>`
  }
  const choices=[['',t('authors')],...['owner','hermes','codex','dot','grok'].map(k=>[k,known(k)])]
  return `<div class="aLineFilters"><div class="aTabs">${['',...kinds].map(k=>button('kind',t(k||'all'),'',S.kind===k?'aSelected':'',k,`aria-pressed="${S.kind===k}"`)).join('')}</div>${pick('author',choices,S.author)}</div>`
 }
 function pager({size,page:p,data:{total,more,items}},compact=false){
  const max=total==null?Math.min(100000,p+(more?1:0)):Math.min(100000,Math.max(1,Math.ceil(total/size)))
  if(p===1&&(!items.length||(!more&&items.length<=10)))return ''
  const pages=[1,p-2,p-1,p,p+1,p+2,max].filter((v,i,a)=>v>0&&v<=max&&a.indexOf(v)===i).sort((a,b)=>a-b)
  const numbers=pages.map((v,i)=>(i&&pages[i-1]+1<v?' … ':'')+button('page',''+v,'',p===v?'aSelected':'',v,p===v?'aria-current="page"':'')).join('')
  const step=(dir,n,disabled)=>symbol('page',dir,dir,n,'step'+(disabled?' inactive':''))
  return `<footer class="aPager"><small>${items.length?t('range',{start:(p-1)*size+1,end:(p-1)*size+items.length}):''} ${total!=null?t('total',{n:total}):''}</small>
    ${pick('size',[10,20,50,100].map(n=>[n,t('size',{n})]),size,'rowsPerPage')}
    ${p===1&&!more?'':`<div class="aPages">${step('prev',p-1,p===1)}${numbers}${step('next',p+1,!more||p>=max)}</div>
    <form class="aJump"><input name="number" aria-label="${t('jump')}" type="number" min="1" max="${total==null?100000:max}" required value="${p}"><button class="aBtn">${t('jump')}</button></form>`}</footer>`
 }
 // All list views share the same controls. A service that returns only a
 // continuation flag never gets a made-up total or last-page shortcut.
 function bindPages(root,update){
  const bar=root.querySelector('.aPager')
  if(!bar)return
  const size=bar.querySelector('[data-pick=size]')
  bar.querySelectorAll('.inactive').forEach(b=>b.disabled=true)
  bar.onclick=e=>{
   const target=e.target.closest('[data-lib=page]')
   if(!target)return
   e.stopPropagation()
   if(!target.disabled&&!target.hasAttribute('aria-current'))update(+target.dataset.val,+size.value)
  }
  bar.onchange=e=>{
   if(e.target!==size)return
   e.stopPropagation();update(1,+size.value)
  }
  bar.onsubmit=e=>{
   e.preventDefault();e.stopPropagation()
   const input=e.target.elements.namedItem('number')
   if(input?.checkValidity()&&Number.isInteger(+input.value))update(+input.value,+size.value)
  }
 }
 function draw(){
  if(!host)return
  const previous=host.querySelector('.aArticle')
  if(previous&&S.detail)S.articleTop=previous.scrollTop
  const list=host.querySelector('.aRows')
  if(list&&S.data&&!S.narrow)S.listTop=list.scrollTop
  const previousFolders=host.querySelector('.aFolders')
  if(previousFolders?.clientHeight)S.folderTop=previousFolders.scrollTop
  const previousShelf=previousFolders?.querySelector('[aria-pressed=true]')?.dataset.val
  for(const branch of previousFolders?.querySelectorAll('[data-branch]')||[])S.treeExpanded.set(branch.dataset.branch,branch.open)
  host.className=(S.hidden||S.graph?'noFolders ':'')+(S.reading?'aReading ':'')+(S.narrow&&S.detail&&!S.graph?'aMobileArticle ':'')+(S.lock?'isVault ':'')+(S.graph?'isGraph':'')
  const hint=S.data?.partial&&S.data.items.length?'partialSearch':S.data?.direct?'otherHit':''
  host.innerHTML=top()+(hint&&!S.graph?`<div class="aHint" role="status">${t(hint)}</div>`:'')+`<div class="aWorkspace">${side()}<div class="aCenter">${bar()}${tabs()}<div class="aContent"></div>${S.data&&!S.graph?pager(S):''}</div></div>`
  revealFilter()
  const folders=host.querySelector('.aFolders')
  if(folders){
   folders.scrollTop=S.folderTop||0
   const selected=folders.querySelector('[aria-pressed=true]')
   if(selected&&selected.dataset.val!==previousShelf){
    for(let parent=selected.parentElement;parent&&parent!==folders;parent=parent.parentElement){
     if(parent.matches('details'))parent.open=true
    }
    const top=folders.getBoundingClientRect().top+folders.clientTop
    const rect=selected.getBoundingClientRect()
    const label=selected.closest('details')?.querySelector('summary')?.getBoundingClientRect()
    const start=label&&rect.bottom-label.top<=folders.clientHeight?label.top:rect.top
    // Scroll only the directory. Include the identity heading when it fits with the selected item.
    if(start<top)folders.scrollTop+=start-top
    else if(rect.bottom>top+folders.clientHeight)folders.scrollTop+=rect.bottom-top-folders.clientHeight
   }
  }
  bindPages(host,(p,n)=>{S.page=p;S.size=n;refresh()})
  if(S.graph)return renderMap()
  const area=host.querySelector('.aContent')
  if(!S.data){area.innerHTML=spinner();return}
  if(!S.data.items.length){
   const first=S.page===1&&!S.query&&(S.lock?S.filter==='all':S.shelf==='all'&&!S.kind&&!S.author)
   area.innerHTML=first?blank(t(S.lock?'noVault':'noKnowledge'),t(S.lock?'noVaultDetail':'noKnowledgeDetail'),button('add',t(S.lock?'add':'new'),'plus','isBlue'),S.lock?'lock':'book'):blank(t(S.data.partial?'partialSearch':S.query?'noResults':'noRecords'),'',S.query||S.author||S.kind||S.page>1?button('reset',t('reset'),'refresh'):derived.includes(S.shelf)?button('compile',t('compile'),'sliders'):'')
   return
  }
  area.innerHTML=`<div class="aRows"></div><article class="aArticle"></article>`
  rows()
  detail()
  if(S.articleTop)host.querySelector('.aArticle').scrollTop=S.articleTop
  if(S.listTop)host.querySelector('.aRows').scrollTop=S.listTop
 }
 function rows(){
  const list=host.querySelector('.aRows')
  if(!list)return
  const rect=list.scrollTop
  list.innerHTML=S.data.items.map((r,i)=>{
   const label=S.lock?r.name:title(r)
   const glyph=S.lock?secretIcon(r.kind):r.folder?'folder':documentIcons[r.kind]||'doc'
   const meta=S.lock?[vLabel(r.kind),r.deletePending?t('unconfirmed'):expiry(r)||renderTime(r.updated)]:[r.folder?'':archiveSource(r,S.data.items)||t(r.kind),r.role==='owner'?known(r.author):t(r.role),renderTime(r.time)]
   return `<button data-lib="row" data-val="${i}" title="${safe(label)}" class="aRow ${S.selected===i?'aCurrent':''}" aria-pressed="${S.selected===i}">
     <i class="aMark mark-${safe(glyph)}">${icon(glyph,18)}</i><span><b>${safe(label)}</b><small>${safe(meta.filter(Boolean).join(' · '))}</small></span>
     ${r.folder?icon('next',15):(r.starred||r.favorite)?`<i class="aStar">${icon('star',14)}</i>`:''}</button>`
  }).join('')
  list.scrollTop=rect
 }
 async function refresh(reset=false,want='',direct=null){
  const epoch=++listEpoch
  readEpoch++
  if(reset)S.page=1
  S.articleTop=S.listTop=0
  S.selected=null;S.detail=null;S.loading=false;S.retryRead=null;S.data=null;S.reading=false;S.trailDoc=[]
  graph?.destroy();graph=null
  draw()
  if(S.graph)return
  if(direct?.matchLine){
   S.data={items:[direct],total:1,more:false};draw()
   return select(0)
  }
  try{
   const {page,size,query,filter,sort,role,shelf,kind,folder,author}=S
   const data=await send('list',{page,size,query,filter,sort,role,shelf,kind,folder,author})
   if(epoch!==listEpoch)return
   if(direct&&!direct.folder&&!data.items.some(x=>(x.id||x.uri)===want&&(!direct.role||direct.role===x.role))){
    // A search hit may be a compiled output or an older entry outside the list window.
    // Its content and access are rechecked with the ordinary read endpoint.
    S.data={...data,items:[direct],total:1,more:false,direct:true};draw();return select(0)
   }
   S.data=data
   if(S.graph)return
   draw()
   const i=want?data.items.findIndex(x=>(x.id||x.uri)===want):data.items.findIndex(x=>!x.folder)
   if(i>=0&&(want||!S.narrow))await select(i,direct)
  }catch(e){
   if(epoch!==listEpoch)return
   host.querySelector('.aContent').innerHTML=blank(t('error'),e.message,button('retry',t('retry'),'refresh'))
  }
 }
 async function select(i,direct=null){
  const r=S.data.items[i]
  if(!r)return
  if(r.folder){
   S.trail.push(r);S.folder=r.uri;S.query=''
   return refresh(true)
  }
  S.listTop=host.querySelector('.aRows')?.scrollTop||0
  S.trailDoc=[];S.selected=i;rows()
  if(S.lock&&r.removed){readEpoch++;S.detail=r;if(S.narrow)host.classList.add('aMobileArticle');return detail()}
  const target=direct?.matchLine?direct:r
  await read(r,target.matchLine?{segment:target.segment,page:target.page,matchLine:target.matchLine}:{})
 }
 async function read(r,{matchLine,...params}={}){
  const epoch=++readEpoch
  const pane=host.querySelector('.aArticle')
  if(!pane)return
  S.detail=null;S.retryRead=null;S.loading=true;S.articleTop=0
  if(S.narrow)host.classList.add('aMobileArticle')
  pane.innerHTML=spinner()
  try{
   const row=await send('read',S.lock?{id:r.id}:{uri:r.uri,role:r.role,...params})
   if(epoch!==readEpoch)return
   if(S.lock)row.favorite=r.favorite
   if(row.kind==='session'){
    row.title=r.title||row.title
    if(row.segment===params.segment&&row.page===params.page)row.matchLine=matchLine
   }
   S.loading=false;S.detail=row
   detail()
   const match=pane.querySelector('.aMatch')
   if(match)pane.scrollTop+=match.getBoundingClientRect().top-pane.getBoundingClientRect().top-14
  }catch(e){
   if(epoch!==readEpoch)return
   S.loading=false;S.retryRead={r,params:{...params,matchLine}}
   pane.innerHTML=blank(t('error'),e.message,button('back',t('back'),'prev')+button('retry',t('retry'),'refresh'))
  }
 }
 function detail(preserve=false){
  const pane=host.querySelector('.aArticle')
  if(!pane)return
  const row=S.detail
  if(!row){pane.innerHTML=blank(t('choose'));return}
  const back=!row.history&&(S.narrow||S.trailDoc.length)?symbol('back','back','prev'):''
  const position=preserve?pane.scrollTop:0
  pane.innerHTML=back+(S.lock?vaultDetail(row):article(row))
  pane.scrollTop=position
 }

 // Markdown remains text unless it matches a supported formatting token. Raw HTML,
 // images and non-HTTPS schemes never become live page content.
 function markdown(text,base='',role='owner',heading=''){
  const refs=[]
  function link(label,url){
   const external=/^https?:\/\/[^\s]+$/i.test(url)
   if(external)return `<a href="${safe(url)}" rel="noopener noreferrer" target="_blank">${safe(label)}${icon('forward',13)}</a>`
   let uri=url
   if(!uri.startsWith('viking://')){
    if(!base||/[:?#\\]/.test(url))return safe(label)
    try{uri=decodeURI(new URL(url,base).href)}catch{return safe(label)}
   }
   return `<button class="aInline" type="button" data-lib="ref" data-val="${safe(uri)}" data-owner="${safe(role)}">${safe(label)}</button>`
  }
  function inline(line){
   let html='',start=0
   const rx=/\[([^\]\n]{1,300})\]\(([^)\s]{1,1500})\)|\[\[([^\]\n]{1,300})\]\]|\*\*([^*\n]{1,500})\*\*|\x60([^\x60\n]+)\x60/g
   for(const m of line.matchAll(rx)){
    html+=safe(line.slice(start,m.index))
    if(m[1]){
     let num=refs.findIndex(r=>r.url===m[2])
     if(num<0){refs.push({label:m[1],url:m[2]});num=refs.length-1}
     html+=link(m[1],m[2])+`<sup><button class="aCitation" data-lib="cite" data-val="${num}">[${num+1}]</button></sup>`
    }else if(m[3]){
     const [file,label]=m[3].split('|')
     html+=link(label||file,file.endsWith('.md')?file:file+'.md')
    }else if(m[4])html+='<b>'+safe(m[4])+'</b>'
    else html+='<code>'+safe(m[5])+'</code>'
    start=m.index+m[0].length
   }
   return html+safe(line.slice(start))
  }
  const lines=String(text||'').replace(/\r\n/g,'\n').split('\n')
  let html='',code=null,list='',table=false,paragraph=[]
  function close(){
   if(paragraph.length)html+='<p>'+paragraph.map(inline).join('<br>')+'</p>'
   paragraph=[]
   if(list)html+='</'+list+'>'
   if(table)html+='</table></div>'
   list='';table=false
  }
  for(const line of lines){
   if(/^\x60{3}/.test(line)){
    close()
    if(code){html+='<pre>'+safe(code.join('\n'))+'</pre>';code=null}else code=[]
    continue
   }
   if(code){code.push(line);continue}
   if(!line.trim()){close();continue}
   const head=line.match(/^(#{1,6})\s+(.+)/),item=line.match(/^\s{0,6}([-*+]|\d+\.)\s+(.+)/)
   if(head){close();if(head[2].trim()!==heading)html+='<h3>'+inline(head[2])+'</h3>';continue}
   if(/^>\s*/.test(line)){close();html+='<blockquote>'+inline(line.slice(1).trim())+'</blockquote>';continue}
   if(/^\|.*\|\s*$/.test(line)){
    if(!table){close();table=true;html+='<div class="aTable"><table>'}
    if(!/^\|[|:\-\s]+\|$/.test(line))html+='<tr>'+line.trim().slice(1,-1).split('|').map(x=>'<td>'+inline(x.trim())+'</td>').join('')+'</tr>'
    continue
   }
   if(item){
    const type=item[1].endsWith('.')?'ol':'ul'
    if(list!==type){close();list=type;html+='<'+type+'>'}
    html+='<li>'+inline(item[2])+'</li>';continue
   }
   if(list||table)close()
   paragraph.push(line)
  }
  close()
  if(code)html+='<pre>'+safe(code.join('\n'))+'</pre>'
  return html+(refs.length?`<div class="aSources"><h4>${t('sources')}</h4>${refs.map((r,i)=>`<p><span>[${i+1}]</span>${link(r.label,r.url)}</p>`).join('')}</div>`:'')
 }
 function changes(text){
  const lines=(text||'').split('\n')
  if(lines[0]?.startsWith('--- ')&&lines[1]?.startsWith('+++ '))lines.splice(0,2)
  const out=lines.filter(l=>l&&!l.startsWith('\\ ')).map(l=>{
   if(l.startsWith('@@'))return '<hr>'
   const kind=l[0]==='+'?'add':l[0]==='-'?'remove':'same'
   return `<p class="${kind}"><span>${safe(l[0])}</span>${safe(l.slice(1))}</p>`
  }).join('')
  return out?`<div class="aChanges">${out}</div>`:`<p class="aHint">${t('same')}</p>`
 }
 function versionPage(r){
  const h=r.history
  const dates=h.items.map((v,i)=>{
   const date=new Date(v.time).toLocaleString(locale,{timeZone:state.zone||undefined,dateStyle:'medium',timeStyle:'medium',hourCycle:'h23'})
   return [i,date+' · '+(i===1?t('previousSave'):i?t('earlier',{n:i}):t('current'))]
  })
  const body=h.diff!=null?changes(h.diff):`<div class="aBody">${markdown(h.content??r.content,r.uri,r.role,r.title)}</div>`
  return `<div class="aArticleBar">${button('live',t('readLive'),'prev')}<small>${t('history')}</small></div>
    <h2>${safe(r.title)}</h2>
    <div class="aRevisions">${pick('revision',dates,h.i,'history') }
     ${h.more?button('earlier',t('more')):''}
     ${h.i?button('diff',t(h.diff!=null?'snapshot':'compare'),'','tint'):''}</div>
    ${h.diff!=null?`<div class="aLegend"><span>− ${t('oldText')}</span><span>+ ${t('newText')}</span></div>`:''}
    ${body}`
 }
 async function versions(r,op,index){
  if(!r?.editable)return
  const epoch=++readEpoch
  const current=()=>S?.detail===r&&epoch===readEpoch
  const h=op==='history'?{items:[],more:'',i:0}:{...r.history}
  if(op==='history'||op==='earlier'){
   const before=h.more
   const data=await send('revisions',{uri:r.uri,before})
   if(!current())return
   if(!data.items.length||(!before&&data.items.length===1&&!data.more))return notice(t('noRevisions'))
   h.i=before?h.items.length:1
   h.items=[...h.items,...data.items.map(v=>({...v,before}))]
   h.more=data.more
  }else if(op==='choose'){h.i=index}
  const item=h.items[h.i]
  if(!item)return
  const compare=op==='diff'&&h.diff==null&&h.i
  if(compare){
   const first=await send('revisions',{uri:r.uri,before:''})
   if(!current())return
   if(first.items[0]?.id!==h.items[0].id)throw Error(msg('api.object_conflict'))
  }
  const data=await send('revisions',{uri:r.uri,revision:item.id,before:item.before,diff:compare?1:0})
  h.content=data.content;h.diff=data.diff
  if(!current())return
  r.history=h
  detail()
  host.querySelector('.aRevisions select')?.focus({preventScroll:true})
 }
 // Hide only the native daily header followed by its matching Markdown heading.
 function briefingBody(r){
  if(r.role!=='owner'||r.kind!=='report'||r.managed!==false||r.editable!==false||
     !/^viking:\/\/resources\/compiled\/briefing\/(?:[^./?#%\\]+\/)*[^./?#%\\]+\.md$/.test(r.uri))return r.content
  return r.content.replace(/^\uFEFF?---\r?\ntype: daily-report\r?\ntitle: ([^\r\n]+)\r?\ndescription: [^\r\n]+\r?\ndate: \d{4}-\d{2}-\d{2}\r?\n---\r?\n(?=(?:\r?\n)*# \1(?:\r?\n|$))/,'')
 }
 function article(r){
  if(r.history)return versionPage(r)
  const favorite=symbol('star',r.starred?'unstar':'star','star','',r.starred?'aStar':'')
  const expand=symbol('expand',S.reading?'shrink':'open',S.reading?'collapse':'maximize')
  if(r.kind==='session'){
   const options=[['',t('live')],...r.segments.map(x=>[x,t('chapter',{n:+x.split('_')[1]})])]
   return `<div class="aArticleBar"><b class="aSessionTitle" title="${safe(title(r))}">${safe(title(r))}</b><div class="aTools">${pick('segment',options,r.segment,'sessions')}${button('sessionReport',t('sessionReport'),'trend')}${expand}</div></div>
    <div class="aTranscript">${r.messages.map(m=>`<div class="${m.role==='user'?'aMine ':''}${r.matchLine&&m.line===r.matchLine?'aMatch':''}"><small>${[t(m.role==='user'?'me':'assistant'),safe(renderTime(m.time,true))].filter(Boolean).join(' · ')}</small><p>${safe(m.text)}</p></div>`).join('')||blank(t('messages'),'','','chat')}</div>
    <div class="aTools">${r.page>1?button('segmentPage',t('prev'),'prev','',r.page-1):''}${r.more?button('segmentPage',t('next'),'next','',r.page+1):''}</div>`
  }
  const note=r.uri.includes('/resources/notebook/')
  const info=[known(r.author),renderTime(r.time,true),note?t(({grok:'grokScope',hermes:'hermesScope'})[r.role]||'notebookScope'):r.managed||r.registered?t(r.shared?'shared':'private'):''].filter(Boolean).join(' · ')
  const body=r.registered?r.content.replace(/^---\n[\s\S]*?\n---\n/,''):briefingBody(r)
  const heading=/^(?:index|README|SKILL)$/i.test(r.title)?r.content?.match(/^#\s+(.+)$/m)?.[1]||r.title:r.title
  const relate=r.role==='owner'&&r.kind!=='skill'?button('related',t('related'),'net'):''
  const share=r.shareReadPending?'':r.deliveryTag?(r.delivery?'':button('forwardBriefing',t('forwardBriefing'),'forward')):note?button('copyNote',t('copyNote'),'copy'):r.managed?button('share',t(r.shared?'unshare':'share')):r.role!=='owner'&&!r.registered?button('excerpt',t('copyAs'),'copy'):''
  const trackAction=r.registered||r.uri.includes('/memories/experiences/')?button('track',t(r.registered?'skillLog':'lineage'),'clock'):''
  return `<div class="aArticleBar"><small>${t(r.kind)}</small><div class="aTools">${favorite}${expand}${r.editable&&!r.shareReadPending?symbol('edit','edit','compose')+symbol('revisions','history','clock'):''}${r.issue?button('issue',msg('cal.openTask'),'doc'):''}${relate}${share}${trackAction}</div></div>
   ${r.shareReadPending?`<div class="aProcess"><small role="status">${t('written')}</small>${button('readShare',t('readAgain'),'refresh')}</div>`:''}
   ${r.deliveryTag&&r.delivery?`<div class="aProcess" role="status"><small>${t('deliveryProgress')} · ${safe(msg('cal.'+r.delivery))} ${r.delivery==='contact'?t('checkContact'):r.delivery==='detached'?t('checkTarget'):r.delivery==='unconfirmed'?t('checkBeforeSend'):''}</small>${button('checkDelivery',t('checkDelivery'),'refresh')}</div>`:''}
   <div class="aTrack" hidden></div><h2>${safe(heading)}</h2><small>${safe(info)}</small>
   <div class="aBody">${markdown(body,r.uri,r.role,heading)}</div>`
 }
 function skillForm(){
  const el=formDialog(t('register'),`<p class="aHint">${t('skillShare')}</p>
    ${filePickerMarkup({accept:'.md,text/markdown'})}
    <label>SKILL.md<textarea name="text" rows="12" required spellcheck="false" placeholder="${t('skillExample')}"></textarea></label>`,
    async d=>{
     const result=await send('register',d)
     if(!el.open||!S)return
     Object.assign(S,{shelf:'skills',author:'',role:'owner',folder:'',trail:[],query:'',kind:'',graph:false,sort:'newest'})
     await refresh(true,result.uri);notice(t('skillStored'))
    },'aWide','registerSkill')
  const field=el.querySelector('textarea'),submit=el.querySelector('[type=submit]')
  let inserted=null,pending=false,version=0
  const restoreSelection=()=>{
   picker.replace(inserted?[inserted.file]:[])
   if(inserted)picker.status(t('attachmentName'))
  }
  const picker=mountFilePicker(el.querySelector('[data-file-picker]'),{
   validate:file=>file.size>=180000||!/\.md$/i.test(file.name)?msg('api.skill_invalid'):'',
   onChange:async ([file])=>{
    const reading=++version
    const wasPending=pending
    pending=!!file
    el.querySelector('.aError').hidden=true
    submit.disabled=pending
    if(!file){
     if(wasPending)restoreSelection()
     else{
      if(inserted&&field.value===inserted.text)field.value=inserted.previous
      inserted=null
     }
     return
    }
    const before=field.value
    picker.status(t('readFile'))
    try{
     const text=(await file.text()).replace(/\r\n/g,'\n')
     if(!el.open||reading!==version)return
     if(!text.trim()||text.includes('\uFFFD'))throw Error(msg('api.skill_invalid'))
     if(field.value!==before)throw Error(t('fileDraftKept'))
     const previous=inserted&&before===inserted.text?inserted.previous:before
     field.value=text
     inserted={file,text,previous}
     picker.status(t('attachmentName'))
    }catch(e){
     if(el.open&&reading===version){restoreSelection();problem(el,e)}
    }finally{
     if(reading===version){pending=false;submit.disabled=false}
    }
   }
  })
 }
 async function track(row,node,page=1){
  const audit=row.registered
  node.innerHTML=spinner()
  let data
  try{data=await send(audit?'audit':'lineage',{role:row.role,uri:row.uri,page})}
  catch(e){
   if(node.isConnected)node.innerHTML=blank(t('error'),e.message,button('tracePage',t('retry'),'refresh','',page))
   return
  }
  if(!node.isConnected||S?.detail!==row)return
  const summary=audit?'':data.counts.filter(r=>r.count).map(r=>`${safe(known(r.outcome))} ${r.count}`).join(' · ')
  node.innerHTML=(summary?`<p class="aHint">${summary}</p>`:'')+data.items.map(r=>`<div class="aProcess">
    ${audit?`<strong>${safe(known(r.action))} · ${safe(known(r.user))}</strong>`:button('ref',r.title,'doc','',r.uri,`data-owner="${safe(row.role)}"`)}<small>${safe(renderTime(r.time,true))}</small></div>`).join('')+
   (data.items.length?'':`<p class="aHint">${t(audit?'noRecords':'lineageNone')}</p>`)+
   (page>1?button('tracePage',t('prev'),'prev','',page-1):'')+(data.more?button('tracePage',t('next'),'next','',page+1):'')
 }
 function documentForm(old,excerpt=null){
  let receipt
  return formDialog(t(excerpt?'copyAs':old?'edit':'new'),`${old?.shared?`<p class="aHint"><strong>${t('shared')}</strong> · ${t('sharedEdit')}</p>`:''}${excerpt?`<p class="aHint">${t('privateCopy')}</p>`:''}<label>${t('title')}<input name="title" required maxlength="70" value="${safe(old?.title||excerpt?.title)}" ${old?'readonly':'autofocus'}></label>
   <label>${t('category')}<select name="kind">${kinds.map(k=>`<option value="${k}" ${k===old?.kind?'selected':''}>${t(k)}</option>`).join('')}</select></label>
   <label>${t('text')}<textarea name="text" rows="12" required placeholder="${t('bodyHint')}">${safe(old?.content||excerpt?.content)}</textarea></label>`,
   async (d,box)=>{
    if(old&&!old.documentTag)throw Error(msg('api.object_conflict'))
    if(!receipt){
     receipt=await send('save',{...d,...(old?{uri:old.uri,version:old.version,documentTag:old.documentTag}:{})})
     if(!box.open||!S)return
     box.querySelector('form').dataset.saved=''
     box.querySelector('[type=submit]').textContent=t('readAgain')
     box.querySelector('[data-lib=cancel]').textContent=t('close')
     for(const field of box.querySelectorAll('input,textarea'))field.readOnly=true
     box.querySelector('select').disabled=true
     if(receipt.readPending)throw Error(t('written'))
    }
    Object.assign(S,{shelf:'library',author:'',role:'owner',folder:'',trail:[],query:'',kind:'',graph:false,sort:'newest'})
    await refresh(true,receipt.uri,{uri:receipt.uri,role:'owner',title:d.title,kind:d.kind})
    if(!box.open||!S)return
    if(S.detail?.uri!==receipt.uri)throw Error(t('written'))
    notice(t('changed'))
   },'aWide')
 }
 async function sessionReport(r){
  const el=dialog(t('sessionReport'),spinner(),'aWide')
  const body=el.querySelector('.aModalBody'),args={role:r.role,uri:r.uri}
  async function load(){
   if(!el.open)return
   let data
   try{data=await send('report-status',args)}
   catch(e){
    if(el.open)body.innerHTML=blank(t('error'),e.message,button('reportBack',t('readAgain'),'refresh'))
    return
   }
   if(!el.open)return
   const waiting=['pending','queued','running','cancelling'].includes(data.status)
   const receipt=runState(data.status)+(data.time?' · '+renderTime(data.time*1000,true):'')
   body.innerHTML=`<div class="aProcess"><b role="status">${safe(receipt)}</b>
     ${waiting?spinner():button('analyze',t(data.content?'analyzeAgain':'run'),'trend','tint')}</div>
     ${data.content?`<small>${t('latestOutput')} ${safe(renderTime(data.artifactTime,true))}</small><div class="aBody">${markdown(data.content,data.artifactUri||'',r.role)}</div>`:`<p>${t('reportTip')}</p>`}`
   if(waiting){pollTimer=setTimeout(()=>load().catch(e=>problem(el,e)),3500);return}
   const submit=body.querySelector('[data-lib=analyze]')
   submit.onclick=()=>run(el,submit,async()=>{
    if(!await askConfirm(t('sessionReport'),t('reportConsent'),t('run'))||!el.open)return
    try{await send('report-run',{...args,request:requestId()})}
    catch(e){
     if(el.open)body.innerHTML=blank(t('jobRetry'),e.message,button('reportBack',t('readAgain'),'refresh'))
     return
    }
    await load()
   })
  }
  body.onclick=e=>{
   const b=e.target.closest('[data-lib]')
   if(b?.dataset.lib==='cite')return cite(b)
   if(b?.dataset.lib==='ref')return run(el,b,async()=>{
    const doc=await send('read',{role:b.dataset.owner,uri:b.dataset.val})
    if(!el.open||!b.isConnected)return
    body.querySelector('.aBody').innerHTML=button('reportBack',t('back'),'prev')+`<h3>${safe(doc.title)}</h3>`+markdown(doc.content,doc.uri,doc.role)
   })
   if(b?.dataset.lib==='reportBack')return run(el,b,load)
  }
  await run(el,null,load)
 }
 async function jobs(){
  const el=dialog(t('compile'),spinner(),'aWide')
  const body=el.querySelector('.aModalBody')
  let config,jobEpoch=0
  async function saveLearning(enable){
   const save=async()=>{
    try{
     const result=await send('automatic',{enable:enable?'1':'0'})
     if(result?.automatic!==enable)throw Error(msg('api.operation_failed'))
    }catch(e){
     if(!e.unconfirmed)throw e
     const actual=await showLearning()
     if(actual?.automatic!==enable)throw e
     return actual
    }
   }
   // Only a lost reply requires reading back the setting before confirming the action.
   const readback=await (typeof trackedAction==='function'?trackedAction({type:'learning'},save):save())
   if(!readback)await showLearning(true)
  }
  async function showLearning(saved=false){
   if(!el.open)return
   clearTimeout(pollTimer);jobEpoch++
   try{config=await send('settings')}
   catch(e){
    if(el.open)body.innerHTML=blank(t(saved?'written':'error'),e.message,button('reloadLearning',t('readAgain'),'refresh'))
    return
   }
   if(!el.open)return
   const m=config.extraction||config.models.find(x=>x.key===config.model)
   const model=[m?.name,m?.provider].filter(Boolean).join(' · ')||t('chooseExtraction')
   const on=config.automatic||config.legacy
   const mode=config.documentSearch||'combined'
   body.innerHTML=`<section style="overflow-wrap:anywhere">
     <label class="aCheck"><input type="checkbox" role="switch" data-learning ${on?'checked':''} ${!on&&(!config.ready||!config.model)?'disabled':''}><strong>${t('learning')}</strong></label>
     <p><small>${t('learningTip')}</small></p>
     <div>${t('processingModel')} ${button('models',model,'forward')}</div>
     ${!config.model?`<small>${t(config.paused?'pausedModel':'modelTip')}</small>`:''}
     <p><small>${t('learningScope')}</small></p>
     ${config.legacy?`<p>${t('legacyLearning')} ${button('upgradeLearning',t('learning'),'refresh')}</p>`:''}
     <details data-receipts ${on?'open':''}><summary>${t('learningHistory')}</summary><div aria-live="polite">${spinner()}</div></details>
    </section>
    <section class="aProcess"><div><label for="aDocumentSearch"><strong>${t('documentSearch')}</strong></label>
    <small id="aSearchHelp">${t('documentSearchHint')}</small></div>
    <select id="aDocumentSearch" aria-describedby="aSearchHelp">${['combined','literal'].map(k=>`<option value="${k}" ${mode===k?'selected':''}>${t('search_'+k)}</option>`).join('')}</select>
    <small role="status" data-search-status></small></section>
    <h3>${t('workflows')}</h3><small>${t('workflowTip')}</small><div class="aProcesses">${spinner()}</div>`
   const toggle=body.querySelector('[data-learning]')
   toggle.onchange=()=>run(el,toggle,async()=>{
    const enable=toggle.checked
    try{await saveLearning(enable)}
    catch(e){if(toggle.isConnected)toggle.checked=!enable;throw e}
    if(el.open)body.querySelector('[data-learning]')?.focus({preventScroll:true})
   })
   const selector=body.querySelector('#aDocumentSearch')
   const feedback=body.querySelector('[data-search-status]')
   selector.onchange=()=>run(el,selector,async()=>{
    const wanted=selector.value
    feedback.textContent=''
    try{
     const saved=await send('document-search',{mode:wanted})
     if(saved.documentSearch!==wanted)throw Error(msg('api.operation_failed'))
     config.documentSearch=wanted
     feedback.textContent=t('changed')
     if(el.open&&S?.query&&!S.lock&&!S.graph&&['all','library','notes'].includes(S.shelf))await refresh(true)
    }catch(e){
     if(e.unconfirmed){
      const actual=await showLearning()
      if(actual?.documentSearch===wanted)return
     }else selector.value=config.documentSearch||'combined'
     throw e
    }
   })
   const receipts=body.querySelector('[data-receipts] div')
   const experience=m=>button('learned',(m.change?t('memory_'+m.change)+' · ':'')+m.title,'book','',m.uri,'data-owner="'+safe(m.role)+'"')
   async function loadReceipts(){
    const {items,memories,partial}=await send('recent-learning')
    if(!receipts.isConnected)return
    const linked=new Set(items.flatMap(r=>(r.changes||[]).map(m=>m.uri)))
    const others=memories.filter(m=>!linked.has(m.uri))
    receipts.innerHTML=(partial?t('unsynced'):items.length?`<small>${t('learningResults')}</small>`:t('noRecords'))+button('reloadReceipts',t('reloadReceipts'),'refresh')+
     items.map(r=>`<div class="aProcess"><div><strong>${safe(r.source)}</strong><small>${safe([known(r.role),t(r.kind),renderTime(r.time,true),known(r.state)].join(' · '))}</small>
      ${r.changes?.length===0?`<small>${t('noExperienceChange')}</small>`:''}
      ${(r.changes||[]).map(experience).join('')}</div>
      ${r.state!=='unconfirmed'?button('learnSource',t('learnSource'),'forward','',r.session):''}</div>`).join('')+
     (others.length?`<small>${t('otherExperience')}</small>`:'')+
     others.map(m=>`<div class="aProcess">${experience(m)}<small>${safe(known(m.role))}</small></div>`).join('')
   }
   receipts.onclick=e=>{
    const reload=e.target.closest('[data-lib=reloadReceipts]')
    if(reload){e.stopPropagation();run(el,reload,loadReceipts)}
   }
   loadReceipts().catch(e=>{receipts.innerHTML=safe(e.message)+button('reloadReceipts',t('reloadReceipts'),'refresh')})
   await loadJobs()
   return config
  }
  async function loadJobs(saved=false){
   if(!el.open)return
   if(!config.ready){body.querySelector('.aProcesses').textContent=msg('api.knowledge_missing');return}
   const epoch=++jobEpoch
   let data
   try{data=await send('jobs')}
   catch(e){
    if(el.open&&epoch===jobEpoch)body.querySelector('.aProcesses').innerHTML=blank(t(saved?'written':'error'),e.message,button('reloadJobs',t('readAgain'),'refresh'))
    return
   }
   if(!el.open||epoch!==jobEpoch)return
   const {jobs:items,available}=data
   let watch=false
   const section=()=>Object.entries(items).map(([key,val])=>{
    const latest=val.runs[0]
    const waiting=['pending','queued','running','cancelling'].includes(latest?.status)
    watch||=waiting
    const enabled=!!config.model&&available&&!val.drift
    const stamp=latest?renderTime(latest.time*1000,true):''
    const count=latest?Object.values(latest.counts).reduce((a,n)=>a+n,0):0
    return `<section class="aProcess"><div><strong>${t(key)}</strong>
       <small class="${waiting?'isWorking':''}">${safe(runState(latest?.status||'notStarted'))}${stamp?' · '+safe(stamp):''}${latest?.status==='completed'?' · '+t('outputs',{n:count}):''}</small>
       ${val.drift?`<small>${t('jobChanged')}</small>${button('reloadJobs',t('readAgain'),'refresh')}`:''}
       ${val.auto?`<small>${t('scheduled')} ${safe(renderTime(val.next,true))}</small>`:''}</div>
       <div class="aTools">${button('auto',t(val.auto?'pauseAuto':'daily'),'clock','',key,val.drift?'disabled':val.auto?'data-pause="1"':enabled?'':'disabled')}
       ${button('run',t('run'),'refresh','tint',key,enabled&&!waiting?'':'disabled')}</div></section>`
   }).join('')
   const issue=data.partial&&!available?`<p class="aHint">${t('unsynced')} ${button('reloadJobs',t('readAgain'),'refresh')}</p>`:''
   const list=`<div class="aProcesses">${issue}${section()}</div>`
   const area=body.querySelector('.aProcesses'),focus=area.contains(document.activeElement)?document.activeElement.dataset:null
   if(area.outerHTML!==list){
    area.outerHTML=list
    if(focus)Array.from(body.querySelectorAll('.aProcesses button')).find(b=>b.dataset.lib===focus.lib&&b.dataset.val===focus.val)?.focus({preventScroll:true})
   }
   clearTimeout(pollTimer)
   if(watch)pollTimer=setTimeout(()=>loadJobs().catch(e=>problem(el,e)),4500)
  }
  body.onclick=e=>{
   const b=e.target.closest('[data-lib]')
   if(!b)return
   run(el,b,async()=>{
    if(b.dataset.lib==='reloadLearning')return showLearning()
    if(b.dataset.lib==='reloadJobs')return loadJobs()
    if(b.dataset.lib==='models'){
     if(!await showPanel('model:extract')&&el.open)throw Error(msg('ui.target_missing'))
     const editor=$('#studioSettingsDialog[open]')
     if(editor)editor.addEventListener('studio-settings-closed',()=>run(el,null,async()=>{
      if(!el.open)return
      const previous=config.model
      await showLearning()
      const focus=config.model!==previous?body.querySelector('[data-learning]:enabled'):null
      if(el.open)(focus||body.querySelector('[data-lib=models]'))?.focus({preventScroll:true})
     }),{once:true})
     return
    }
    if(b.dataset.lib==='upgradeLearning')return saveLearning(true)
    if(['learnSource','learned'].includes(b.dataset.lib)){
     const panel=b.closest('.aProcess')
     const old=panel.nextElementSibling
     if(old?.classList.contains('aLearningText')){
      old.remove()
      if(old.dataset.ref===b.dataset.val)return
     }
     panel.pendingSource=b
     const source=b.dataset.lib==='learned'?await send('learned-experience',{role:b.dataset.owner,uri:b.dataset.val}):await send('learning-source',{session:b.dataset.val})
     if(!el.open||!panel.isConnected||panel.pendingSource!==b)return
     panel.insertAdjacentHTML('afterend',`<div class="aLearningText" data-ref="${safe(b.dataset.val)}">${source.messages.map(m=>`<p style="white-space:pre-wrap;overflow-wrap:anywhere">${safe(m.text)}</p>`).join('')||t('noRecords')}</div>`)
     panel.nextElementSibling.scrollIntoView({block:'nearest'})
     return
    }
    const job=b.dataset.val,manual=b.dataset.lib==='run',pausing=b.dataset.lib==='auto'&&b.dataset.pause==='1'
    if(!pausing&&!await askConfirm(t(job),t('compileConsent'),t(manual?'run':'daily')))return
    if(!el.open||!b.isConnected)return
    clearTimeout(pollTimer);jobEpoch++
    const args=manual?{request:requestId()}:{auto:pausing?'0':'1'}
    const area=body.querySelector('.aProcesses')
    area.inert=true
    try{await send('compile',{job,...args})}
    catch(e){
     if(el.open&&area.isConnected)area.innerHTML=blank(t('jobRetry'),e.message,button('reloadJobs',t('readAgain'),'refresh'))
     return
    }finally{area.inert=false}
    await loadJobs(true)
   })
  }
  await run(el,null,showLearning)
  if(!el.open)return
  const toggle=body.querySelector('[data-learning]')
  return toggle?.disabled?toggle.closest('label'):toggle
 }

 const vLabel=k=>k==='knowledge'?t('library'):k==='private'?t('privateKey'):known(k)
 function secretIcon(k){
  return {all:'lock',login:'team',stars:'star',trash:'trash',database:'server',ssh:'server',note:'doc',certificate:'shield',webhook:'forward',custom:'sliders'}[k]||'key'
 }
 function expiry(r){
  return r.expires?r.expires<S.data.today?t('expired'):t('expiry',{date:r.expires}):''
 }
 function specifications(type,values){
  const defs=S.data.types[type]||[]
  if(type==='api')return defs.slice(0,2).concat(S.data.auth[values.auth||'bearer'])
  if(type==='ssh'&&values.method==='private')return defs.slice(0,-1).concat(['*private','*passphrase'])
  return defs
 }
 function vaultForm(old){
  const types=Object.keys(S.data.types),drafts=new Map()
  const initial=old?.kind||(types.includes(S.filter)?S.filter:'')
  let request='',reading=0
  const nameField=`<label>${t('vname')}<input autocomplete="off" ${initial?'autofocus':''} maxlength="90" required name="vname" value="${safe(old?.name)}"></label>`
  const fields=`<div class="aPair"><label>${t('category')}<select name="kind" required ${old?'disabled':initial?'':'autofocus'}>
    ${initial?'':`<option value="" disabled selected>${t('chooseCategory')}</option>`}
    ${types.map(v=>`<option value="${safe(v)}" ${v===initial?'selected':''}>${safe(vLabel(v))}</option>`).join('')}</select></label>${nameField}</div>
   <div class="secretGrid"></div>
   <div class="aPair aExpiry">${DateTimeField.field('date','expires',t('expireAt'),old?.expires,{zone:state.zone})}
   <label>${t('purpose')}<input name="purpose" maxlength="260" autocomplete="off" placeholder="${t('vnote')}" value="${safe(old?.purpose)}"></label></div>
   ${old?`<small>${t('keyChange')}</small>`:''}`
  const box=formDialog(t(old?'edit':'add'),fields,async d=>{
   if(reading)throw Error(t('secretReading'))
   const kind=old?.kind||d.kind,values={}
   for(const [name,value] of Object.entries(d)){
    if(!name.startsWith('item-'))continue
    const key=name.slice(5)
    if(!value&&old?.filled?.includes(key)&&!d['clear-'+key])continue
    values[key]=value
   }
   // One creation per dialog. A lost reply must survive edits and undo.
   request||=requestId()
   let saved
   try{
    saved=await send('save',{request,id:old?.id||'',version:old?.version||0,name:d.vname,kind,expires:d.expires,purpose:d.purpose,values:JSON.stringify(values)})
   }catch(e){
    if(!old&&(!e.code||e.status>=500||e.code==='api.object_conflict'))throw Error(t('vaultRecheck'))
    throw e
   }
   if(!box.open||!S)return
   Object.assign(S,{filter:'all',sort:'newest',query:''})
   await refresh(true,saved.id);notice(t('changed'))
  },'aWide')
  const form=box.querySelector('form'),grid=form.querySelector('.secretGrid')
  function resetAttachment(input){
   input.closest('.aField').querySelector('[data-attachment-status]')?.remove()
   const field=input.closest('.aField')
   input.setCustomValidity('')
   field.querySelector('.attached')?.classList.remove('attached')
   field.querySelector('[data-attachment-error]')?.remove()
  }
  grid.oninput=e=>{if(e.target.matches('textarea'))resetAttachment(e.target)}
  let previous
  function paint(values){
   reading=0
   const type=form.kind.value
   const fields=specifications(type,values)
   previous={type,fields,variant:type==='api'?values.auth||'bearer':type==='ssh'?values.method||'password':''}
   const required=new Set(S.data.required?.[type]||[])
   if(type==='api')for(const key of fields.slice(2)){
    if(!['model','*passphrase','*refresh'].includes(key))required.add(key.replace(/^\*/,''))
   }
   if(type==='ssh')required.add(previous.variant)
   const paired=['username','password','access','secret','host','port','client','driver','database','region','model','field','parameter','header']
   grid.innerHTML=fields.map(raw=>{
    const secret=raw.startsWith('*')
    const k=secret?raw.slice(1):raw
    const keep=old?.filled.includes(k)
    const tag='item-'+k
    const hint=keep?t('keep'):k==='private'?t('privateHint'):''
    const value=secret?'':safe(values[k]||'')
    const mandatory=!keep&&required.has(k)
    const clear=secret&&keep&&!required.has(k)?`<label class="aCheck"><input type="checkbox" name="clear-${k}">${t('removeSaved')}</label>`:''
    const common=`name="${tag}" ${mandatory?'required':''} placeholder="${safe(hint)}"`
    const menu=k==='method'?['password','private']:k==='auth'?Object.keys(S.data.auth):null
    const large=['private','certificate','note','value'].includes(k)
    const file=k==='private'||k==='certificate'
    if(k==='driver'){
     const drivers=['PostgreSQL','MySQL','MariaDB','SQL Server','Oracle','SQLite','MongoDB','Redis','ClickHouse','DB2']
     const custom=value&&!drivers.includes(values[k])
     return `<div class="aField"><label><span>${safe(vLabel(k))}</span><select ${custom?'':'name="item-driver"'} data-driver>
      <option value="">${t('driverPick')}</option>
      ${drivers.map(x=>`<option ${x===values[k]?'selected':''}>${x}</option>`).join('')}
      <option value="other" ${custom?'selected':''}>${t('driverOther')}</option></select></label>
      <input data-custom-driver aria-label="${t('driverOther')}" maxlength="500" autocomplete="off" ${custom?'name="item-driver"':'hidden disabled'} value="${custom?value:''}"></div>`
    }
    const input=menu?`<select name="${tag}">${menu.map(x=>`<option value="${x}" ${x===values[k]?'selected':''}>${safe(vLabel(x))}</option>`).join('')}</select>`:
     large?`<textarea rows="${k==='note'?6:4}" class="aSensitive" autocomplete="off" spellcheck="false" maxlength="150000" ${common}></textarea>`:
     `<input ${secret?secretAttrs:'type="'+(['site','endpoint','issuer'].includes(k)?'url':'text')+'" autocomplete="off"'} value="${value}" ${common} maxlength="${secret?80000:500}" ${k==='port'?'inputmode="numeric"':''}>`
    return `<div class="aField ${paired.includes(k)&&!large?'':'full'}"><label><span>${safe(vLabel(k))}${mandatory?' <em>*</em>':''}</span>${input}</label>${clear}${file?`<label class="aAttach">${icon('download',14)}${t('upload')}<input type="file" data-file="${k}"></label>`:''}</div>`
   }).join('')+gridWarning(fields)+(type==='api'&&(values.auth||'bearer')==='bearer'?`<small class="full">${t('useModel')}</small>`:'')
  }
  function gridWarning(fields){
   return !CSS.supports('-webkit-text-security','disc')&&fields.some(v=>['*private','*certificate','*note','*value'].includes(v))?`<small class="full">${t('plainEntry')}</small>`:''
  }
  function switchFields(){
   const {type,variant,fields}=previous,values={}
   let lost=false
   for(const field of fields){
    const input=form.elements.namedItem('item-'+field.replace(/^\*/,''))
    if(field.startsWith('*'))lost||=!!input?.value
    else if(input)values[field]=input.value
   }
   const next=form.kind.value
   const key=next==='api'?'auth':next==='ssh'?'method':''
   const choice=next===type?values[key]:drafts.get(next)
   drafts.set(type+':'+variant,values)
   if(next!==type)drafts.set(type,variant)
   const saved={...drafts.get(next+':'+(choice||''))}
   if(next===type)for(const k of ['endpoint','host','port','username'])if(k in values)saved[k]=values[k]
   if(key&&choice)saved[key]=choice
   paint(saved)
   if(lost)grid.insertAdjacentHTML('afterbegin',`<small class="full" role="status">${t('reenter')}</small>`)
  }
  form.kind.onchange=switchFields
  grid.ondragover=e=>{
   if(e.target.closest('.aField')?.querySelector('[data-file]'))e.preventDefault()
  }
  grid.ondrop=e=>{
   const el=e.target.closest('.aField')?.querySelector('[data-file]')
   if(!el)return
   e.preventDefault()
   if(!el.disabled)readAttachment(el,e.dataTransfer.files)
  }
  grid.onchange=async e=>{
   const el=e.target
   if(el.matches('[data-driver]')){
    const custom=grid.querySelector('[data-custom-driver]'),other=el.value==='other'
    custom.disabled=custom.hidden=!other
    el.name=other?'':'item-driver'
    custom.name=other?'item-driver':''
    if(other)custom.focus()
    return
   }
   if(['item-auth','item-method'].includes(el.name))return switchFields()
   if(el.name.startsWith('clear-')){
    const input=form.elements.namedItem('item-'+el.name.slice(6))
    if(el.checked){input.value='';resetAttachment(input)}
    input.readOnly=el.checked
    const picker=el.closest('.aField').querySelector('[data-file]')
    if(picker)picker.disabled=el.checked
   }
   if(!el.dataset.file||!el.files.length)return
   const files=Array.from(el.files)
   el.value=''
   return readAttachment(el,files)
  }
  async function readAttachment(el,files){
   if(!files.length)return
   const name=el.dataset.file,input=form.elements.namedItem('item-'+name),file=files[0]
   if(input.readOnly)return
   const before=input.value
   resetAttachment(input)
   const status=document.createElement('div')
   status.dataset.attachmentStatus=''
   status.setAttribute('role','status')
   status.textContent=t('readFile')
   el.closest('.aField').append(status)
   await run(box,el,async()=>{
    reading++
    try{
     if(files.length!==1||!file.size||file.size>150000)throw Error(t('fileHint'))
     const data=await file.text()
     if(!status.isConnected||!box.open||input.value!==before||input.readOnly)return
     const blocks=[...data.matchAll(/^-----(BEGIN|END) ([A-Z0-9 ]+)-----\r?$/gm)]
     const label=blocks[0]?.[2]
     if(!label||data.includes('\uFFFD')||(name==='private'?!/^(?:[A-Z0-9]+ )*PRIVATE KEY$/.test(label):label!=='CERTIFICATE')||
        blocks.length%2||blocks.some((m,i)=>m[1]!==(i%2?'END':'BEGIN')||m[2]!==label))throw Error(t('fileHint'))
     input.value=data
     el.closest('label').classList.add('attached')
     status.innerHTML=`<b>${safe(file.name)}</b><span>${t('attachmentName')}</span><button type="button" class="aBtn aIcon" title="${t('removeSelection')}" aria-label="${t('removeSelection')}">${icon('close',16)}</button>`
     status.querySelector('button').onclick=()=>{
      input.value=before
      resetAttachment(input)
      el.focus()
     }
    }catch(e){
     if(!status.isConnected||!box.open||input.value!==before||input.readOnly)return
     status.remove()
     input.setCustomValidity(files.length>1?t('pickSingle'):t('fileHint'))
     const hint=document.createElement('div')
     hint.dataset.attachmentError=''
     hint.setAttribute('role','alert')
     hint.textContent=t(files.length>1?'pickSingle':input.required&&!before?'fileHint':'attachmentFailed')
     if(before||!input.required){
      const keep=document.createElement('button')
      keep.type='button';keep.className='aBtn';keep.dataset.keep=''
      keep.textContent=t('keepField')
      keep.onclick=()=>resetAttachment(input)
      hint.append(keep)
     }
     el.closest('.aField').append(hint)
     hint.scrollIntoView({block:'nearest'})
    }finally{if(el.isConnected)reading--}
   })
  }
  paint(old?.values||{})
 }
 function vaultDetail(r){
  const meta=`<div class="aArticleBar"><small>${safe(vLabel(r.kind))}</small><div class="aTools">`
  const heading=`<h2>${safe(r.name)}</h2>`
  if(r.removed)return meta+button('undelete',t('restore'),'refresh')+'</div></div>'+heading+`<p class="aHint">${t('undeletePrompt')}</p>`
  if(r.deletePending)return meta+button('delete',t('delete'),'trash','danger')+'</div></div>'+heading+`<p class="aHint">${t('deletePending')}</p>`
  const v=r.values,model=r.kind==='api'&&v.auth==='bearer'&&v.model
  const actions=symbol('star',r.favorite?'unstar':'star','star','',r.favorite?'aStar':'')+button('edit',t('edit'),'compose')+
    button('history',t('history'),'clock')+symbol('delete','delete','trash','','danger')
  const rows=specifications(r.kind,v).map(raw=>{
   const hidden=raw.startsWith('*'),k=hidden?raw.slice(1):raw,value=v[k]
   if(!value&&!r.filled.includes(k))return ''
   let text=hidden?'••••••••••':safe(['method','auth'].includes(k)?vLabel(value):value)
   if(['site','endpoint','issuer'].includes(k)&&/^https?:\/\//i.test(value))text=`<a href="${safe(value)}" rel="noopener noreferrer" target="_blank">${safe(value)}${icon('forward',14)}</a>`
   return `<div class="aKeyRow"><dt>${safe(vLabel(k))}</dt><dd>${text}</dd>${['method','auth'].includes(k)?'':symbol(hidden?'protected':'copy','copy','copy',k)}</div>`
  }).join('')
  const grants=r.grants.map(vLabel).join(locale==='en'?', ':'、')
  return meta+actions+'</div></div>'+heading+`<small>${t('version',{n:r.version})} · ${safe(expiry(r)||t('noExpire'))}</small>
   <dl class="aKeyBox">${rows}</dl>${r.purpose?`<p class="aHint">${safe(r.purpose)}</p>`:''}
   <div class="aProcess"><div><strong>${t('use')}</strong><small>${safe(grants||t('onlyMe'))}</small></div>
   ${model?`<div class="aTools">${button('verify',t('verify'),'verify')}${button('grant',t('use'),'shield','tint')}</div>`:''}</div>`
 }
 async function copy(value){
  try{await navigator.clipboard.writeText(value)}catch{throw Error(t('copyBlocked'))}
  notice(t('copied'))
 }
 function protect(r,field){
  const text=`<small>${t('copyHint')}</small><label>${t('recheck')}<input type="password" name="password" autocomplete="current-password" autofocus required></label>`
  return formDialog(t('secretCopy'),text,async (d,box)=>{
    const p=await send('reveal',{...d,id:r.id,version:r.version,field})
    try{if(box.open&&S?.detail===r)await copy(p.value)}finally{p.value=''}
  },'','copy',false)
 }
 function grant(r){
  const expired=r.expires&&r.expires<S.data.today
  const fields=S.data.actors.map(actor=>`<label class="aCheck"><input type="checkbox" name="${safe(actor)}" value="1" ${r.grants.includes(actor)?'checked':expired?'disabled':''}>${safe(vLabel(actor))}</label>`).join('')
  return formDialog(t('use'),`<small>${t(expired?'expiredGrant':'useHint')}</small><fieldset>${fields}</fieldset>`,async (d,box)=>{
    try{await send('grant',{...d,id:r.id,version:r.version})}
    catch(e){
     if(e.code!=='api.object_denied'||!r.expires||!Object.keys(d).some(k=>!r.grants.includes(k)))throw e
     for(const field of box.querySelectorAll('input'))if(!r.grants.includes(field.name)){
      field.checked=false;field.disabled=true
     }
     throw Error(t('grantDenied'))
    }
    if(!box.open||S?.detail!==r)return
    await refresh(false,r.id);notice(t('changed'))
  })
 }
 async function history(r){
  const el=dialog(t('history'),spinner())
  await run(el,null,async()=>{
   const res=await send('history',{id:r.id})
   if(!el.open)return
   const actions={create:'vaultCreate',edit:'vaultEdit',grant:'vaultGrant',restore:'vaultRestore',delete:'vaultDelete'}
   el.querySelector('.aModalBody').innerHTML=res.items.map(v=>`<section class="aProcess"><div><strong>${t('version',{n:v.version})}</strong>
     <small>${actions[v.action]?t(actions[v.action])+' · ':''}${safe(renderTime(v.created,true))}</small></div>${v.version===r.version?`<small>${t('current')}</small>`:v.removed||v.destroyed?t('unavailable'):button('restore',t('restore'),'refresh','',v.version)}</section>`).join('')
   el.querySelector('.aModalBody').onclick=e=>{
    const b=e.target.closest('button')
    if(!b)return
    run(el,b,async()=>{
     if(!await askConfirm(t('restore'),t('restorePrompt'),t('restore')))return
     await send('restore',{id:r.id,version:r.version,target:b.dataset.val})
     if(!el.open||S?.detail!==r)return
     el.close();await refresh(false,r.id);notice(t('changed'))
    })
   }
  })
 }

 const sensitive=/-----BEGIN [^-\n]*PRIVATE KEY-----|(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-)[a-zA-Z0-9_\-]{16,}|(?:bearer\s+|(?:api[_-]?key|password|passwd|access_token|refresh_token|client_secret|secret|私钥|密钥|密码)["']?\s*[:=：]\s*["']?)[^\s]{4,}/i
 function validTimestamp(value){
  if(typeof value!=='string'||value.length>40)return false
  const parts=/^(\d{4})-(\d\d)-(\d\d)(?:[T ](?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:\.\d+)?)?(?:Z|[+-](?:[01]\d|2[0-3]):?[0-5]\d)?)?$/.exec(value)
  if(!parts||!+parts[1])return false
  const date=new Date(value.slice(0,10)+'T00:00:00Z')
  return Number.isFinite(date.getTime())&&date.toISOString().slice(0,10)===value.slice(0,10)
 }
 async function transfer(file,box,reportProgress,onWrite,cycle){
  if(!/^rollout-.+\.jsonl$/i.test(file.name))throw Error(t('format'))
  const enc=new TextEncoder()
  async function* contents(){
   let hold=''
   const source=file.stream().pipeThrough(new TextDecoderStream('utf-8',{fatal:true})).getReader()
   try{
    while(true){
     const {done,value}=await source.read()
     if(!box.open)return
     const lines=(hold+(value||'')).split('\n');hold=lines.pop()
     for(const line of lines)if(line.trim())yield JSON.parse(line)
     if(done){if(hold.trim())yield JSON.parse(hold);break}
    }
   }catch(e){
    if(e instanceof TypeError)throw Error(t('format'))
    throw e
   }finally{await source.cancel().catch(()=>{})}
  }
  const ids=file.name.match(/[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}/ig)||[]
  const encSize=doc=>enc.encode(JSON.stringify(JSON.stringify(doc))).length+2
  let id=''
  async function* messages(){
   let session=''
   for await(const row of contents()){
    const p=row?.payload||{}
    if(row?.type==='session_meta'){
     if(!p.id||!ids.includes(p.id)||session&&session!==p.id)throw Error(t('format'))
     session=p.id
     id=[p.id,...ids.filter(x=>x!==p.id)].join('_')
    }
    if(!session||row?.type!=='response_item'||p.type!=='message'||!['user','assistant'].includes(p.role))continue
    if(!Array.isArray(p.content))throw Error(t('format'))
    const text=p.content.filter(x=>['input_text','output_text'].includes(x?.type)&&typeof x.text==='string').map(x=>x.text).join('\n')
    if(!text.trim()||/^\s*(?:<(?:environment_context|permissions instructions|system_|developer_instructions)|# AGENTS\.md instructions)/.test(text))continue
    if(sensitive.test(text))throw Error(t('unsafe'))
    const doc={role:p.role,text,timestamp:row.timestamp}
    if(/[\uD800-\uDFFF]/u.test(text)||doc.timestamp!=null&&!validTimestamp(doc.timestamp))throw Error(t('format'))
    const size=encSize(doc)
    if(size>=210000)throw Error(t('oversize'))
    yield {doc,size}
   }
  }
  // Two passes over the same File keep memory bounded without sending an unchecked prefix.
  let total=0
  for await(const entry of messages())total++
  if(!box.open)return
  if(!id||!total)throw Error(t('format'))
  reportProgress(0,total)
  const progress=await send('import',{id,generation:cycle.generation||''})
  if(!box.open)return
  const {offset:saved,generation}=progress
  if(typeof generation!=='string'||!generation||cycle.generation&&generation!==cycle.generation){
   throw Object.assign(Error(msg('api.archive_changed')),{code:'api.archive_changed'})
  }
  cycle.generation=generation
  let offset=0,batch=[],bytes=0
  if(!Number.isSafeInteger(saved)||saved<0||saved>total)throw Error(msg('api.archive_mismatch'))
  async function flush(){
   if(!batch.length||!box.open)return
   const verifying=offset<saved,end=offset+batch.length
   const submit=items=>send('import',{id,generation,offset,items:JSON.stringify(items)})
   if(!verifying)onWrite()
   let result=await submit(verifying?{verify:batch}:batch)
   // A total alone may belong to a concurrent append of different messages.
   if(!verifying&&result.offset===end&&result.written===undefined&&box.open)result=await submit({verify:batch})
   if(result.offset!==(verifying?saved:end)||(verifying||result.written!==true)&&result.verified!==end)throw Error(msg('api.archive_mismatch'))
   offset=end;batch=[];bytes=0
   reportProgress(offset,total)
  }
  for await(const {doc,size} of messages()){
   if(!box.open)return
   if(size+bytes>245000||batch.length>=80||offset+batch.length===saved)await flush()
   batch.push(doc);bytes+=size
  }
  await flush()
  if(box.open&&offset!==total)throw Error(msg('api.object_conflict'))
 }
 async function archivePanel(){
  const el=dialog(t('capture'),spinner(),'aWide')
  const body=el.querySelector('.aModalBody'),cycle={}
  let picker=null,importing=false
  async function render(saved=false){
   if(!el.open)return
   let data,options
   try{[data,options]=await Promise.all([send('archive'),send('settings').catch(()=>null)])}
   catch(e){
    if(el.open)body.innerHTML=blank(t(saved?'written':'error'),e.message,button('status',t('readAgain'),'refresh'))
    return
   }
   if(!options)options={unavailable:true}
   if(!el.open)return
   const staged=cycle.generation===data.generation?picker?.files()||[]:[]
   cycle.generation=data.generation
   picker=null
   const active=data.enabled,device=data.device,paused=data.state==='pausing',usable=active&&data.state!=='failed'&&options.model
   body.innerHTML=`<p class="aHint">${t('syncNotice')}</p>
    <div class="aProcess"><div><strong>${t(data.state)}</strong><small>${t('sessionsCount',{n:data.sessions})} · ${t('messagesCount',{n:data.messages})} · ${t('uncommitted',{n:data.pending})}</small></div>
    <div class="aTools">${symbol('status','retry','refresh')}${button('switch',t(active?'pauseSync':'startSync'),'',active?'':'isBlue',active?'0':'1',paused||!active&&!options.model?'disabled':'')}</div></div>
    ${active&&data.state==='failed'?`<p class="aHint">${t('archiveUnavailable')}</p>`:''}
    ${!options.model?`<p class="aHint">${options.unavailable?t('unsynced'):msg('api.knowledge_model')}</p>`:''}
    ${device?.enabled?`<div class="aProcess"><div><strong>${safe(device.machine||t('syncDevice'))}</strong>
    <small>${t('syncDevice')}</small></div>${button('syncOff',t('syncOff'))}</div>`:''}
    ${usable?`<h3>${t('syncImport')}</h3><p class="aHint">${t('syncExplain')}</p>${filePickerMarkup({multiple:true,accept:'.jsonl'})}
    <div class="aImportState"><p role="status"></p><progress aria-label="${safe(t('importArchive'))}" hidden></progress>
    ${button('importFiles',t('importArchive'),'archive','isBlue','','disabled')}</div>`:''}`
   if(!usable)return
   const upload=body.querySelector('[data-lib=importFiles]')
   picker=mountFilePicker(body.querySelector('[data-file-picker]'),{
    validate:file=>!/^rollout-.+\.jsonl$/i.test(file.name)?t('format'):'',
    onChange:files=>{
     upload.disabled=!files.length
     el.querySelector('.aError').hidden=true
    }
   })
   picker.replace(staged)
   upload.disabled=!staged.length
  }
  body.onclick=async e=>{
   const b=e.target.closest('button[data-lib]');if(!b||importing)return
   if(b.dataset.lib==='importFiles'){await run(el,b,importFiles);b.disabled=!picker?.files().length;return}
   run(el,b,async()=>{
    if(b.dataset.lib==='syncOff')await send('sync-device',{enable:'0'})
    if(b.dataset.lib==='switch')await send('capture',{enable:b.dataset.val})
    await render(b.dataset.lib!=='status')
   })
  }
  async function importFiles(){
   const files=picker.files()
   if(!files.length)return
   importing=true
   const selection=body.querySelector('[data-file-picker]')
   const progress=body.querySelector('progress'),status=body.querySelector('[role=status]')
   const controls=body.querySelectorAll('button:enabled')
   selection.inert=true
   controls.forEach(b=>b.disabled=true)
   try{
    for(const [i,file] of files.entries()){
     if(!el.open)return
     let started=false
     const count={i:i+1,n:files.length}
     progress.removeAttribute('value')
     progress.hidden=false
     status.textContent=t('archiveChecked',count)
     try{
      await transfer(file,el,(done,total)=>{
       if(!el.open)return
       progress.max=total
       progress.value=done
       status.textContent=t('archiveMessages',{...count,done,total})
      },()=>{started=true},cycle)
      if(el.open)picker.replace(files.slice(i+1))
     }catch(e){
      progress.hidden=true
      status.textContent=t('archiveFailed',{i:i+1,file:file.name,n:i,left:files.length-i-1})+(started?' '+t('archiveRetry'):'')
      if(e.code==='api.archive_changed'||e.code==='api.archive_inactive'){
       status.insertAdjacentHTML('beforeend',button('status',t('readAgain'),'refresh'))
      }
      throw e instanceof SyntaxError?Error(t('format')):e
     }
    }
    progress.hidden=true
    status.textContent=t('savedFile',{n:files.length})
   }finally{
    importing=false
    selection.inert=false
    controls.forEach(b=>b.disabled=false)
   }
  }
  await run(el,null,render)
 }
 async function renderMap(){
  const here=host.querySelector('.aContent')
  graph?.destroy()
  graph=KnowledgeMap(here,{api:send,focus:S.focus,t,icon,esc,button,symbol,read:async uri=>{
   const data=await send('read',{role:'owner',uri})
   return {context:{type:data.kind==='report'?'report':'library',id:uri},html:`<h2>${safe(data.title)}</h2><div class="aBody">${markdown(briefingBody(data),uri,'owner',data.title)}</div>`}
  }})
  await graph.load()
 }
 function change(e){
  const key=e.target.dataset.pick
  if(!key)return
  const v=e.target.value
  if(key==='revision'){
   const row=S.detail
   e.target.value=row.history.i
   return run(host,e.target,()=>versions(row,'choose',+v))
  }
  if(key==='segment')return read(S.detail,{segment:v,page:1})
  if(key==='sort'||key==='author'){S[key]=v;return refresh(true)}
 }
 function cite(b){
  const area=b.closest('.aBody')
  const item=area?.querySelectorAll('.aSources p')[+b.dataset.val]
  if(item){item.scrollIntoView({block:'nearest'});item.querySelector('button,a')?.focus({preventScroll:true})}
 }
 async function click(e){
  const b=e.target.closest('[data-lib]')
  if(!b||b.disabled||!host?.contains(b))return
  const a=b.dataset.lib,v=b.dataset.val
  if(a==='retention')return trashSettings('cabinet',b)
  if(!a||a.startsWith('map-'))return
  const r=S.detail
  return run(host,b,async()=>{
   if(a==='row')return select(+v)
   if(a==='retry')return S.retryRead?read(S.retryRead.r,S.retryRead.params):refresh()
   if(a==='live')return read(r)
   if(a==='revisions'||a==='diff'||a==='earlier')return versions(r,a==='revisions'?'history':a)
   if(a==='issue'&&r?.issue)return Portal.detail(r.issue,b)
   if(a==='reset'){S.author='';S.kind='';S.query='';return refresh(true)}
   if(a==='compile')return jobs()
   if(a==='import')return archivePanel()
   if(a==='register')return skillForm()
   if(a==='view'||a==='related'){
    const next=a==='related'||v==='network'
    if(next===S.graph)return
    readEpoch++;S.loading=false;S.retryRead=null
    S.focus=a==='related'?r.uri:'';S.graph=next;S.reading=false
    if(!next){graph?.destroy();graph=null;if(!S.data)return refresh()}
    return draw()
   }
   if(a==='back'){
    readEpoch++;S.retryRead=null;S.loading=false
    if(S.trailDoc.length)return read(S.trailDoc.pop())
    S.reading=false;S.detail=null;S.selected=null;return draw()
   }
   if(a==='cite')return cite(b)
   if(a==='ref'){
    if(S.graph)return graph?.read(v)
    if(S.detail)S.trailDoc.push(S.detail)
    return read({role:b.dataset.owner||'owner',uri:v})
   }
   if(a==='shelf'){
    const [role,key]=v.split(':')
    S.role=role;S.query='';S.kind='';S.author='';S.folder='';S.trail=[]
    if(S.lock)S.filter=key
    else S.shelf=key
    if(S.narrow)S.hidden=true
    return refresh(true)
   }
   if(a==='kind'){S.kind=v;return refresh(true)}
   if(a==='folder'){
    S.trail=S.trail.slice(0,+v+1);S.folder=S.trail.at(-1)?.uri||'';S.query=''
    return refresh(true)
   }
   if(a==='expand'){S.reading=!S.reading;draw();host.querySelector('[data-lib=expand]')?.focus({preventScroll:true});return}
   if(a==='folders'){S.hidden=!S.hidden;return draw()}
   if(a==='add'&&S.lock&&!S.data)return
   if(a==='add'||a==='edit')return S.lock?vaultForm(a==='edit'?r:null):documentForm(a==='edit'?r:null)
   if(!r)return
   if(a==='copyNote')return copy(r.content)
   if(a==='checkDelivery'){
    const next=await send('read',{uri:r.uri,role:r.role})
    if(S?.detail===r){S.detail=next;detail(true)}
    return
   }
   if(a==='forwardBriefing'){
    if(!await askConfirm(t('forwardBriefing'),t('confirmBriefing',{channel:({weixin:msg('ui.wechat'),feishu:msg('ui.feishu'),telegram:'Telegram'})[r.channel]||r.channel}),t('forwardBriefing')))return
    if(S?.detail!==r)return
    try{
     const reply=await send('forward-briefing',{uri:r.uri,role:r.role,tag:r.deliveryTag})
     if(S?.detail===r){r.delivery=reply.status;detail(true)}
    }catch(e){
     if(S?.detail===r){r.delivery='unconfirmed';detail(true);throw e}
    }
    return
   }
   if(a==='sessionReport')return sessionReport(r)
   if(a==='excerpt')return documentForm(null,r)
   if(a==='track'||a==='tracePage'){
    const node=host.querySelector('.aTrack')
    if(a==='track'&&!node.hidden){node.hidden=true;return}
    node.hidden=false;return track(r,node,+v||1)
   }
   if(a==='segmentPage')return read(r,{segment:r.segment,page:+v})
   if(a==='star'){
    const data=S.lock?{id:r.id,value:r.favorite?0:1}:{uri:r.uri,role:r.role,value:r.starred?0:1}
    await send('star',data)
    if(S?.detail!==r)return
    if(S.shelf==='stars'||S.filter==='stars')return refresh()
    if(S.lock)r.favorite=!!data.value;else r.starred=!!data.value
    const row=S.data.items.find(x=>S.lock?x.id===r.id:x.uri===r.uri)
    if(row)Object.assign(row,S.lock?{favorite:r.favorite}:{starred:r.starred})
    rows();detail(true);host.querySelector('[data-lib=star]')?.focus({preventScroll:true});return
   }
   if(a==='readShare'){
    let next
    try{next=await send('read',{uri:r.uri,role:r.role})}
    catch(e){
     if(b.isConnected)b.closest('.aProcess').querySelector('[role=status]').textContent=t('changed')+' · '+e.message
     return
    }
    if(S?.detail!==r)return
    S.detail=next
    detail(true)
    host.querySelector('[data-lib=share]')?.focus({preventScroll:true})
    return
   }
   if(a==='share'){
    if(!r.shared&&!r.documentTag)throw Error(msg('api.object_conflict'))
    const action=t(r.shared?'unshare':'share')
    if(!await askConfirm(action,t(r.shared?'stopShare':'grantShare'),action))return
    if(S?.detail!==r)return
    const next=await send('share',{uri:r.uri,role:r.role,value:r.shared?0:1,documentTag:r.documentTag})
    if(S?.detail!==r)return
    if(next.readPending){
     r.shared=next.shared
     delete r.documentTag
     r.shareReadPending=true
    }else S.detail=next
    detail(true)
    host.querySelector(next.readPending?'[data-lib=readShare]':'[data-lib=share]')?.focus({preventScroll:true})
    return
   }
   if(a==='copy')return copy(r.values[v])
   if(a==='protected')return protect(r,v)
   if(a==='history')return history(r)
   if(a==='grant')return grant(r)
   if(a==='delete'||a==='undelete'){
    const restore=a==='undelete',action=t(restore?'restore':'delete')
    if(!await askConfirm(action,t(restore?'undeletePrompt':'deletePrompt'),action))return
    try{await send(a,{id:r.id,version:r.version})}
    catch(e){
     if(S?.detail!==r)return
     await refresh(false,r.id)
     if(S&&host)problem(host,Error(e.message+' '+t('vaultRecheck')))
     return
    }
    if(S?.detail!==r)return
    if(restore)S.filter='all'
    await refresh(restore,restore?r.id:'')
    return notice(t(restore?'changed':'deleted'))
   }
   if(a==='verify'&&await askConfirm(t('verify'),t('verifyAsk'),t('verify'))){
    const response=await send('verify',{id:r.id,version:r.version})
    if(S?.detail===r)notice(t(response.matched?'verifiedModel':'verifyMissing'))
   }
  })
 }
 async function output(shelf){
  if(!S||S.lock||!derived.includes(shelf))return
  Object.assign(S,{shelf,role:'owner',author:'',query:'',folder:'',trail:[],kind:'',graph:shelf==='graph',focus:''})
  await refresh(true)
 }
 async function fromMember(author){
  if(!S||S.lock)return
  Object.assign(S,{author,query:'',role:'owner',shelf:'all',folder:'',trail:[],kind:'',graph:false})
  await refresh(true)
 }
 async function saved(query='',want='',direct=null){
  if(!S)return
  if(S.lock)S.filter='stars'
  else S.shelf='stars'
  Object.assign(S,{query,author:'',role:'owner',folder:'',trail:[],kind:'',graph:false})
  await refresh(true,want,direct)
 }
 async function locate(r){
  if(!S||!r)return
  const id=r.id||r.uri
  if((r.starred||r.favorite)&&!r.matchLine)await saved(r.title||r.name||'',id,r)
  else{
   Object.assign(S,{author:'',query:'',role:'owner',shelf:'all',filter:'all',folder:'',trail:[],kind:'',graph:false,focus:''})
   if(r.kind==='memory'||r.uri?.startsWith('viking://user/owner/memories/'))S.shelf='memory'
   if(!S.lock&&r.role&&r.role!=='owner'){
    S.role=r.role
    S.shelf=r.uri?.includes('/resources/notebook/')?'notebook':r.kind==='session'?'sessions':r.kind==='skill'?'skills':r.kind==='entity'?'peers':'memory'
   }
   if(r.name)S.query=r.name
   else if(r.title&&S.role==='owner')S.query=r.title
   await refresh(true,id,r)
  }
 }
 async function documentAt(uri,valid,report=false){
  const ctx=S
  await locate({uri,role:'owner',kind:report?'report':'knowledge'})
  if(valid()&&ctx===S&&S?.detail?.uri===uri&&(!report||S.detail.kind==='report'))return host.querySelector('.aArticle')
 }
 async function reports(){
  await output('briefing')
  return S?.shelf==='briefing'&&S.data&&host.querySelector('.aContent')
 }
 function current(){
  if(S?.graph)return graph?.current?.()||null
  if(!S||S.lock||!S.detail?.uri||S.narrow&&!host.classList.contains('aMobileArticle'))return null
  return {type:S.detail.kind==='report'?'report':'library',id:S.detail.uri}
 }
 function bookmark(){
  if(!S||S.lock)return
  const {role,shelf,author,query,folder,trail,kind,focus,sort,page,size,filter,reading}=S
  const map=S.graph?graph?.bookmark():null,history=S.trailDoc.slice()
  const row=S.detail
  const position=host.querySelector('.aArticle')?.scrollTop??S.articleTop
  const list=host.querySelector('.aRows')?.scrollTop??S.listTop
  const learning=!!(modal?.open&&modal.querySelector('[data-learning]'))
  return async valid=>{
   Object.assign(S,{role,shelf,author,query,folder,trail,kind,graph:false,focus,sort,page,size,filter})
   await refresh(false,row?.uri,row)
   if(!valid()||!S)return
   S.trailDoc=history
   if(row?.history&&S.detail?.uri===row.uri){
    const version=row.history.items[row.history.i]
    const fresh=S.detail
    if(fresh.editable){
     const result=await send('revisions',{uri:row.uri,revision:version.id,before:version.before,diff:row.history.diff!=null?'1':'0'})
     if(!valid()||S?.detail!==fresh)return
     fresh.history={...row.history,content:result.content,diff:result.diff}
    }
   }
   if(!S.narrow)S.reading=reading
   if(S.detail)draw()
   if(position&&host.querySelector('.aArticle'))host.querySelector('.aArticle').scrollTop=position
   if(list&&host.querySelector('.aRows'))host.querySelector('.aRows').scrollTop=list
   if(map){
    S.graph=true;S.reading=false
    await draw()
    if(!valid())return
    await graph?.restore(map)
    if(!valid())return
   }
   if(learning){
    const toggle=await jobs()
    if(valid()&&toggle?.isConnected){
     if(toggle.tabIndex<0)toggle.tabIndex=-1
     toggle.focus({preventScroll:true});toggle.scrollIntoView({block:'nearest'})
    }
   }
  }
 }
 return {archiveSource,filePickerMarkup,mountFilePicker,current,bookmark,documentAt,reports,reportAt:(uri,valid)=>documentAt(uri,valid,true),page,mount,leave,markdown,locate,pager,bindPages,saved,fromMember,output,jobs}
})()
