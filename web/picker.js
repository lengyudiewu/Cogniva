'use strict'
// Shared popover for both composers. Native selects retain the underlying form state.
const dialIcons={
 model:'M3 7l9-4 9 4-9 4-9-4Zm0 5 9 4 9-4M3 17l9 4 9-4',
 effort:'M8 4a4 4 0 0 0-4 4v1a5 5 0 0 0 0 8 4 4 0 0 0 8 1V6a3 3 0 0 0-4-2Zm8 0a4 4 0 0 1 4 4v1a5 5 0 0 1 0 8 4 4 0 0 1-8 1V6a3 3 0 0 1 4-2ZM8 12c0 2 1 3 4 3m4-6c0 2-1 3-4 3',
 speed:'M13 2 4 14h7l-1 8 10-13h-8z'
}
const dialIcon=k=>`<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${dialIcons[k]}"/></svg>`
let visibleDial=null
function closeDial(restore=false){
 if(!visibleDial)return
 const {panel,button}=visibleDial
 panel.remove();button.setAttribute('aria-expanded','false');visibleDial=null
 if(restore&&button.isConnected)button.focus()
}
function showDial(button){
 const select=document.getElementById(button.dataset.dial)
 if(!select||button.disabled)return
 const opened=visibleDial?.button===button
 closeDial()
 if(opened)return
 const panel=document.createElement('div')
 panel.className='dialMenu';panel.setAttribute('role','menu')
 const title=select.getAttribute('aria-label')
 panel.setAttribute('aria-label',title)
 const rows=Array.from(select.options)
 panel.innerHTML=`<strong>${esc(title)}</strong>${rows.map((o,i)=>`<button role="menuitemradio" type="button" data-option="${i}" aria-checked="${o.selected}" ${o.disabled?'disabled':''}><span>${esc(o.text)}</span>${o.selected?icon('check',16):''}</button>`).join('')}`
 document.body.append(panel);button.setAttribute('aria-expanded','true')
 const r=button.getBoundingClientRect()
 panel.style.left=Math.max(10,Math.min(innerWidth-panel.offsetWidth-10,r.left))+'px'
 panel.style.maxHeight=Math.min(380,Math.max(120,r.top-20))+'px'
 panel.style.bottom=Math.max(10,innerHeight-r.top+6)+'px'
 visibleDial={panel,button,select,markup:select.innerHTML}
 const focus=panel.querySelector('[aria-checked=true]')||panel.querySelector('button')
 focus?.focus({preventScroll:true})
 if(focus)panel.scrollTop=Math.max(0,focus.offsetTop-panel.clientHeight/2)
 panel.onclick=e=>{
  const opt=e.target.closest('[data-option]')
  if(!opt||!select.isConnected||select.disabled)return closeDial()
  select.selectedIndex=Number(opt.dataset.option)
  closeDial(true);select.dispatchEvent(new Event('change',{bubbles:true}))
 }
 panel.onkeydown=e=>{
  if(e.key==='Tab'||e.key==='Escape'){closeDial(true);return}
  if(!['ArrowUp','ArrowDown','Home','End'].includes(e.key))return
  e.preventDefault()
  const opts=[...panel.querySelectorAll('button:enabled')],n=opts.indexOf(document.activeElement)
  opts[e.key==='Home'?0:e.key==='End'?opts.length-1:(n+(e.key==='ArrowDown'?1:-1)+opts.length)%opts.length]?.focus()
 }
}
function paintDials(box){
 if(!box)return
 for(const select of box.querySelectorAll('select')){
  let btn=box.querySelector(`[data-dial="${select.id}"]`)
  if(!btn){
   btn=document.createElement('button');btn.type='button';btn.dataset.dial=select.id;btn.className='dialButton'
   btn.setAttribute('aria-haspopup','menu');btn.setAttribute('aria-expanded','false');btn.onclick=()=>showDial(btn)
   select.after(btn)
  }
  const type=select.id.endsWith('Model')?'model':select.id.endsWith('Speed')?'speed':'effort'
  const label=select.selectedOptions[0]?.text||'',name=select.getAttribute('aria-label')
  btn.hidden=select.hidden||!label;btn.disabled=select.disabled
  btn.title=select.title||name;btn.setAttribute('aria-label',name+' · '+label)
  const html=(type==='model'?'':dialIcon(type))+`<span>${esc(label)}</span>`+(btn.disabled?'':icon('expand',13))
  if(btn.innerHTML!==html)btn.innerHTML=html
  if(visibleDial?.select===select&&(btn.disabled||btn.hidden||visibleDial.markup!==select.innerHTML))closeDial()
 }
}
document.addEventListener('pointerdown',e=>{
 if(visibleDial&&!visibleDial.panel.contains(e.target)&&!visibleDial.button.contains(e.target))closeDial()
},true)
window.addEventListener('resize',()=>closeDial())
document.addEventListener('scroll',e=>{
 if(visibleDial&&!visibleDial.panel.contains(e.target)&&!visibleDial.panel.contains(document.activeElement))closeDial()
},true)

