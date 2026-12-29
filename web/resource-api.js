'use strict'
window.ResourceAPI=(()=>{
 const call=(action,data={})=>api('resources/'+action,data)
 const url=(id,download=false)=>'/api/resources/'+id+(download?'?download=1':'')
 function upload(file,onProgress,source,group){
  return new Promise((resolve,reject)=>{
   if(!file.size||file.size>32*1024*1024)return reject(Error(msg('ui.asset_size')))
   const xhr=new XMLHttpRequest()
   xhr.open('POST','/api/resources/upload')
   xhr.responseType='json'
   xhr.setRequestHeader('Accept-Language',locale)
   xhr.setRequestHeader('Content-Type','application/octet-stream')
   xhr.setRequestHeader('X-Cogniva','1')
   if(source==='avatar')xhr.setRequestHeader('X-Resource-Source',source)
   if(Number.isInteger(group)&&group>=0)xhr.setRequestHeader('X-Resource-Group',String(group))
   xhr.setRequestHeader('X-File-Name',encodeURIComponent(file.name))
   xhr.upload.onprogress=e=>{if(e.lengthComputable)onProgress?.(Math.floor(e.loaded*100/e.total),e.loaded)}
   xhr.upload.onload=()=>onProgress?.(100,file.size)
   xhr.onerror=xhr.onabort=()=>reject(Error(msg('ui.cannot_reach_your_workspace_check_the_connection')))
   xhr.onload=()=>{
    if(xhr.status===200&&xhr.response?.id)return resolve(xhr.response)
    reject(Error(xhr.response?.error||msg('ui.action_failed_try_again')))
    if(xhr.status===401)api('session').catch(()=>{})
   }
   xhr.send(file)
  })
 }
 const types=['image','document','media','other']
 const avatarType=/\.(jpe?g|png|webp)$/i
 const avatarLimit=10*1024*1024
 const t=(key,vars)=>msg('res.'+key,vars)
 function size(bytes){
  const unit=bytes>=1048576?'MB':bytes>=1024?'KB':'B'
  const amount=bytes/({MB:1048576,KB:1024,B:1}[unit])
  return new Intl.NumberFormat(locale,{maximumFractionDigits:1}).format(amount)+' '+unit
 }

 function choose(parent,onSelect,{avatar=false,files=[]}={}){
  if(!parent.open||document.querySelector('.assetChooser[open]'))return
  const dialog=document.createElement('dialog')
  dialog.className='assetChooser'
  dialog.setAttribute('aria-labelledby','assetChooserTitle')
  const searchLabel=msg(avatar?'ui.find_image':'res.search')
  const view={sort:'date',direction:'desc',list:false}
  dialog.innerHTML=`<header><h2 id="assetChooserTitle">${t('title')}</h2>
   <div><button type="button" class="primary" data-action="browse">${icon('resourceUpload',16)}${t('upload')}</button>
   <button type="button" class="link assetClose" data-action="close" aria-label="${msg('ui.close')}">${icon('close',17)}</button></div>
   </header>
   <div class="assetTools">
    <label class="assetSearch">${icon('search',16)}<input type="search" aria-label="${searchLabel}" placeholder="${searchLabel}"></label>
    <select name="group" aria-label="${t('groups')}"><option value="">${msg('lib.all')}</option></select>
    ${avatar?'':`<select name="type" aria-label="${t('type')}">${['',...types].map(type=>`<option value="${type}">${t(type||'allTypes')}</option>`).join('')}</select>`}
    <div class="assetControls">${ResourceUI.controls()}</div>
   </div>
   <div class="assetResults"><div class="assetGrid"><div class="assetUploads"></div><div class="assetItems"></div></div>
   <p class="assetEmpty" role="status"></p><button type="button" class="link assetMore" data-action="list-retry" hidden>${t('retry')}</button><button type="button" class="link assetMore" data-action="more" hidden>${t('pickerMore')}</button></div>
   <footer><span class="assetStatus" role="status"></span><div>
    <button type="button" class="link" data-action="close">${t('cancel')}</button>
    <button type="button" class="primary" data-action="use" disabled>${avatar?msg('ui.next'):t('pickerUse')}</button></div></footer>
   <input type="file" multiple hidden ${avatar?'accept=".jpg,.jpeg,.png,.webp"':''}>
   <div class="assetDrop" hidden>${t('pickerDrop')}</div>`
  const find=query=>dialog.querySelector(query)
  const grid=find('.assetItems'),queue=find('.assetUploads'),note=find('.assetStatus')
  const group=find('[name=group]'),type=find('[name=type]'),search=find('[type=search]')
  const drop=find('.assetDrop'),fileInput=find('[type=file]'),use=find('[data-action=use]')
  const browse=find('[data-action=browse]'),closers=dialog.querySelectorAll('[data-action=close]')
  let items=[],tags=new Map(),chosen=null,limit=48,loading=false,loadError='',selecting=false
  let dragCount=0,uploading=false,listVersion=0
  const waiting=[]
  const completed=new Set()
  const urls=new Set()
  const eligible=f=>!f.gone&&(!avatar||f.type==='image'&&avatarType.test(f.name)&&f.bytes<=avatarLimit)
  const picked=()=>items.find(f=>f.id===chosen&&eligible(f))
  function showSelection(){
   const item=picked()
   use.disabled=uploading||selecting||!item
   browse.disabled=selecting
   for(const button of closers)button.disabled=uploading
   note.textContent=uploading?msg('ui.working_2'):selecting?t('loading'):item?.name||''
   for(const button of grid.querySelectorAll('[data-id]')){
    button.disabled=selecting
    button.setAttribute('aria-pressed',Number(button.dataset.id)===chosen)
   }
  }
  function draw(){
   const q=search.value.trim().toLocaleLowerCase(locale)
   const matches=f=>[f.name,...(f.tags||[]).map(id=>tags.get(id)||'')].some(value=>value.toLocaleLowerCase(locale).includes(q))
   const files=ResourceUI.sort(items.filter(f=>eligible(f)&&(!group.value||Number(group.value)===f.group)
     &&(!type?.value||type.value===f.type)&&matches(f)),view)
   grid.innerHTML=files.slice(0,limit).map(f=>`<button type="button" class="assetTile${completed.has(f.id)?' assetSaved':''}" data-id="${f.id}" title="${esc(f.name)}">
    <span class="assetPreview">${f.type==='image'?'<img alt="" loading="lazy" src="'+url(f.id)+'">':icon(f.type==='document'?'doc':'archive',24)}</span>
    <span class="assetMeta"><strong>${esc(f.name)}</strong><small>${size(f.bytes)}</small></span><span class="assetSelected">${icon('check',13)}</span>
   </button>`).join('')
   const empty=find('.assetEmpty')
   empty.hidden=!loadError&&(!!files.length||!!queue.children.length)
   empty.textContent=loading?t('loading'):loadError||t(q||group.value||type?.value?'noMatch':'empty')
   find('[data-action=more]').hidden=files.length<=limit
   find('[data-action=list-retry]').hidden=!loadError||loading
   showSelection()
  }
  async function refresh(){
   const token=++listVersion
   loading=true;draw()
   try{
    const data=await call('list')
    if(!dialog.open||token!==listVersion)return
    items=data.items
    tags=new Map(data.tags.map(tag=>[tag.id,tag.name]))
    const active=group.value
    group.length=1
    const append=(parent,depth)=>{
     for(const row of data.groups.filter(g=>g.id&&g.parent===parent)){
      group.add(new Option('　'.repeat(depth)+row.name,row.id))
      append(row.id,depth+1)
     }
    }
    group.add(new Option(t('default'),'0'))
    append(0,0)
    group.value=Array.from(group.options).some(option=>option.value===active)?active:''
    loadError=''
   }catch(err){if(token===listVersion)loadError=err.message}
   finally{if(token===listVersion){loading=false;if(dialog.open)draw()}}
  }
  const reset=()=>{limit=48;find('.assetResults').scrollTop=0;draw()}
  ResourceUI.bindControls(find('.assetControls'),view,()=>{
   find('.assetGrid').classList.toggle('assetList',view.list)
   draw()
  })
  const close=()=>{if(dialog.open)dialog.close()}
  parent.addEventListener('close',close,{once:true})
  dialog.oncancel=e=>{if(uploading)e.preventDefault()}
  dialog.onclose=()=>{
   parent.removeEventListener('close',close)
   for(const source of urls)URL.revokeObjectURL(source)
   urls.clear()
   dialog.remove()
  }
  async function confirm(){
   const f=picked()
   if(!f||selecting)return
   selecting=true;showSelection()
   let failure
   try{
    let blob
    if(avatar){
     const result=await fetch(url(f.id))
     if(!result.ok)throw Error(msg('ui.use_a_valid_jpg_png_or_webp'))
     blob=await result.blob()
    }
    if(!dialog.open||!parent.open)return
    close();await onSelect(f,blob)
   }catch(err){failure=err.message}
   finally{
    selecting=false
    if(dialog.open){
     showSelection()
     if(failure)note.textContent=failure
    }
   }
  }
  function release(entry){
   if(entry.source&&urls.delete(entry.source))URL.revokeObjectURL(entry.source)
   entry.row.remove()
  }
  function update(entry,percent,status,caption){
   ResourceUI.updateProgress(entry.art,percent,status)
   entry.status.textContent=caption
  }
  async function preview(entry){
   const {art,file}=entry
   if(!art.classList.contains('rProgressImage'))return false
   try{
    (await createImageBitmap(file)).close()
    if(!dialog.open)return false
    entry.source=URL.createObjectURL(file)
    urls.add(entry.source)
    art.style.setProperty('--r-art','url("'+entry.source+'")')
    return true
   }catch{return false}
  }
  async function drain(){
   if(uploading)return
   uploading=true
   showSelection()
   let savedAny=false
   while(dialog.open&&waiting.length){
    const entry=waiting.shift()
    const {file,actions}=entry
    actions.hidden=true
    update(entry,null,'uploading',t('sending'))
    try{
     if(avatar&&(!avatarType.test(file.name)||!file.size||file.size>avatarLimit))throw Error(msg('ui.use_a_valid_jpg_png_or_webp'))
     const validImage=!!entry.source||await preview(entry)
     if(!dialog.open)break
     if(avatar&&!validImage)throw Error(msg('ui.use_a_valid_jpg_png_or_webp'))
     const saved=await upload(file,(percent,loaded)=>{
      if(dialog.open)update(entry,percent,percent===100?'saving':'uploading',percent===100?t('saving'):size(loaded)+' / '+size(file.size))
     },avatar?'avatar':undefined)
     if(!dialog.open)break
     const original=items.find(f=>f.id===saved.id)
     if(original)items=items.map(f=>f===original?{...f,...saved,gone:false}:f)
     else items=[{...saved,bytes:file.size,created:Math.floor(Date.now()/1000),tags:[]},...items]
     if(chosen===null)chosen=saved.id
     search.value='';group.value=''
     if(type)type.value=''
     completed.add(saved.id)
     setTimeout(()=>completed.delete(saved.id),420)
     savedAny=true
     release(entry)
     draw()
    }catch(err){
     if(!dialog.open)break
     update(entry,null,'failed',err.message)
     actions.hidden=false
    }
   }
   uploading=false
   if(dialog.open){
    showSelection()
    if(savedAny)await refresh()
   }
  }
  function enqueue(files){
   if(selecting||!files.length)return
   for(const file of files){
    const row=document.createElement('article')
    row.className='assetUpload'
    const image=avatarType.test(file.name)&&file.size>0&&file.size<=(avatar?avatarLimit:32*1024*1024)
    row.innerHTML=`<div class="assetPreview ${image?'rProgressImage':'rProgressFile'}">${image?'':icon('doc',24)}
     ${ResourceUI.progress()}</div><div class="assetMeta">
     <strong title="${esc(file.name)}">${esc(file.name)}</strong><small></small>
     <div class="assetActions" hidden><button type="button" class="link">${t('retry')}</button>
     <button type="button" class="link" title="${esc(t('removeFromUpload'))}" aria-label="${esc(t('removeFromUpload'))}">${t('remove')}</button></div></div>`
    const art=row.querySelector('.assetPreview')
    const entry={row,file,art,status:row.querySelector('small'),actions:row.querySelector('.assetActions'),source:''}
    const [retry,remove]=entry.actions.querySelectorAll('button')
    retry.onclick=()=>{
     entry.actions.hidden=true
     update(entry,null,'idle',t('pendingUpload'))
     waiting.push(entry);drain()
    }
    remove.onclick=()=>{release(entry);draw()}
    queue.append(row)
    update(entry,null,'idle',t('pendingUpload'))
    waiting.push(entry)
   }
   find('.assetResults').scrollTop=0
   drain();draw()
  }
  dialog.onclick=e=>{
   const button=e.target.closest('button')
   if(!button||button.disabled)return
   switch(button.dataset.action){
    case 'browse':fileInput.click();break
    case 'close':close();break
    case 'use':confirm();break
    case 'list-retry':refresh();break
    case 'more':{
     const next=limit
     limit+=48;draw();grid.children[next]?.focus();break
    }
    default:
     if(button.dataset.id){chosen=Number(button.dataset.id);showSelection()}
   }
  }
  search.oninput=reset
  group.onchange=reset
  if(type)type.onchange=reset
  fileInput.onchange=()=>{
   const files=[...fileInput.files]
   fileInput.value=''
   enqueue(files)
  }
  dialog.ondragenter=e=>{
   if(!e.dataTransfer.types.includes('Files'))return
   e.preventDefault();dragCount++;drop.hidden=false
  }
  dialog.ondragover=e=>{if(e.dataTransfer.types.includes('Files'))e.preventDefault()}
  dialog.ondragleave=()=>{if(--dragCount<=0){dragCount=0;drop.hidden=true}}
  dialog.ondrop=e=>{
   if(!e.dataTransfer.files.length)return
   e.preventDefault();dragCount=0;drop.hidden=true
   enqueue([...e.dataTransfer.files])
  }
  document.body.append(dialog)
  dialog.showModal()
  refresh()
  if(files.length)enqueue(files)
 }

 function chooseImage(parent,select,files){
  return choose(parent,(item,blob)=>select(blob,String(item.id)),{avatar:true,files})
 }
 return {call,url,upload,choose,chooseImage}
})()
