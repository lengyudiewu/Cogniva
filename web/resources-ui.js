'use strict'

window.ResourceUI=(()=>{
 Object.assign(paths,{
  resourceArrows:'M7 4v16m-4-4 4 4 4-4M17 20V4l-4 4m4-4 4 4',
  resourceTiles:'M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2M12 3v18M3 12h18',
  resourceRows:'M3 4h5v5H3zM3 15h5v5H3zM12 5h9M12 9h6M12 16h9M12 20h6'
 })
 const t=key=>esc(msg('res.'+key))
 const sorts=['date','name','size','type']
 let nextMenu=0
 const defaultDirection=key=>key==='date'||key==='size'?'desc':'asc'

 function controls(){
  const menu='resourceOrder'+(++nextMenu)
  return `<div class="rPresentation"><div class="rSortControl">
   <button type="button" class="rFlipOrder">${icon('resourceArrows',16)}</button>
   <button type="button" class="rSortLabel" popovertarget="${menu}"><span></span>${icon('expand',14)}</button>
   <div id="${menu}" class="rOrderMenu" popover="auto" aria-label="${t('sort')}">
    ${sorts.map(key=>`<button type="button" data-r-sort="${key}">${t(key==='date'?'dateSort':key)}</button>`).join('')}
    <hr>
    <button type="button" data-r-dir="asc">${t('ascending')}</button>
    <button type="button" data-r-dir="desc">${t('descending')}</button>
   </div>
  </div><div class="rViewSwitch" role="group" aria-label="${t('viewMode')}">
   <button type="button" data-r-view="grid" aria-label="${t('grid')}" title="${t('grid')}">${icon('resourceTiles',17)}</button>
   <button type="button" data-r-view="list" aria-label="${t('list')}" title="${t('list')}">${icon('resourceRows',17)}</button>
  </div></div>`
 }
 function bindControls(host,state,update){
  const flip=host.querySelector('.rFlipOrder')
  const labelButton=host.querySelector('.rSortLabel')
  const menu=host.querySelector('.rOrderMenu')
  const views=host.querySelectorAll('[data-r-view]')
  const directionLabel=dir=>msg(dir==='asc'?'res.ascending':'res.descending')
  function sync(){
   const direction=directionLabel(state.direction)
   const nextDirection=directionLabel(state.direction==='asc'?'desc':'asc')
   const label=msg('res.flipOrder',{direction,next:nextDirection})
   const chosen=msg('res.sortLabel.'+state.sort+'.'+state.direction)
   labelButton.querySelector('span').textContent=chosen
   labelButton.setAttribute('aria-label',msg('res.sort')+' · '+chosen)
   for(const option of menu.querySelectorAll('button')){
    option.setAttribute('aria-pressed',String(state.sort===option.dataset.rSort||state.direction===option.dataset.rDir))
   }
   flip.title=label
   flip.setAttribute('aria-label',label)
   flip.dataset.direction=state.direction
   for(const view of views)view.setAttribute('aria-pressed',String(state.list===(view.dataset.rView==='list')))
  }
  flip.onclick=()=>{
   state.direction=state.direction==='asc'?'desc':'asc'
   sync()
   update('direction',state.direction)
  }
  menu.onclick=event=>{
   const option=event.target.closest('button')
   if(!option)return
   const {rSort,rDir}=option.dataset
   if(rSort&&rSort!==state.sort){
    state.sort=rSort
    state.direction=defaultDirection(rSort)
   }
   if(rDir)state.direction=rDir
   sync()
   menu.hidePopover()
   labelButton.focus({preventScroll:true})
   update(rSort?'sort':'direction',rSort||rDir)
  }
  menu.addEventListener('beforetoggle',event=>{
   if(event.newState!=='open')return
   const bounds=labelButton.parentElement.getBoundingClientRect()
   const above=bounds.top>innerHeight-bounds.bottom
   menu.style.inset=above?'auto auto '+(innerHeight-bounds.top+5)+'px 0':(bounds.bottom+5)+'px auto auto 0'
   menu.style.left=Math.max(6,Math.min(innerWidth-182,bounds.left))+'px'
   menu.style.maxHeight=Math.max(64,(above?bounds.top:innerHeight-bounds.bottom)-10)+'px'
  })
  for(const view of views)view.onclick=()=>{
   const list=view.dataset.rView==='list'
   if(list===state.list)return
   state.list=list
   sync()
   update('list',list)
  }
  sync()
 }

 function sort(items,state){
  const collator=new Intl.Collator(locale,{numeric:true,sensitivity:'base'})
  const direction=state.direction==='asc'?1:-1
  const comparing={
   date:(a,b)=>a.created-b.created,
   name:(a,b)=>collator.compare(a.name,b.name),
   size:(a,b)=>a.bytes-b.bytes,
   type:(a,b)=>collator.compare(msg('res.'+a.type),msg('res.'+b.type))
  }[state.sort]
  return [...items].sort((a,b)=>direction*(comparing(a,b)||(state.sort==='date'?a.id-b.id:collator.compare(a.name,b.name)||a.id-b.id)))
 }

 function progress(){
  return `<i class="rPreviewGray"></i><i class="rPreviewColor"></i><i class="rPreviewFront"></i>
   <div class="rTransfer" role="progressbar" aria-label="${t('upload')}" hidden>
    <svg viewBox="0 0 100 100" aria-hidden="true"><circle cx="50" cy="50" r="45"/><circle cx="50" cy="50" r="45" pathLength="100"/></svg>
    <span></span>
   </div>`
 }
 function updateProgress(art,percent,status='uploading'){
  const bar=art.querySelector('.rTransfer')
  const known=Number.isFinite(percent)
  const value=known?Math.max(0,Math.min(100,percent)):0
  art.dataset.progress=status
  const radius=value===100?151:Math.sqrt(value/100)*(96+.0046*value*value)
  art.style.setProperty('--rSpread',radius+'%')
  art.style.setProperty('--rGlow',String(Math.min(1,value/10,(100-value)/12)))
  art.style.setProperty('--rDash',String(value))
  bar.hidden=!['uploading','saving'].includes(status)
  bar.classList.toggle('rIndeterminate',!known)
  if(known)bar.setAttribute('aria-valuenow',String(Math.round(value)))
  else bar.removeAttribute('aria-valuenow')
  if(status==='saving')bar.setAttribute('aria-valuetext',msg('res.saving'))
  else bar.removeAttribute('aria-valuetext')
  bar.querySelector('span').textContent=known?Math.round(value)+'%':''
 }
 return {controls,bindControls,sort,progress,updateProgress}
})()
