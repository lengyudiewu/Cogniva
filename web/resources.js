'use strict'

window.Resources=(()=>{
 Object.assign(paths,{
  resourceGrid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  resourceUpload:'M12 16V3m-5 5 5-5 5 5M4 15v4q0 2 2 2h12q2 0 2-2v-4',
  resourceTag:'M3 4h8l10 10-7 7L4 11zM8 8h.1',
  resourceLink:'M10 14l4-4M8 11l-3 3a4 4 0 0 0 6 6l3-3M16 13l3-3a4 4 0 0 0-6-6l-3 3'
 })
 const t=(key,vars)=>msg('res.'+key,vars)
 const safe=value=>esc(String(value??''))
 const $res=(selector,within)=>within?.querySelector(selector)
 const types=['image','document','media','other']
 const scopes={all:'resourceGrid',fav:'star',free:'archive',trash:'trash'}
 const PAGE_SIZE=24
 const acceptedImages=/\.(avif|gif|jpe?g|png|webp)$/i
 let current=null, modal=null, notice=null
 function b(action,key,iconName='',style='',value='',extra=''){
  const tooltip=style.includes('aIcon')?` aria-label="${safe(t(key))}" title="${safe(t(key))}"`:''
  return `<button type="button" class="aBtn ${style}" data-r="${action}" data-v="${safe(value)}"${tooltip} ${extra}>${iconName?icon(iconName,16):''}${tooltip?'':safe(t(key))}</button>`
 }
 function option(value,label,chosen){
  return `<option value="${safe(value)}" ${String(chosen)===String(value)?'selected':''}>${safe(label)}</option>`
 }
 const size=bytes=>new Intl.NumberFormat(locale,{maximumFractionDigits:1}).format(bytes>=1048576?bytes/1048576:bytes>=1024?bytes/1024:bytes)+' '+(bytes>=1048576?'MB':bytes>=1024?'KB':'B')
 const ext=name=>name.match(/\.([^.]+)$/)?.[1].toLowerCase()||''
 const groupLabel=(S,id)=>Number(id)===0?t('default'):S.groups.find(g=>g.id===id)?.name||t('default')
 const locationLabel=id=>t(id==='extra'?'extra':'local')
 const refLabel=(ref)=>{
  if(current?.refNames?.[ref])return current.refNames[ref]
  if(ref==='personal')return msg('ui.personal')
  if(ref==='workbench')return msg('ui.role_workbench')
  const id=ref.startsWith('member:')?ref.slice(7):''
  if(id){
   const rows=typeof state==='object'&&Array.isArray(state.members)?state.members:[]
   return rows.find(m=>m.id===id||m.agent===id)?.name||t('memberAvatar',{id})
  }
  return ref
 }
 function groupChildren(groups,parent){
  return groups.filter(g=>g.id!==0&&g.parent===parent).sort((a,b)=>a.name.localeCompare(b.name,locale))
 }
 function groupTree(groups,parent=0,depth=0){
  return groupChildren(groups,parent).flatMap(g=>[{...g,depth},...groupTree(groups,g.id,depth+1)])
 }
 const groupOptions=(S,value,excluded=new Set())=>[option(0,t('default'),value),...groupTree(S.groups).filter(g=>!excluded.has(g.id)).map(g=>option(g.id,'　'.repeat(g.depth)+g.name,value))].join('')
 const used=f=>!!f.refs.length
 function inScope(S,f){
  if(S.scope==='trash')return f.gone
  if(f.gone)return false
  switch(S.scope){
   case 'all':return true
   case 'fav':return f.fav
   case 'free':return !used(f)
   default:return f.group===S.scope
  }
 }
 function filtered(S){
  const q=S.query.trim().toLocaleLowerCase(locale)
  const tags=[...S.tagIds]
  const match=f=>!tags.length||(S.tagMode==='any'?tags.some(id=>f.tags.includes(id)):tags.every(id=>f.tags.includes(id)))
  const files=S.items.filter(f=>inScope(S,f)&&(!S.type||S.type===f.type)&&match(f)&&f.name.toLocaleLowerCase(locale).includes(q))
  return ResourceUI.sort(files,S)
 }
 function report(S,message){
  if(current!==S)return
  clearTimeout(notice)
  const box=$res('.aNotice',S.host)
  box.textContent=message
  box.hidden=false
  notice=setTimeout(()=>box.hidden=true,2800)
 }
 function page(){return '<div id="resourceDesk"></div>'}
 async function mount(){
  leave()
  const host=document.querySelector('#resourceDesk')
  if(!host)return
  const S=current={host,groups:[],items:[],tags:[],rules:[],locations:[],scope:'all',type:'',tagIds:new Set(),tagMode:'all',sort:'date',direction:'desc',query:'',page:1,list:false,selected:new Set(),folded:new Set(),menu:false,loading:false}
  host.innerHTML=`<div class="aNotice" role="status" hidden></div><div class="rTop rRow rBetween"><h1>${t('title')}</h1>
   <div class="rTools">${b('folders','groups','folder','aIcon rNarrow','','aria-expanded="false"')}${b('group-new','newGroup','plus','rNew')}${b('upload','upload','resourceUpload','isBlue')}</div></div>
   <div class="rSpace"><div class="rGroups" aria-label="${t('groups')}"><div class="rGroupContent"></div><div class="rGroupFooter"></div></div><div class="rResult">
   <div class="rHeading rRow rBetween"></div><div class="rBar">
    <label class="rSearch">${icon('search',16)}<input name="rSearch" type="search" aria-label="${t('search')}" placeholder="${t('search')}"></label>
    <button type="button" name="rTag" class="rTagButton" popovertarget="rTagFilter"><span class="rCut"></span>${icon('expand',16)}</button>
    <section popover="auto" id="rTagFilter" aria-label="${t('tags')}">
     <div class="rRow rBetween"><div class="rTagModes" role="group" aria-label="${t('tagMode')}">
      ${b('tag-mode','matchAll','','','all')}${b('tag-mode','matchAny','','','any')}
     </div>${b('clear-tags','clearTags','','link')}</div>
     <input type="search" name="rTagSearch" placeholder="${t('findTag')}" aria-label="${t('findTag')}" hidden>
     <div class="rTagOptions"></div><p class="rMuted" hidden>${t('noTagMatches')}</p>
     <button type="button" class="aBtn isBlue rShowMatches" popovertarget="rTagFilter" popovertargetaction="hide"></button>
    </section>
    ${ResourceUI.controls()}
   </div><div class="rScope rRow"></div><div class="rCollection"></div><div class="rPager rRow"></div>
   </div></div>`
  host.onclick=e=>click(S,e)
  host.onchange=e=>{
   if(e.target.name==='rTagChoice')toggleTag(S,Number(e.target.value))
  }
  ResourceUI.bindControls(host,S,field=>{
   if(field!=='list'){
    S.page=1
    $res('.rCollection',host).scrollTop=0
   }
   draw(S)
  })
  host.oninput=e=>{
   if(e.target.name==='rSearch'){S.query=e.target.value;reset(S)}
   if(e.target.name==='rTagSearch')findTags(S,e.target.value)
  }
  $res('#rTagFilter',host).onbeforetoggle=e=>{
   if(e.newState!=='open')return
   $res('[name=rTagSearch]',host).value=''
   findTags(S,'')
   $res('.rTagOptions',host).scrollTop=0
  }
  await refresh(S)
 }
 function leave(){
  clearTimeout(notice)
  modal?.close()
  current=null
 }
 function reset(S){
  S.selected.clear()
  S.page=1
  draw(S)
  $res('.rCollection',S.host).scrollTop=0
 }
 async function refresh(S){
  S.loading=true
  draw(S)
  try{
   const data=await ResourceAPI.call('list')
   if(current!==S||!S.host.isConnected)return false
   Object.assign(S,data)
   if(typeof S.scope==='number'&&S.scope!==0&&!S.groups.some(g=>g.id===S.scope))S.scope='all'
   S.tagNames=new Map(S.tags.map(x=>[x.id,x.name]))
   for(const id of S.tagIds)if(!S.tagNames.has(id))S.tagIds.delete(id)
   if(!S.tagIds.size)S.tagMode='all'
   const menu=$res('#rTagFilter',S.host)
   $res('[name=rTagSearch]',menu).hidden=S.tags.length<=10
   $res('.rTagOptions',menu).innerHTML=S.tags.map(tag=>
    `<label><input type="checkbox" name="rTagChoice" value="${tag.id}"><span>${safe(tag.name)}</span></label>`).join('')
   S.failure=''
   return true
  }catch(e){S.failure=e.message;return false}
  finally{S.loading=false;if(current===S)draw(S)}
 }
 function navigation(S){
  function entry(value,label,glyph,count,parent=false){
   const folder=glyph==='folder',selected=S.scope===value,expanded=!S.folded.has(value)
   const toggle=parent?`<button type="button" data-r="fold" data-node="${value}" class="rTwist" aria-expanded="${expanded}" aria-controls="rChildren-${value}" aria-label="${safe(label)}">${icon('next',14)}</button>`:''
   return `<div class="rTree${folder?' rFolder':''}${selected?' rCurrent':''}">${toggle}
    <button type="button" data-r="scope" data-v="${safe(value)}" title="${safe(label)}" aria-pressed="${selected}" class="aBtn">
     <span class="rNav">${icon(glyph,17)}<span class="rCut">${safe(label)}</span>${count?`<small>${count}</small>`:''}</span>
    </button></div>`
  }
  const counts=new Map()
  for(const f of S.items)if(!f.gone)counts.set(f.group,(counts.get(f.group)||0)+1)
  function branches(parent){
   const groups=groupChildren(S.groups,parent)
   if(!groups.length)return ''
   const nested=parent?` id="rChildren-${parent}" ${S.folded.has(parent)?'hidden':''}`:''
   return `<ul class="rBranches${parent?' rChildren':''}" role="list"${nested}>${groups.map(g=>{
    const children=branches(g.id)
    return `<li class="rBranch">${entry(g.id,g.name,'folder',counts.get(g.id),!!children)}${children}</li>`
   }).join('')}</ul>`
  }
  const area=$res('.rGroups',S.host)
  const content=$res('.rGroupContent',area)
  if(content.clientHeight)S.groupScroll=content.scrollTop
  area.classList.toggle('rShown',S.menu)
  content.innerHTML=[
   ...['all','fav','free'].map(k=>entry(k,t(k),scopes[k],S.items.filter(f=>!f.gone&&(k==='all'||k==='fav'&&f.fav||k==='free'&&!used(f))).length)),
   `<div class="rGroupHeader rRow rMuted">${t('groups')}${b('group-new','newGroup','plus','aIcon')}</div>`,
   entry(0,t('default'),'folder',counts.get(0)||0),
   branches(0)
  ].join('')
  if(content.clientHeight)content.scrollTop=S.groupScroll||0
  $res('.rGroupFooter',area).innerHTML=`<div class="rDisk">${b('tags-manager','manageTags','resourceTag')}${b('rules','rules','sliders')}${b('storage','storage','server')}</div><div class="rTrash">${entry('trash',t('trash'),scopes.trash,S.items.filter(f=>f.gone).length)}</div>`
  $res('[data-r=folders]',S.host).setAttribute('aria-expanded',String(S.menu))
 }
 function preview(f,showRefs=false){
  const suffix=ext(f.name)
  return `<span class="rThumb">${!f.gone&&f.type==='image'&&acceptedImages.test(f.name)?`<img src="${safe(ResourceAPI.url(f.id))}" alt="" loading="lazy">`:`<span class="rFormat" data-ext="${safe(suffix)}">${safe(suffix.toUpperCase().slice(0,5)||t('file'))}</span>`}${showRefs&&used(f)?`<span class="rUsed">${icon('resourceLink',13)} ${f.refs.length}</span>`:''}</span>`
 }
 function findTags(S,value){
  const q=value.trim().toLocaleLowerCase(locale)
  const menu=$res('#rTagFilter',S.host)
  let found=false
  for(const label of menu.querySelectorAll('label')){
   label.hidden=!label.textContent.toLocaleLowerCase(locale).includes(q)
   if(!label.hidden)found=true
  }
  $res('p',menu).hidden=found
 }
 function toggleTag(S,id){
  if(S.tagIds.has(id))S.tagIds.delete(id)
  else S.tagIds.add(id)
  if(!S.tagIds.size)S.tagMode='all'
  reset(S)
 }
 function tagFilter(S,count){
  const trigger=$res('[name=rTag]',S.host)
  trigger.hidden=!S.tags.length
  $res('.rBar',S.host).classList.toggle('rNoTags',trigger.hidden)
  if(trigger.hidden)return
  const menu=$res('#rTagFilter',S.host)
  const names=[...S.tagIds].map(id=>S.tagNames.get(id))
  const label=names.length>1?t('selectedTags',{n:names.length}):names[0]||t('allTags')
  const mode=t(S.tagMode==='all'?'matchAll':'matchAny')
  trigger.classList.toggle('rFiltered',!!names.length)
  $res('span',trigger).textContent=label
  trigger.title=names.length>1?mode+' · '+names.join(' · '):label
  trigger.setAttribute('aria-label',t('tags')+' · '+trigger.title)
  for(const input of menu.querySelectorAll('input[type=checkbox]'))input.checked=S.tagIds.has(Number(input.value))
  for(const button of menu.querySelectorAll('[data-r=tag-mode]'))button.setAttribute('aria-pressed',String(S.tagMode===button.dataset.v))
  $res('[data-r=clear-tags]',menu).disabled=!names.length
  $res('.rShowMatches',menu).textContent=t('showMatches',{n:count})
 }
 function fileTags(S,f){
  return f.tags.map(id=>S.tagNames.get(id)).filter(Boolean)
 }
 function tagLinks(S,f){
  if(!f.tags.length)return ''
  const ids=S.tagIds.size?[...f.tags.filter(id=>S.tagIds.has(id)),...f.tags.filter(id=>!S.tagIds.has(id))]:f.tags
  const more=ids.length-2
  return `<div class="rTagLinks">${ids.slice(0,2).map(id=>{
   const label=safe(S.tagNames.get(id))
   return `<button type="button" data-r="filter-tag" data-v="${id}" title="${label}" aria-label="${safe(t('filterTag',{name:S.tagNames.get(id)}))}" aria-pressed="${S.tagIds.has(id)}"><span class="rCut">${label}</span></button>`
  }).join('')}${more>0?`<button type="button" data-r="detail" data-v="${f.id}" title="${safe(fileTags(S,f).join(' · '))}" aria-label="${safe(t('detail'))}">+${more}</button>`:''}</div>`
 }
 function tile(S,f){
  const picked=S.selected.has(f.id)
  return `<article class="rItem ${picked?'rPicked':''}" data-resource="${f.id}">
   <button type="button" data-r="detail" data-v="${f.id}" class="rOpen" title="${safe(f.name)}">
    ${preview(f,true)}<span class="rDesc"><b class="rCut">${safe(f.name)}</b><small><span>${size(f.bytes)}</span><span class="rCut">${safe(groupLabel(S,f.group))}</span></small></span>
   </button>
   ${tagLinks(S,f)}
   ${b('pick',picked?'unpick':'pick',picked?'check':'resourceGrid','aIcon rCardBtn rCheck'+(picked?' isBlue':''),f.id,`aria-pressed="${picked}"`)}
   ${f.gone?'':b('favorite',f.fav?'unfavorite':'favorite','star','aIcon rCardBtn rFavorite'+(f.fav?' aStar':''),f.id,`aria-pressed="${f.fav}"`)}
   ${b('detail','detail','sliders','aIcon rCardBtn rMore',f.id)}
   </article>`
 }
 function draw(S){
  const rows=filtered(S), max=Math.max(1,Math.ceil(rows.length/PAGE_SIZE))
  const scope=S.scope,trash=scope==='trash', group=typeof scope==='number'
  const collection=$res('.rCollection',S.host)
  S.page=Math.min(S.page,max)
  const visible=rows.slice((S.page-1)*PAGE_SIZE,S.page*PAGE_SIZE)
  navigation(S)
  const uploadButton=$res('[data-r=upload]',S.host)
  uploadButton.hidden=trash
  uploadButton.disabled=S.loading||!!S.failure
  $res('.rHeading',S.host).innerHTML=`<div class="rRow"><h2>${safe(group?groupLabel(S,scope):t(scope))}</h2><span class="rMuted">${t('count',{n:rows.length})}</span>${trash?b('retention','retention','settings','aIcon'):''}${group&&scope?b('group-edit','editGroup','compose','aIcon',scope):''}</div>`
  tagFilter(S,rows.length)
  const bar=$res('.rScope',S.host)
  bar.classList.toggle('rBulk',!!S.selected.size)
  const pageSelected=visible.length>0&&visible.every(f=>S.selected.has(f.id))
  const selectPage=visible.length?b('select-page',pageSelected?'unselectPage':'selectPage'):''
  bar.innerHTML=S.selected.size?`<span>${t('selected',{n:S.selected.size})}</span>${selectPage}
   ${trash?b('restore','restore','refresh'):b('move','move','folder')+b('tags','tags','resourceTag')+b('classify','classify','sliders')}
   ${b(trash?'purge':'trash',trash?'purge':'delete','trash','danger')}${b('unselect','cancel')}`:
   ['',...types].map(k=>b('type',k||'allTypes','',S.type===k?'aSelected':'',k,`aria-pressed="${S.type===k}"`)).join('')+
   `<span class="rFill"></span>${selectPage}`
  const visual=S.loading?`<div class="aLoading" role="status">${t('loading')}</div>`:S.failure?`<div class="aError" role="alert">${safe(S.failure)} ${b('retry','retry')}</div>`:
   visible.length?`<div class="${S.list?'rList':'rGrid'}">${visible.map(f=>tile(S,f)).join('')}</div>`:
   `<div class="aEmpty"><i>${icon(trash?'trash':'folder',25)}</i><strong>${t(S.query||S.type||S.tagIds.size?'noMatch':trash?'emptyTrash':'empty')}</strong>${!trash&&!S.query&&!S.type&&!S.tagIds.size?b('upload','upload','resourceUpload','isBlue'):''}</div>`
  collection.innerHTML=visual
  const pager=$res('.rPager',S.host)
  pager.hidden=max<2
  pager.innerHTML=max<2?'':b('page','prev','prev','aIcon',S.page-1,S.page===1?'disabled':'')+`<span class="rMuted">${S.page} / ${max}</span>`+b('page','next','next','aIcon',S.page+1,S.page===max?'disabled':'')
 }

 function show(S,title,body,{submit,save='save',wide=false}={}){
  modal?.close()
  const el=document.createElement('dialog')
  el.className='aModal rModal'+(wide?' aWide':'')
  el.setAttribute('aria-labelledby','rDialogTitle')
  el.innerHTML=`<header><h2 id="rDialogTitle">${safe(title)}</h2>${b('close','close','close','aIcon')}</header>
   <div class="aModalBody">${submit?'<form>':''}${body}<div class="aError rError" role="alert" hidden></div>
   ${submit?`<footer>${b('close','cancel')}<button type="submit" class="aBtn isBlue">${safe(t(save))}</button></footer></form>`:''}</div>`
  const form=el.querySelector('form')
  if(submit)form.addEventListener('submit',async e=>{
   e.preventDefault()
   if(el.pending)return
   const fields=new FormData(form)
   await runDialog(el,()=>submit(fields,el))
  })
  el.querySelectorAll('[data-r=close]').forEach(x=>x.onclick=()=>{if(!el.pending)el.close()})
  el.addEventListener('cancel',e=>{if(el.pending)e.preventDefault()})
  el.addEventListener('close',()=>{if(modal===el)modal=null;el.remove()},{once:true})
  document.body.append(el)
  modal=el
  el.showModal()
  return el
 }
 function dialogError(el,e){
  const alert=el.querySelector('.rError')
  alert.hidden=false
  alert.textContent=e.message
 }
 async function runDialog(el,fn){
  if(el.pending)return
  el.pending=true
  const submit=el.querySelector('button[type=submit]')
  if(submit)submit.disabled=true
  el.querySelector('.rError').hidden=true
  try{await fn()}
  catch(e){if(el.isConnected)dialogError(el,e)}
  finally{
   el.pending=false
   if(submit&&el.isConnected)submit.disabled=false
   el.dispatchEvent(new Event('res-idle'))
  }
 }
 function chooseGroup(S,id){
  S.scope=id
  const parents=new Map(S.groups.map(g=>[g.id,g.parent]))
  for(let ancestor=parents.get(id);ancestor;ancestor=parents.get(ancestor))S.folded.delete(ancestor)
  S.type=''
  S.tagIds.clear()
  S.tagMode='all'
  S.query=''
  S.menu=false
  $res('[name=rSearch]',S.host).value=''
  reset(S)
 }
 async function change(S,action,args,el,after){
  const result=await ResourceAPI.call(action,args)
  if(current!==S)return
  S.selected.clear()
  if(el?.open)el.close()
  await refresh(S)
  if(current===S){
   after?.(result)
   report(S,t('saved'))
  }
 }
 function groupForm(S,row){
  const id=row?.id,excluded=new Set(id?[id,...groupTree(S.groups,id).map(g=>g.id)]:[])
  const parent=row?.parent??(typeof S.scope==='number'?S.scope:0)
  const el=show(S,t(id?'editGroup':'newGroup'),`<label><span>${t('groupName')}</span><input name="name" maxlength="60" required value="${safe(row?.name)}" autofocus></label>
   <label><span>${t('parent')}</span><select name="parent">${groupOptions(S,parent,excluded)}</select></label>
   ${id?`<div class="rTools">${b('delete-group','deleteGroup','trash','danger')}</div>`:''}`,
   {save:id?'save':'create',submit:(f,d)=>change(S,'group',{name:f.get('name').trim(),parent:Number(f.get('parent')),id},d,result=>chooseGroup(S,result.id))})
  $res('[data-r=delete-group]',el)?.addEventListener('click',()=>confirm(S,'deleteGroup',t('deleteGroupHelp',{name:row.name}),'delete',(f,d)=>change(S,'delete-group',{id},d,()=>chooseGroup(S,0))))
 }
 function confirm(S,title,copy,key,submit,extra=''){
  show(S,t(title),`<p>${safe(copy)}</p>${extra}`,{save:key,submit})
 }
 function names(rows,mapper=f=>f.name){
  return `<div class="rOptionList">${rows.map(f=>`<div class="rManage">${safe(mapper(f))}</div>`).join('')}</div>`
 }
 function details(S,f){
  const tags=fileTags(S,f)
  const el=show(S,t('detail'),`<div class="rDetail">${preview(f)}</div>
   <dl><dt>${t('name')}</dt><dd>${safe(f.name)}</dd><dt>${t('type')}</dt><dd>${t(f.type)} · ${size(f.bytes)}</dd>
   <dt>${t('group')}</dt><dd>${safe(groupLabel(S,f.group))}</dd><dt>${t('tags')}</dt><dd class="rAllTags">${tags.length?tags.map(name=>`<span>${safe(name)}</span>`).join(''):t('none')}</dd>
   <dt>${t('source')}</dt><dd>${t(f.source==='avatar'?'avatarSource':'uploaded')}</dd>
   <dt>${t('usedAt')}</dt><dd>${f.refs.length?f.refs.map(x=>safe(refLabel(x))).join('<br>'):t('free')}</dd></dl>
   <div class="rTools">
    ${f.gone?b('restore','restore','refresh')+b('purge','purge','trash','danger'):`<a class="aBtn rDownload" href="${safe(ResourceAPI.url(f.id,true))}" download>${icon('download',16)}${t('download')}</a>${b('move','move','folder')}${b('rename','rename','compose')}${b('tags','tags','resourceTag')}${b('trash','delete','trash','danger')}`}
   </div>`)
  el.addEventListener('click',e=>{
   const a=e.target.closest('[data-r]')?.dataset.r
   if(a==='rename')rename(S,f)
   else if(['restore','purge','move','tags','trash'].includes(a))bulk(S,a,[f])
  })
 }
 function rename(S,f){
  const dot=f.name.lastIndexOf('.'),name=dot>0?f.name.slice(0,dot):f.name
  show(S,t('rename'),`<label><span>${t('name')}</span><input name="name" required maxlength="160" value="${safe(name)}" autofocus></label>`,{submit:(v,d)=>change(S,'rename',{id:f.id,name:v.get('name').trim()},d)})
 }
 function bulk(S,action,rows){
  if(!rows.length)return
  const ids=rows.map(f=>f.id)
  if(action==='restore'){
   confirm(S,'restore',t('restoreHelp',{n:ids.length}),'restore',(f,d)=>change(S,'restore',{ids},d))
   return
  }
  if(action==='trash'||action==='purge'){
   const allowed=rows.filter(f=>!used(f)),blocked=rows.filter(used)
   const extra=blocked.length?`<h3>${t('usedKeep')}</h3>${names(blocked,f=>f.name+' · '+f.refs.map(refLabel).join('、'))}`:''
   if(!allowed.length){show(S,t('usedKeep'),names(blocked,f=>f.name+' · '+f.refs.map(refLabel).join('、')));return}
   const key=action==='purge'?'purge':'delete'
   confirm(S,key,t(action==='purge'?'purgeHelp':'trashHelp',{n:allowed.length}),key,
    (f,d)=>change(S,action,{ids:allowed.map(item=>item.id)},d),extra)
   return
  }
  if(action==='move'){
   show(S,t('move'),`<label><span>${t('group')}</span><select name="group">${groupOptions(S,rows[0].group)}</select></label>`,
    {save:'move',submit:(f,d)=>change(S,'move',{ids,group:Number(f.get('group'))},d)})
   return
  }
  if(action==='tags'){
   if(!S.tags.length){tagEditor(S,undefined,()=>bulk(S,'tags',rows));return}
   const all=S.tags.filter(v=>rows.every(f=>f.tags.includes(v.id))).map(x=>x.id)
   const mixed=S.tags.filter(v=>!all.includes(v.id)&&rows.some(f=>f.tags.includes(v.id))).map(x=>x.id)
   const el=show(S,t('tags'),`<div class="rOptionList">${S.tags.map(tag=>`<div class="rManage"><label><input type="checkbox" name="tag" value="${tag.id}" ${all.includes(tag.id)?'checked':''}>${safe(tag.name)}</label></div>`).join('')}</div>`,
    {submit:async (v,d)=>{
     const next=v.getAll('tag').map(Number)
     const uncheckedMixed=new Set([...d.querySelectorAll('input:indeterminate')].map(x=>Number(x.value)))
     if(!uncheckedMixed.size)await change(S,'tags',{ids,tags:next},d)
     else{
      for(const f of rows)await ResourceAPI.call('tags',{ids:[f.id],tags:[...new Set([...next,...f.tags.filter(id=>uncheckedMixed.has(id))])]})
      if(current===S){d.close();S.selected.clear();await refresh(S);report(S,t('saved'))}
     }
    }})
   for(const input of el.querySelectorAll('[name=tag]'))if(mixed.includes(Number(input.value)))input.indeterminate=true
   return
  }
  confirm(S,'classify',t('classifyHelp',{n:ids.length}),'classify',(f,d)=>change(S,'classify',{ids},d))
 }
 function manager(S,kind){
  const tags=kind==='tag'
  const rows=tags?S.tags:S.rules
  const itemLabel=row=>tags?row.name:t('ruleSummary',{field:t(row.field),value:ruleLabel(row.field,row.value),group:groupLabel(S,row.group)})
  const body=rows.length?`${tags?'':`<p class="rMuted">${t('ruleOrder')}</p>`}<div class="rOptionList">${rows.map(row=>`<div class="rManage rRow"><span class="rFill">${safe(itemLabel(row))}</span>
   ${b('edit','edit','compose','aIcon',row.id)}${b('remove','delete','trash','aIcon danger',row.id)}</div>`).join('')}</div>`:`<p class="rMuted">${t(tags?'noTags':'noRules')}</p>`
  const el=show(S,t(tags?'manageTags':'rules'),body+`<div class="rTools">${b('new',tags?'newTag':'newRule','plus','isBlue')}</div>`)
  el.addEventListener('click',e=>{
   const button=e.target.closest('[data-r]')
   if(!button)return
   const row=rows.find(x=>x.id===Number(button.dataset.v))
   const reopen=()=>manager(S,kind)
   if(['edit','new'].includes(button.dataset.r)){
    if(tags)tagEditor(S,row,reopen)
    else ruleEditor(S,row,reopen)
   }else if(button.dataset.r==='remove'&&row){
    confirm(S,'delete',t(tags?'deleteTagHelp':'deleteRuleHelp',{name:itemLabel(row)}),'delete',(f,d)=>change(S,tags?'delete-tag':'delete-rule',{id:row.id},d,reopen))
   }
  })
 }
 function tagEditor(S,row,after){
  show(S,t(row?'editTag':'newTag'),`<label><span>${t('tagName')}</span><input name="name" maxlength="60" required value="${safe(row?.name)}" autofocus></label>`,
   {save:row?'save':'create',submit:(f,d)=>change(S,'tag',{name:f.get('name').trim(),id:row?.id},d,after)})
 }
 function ruleLabel(field,value){
  return field==='type'?t(value):field==='source'?t(value==='avatar'?'avatarSource':'uploaded'):value
 }
 function ruleEditor(S,row,after){
  const field=row?.field||'type'
  const el=show(S,t(row?'editRule':'newRule'),`<label><span>${t('match')}</span><select name="field">${['type','source','name'].map(k=>option(k,t(k),field)).join('')}</select></label>
   <div class="rValue"></div><label><span>${t('group')}</span><select name="group">${groupOptions(S,row?.group??0)}</select></label>`,
   {save:row?'save':'create',submit:(f,d)=>change(S,'rule',{id:row?.id,field:f.get('field'),value:f.get('value').trim(),group:Number(f.get('group'))},d,after)})
  function condition(){
   const kind=$res('[name=field]',el).value, val=row?.field===kind?row.value:''
   const choices=kind==='type'?types:['upload','avatar']
   $res('.rValue',el).innerHTML=`<label><span>${t(kind==='name'?'nameContains':'value')}</span>${kind==='name'?
    `<input name="value" maxlength="160" required value="${safe(val)}">`:`<select name="value">${choices.map(v=>option(v,ruleLabel(kind,v),val)).join('')}</select>`}</label>`
  }
  $res('[name=field]',el).onchange=condition
  condition()
 }
 function disk(S){
  const occupied=S.items.reduce((sum,f)=>sum+f.bytes,0)
  const unused=S.items.filter(f=>!f.gone&&!used(f)).reduce((sum,f)=>sum+f.bytes,0)
  const el=show(S,t('storage'),`<dl><dt>${t('occupied')}</dt><dd>${size(occupied)}</dd><dt>${t('unusedSpace')}</dt><dd>${size(unused)}</dd>
   <dt>${t('current')}</dt><dd>${locationLabel(S.location)}</dd></dl>
   <label><span>${t('location')}</span><select name="location">${S.locations.map(x=>option(x.id,locationLabel(x.id)+(x.free==null?'':' · '+t('available',{size:size(x.free)})),S.location)).join('')}</select></label>
   <p class="rMuted">${t('migrateHelp')}</p>`,
   {save:'migrate',submit:async (f,d)=>{
    const location=f.get('location')
    if(location===S.location){d.close();return}
    const submit=$res('button[type=submit]',d)
    submit.textContent=t('migrating')
    try{await change(S,'storage',{location},d)}
    finally{submit.textContent=t('migrate')}
   }})
  const select=$res('select',el),button=$res('button[type=submit]',el)
  const sync=()=>button.disabled=select.value===S.location
  select.onchange=sync
  sync()
 }

 function upload(S){
  let pending=[]
  const byRule=S.rules.some(rule=>rule.field!=='source'||rule.value==='upload')
  const group=typeof S.scope==='number'?S.scope:byRule?-1:0
  const el=show(S,t('upload'),`<input type="file" multiple hidden><button type="button" class="rDrop">${icon('resourceUpload',29)}<span>${t('drop')}</span></button>
   <div class="rUploadList" aria-live="polite"></div><label><span>${t('group')} ${byRule?fieldHelp('resourceGroupHelp',t('uploadHelp')):''}</span>
   <select name="group">${byRule?option(-1,t('automatic'),group):''}${groupOptions(S,group)}</select></label>`,
   {save:'upload',submit:async(v,d)=>{
    let n=0,reused=0
    const chosen=Number(v.get('group'))
    for(const row of pending){
     if(current!==S||!d.open)return
     if(row.complete||row.invalid)continue
     row.error=''
     row.progress=null
     row.stage='uploading'
     row.status=t('sending')
     render()
     try{
      const saved=await ResourceAPI.upload(row.file,percent=>{
       if(current!==S||!d.open)return
       row.progress=percent
       row.stage=percent>=100?'saving':'uploading'
       row.status=percent>=100?t('saving'):''
       paintRow(row,list.children[pending.indexOf(row)])
      },'upload',chosen)
      row.complete=true
      row.status=t(saved.reused?'reused':'uploadSuccess')
      if(saved.reused)reused++
      else n++
     }catch(e){row.error=e.message;row.stage='failed'}
     render()
    }
    if(current!==S)return
    const valid=pending.filter(row=>!row.invalid)
    if(valid.length&&valid.every(row=>row.complete)&&valid.length===pending.length){
     d.close()
    }
    if(n||reused){await refresh(S);report(S,t('uploadDone',{n,reused}))}
   }})
  const picker=$res('input[type=file]',el),drop=$res('.rDrop',el),list=$res('.rUploadList',el)
  function paintRow(row,node){
   const art=$res('.rUploadArt',node)
   if(row.preview)art.style.setProperty('--r-art',`url(${row.preview})`)
   ResourceUI.updateProgress(art,row.progress,row.complete?'done':row.stage||'idle')
   const status=$res('.rUploadStatus',node)
   status.classList.toggle('rInvalid',Boolean(row.error))
   const label=row.error||row.status||(row.stage==='uploading'?size(row.file.size):t('pendingUpload')+' · '+size(row.file.size))
   if(status.textContent!==label)status.textContent=label
  }
  function render(){
   list.innerHTML=pending.map((row,i)=>`<div class="rUploadLine">
    <div class="rUploadArt ${row.preview?'rProgressImage':'rProgressFile'}">${row.preview?'':icon('doc',22)}${ResourceUI.progress()}</div>
    <span class="rFill"><b class="rCut">${safe(row.file.name)}</b><span class="rMuted rUploadStatus"></span></span>
    ${row.complete||el.pending?'':b('remove-upload','removeFromUpload','close','aIcon',i)}</div>`).join('')
   pending.forEach((row,i)=>paintRow(row,list.children[i]))
   $res('[type=submit]',el).disabled=el.pending||!pending.some(row=>!row.invalid&&!row.complete)
   $res('[name=group]',el).disabled=el.pending
  }
  function add(files){
   if(el.pending)return
   for(const file of files){
    if(!file.size||file.size>32*1024*1024){
     pending.push({file,invalid:true,error:t(file.size?'tooLarge':'emptyFile')})
    }else pending.push({file,preview:acceptedImages.test(file.name)?URL.createObjectURL(file):''})
   }
   render()
  }
  drop.onclick=()=>picker.click()
  picker.onchange=()=>{add([...picker.files]);picker.value=''}
  drop.ondragover=e=>{if(e.dataTransfer.types.includes('Files')){e.preventDefault();drop.classList.add('rDragging')}}
  drop.ondragleave=()=>drop.classList.remove('rDragging')
  drop.ondrop=e=>{e.preventDefault();drop.classList.remove('rDragging');add([...e.dataTransfer.files])}
  list.onclick=e=>{
   const button=e.target.closest('[data-r=remove-upload]')
   if(button&&!el.pending){
    const [row]=pending.splice(Number(button.dataset.v),1)
    if(row.preview)URL.revokeObjectURL(row.preview)
    render()
   }
  }
  el.addEventListener('close',()=>{for(const row of pending)if(row.preview)URL.revokeObjectURL(row.preview)},{once:true})
  el.addEventListener('res-idle',()=>{if(el.isConnected)render()})
  render()
 }
 async function click(S,e){
  if(current!==S)return
  const button=e.target.closest('[data-r]')
  if(!button||button.disabled)return
  const action=button.dataset.r,value=button.dataset.v,id=Number(value)
  if(action==='fold'){
   const node=Number(button.dataset.node)
   const close=!S.folded.has(node)
   if(close)S.folded.add(node);else S.folded.delete(node)
   button.setAttribute('aria-expanded',String(!close))
   $res('#rChildren-'+node,S.host).hidden=close
   return
  }
  const file=S.items.find(f=>f.id===id)
  if(S.menu&&action!=='folders'&&action!=='scope'){S.menu=false;navigation(S)}
  switch(action){
   case 'retention':return trashSettings('resources',button)
   case 'folders':S.menu=!S.menu;navigation(S);break
   case 'scope':chooseGroup(S,Number.isFinite(id)?id:value);break
   case 'tag-mode':S.tagMode=value;reset(S);break
   case 'clear-tags':{
    S.tagIds.clear()
    S.tagMode='all'
    $res('[name=rTagSearch]',S.host).value=''
    findTags(S,'')
    reset(S)
    $res('.rTagOptions input',S.host)?.focus()
    break
   }
   case 'filter-tag':{
    const fileId=button.closest('[data-resource]').dataset.resource
    toggleTag(S,id)
    const next=$res(`[data-resource="${fileId}"] [data-r=filter-tag][data-v="${id}"]`,S.host)
    const focus=next||$res('[name=rTag]',S.host)
    focus.focus({preventScroll:true})
    break
   }
   case 'page':S.page=id;draw(S);$res('.rCollection',S.host).scrollTop=0;break
   case 'type':S.type=value;reset(S);break
   case 'unselect':S.selected.clear();draw(S);break
   case 'select-page':{
    const start=(S.page-1)*PAGE_SIZE
    const visible=filtered(S).slice(start,start+PAGE_SIZE)
    const unset=visible.every(f=>S.selected.has(f.id))
    for(const f of visible)if(unset)S.selected.delete(f.id);else S.selected.add(f.id)
    draw(S);break
   }
   case 'pick':if(S.selected.has(id))S.selected.delete(id);else S.selected.add(id);draw(S);break
   case 'detail':if(file)details(S,file);break
   case 'favorite':
    if(file){
     button.disabled=true
     try{
      await ResourceAPI.call('favorite',{ids:[id],fav:!file.fav})
      if(current===S){
       if(S.scope==='fav')S.selected.delete(id)
       await refresh(S)
      }
     }catch(e){if(current===S)report(S,e.message)}
     finally{button.disabled=false}
    }
    break
   case 'storage':disk(S);break
   case 'rules':manager(S,'rule');break
   case 'tags-manager':manager(S,'tag');break
   case 'group-new':groupForm(S);break
   case 'group-edit':groupForm(S,S.groups.find(g=>g.id===id));break
   case 'upload':upload(S);break
   case 'retry':await refresh(S);break
   case 'move':case 'classify':case 'tags':case 'restore':case 'trash':case 'purge':
    bulk(S,action,S.items.filter(f=>S.selected.has(f.id)));break
  }
 }
 return {page,mount,leave}

})()
