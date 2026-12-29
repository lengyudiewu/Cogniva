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
let preferredLanguage
try{preferredLanguage=localStorage.getItem('cogniva.language')}catch{}
function preferLanguage(value){
 preferredLanguage=value
 try{localStorage.setItem('cogniva.language',value)}catch{} // Keep the choice for this page.
}
// A fragment is local to the browser. Consume only our exact root-page handoff.
const siteLanguagePrefix='#cogniva-lang='
if(location.pathname==='/'&&!location.search&&location.hash.startsWith(siteLanguagePrefix)){
 const language=location.hash.slice(siteLanguagePrefix.length)
 history.replaceState(history.state,'','/')
 if(availableLanguages.includes(language))preferLanguage(language)
}
let locale=languageFor([preferredLanguage,...(navigator.languages||[navigator.language])])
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
 preferLanguage(e.target.value)
 locale=e.target.value
 document.documentElement.lang=locale
 e.target.setAttribute('aria-label',msg('ui.language'))
 for(const refresh of translations)refresh()
 clockZone=null
 const siteForm=$('#siteSetup')||$('#siteSettings'),files=siteForm?.certDocuments,locked=$('#certLocked')?.hidden
 const certOpen=$('#certDialog')?.open,certIssue=siteForm?.certIssue
 const protocol=$('#siteHttps')?.checked
 const options=$('#assistantOptions')
 const choices=options&&new FormData(options.querySelector('form'))
 const values=[...root.querySelectorAll('input[id]:not([type=file]):not([type=checkbox]),select#zone,select#certMode')].map(f=>[f.id,f.value])
 const opened=$('#pwdForm')?.closest('details')?.open
 if($('#auth'))login()
 else if($('#initialPassword'))firstPassword()
 else if($('#siteSetup'))siteSetup()
 else if($('#siteSettings'))workspace()
 else if($('#pwdForm'))workspace()
 for(const [id,value] of values){const f=document.getElementById(id);if(f)f.value=value}
 if(choices){
  const next=$('#assistantOptions form')
  if(next){
   next.closest('details').open=options.open
   for(const [name,value] of choices)next.elements[name].value=value
   next.onchange?.()
  }
 }
 const nextSiteForm=$('#siteSetup')||$('#siteSettings')
 if(siteForm&&nextSiteForm){
  $('#siteHttps').checked=protocol
  nextSiteForm.certDocuments=files
  $('#certLocked').hidden=locked
  renderCertFiles(nextSiteForm)
  if(certIssue){
   nextSiteForm.certIssue=certIssue
   certificateMessage(nextSiteForm,msg(certIssue))
  }
  if(certOpen&&!$('#certDialog').open)showCertDialog(nextSiteForm)
 }
 siteButton()
 if(opened)$('#pwdForm').closest('details').open=true
 clock()
})
const translations=[]
