'use strict'
const availableLanguages=Object.keys(languagePacks).sort((a,b)=>Number(b==='zh-CN')-Number(a==='zh-CN'))
function languageFor(preferences){
 for(const tag of preferences){
  if(!tag)continue
  const full=availableLanguages.find(k=>k.toLowerCase()===tag.toLowerCase())
  if(full)return full
  const base=tag.split('-')[0].toLowerCase()
  const match=availableLanguages.find(k=>k.split('-')[0]===base)
  if(match)return match
 }
 return 'zh-CN'
}
// A fragment is local to the browser. Consume only our exact root-page handoff.
const siteLanguagePrefix='#cogniva-lang='
if(location.pathname==='/'&&!location.search&&location.hash.startsWith(siteLanguagePrefix)){
 const language=location.hash.slice(siteLanguagePrefix.length)
 history.replaceState(history.state,'','/')
 if(availableLanguages.includes(language))localStorage.setItem('cogniva.language',language)
}
let locale=languageFor([localStorage.getItem('cogniva.language'),...(navigator.languages||[navigator.language])])
document.documentElement.lang=locale
function msg(key,params={}){
 const template=languagePacks[locale].messages[key]??languagePacks.en.messages[key]??languagePacks['zh-CN'].messages[key]??key
 return template.replace(/\{(\w+)\}/g,(whole,name)=>Object.hasOwn(params,name)?String(params[name]):whole)
}
function languagePicker(compact=false){
 const globe='<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" aria-hidden="true"><circle cx="12" cy="12" r="9.5"/><ellipse cx="12" cy="12" rx="4" ry="9.5"/><path d="M3 9h18M3 15h18"/></svg>'
 const label=msg('ui.language')
 const choices=availableLanguages.map(k=>`<option lang="${k}" value="${k}" ${locale===k?'selected':''}>${esc(languagePacks[k].name)}</option>`).join('')
 const select=`<select id="language" aria-label="${esc(label)}" autocomplete="off">${choices}</select>`
 return compact?`<div class="languageSwitch">${globe}${select}${icon('expand',14)}</div>`:`<label for="language">${esc(label)}</label>${select}`
}
document.addEventListener('change',async e=>{
 if(e.target.id!=='language'||!availableLanguages.includes(e.target.value))return
 localStorage.setItem('cogniva.language',e.target.value)
 locale=e.target.value
 document.documentElement.lang=locale
 for(const refresh of translations)refresh()
 clockZone=null
 const setup=$('#siteSetup'),files=setup?.certFilesSelected,locked=$('#certLocked')?.hidden
 const values=[...root.querySelectorAll('input[id]:not([type=file]),select#zone,select#certMode')].map(f=>[f.id,f.value])
 const opened=$('#pwdForm')?.closest('details')?.open
 if($('#auth'))login()
 else if($('#initialPassword'))firstPassword()
 else if($('#siteSetup'))siteSetup()
 else if($('#pwdForm'))workspace()
 for(const [id,value] of values){const f=document.getElementById(id);if(f)f.value=value}
 if(setup&&$('#siteSetup')){
  $('#siteSetup').certFilesSelected=files
  $('#certLocked').hidden=locked
  renderCertFiles($('#siteSetup'))
 }
 siteButton()
 if(opened)$('#pwdForm').closest('details').open=true
 clock()
})
const translations=[]
