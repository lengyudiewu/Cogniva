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
   <div class="moveActions">${button('content','content')}${button('export','export')}${button('safe','safe')}${button('summary','records')}</div>
   <form data-form="migration" autocomplete="off" hidden></form>
   <div role="status" aria-live="polite"></div><p class="hAlert" role="alert" hidden></p>
  </div>`
 }

 async function records(){
  const data=await call('summary')
  const rows={members:r=>[r.name,r.provider],models:r=>[r.role,r.id],compiled:r=>[r.job,r.count]}
  return `<h3>${t('records')}</h3><p>${t('reconnect')}</p>${Object.entries(rows).map(([key,values])=>
   `<details open><summary>${t(key)} (${data[key].length})</summary>
    ${data[key].map(row=>`<p>${esc(values(row).join(' · '))}</p>`).join('')}</details>`).join('')}
   <p>${t('skills')}</p>${actions(button('cancel','close'))}`
 }

 function summary(report,done=false){
  const {added,skipped,conflicts,items,warnings}=report
  return `<h3>${t(done?'result':'preview')}</h3>
   <p>${t(done?'added':'available',{added,skipped,conflicts})}</p>
   ${items.length?`<p>${t('kept')}${items.map(v=>esc(String(v))).join(' · ')}${conflicts>items.length?' …':''}</p>`:''}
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
  let item={},file=null,mode='',proof='',selected=[],busy=false
  const safe=()=>item.kind==='safe'
  const cancel=()=>button('cancel',item.id?'discard':'cancel')
  const field=k=>form.elements.namedItem(k)
  function show(next,html=''){
   mode=next
   notice.textContent=''
   menu.hidden=!!next
   form.hidden=!next
   form.innerHTML=html
  }
  function choose(kind){
   if(kind==='export'){
    show('export',`<h3>${t('export')}</h3><p>${t('secret')}</p>
     ${phrase('passphrase','newPhrase')}${phrase('repeat','repeat')}${owner()}
     ${actions(cancel()+submit('download'))}`)
   }else{
    show(kind,`<h3>${t(kind)}</h3><p>${t(kind==='safe'?'safeHint':'contentHint')}</p>
     <label>${t('file')}<input type="file" required name="upload" ${kind==='content'?'accept=".zip,application/zip"':''}></label>
     ${actions(cancel()+submit('read'))}`)
   }
  }
  function preview(){
   const names=item.scopes||[]
   const choices=names.map(k=>`<label class="calCheck"><input type="checkbox" name="scopes" value="${k}" ${selected.includes(k)?'checked':''}>${scope(k)}</label>`).join('')
   show('preview',`<h3>${t(item.kind)} · ${(item.size/1048576).toLocaleString(locale,{maximumFractionDigits:2})} MB</h3>
    <p>${t('resume')}</p>
    ${safe()?phrase('passphrase','phrase'):`<fieldset><legend>${t('select')}</legend><div class="calChecks">${choices}</div></fieldset>`}
    <p>${t('policy')}</p>${actions(cancel()+submit('preview'))}`)
  }
  function resume(data){
   item=data
   proof=''
   if(!item.id){file=null;show('');return}
   if(item.offset<item.size){
    show('partial',`<p>${t(file?'partial':'restart')}</p>${actions(cancel()+(file?submit('continue'):''))}`)
    return
   }
   file=null
   selected=(item.scopes||[]).filter(k=>k!=='settings')
   preview()
  }
  async function upload(){
   const bar=document.createElement('progress')
   bar.max=file.size;bar.value=item.offset;bar.setAttribute('aria-label',t('upload'))
   notice.replaceChildren(t('upload'),bar)
   while(item.offset<file.size&&host.isConnected){
    const block=file.slice(item.offset,item.offset+chunkSize)
    const response=await send('chunk',block,{'Content-Type':'application/octet-stream','X-Upload-Id':item.id,'X-Offset':String(item.offset)})
    item=await response.json()
    bar.value=item.offset
   }
   if(host.isConnected)resume(item)
  }
  async function download(){
   const passphrase=field('passphrase').value,password=field('password').value
   if(passphrase.trim()!==passphrase||[...passphrase].length<8||[...passphrase].length>256)throw Error(t('phraseRule'))
   if(passphrase!==field('repeat').value)throw Error(msg('ui.passwords_do_not_match'))
   if(passphrase===password)throw Error(t('distinct'))
   form.reset()
   const res=await send('export',JSON.stringify({password,passphrase}),{'Content-Type':'application/json'})
   const blob=await res.blob()
   if(!host.isConnected)return
   if(!blob.size||blob.type!=='application/octet-stream'||blob.size!==Number(res.headers.get('Content-Length')))throw Error(msg('api.backup_corrupt'))
   const link=document.createElement('a')
   link.download='Cogniva-vault.enc';link.href=URL.createObjectURL(blob)
   link.click();setTimeout(()=>URL.revokeObjectURL(link.href),60000)
   show('');notice.textContent=t('downloaded')
  }
  async function process(){
   if(mode==='export')return download()
   if(mode==='content'||mode==='safe'){
    file=field('upload').files[0]
    item=await call('begin',{kind:mode,size:String(file.size)})
    if(!host.isConnected)return
    return upload()
   }
   if(mode==='partial')return upload()
   if(mode==='preview'){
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
   try{
    const report=await call('apply',{...args,proof,password})
    if(!host.isConnected)return
    item={}
    show('');notice.innerHTML=summary(report,true)+(selected.includes('memory')&&!report.warnings.includes('api.migration_private_skills')?`<p>${t('skills')}</p>`:'')
    if(selected.includes('settings'))await latest()
   }catch(e){
    if(item.id&&host.isConnected){
     const status=await call('status').catch(()=>null)
     if(!status||status.id!==item.id){
      resume(status||{})
      throw Error(t('uncertain'))
     }
     preview()
    }
    throw e
   }
  }
  async function task(fn){
   if(busy)return
   busy=true;host.inert=true
   alert.hidden=true;notice.textContent=t('working')
   try{await fn()}
   catch(e){
    if(!host.isConnected)return
    if(file||mode==='partial'){
     const data=await call('status').catch(()=>null)
     if(data){
      if(data.id!==item.id)file=null
      resume(data)
     }
    }
    alert.textContent=safe()&&e.message===msg('api.backup_corrupt')?t('safeError'):
     e instanceof TypeError?msg('api.operation_failed'):e.message
    alert.hidden=false
   }finally{
    if(notice.textContent===t('working'))notice.textContent=''
    host.inert=false;busy=false
    if(mode==='apply')field('password').focus()
   }
  }
  host.onclick=e=>{
   const op=e.target.closest('[data-move]')?.dataset.move
   if(!op)return
   task(async()=>{
    if(op==='cancel'){
     if(item.id)await call('cancel',{id:item.id})
     resume({})
    }else if(op==='back')preview()
    else if(op==='summary')show('summary',await records())
    else choose(op)
   })
  }
  form.onsubmit=e=>{e.preventDefault();task(process)}
  task(async()=>resume(await call('status')))
 }
 return {page,mount}
})()
