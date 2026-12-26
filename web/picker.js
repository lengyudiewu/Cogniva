'use strict'
// Keep the original selects as the source for supported capabilities and submitted values.
let visibleDial=null
const bolt='<svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" fill="none"><path d="M13 2 4 14h7l-1 8 10-13h-8z"/></svg>'
const dialLabel=s=>s?.selectedOptions[0]?.text||''
const modelLabel=s=>s.value?dialLabel(s).split(' · ')[0]:s.dataset.default||dialLabel(s).split(' · ')[0]
function dialSelects(box){
 const [model,effort,speed]=['Model','Effort','Speed'].map(key=>box.querySelector('select[id$='+key+']:not([hidden])'))
 return {model,effort,speed}
}
function closeDial(restore=false){
 if(!visibleDial)return
 const {panel,button}=visibleDial
 visibleDial=null;panel.remove();button.setAttribute('aria-expanded','false')
 if(restore&&button.isConnected)button.focus({preventScroll:true})
}
function placeDial(){
 if(!visibleDial)return
 const {button,panel}=visibleDial,r=button.getBoundingClientRect()
 const above=r.top>innerHeight-r.bottom
 panel.style.maxHeight=Math.max(80,(above?r.top:innerHeight-r.bottom)-18)+'px'
 panel.style.left=Math.max(9,Math.min(innerWidth-panel.offsetWidth-9,r.left))+'px'
 panel.style.top=above?'auto':(r.bottom+6)+'px'
 panel.style.bottom=above?(innerHeight-r.top+6)+'px':'auto'
}
function setDialValue(select,i){
 if(!select?.isConnected||select.disabled||!select.options[i]||select.options[i].disabled)return
 select.selectedIndex=i
 select.dispatchEvent(new Event('change',{bubbles:true}))
}
function dialContent(focus=''){
 const {panel,button}=visibleDial,box=button.parentElement
 const {model,effort,speed}=dialSelects(box)
 const adjust=effort&&!effort.disabled&&effort.options.length>1
 const fast=speed&&speed.value&&speed.value!=='default'
 const row=(kind,select,label)=>`<button type="button" class="dialLine" data-part="${kind}" title="${esc(select.title||select.getAttribute('aria-label'))}" ${select.disabled?'disabled':''}>${kind==='speed'?bolt:''}<span>${esc(label)}</span>${select.disabled?'':icon('expand',14)}</button>`
 panel.innerHTML=`<div class="dialHead">
 ${speed?'<button type="button" data-part="speed" class="turbo" aria-label="'+esc(msg('ui.speed'))+'" title="'+esc(dialLabel(speed))+'" aria-pressed="'+!!fast+'" '+(speed.disabled?'disabled':'')+'>'+bolt+'</button>':'<span></span>'}
 <strong aria-live="polite">${esc(dialLabel(effort)||msg('ui.model'))}</strong>
 <button type="button" data-part="reset" title="${msg('ui.reset')}" aria-label="${msg('ui.reset')}">${refreshMark}</button></div>
 ${row('model',model,dialLabel(model))}
 <small class="peakHint">${msg("ui.peak_usage")}</small>${adjust?`<div class="effortTrack"><div class="effortDots">${Array.from(effort.options,()=>'<i></i>').join('')}</div><input aria-label="${msg('ui.reasoning_effort')}" step="1" type="range" min="0" max="${effort.options.length-1}" value="${effort.selectedIndex}"></div>`:''}
 ${speed?`<small class="speedNote">${esc(dialLabel(speed))}${fast?' · '+msg('ui.fast_mode_increases_usage'):''}</small>`:''}`
 const range=panel.querySelector('input')
 if(range){
  const update=()=>{
   const label=effort.options[Number(range.value)].text
   panel.querySelector('strong').textContent=label
   range.setAttribute('aria-valuetext',label)
   const mode=effort.options[Number(range.value)].value
   panel.classList.toggle('peak',mode==='ultra'||mode==='max'&&Number(range.value)===Number(range.max))
   range.parentElement.classList.toggle('base',Number(range.value)===0)
   range.parentElement.style.setProperty('--portion',range.value/range.max)
   panel.querySelectorAll('.effortDots i').forEach((el,i)=>el.classList.toggle('lit',i<Number(range.value)))
  }
  update()
  range.oninput=update
  range.onchange=()=>setDialValue(effort,Number(range.value))
 }
 panel.onclick=e=>{
  const kind=e.target.closest('button')?.dataset.part
  if(!kind)return
  if(kind==='reset'){
   if(!model.disabled&&model.value)setDialValue(model,0)
   else for(const key of ['effort','speed'])setDialValue(dialSelects(box)[key],0)
   if(visibleDial)dialContent('reset')
  }else dialList(kind,kind==='model'?model:speed)
 }
 placeDial()
 const el=panel.querySelector('[data-part="'+focus+'"]:enabled')||range||panel.querySelector('button:enabled')
 el?.focus({preventScroll:true})
}
function dialList(kind,select){
 if(!select||select.disabled)return
 const {panel}=visibleDial
 panel.innerHTML=`<button type="button" class="dialBack">${icon('expand',15)}${esc(select.getAttribute('aria-label'))}</button>
 <div class="dialList">${Array.from(select.options,(o,i)=>`<button type="button" data-choice="${i}" aria-pressed="${o.selected}" ${o.disabled?'disabled':''}><span>${esc(o.text)}</span>${o.selected?icon('check',16):''}</button>`).join('')}</div>
 ${kind==='speed'?'<small class="speedNote">'+msg('ui.fast_mode_increases_usage')+'</small>':''}`
 panel.onclick=e=>{
  const b=e.target.closest('button')
  if(!b)return
  if(b.hasAttribute('data-choice'))setDialValue(select,Number(b.dataset.choice))
  if(visibleDial)dialContent(kind)
 }
 placeDial()
 const focus=panel.querySelector('[aria-pressed=true]')
 focus?.focus({preventScroll:true})
 if(focus)panel.scrollTop=Math.max(0,focus.offsetTop-panel.clientHeight/2)
}
function showDial(button){
 const opened=visibleDial?.button===button
 closeDial()
 if(opened||button.disabled)return
 const panel=document.createElement('div')
 panel.className='modelDial';panel.setAttribute('role','dialog');panel.setAttribute('aria-label',msg('ui.model_controls'))
 document.body.append(panel);button.setAttribute('aria-expanded','true')
 visibleDial={button,panel}
 panel.onkeydown=e=>{
  const controls=panel.querySelectorAll('button:enabled,input')
  if(e.key==='Escape'||(e.key==='Tab'&&document.activeElement===controls[e.shiftKey?0:controls.length-1])){
   e.preventDefault();closeDial(true);return
  }
  if(e.target.tagName==='INPUT'||!['ArrowUp','ArrowDown','Home','End'].includes(e.key))return
  e.preventDefault()
  const opts=[...panel.querySelectorAll('button:enabled')],n=opts.indexOf(document.activeElement)
  opts[e.key==='Home'?0:e.key==='End'?opts.length-1:(n+(e.key==='ArrowDown'?1:-1)+opts.length)%opts.length]?.focus()
 }
 dialContent()
}
function paintDials(box){
 if(!box)return
 const {model,effort,speed}=dialSelects(box)
 if(!model)return
 let button=box.querySelector('.dialButton')
 if(!button){
  button=document.createElement('button');button.type='button';button.className='dialButton'
  button.setAttribute('aria-haspopup','dialog');button.setAttribute('aria-expanded','false')
  button.onclick=()=>showDial(button);box.append(button)
 }
 const labels=[model,effort,speed].filter(Boolean).map(s=>dialLabel(s)).join(' · ')
 const fast=speed?.value&&speed.value!=='default'
 button.disabled=[model,effort,speed].every(s=>!s||s.disabled||s.options.length<2)
 button.title=[labels,model.title,effort?.title,speed?.title].filter(Boolean).join('\n')
 button.setAttribute('aria-label',msg('ui.model_controls')+' · '+labels)
 const html=(fast?bolt:'')+'<span>'+esc(modelLabel(model))+'</span>'+(effort?'<em>'+esc(dialLabel(effort))+'</em>':'')+(button.disabled?'':icon('expand',13))
 if(button.innerHTML!==html)button.innerHTML=html
 if(visibleDial?.button===button&&button.disabled)closeDial()
}
document.addEventListener('pointerdown',e=>{
 if(visibleDial&&!visibleDial.panel.contains(e.target)&&!visibleDial.button.contains(e.target))closeDial()
},true)
window.addEventListener('resize',()=>closeDial())
document.addEventListener('scroll',e=>{
 if(visibleDial&&!visibleDial.panel.contains(e.target)&&!visibleDial.panel.contains(document.activeElement))closeDial()
},true)
