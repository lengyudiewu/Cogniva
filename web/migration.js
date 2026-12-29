'use strict'
window.Migration=(()=>{
 const t=(k,args)=>msg('move.'+k,args)
 const call=(op,args={})=>api('migration/'+op,args)
 const button=(op,key)=>`<button type="button" class="aBtn" data-move="${op}">${t(key)}</button>`
 const owner=()=>`<label>${msg('cal.password')}<input type="password" name="password" autocomplete="current-password" required maxlength="256"></label>`
 const phrase=(name,key)=>`<label>${t(key)}<input type="password" name="${name}" autocomplete="off" required></label>`
 const submit=key=>`<button type="submit" class="aBtn isBlue">${t(key)}</button>`
 const actions=html=>`<div class="moveActions">${html}</div>`
 const scope=k=>msg('cal.'+k)
 const chunkSize=2*1024*1024

 function page(){
  return `<div id="migration" class="calForm">
   <div class="moveActions">${button('content','content')}${button('export','export')}${button('safe','safe')}${button('summary','info')}</div>
   <form data-form="migration" autocomplete="off" hidden></form>
   <div role="status" aria-live="polite"></div><p class="hAlert" role="alert" hidden></p>
  </div>`
 }

 async function records(){
  const data=await call('summary')
  const label=(prefix,k)=>msg(prefix+k)===prefix+k?k:msg(prefix+k)
  const rows={members:r=>[r.name,r.provider],models:r=>[roleLabel(r.role),r.id],compiled:r=>[label('lib.',r.job),r.count]}
  return `<h3>${t('info')}</h3><p>${t('reconnect')}</p>${Object.entries(rows).map(([key,values])=>
   `<details open><summary>${t(key)} (${data[key].length})</summary>
    ${data[key].map(row=>`<p>${esc(values(row).join(' · '))}</p>`).join('')}</details>`).join('')}
   ${actions(button('cancel','close'))}`
 }

 function summary(report,done=false){
  const {added,skipped,conflicts,items,warnings}=report
  return `<h3>${t(done?'result':'preview')}</h3>
   <p>${t(done?'added':'available',{added,skipped,conflicts,files:report.resourceFiles==null?'':t('fileCount',{n:report.resourceFiles})})}</p>
   ${items.length?`<details><summary>${t('kept')}</summary><p>${items.map(v=>esc(String(v))).join(' · ')}${conflicts>items.length?' …':''}</p></details>`:''}
   ${warnings.map(w=>`<p class="calNote">${esc(String(w).startsWith('api.')?msg(w):String(w))}</p>`).join('')}`
 }

 async function send(op,body,headers){
  const res=await fetch('/api/migration/'+op,{method:'POST',headers:{'Accept-Language':locale,'X-Cogniva':'1',...headers},body})
  if(res.status===401){await api('session');throw Error(msg('api.login_required'))}
  if(!res.ok){
   const data=await res.json().catch(()=>({}))
   throw Error(data.error||msg('api.operation_failed'))
  }
  return res
 }

 function mount(){
  const host=$('#migration'),form=host.querySelector('form')
  const notice=host.querySelector('[role=status]'),alert=host.querySelector('[role=alert]')
  const menu=host.firstElementChild
  let item={},uploadSource=null,mode='',proof='',selected=[],busy=false,picker=null
  const safe=()=>item.kind==='safe'
  const cancel=()=>button('cancel',item.id?'discard':'cancel')
  const field=k=>form.elements.namedItem(k)
  function show(next,html=''){
   mode=next
   notice.textContent=''
   menu.hidden=!!next
   form.hidden=!next
   form.innerHTML=html
   picker=null
  }
  function choose(kind){
   if(kind==='export'){
    show('export',`<h3>${t('export')}</h3><p>${t('secret')}</p>
     ${phrase('passphrase','newPhrase')}${phrase('repeat','repeat')}${owner()}
     ${actions(cancel()+submit('download'))}`)
   }else{
    show(kind,`<h3>${t(kind)}</h3><p>${t(kind==='safe'?'safeHint':'contentHint')}</p>
     ${Library.filePickerMarkup({accept:kind==='content'?'.zip,application/zip':''})}
     ${actions(cancel()+`<button type="submit" class="aBtn isBlue" disabled>${t('read')}</button>`)}`)
    picker=Library.mountFilePicker(form.querySelector('[data-file-picker]'),{
     onChange:files=>{
      form.querySelector('[type=submit]').disabled=!files.length
      alert.hidden=true
     }
    })
   }
  }
  function preview(){
   const names=item.scopes||[]
   const choices=names.map(k=>`<label class="calCheck"><input type="checkbox" name="scopes" value="${k}" ${selected.includes(k)?'checked':''}>${scope(k)}</label>`).join('')
   show('preview',`<h3>${t(item.kind)} · ${(item.size/1048576).toLocaleString(locale,{maximumFractionDigits:2})} MB</h3>
    ${item.partial?`<p role="alert">${msg('api.migration_partial')}</p>`:`<p>${t('resume')}</p>`}
    ${safe()?phrase('passphrase','phrase'):`<fieldset><legend>${t('select')}</legend><div class="calChecks">${choices}</div></fieldset>`}
    <p>${t('policy')}</p>${actions(cancel()+submit('preview'))}`)
  }
  function resume(data,initial=false){
   const changed=data.id&&(item.id?data.id!==item.id:!initial&&data.offset===data.size)
   if(data.id!==uploadSource?.id||data.kind!==uploadSource?.kind||data.size!==uploadSource?.file.size)uploadSource=null
   item=data
   proof=''
   if(!item.id){uploadSource=null;show('');return}
   if(changed){
    selected=[]
    show('replaced',`<p>${t('replaced')}</p>${actions(submit('openUpload'))}`)
    return
   }
   if(item.offset<item.size){
    show('partial',`<p>${t(uploadSource?'partial':'restart')}</p>${actions(cancel()+(uploadSource?submit('continue'):''))}`)
    return
   }
   uploadSource=null
   selected=item.partialScopes||(item.scopes||[]).filter(k=>k!=='settings')
   preview()
  }
  async function upload(){
   const {id,kind,file}=uploadSource
   const bar=document.createElement('progress')
   bar.max=file.size;bar.value=item.offset;bar.setAttribute('aria-label',t('upload'))
   notice.replaceChildren(t('upload'),bar)
   while(item.offset<file.size&&host.isConnected){
    const block=file.slice(item.offset,item.offset+chunkSize)
    const response=await send('chunk',block,{'Content-Type':'application/octet-stream','X-Upload-Id':item.id,'X-Offset':String(item.offset)})
    const next=await response.json()
    if(next.id!==id||next.kind!==kind||next.size!==file.size||next.offset!==item.offset+block.size)throw Error(msg('api.migration_offset'))
    item=next
    bar.value=item.offset
   }
   if(host.isConnected)resume(item)
  }
  async function download(){
   const passphrase=field('passphrase').value,password=field('password').value
   validatePhrase(passphrase)
   if(passphrase!==field('repeat').value)throw Error(msg('ui.passwords_do_not_match'))
   if(passphrase===password)throw Error(t('distinct'))
   field('password').value=''
   const res=await send('export',JSON.stringify({password,passphrase}),{'Content-Type':'application/json'})
   const blob=await res.blob()
   if(!host.isConnected)return
   if(!blob.size||blob.type!=='application/octet-stream'||blob.size!==Number(res.headers.get('Content-Length')))throw Error(msg('api.backup_corrupt'))
   const link=document.createElement('a')
   link.download='Cogniva-vault.enc';link.href=URL.createObjectURL(blob)
   link.click();setTimeout(()=>URL.revokeObjectURL(link.href),60000)
   show('');notice.textContent=t('downloaded')
  }
  function validatePhrase(value){
   if(value.trim()!==value||[...value].length<8||[...value].length>256)throw Error(t('phraseRule'))
  }
  function recheck(){
   show('recheck',`<p>${t('again')}</p>${actions(submit('recheck'))}`)
  }
  async function reloadSettings(){
   try{await latest();notice.querySelector('[data-move=reloadSettings]')?.remove()}
   catch{
    if(!notice.querySelector('[data-move=reloadSettings]'))notice.insertAdjacentHTML('beforeend',button('reloadSettings','refreshSettings'))
    throw Error(t('settingsSaved'))
   }
  }
  async function process(){
   if(mode==='export')return download()
   if(mode==='content'||mode==='safe'){
    const [file]=picker.files()
    if(!file)return
    uploadSource=null
    const created=await call('begin',{kind:mode,size:String(file.size)})
    // Only a successful begin can associate this File with a server upload.
    if(!created.id||created.kind!==mode||created.size!==file.size||created.offset!==0)throw Error(msg('api.migration_stale'))
    item=created
    uploadSource={id:item.id,kind:item.kind,file}
    if(!host.isConnected)return
    return upload()
   }
   if(mode==='recheck'||mode==='replaced')return resume(await call('status'))
   if(mode==='partial')return upload()
   if(mode==='preview'){
    if(safe())validatePhrase(field('passphrase').value)
    selected=Array.from(form.querySelectorAll('[name=scopes]:checked'),el=>el.value)
    if(!safe()&&!selected.length)throw Error(msg('api.migration_scope'))
   }
   const args={id:item.id,...(safe()?{passphrase:field('passphrase').value}:{scopes:selected.join(',')})}
   if(mode==='preview'){
    const report=await call('preview',args)
    if(!host.isConnected)return
    proof=report.proof
    // Keep the migration passphrase only in its original, hidden input until confirmation.
    const input=field('passphrase')
    const scopeText=safe()?t('safe'):selected.map(scope).join(' · ')
    show('apply',`<p>${scopeText}</p>${summary(report)}<p>${t('policy')}</p>${owner()}
     ${actions(cancel()+button('back','back')+submit('confirm'))}`)
    if(input){input.hidden=true;form.append(input)}
    return
   }
   const password=field('password').value
   field('password').value=''
   const report=await call('apply',{...args,proof,password})
   if(!host.isConnected)return
   item={}
   show('');notice.innerHTML=summary(report,true)
   if(selected.includes('settings'))await reloadSettings()
  }
  async function task(fn,op){
   if(busy)return
   busy=true;form.inert=menu.inert=true
   alert.hidden=true
   if(op!=='reloadSettings')notice.textContent=t('working')
   try{await fn()}
   catch(e){
    if(!host.isConnected)return
    const stale=e.code==='api.migration_stale',applying=mode==='apply'&&op!=='cancel'
    // Reauthentication happens before the server consumes the preview.
    const retryPassword=applying&&['api.password_wrong','api.too_many_attempts'].includes(e.code)
    if(mode==='recheck'||mode==='replaced')recheck()
    else if(!retryPassword&&(stale||item.id&&op==='cancel'||['content','safe','partial','apply'].includes(mode))){
     const data=await call('status').catch(()=>null)
     if(!host.isConnected)return
     const original=item.id
     if(!data)recheck()
     else if(data.id||original)resume(data)
     else notice.textContent=''
     if(applying&&(!data||data.id!==original)&&!stale)e=Error(t('uncertain'))
     else if(stale&&data&&!data.id)e=Error(t('expired'))
     else if(mode==='replaced'||data?.partial&&e.code==='api.migration_partial')return
    }
    alert.textContent=(safe()||mode==='safe')&&e.message===msg('api.backup_corrupt')?t('safeError'):
     e instanceof TypeError?msg('api.operation_failed'):e.message
    alert.hidden=false
   }finally{
    if(notice.textContent===t('working'))notice.textContent=''
    form.inert=menu.inert=false;busy=false
    if(host.isConnected&&mode&&!form.contains(document.activeElement)){
     const target=form.querySelector('input:not([hidden]), button[type=submit], button')
     target?.focus({preventScroll:true})
    }
   }
  }
  host.onclick=e=>{
   const op=e.target.closest('[data-move]')?.dataset.move
   if(!op)return
   task(async()=>{
    if(op==='reloadSettings')return reloadSettings()
    if(op==='cancel'){
     if(item.id)await call('cancel',{id:item.id})
     resume({})
    }else if(op==='back')preview()
    else if(op==='summary')show('summary',await records())
    else choose(op)
   },op)
  }
  form.onsubmit=e=>{e.preventDefault();e.stopPropagation();task(process)}
  mode='recheck'
  task(async()=>resume(await call('status'),true))
 }
 return {page,mount}
})()
