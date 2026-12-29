'use strict'
window.DateTimeField=(()=>{
 let count=0,opened=null
 const two=n=>String(n).padStart(2,'0')
 const l=k=>msg('dateTime.'+k)
 function utc(y,m,d=1){
  const day=new Date(0)
  day.setUTCFullYear(y,m,d)
  return day
 }
 const validTime=/^([01][0-9]|2[0-3]):[0-5][0-9]$/
 const iso=d=>d.toISOString().slice(0,10)
 function field(type,name,title,value='',{required=false,zone}={}){
  const id='date-time-'+(++count)
  // Native time fields can force a 12-hour display even when the site uses a 24-hour clock.
  const control=type==='time'?`type="text" inputmode="numeric" placeholder="HH:MM" pattern="${validTime.source}" title="${esc(l('format'))}" autocomplete="off"`:'type="date"'
  const buttonTitle=l(type==='date'?'selectDate':'selectTime')
  return `<div class="dateTimeField" data-dt="${type}" ${zone?`data-zone="${esc(zone)}"`:''}>
   <label for="${id}">${esc(title)}</label>
   <div class="dateTimeInput">
    <input id="${id}" name="${esc(name)}" ${control} value="${esc(value??'')}" ${required?'required':''}>
    <button type="button" data-dt-toggle aria-label="${esc(buttonTitle+' · '+title)}" aria-haspopup="dialog" aria-expanded="false" title="${esc(buttonTitle)}">
     ${icon(type==='date'?'schedule':'history',17)}
    </button>
   </div>
  </div>`
 }
 function close(restore=false){
  if(!opened)return
  const {panel,trigger}=opened
  opened=null
  panel.remove()
  trigger.setAttribute('aria-expanded','false')
  if(restore&&trigger.isConnected)trigger.focus({preventScroll:true})
 }
 function place(){
  if(!opened)return
  const {panel,trigger}=opened
  if(!trigger.isConnected||!trigger.getClientRects().length)return close()
  const rect=trigger.getBoundingClientRect()
  const dialog=trigger.closest('dialog')?.getBoundingClientRect()
  if(dialog&&panel.classList.contains('timeClockPanel'))panel.style.maxWidth=(dialog.width-16)+'px'
  const availableBelow=innerHeight-rect.bottom-14
  const availableAbove=rect.top-14
  const above=availableBelow<panel.offsetHeight&&availableAbove>availableBelow
  panel.style.maxHeight=Math.max(120,above?availableAbove:availableBelow)+'px'
  const input=trigger.closest('.dateTimeInput').getBoundingClientRect()
  const left=Math.min(input.left,input.right-panel.offsetWidth)
  const dialogLeft=dialog?dialog.left+8:8
  panel.style.left=Math.max(8,Math.min(innerWidth-panel.offsetWidth-8,Math.max(dialogLeft,left)))+'px'
  panel.style.top=Math.max(8,above?rect.top-panel.offsetHeight-7:rect.bottom+7)+'px'
 }
 function commit(value){
  const {input}=opened
  input.value=value
  close(true)
  input.dispatchEvent(new Event('input',{bubbles:true}))
  input.dispatchEvent(new Event('change',{bubbles:true}))
 }
 function today(zone){
  if(!zone)return new Date()
  const p=Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit'})
    .formatToParts().map(x=>[x.type,x.value]))
  return new Date(Number(p.year),Number(p.month)-1,Number(p.day))
 }
 function calendar(y,m,focus){
  const {panel,input,current}=opened
  const first=utc(y,m),month=first.getUTCMonth(),year=first.getUTCFullYear()
  const start=(first.getUTCDay()+6)%7
  const count=utc(year,month+1,0).getUTCDate()
  const title=new Intl.DateTimeFormat(locale,{month:'long',year:'numeric',timeZone:'UTC'}).format(first)
  const week=new Intl.DateTimeFormat(locale,{weekday:'short',timeZone:'UTC'})
  const full=new Intl.DateTimeFormat(locale,{dateStyle:'full',timeZone:'UTC'})
  const prev=esc(l('previousMonth')),next=esc(l('nextMonth'))
  const dateButtons=Array.from({length:count},(_,i)=>{
   const date=utc(year,month,i+1),value=iso(date)
   return `<button type="button" data-date="${value}" aria-label="${esc(full.format(date))}" aria-pressed="${value===input.value}" ${value===current?'aria-current="date"':''}>${i+1}</button>`
  })
  panel.innerHTML=`<div class="dateTimeHead"><button type="button" data-month="-1" aria-label="${prev}" ${year<=1&&month===0?'disabled':''}>‹</button>
   <strong aria-live="polite">${esc(title)}</strong><button type="button" data-month="1" aria-label="${next}" ${year>=9999&&month===11?'disabled':''}>›</button></div>
   <div class="dateTimeCalendar">${Array.from({length:7},(_,i)=>`<span>${esc(week.format(utc(2024,0,i+1)))}</span>`).join('')}
   ${'<i aria-hidden="true"></i>'.repeat(start)}${dateButtons.join('')}</div>
   <div class="dateTimeFooter">${!input.required&&input.value?`<button type="button" data-value="">${esc(l('clear'))}</button>`:''}
   <button type="button" data-value="${current}">${esc(l('today'))}</button></div>`
  panel.onclick=e=>{
   const node=e.target.closest('button')
   if(!node)return
   if(node.dataset.month)calendar(year,month+Number(node.dataset.month),node.dataset.month)
   else if(node.dataset.date||node.hasAttribute('data-value'))commit(node.dataset.date||node.dataset.value)
  }
  place()
  const chosen=focus?panel.querySelector(`[data-month="${focus}"]:enabled`):(panel.querySelector('[aria-pressed="true"]')||panel.querySelector('[aria-current="date"]'))
  ;(chosen||panel.querySelector('[data-date]')).focus({preventScroll:true})
 }
 function timeClock(){
  const {panel,input}=opened
  const [hour,minute]=(validTime.test(input.value)?input.value:'08:00').split(':').map(Number)
  const draft={hour,minute}
  let unit='hour'
  const limit={hour:24,minute:60}
  const picker=name=>`<button type="button" data-time-unit="${name}">
    <span>${esc(l(name))}</span><b></b></button>`
  panel.classList.add('timeClockPanel')
  panel.innerHTML=`<div class="timeClockReadout">
    <button type="button" class="timeClockStep" data-time-step="-1">−</button>
    ${picker('hour')}<span class="timeClockSeparator" aria-hidden="true">:</span>${picker('minute')}
    <button type="button" class="timeClockStep" data-time-step="1">+</button>
   </div>
   <div class="timeClockFace" tabindex="-1">
    <div class="timeClockHand" data-time-hand="hour" aria-hidden="true"></div>
    <div class="timeClockHand" data-time-hand="minute" aria-hidden="true"></div>
    <div class="timeClockPin" aria-hidden="true"></div>
    <div class="timeClockChoices" role="group"></div>
   </div>
   <div class="dateTimeFooter">${!input.required&&input.value?`<button type="button" data-value="">${esc(l('clear'))}</button>`:''}
   <button type="button" data-value="apply">${esc(l('apply'))}</button></div>`
  const face=panel.querySelector('.timeClockFace')
  const choices=face.querySelector('.timeClockChoices')
  const readout=Object.fromEntries([...panel.querySelectorAll('[data-time-unit]')].map(button=>[button.dataset.timeUnit,button]))
  const hand=Object.fromEntries([...face.querySelectorAll('[data-time-hand]')].map(element=>[element.dataset.timeHand,element]))
  const steps=[...panel.querySelectorAll('[data-time-step]')]
  const hourRadius=value=>value===0||value>12 ? .28 : .40
  function selectUnit(name){
   unit=name
   face.dataset.show=name
   choices.setAttribute('aria-label',l(name))
   const hourMode=name==='hour'
   const count=hourMode?24:12
   choices.innerHTML=Array.from({length:count},(_,i)=>{
    const value=hourMode?i:i*5
    return `<button type="button" class="timeClockNumber" data-time-number="${value}" tabindex="-1">${two(value)}</button>`
   }).join('')
   for(const [i,button] of [...choices.children].entries()){
    const angle=i*Math.PI/6
    const radius=hourMode?hourRadius(Number(button.dataset.timeNumber)):.40
    button.classList.toggle('timeClockInner',radius<.3)
    button.style.setProperty('--clock-x',50+100*Math.sin(angle)*radius+'%')
    button.style.setProperty('--clock-y',50-100*Math.cos(angle)*radius+'%')
   }
   for(const button of steps){
    const symbol=Number(button.dataset.timeStep)<0?'−':'+'
    button.setAttribute('aria-label',symbol+' '+l(name))
   }
   update()
  }
  function update(){
   for(const name of Object.keys(readout)){
    readout[name].querySelector('b').textContent=two(draft[name])
    readout[name].setAttribute('aria-pressed',String(name===unit))
   }
   // The full-length hand lines up with the selected number while setting a unit.
   const hourAngle=30*(draft.hour%12)+(unit==='hour'?0:draft.minute*.5)
   const hourLength=unit==='hour'?100*hourRadius(draft.hour):28
   hand.hour.style.setProperty('--clock-angle',hourAngle+'deg')
   hand.hour.style.setProperty('--clock-length',hourLength+'%')
   hand.minute.style.setProperty('--clock-angle',draft.minute*6+'deg')
   hand.minute.style.setProperty('--clock-length','40%')
   for(const button of choices.children){
    button.setAttribute('aria-pressed',String(Number(button.dataset.timeNumber)===draft[unit]))
   }
  }
  function step(name,delta){
   draft[name]=(draft[name]+delta+limit[name])%limit[name]
   if(unit===name)update()
   else selectUnit(name)
  }
  function choose(value){
   draft[unit]=value
   if(unit==='hour'){
    selectUnit('minute')
    readout.minute.focus({preventScroll:true})
   }else{
    update()
    readout.minute.focus({preventScroll:true})
   }
  }
  function selectDialPoint(x,y){
   const rect=face.getBoundingClientRect()
   x=(x-rect.left)/rect.width-.5
   y=(y-rect.top)/rect.height-.5
   const radius=Math.hypot(x,y)
   if(radius<.16||radius>.5)return
   const angle=(Math.atan2(x,-y)+2*Math.PI)%(2*Math.PI)
   if(unit==='minute')choose(Math.round(angle*60/(2*Math.PI))%60)
   else{
    const mark=Math.round(angle*12/(2*Math.PI))%12
    choose(radius<.34?(mark?mark+12:0):(mark||12))
   }
  }
  face.onclick=e=>{
   const button=e.target.closest('[data-time-number]')
   if(button)return choose(Number(button.dataset.timeNumber))
   if(e.detail)selectDialPoint(e.clientX,e.clientY)
  }
  // Use the original touch position for the minute ticks. Mobile browsers
  // can otherwise snap a tap to a nearby labelled button.
  let touchStart
  face.addEventListener('touchstart',e=>{
   touchStart=unit==='minute'&&e.touches.length===1?e.touches[0]:null
  },{passive:true})
  face.addEventListener('touchcancel',()=>{touchStart=null})
  face.addEventListener('touchend',e=>{
   const end=e.changedTouches[0]
   const tap=touchStart&&end.identifier===touchStart.identifier&&
    Math.hypot(end.clientX-touchStart.clientX,end.clientY-touchStart.clientY)<8
   touchStart=null
   if(tap){
    e.preventDefault()
    selectDialPoint(end.clientX,end.clientY)
   }
  },{passive:false})
  panel.onclick=e=>{
   const node=e.target.closest('button')
   if(!node)return
   if(node.dataset.timeUnit)selectUnit(node.dataset.timeUnit)
   else if(node.dataset.timeStep)step(unit,Number(node.dataset.timeStep))
   else if(node.dataset.value==='apply')commit(two(draft.hour)+':'+two(draft.minute))
   else if(node.hasAttribute('data-value'))commit('')
  }
  panel.onkeydown=e=>{
   const name=e.target.dataset.timeUnit
   if(!name)return
   if(e.key==='Home'||e.key==='End'){
    e.preventDefault()
    step(name,(e.key==='Home'?0:limit[name]-1)-draft[name])
   }
   if(e.key==='ArrowUp'||e.key==='ArrowDown'){
    e.preventDefault()
    step(name,e.key==='ArrowUp'?1:-1)
   }
   if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
    e.preventDefault()
    const other=name==='hour'?'minute':'hour'
    selectUnit(other)
    readout[other].focus()
   }
  }
  selectUnit(unit)
  place()
  readout.hour.focus({preventScroll:true})
 }
 function toggle(trigger){
  const panel=document.createElement('div')
  if(typeof panel.showPopover!=='function'){
   trigger.closest('.dateTimeField').querySelector('input').focus()
   return
  }
  const wasOpen=opened?.trigger===trigger
  close()
  if(wasOpen)return
  const wrap=trigger.closest('.dateTimeField'),input=wrap.querySelector('input')
  if(input.disabled)return
  const now=today(wrap.dataset.zone)
  const current=iso(utc(now.getFullYear(),now.getMonth(),now.getDate()))
  panel.className='dateTimePanel'
  panel.popover='manual'
  panel.setAttribute('role','dialog')
  panel.setAttribute('aria-label',trigger.getAttribute('aria-label'))
  wrap.append(panel)
  opened={panel,trigger,input,current}
  trigger.setAttribute('aria-expanded','true')
  panel.showPopover()
  if(wrap.dataset.dt==='time')timeClock()
  else{
   const [year,month]=(input.value||current).split('-').map(Number)
   calendar(year,month-1)
  }
 }
 function formatTime(input,finish){
  if(!input.matches?.('.dateTimeField[data-dt=time] input'))return
  const raw=input.value.trim().replace('：',':')
  if(!finish&&raw.length<4)return
  const match=raw.match(/^([0-9]{1,2}):?([0-9]{2})$/)
  if(!match)return
  const value=two(+match[1])+':'+match[2]
  if(input.value!==value)input.value=value
 }
 document.addEventListener('input',e=>{
  if(!e.isComposing&&!e.inputType?.startsWith('delete'))formatTime(e.target,false)
 })
 document.addEventListener('focusout',e=>formatTime(e.target,true))
 document.addEventListener('keydown',e=>{
  if(e.key==='Enter')formatTime(e.target,true)
 })
 document.addEventListener('click',e=>{
  const trigger=e.target.closest('[data-dt-toggle]')
  if(trigger)toggle(trigger)
  else if(opened&&!e.composedPath().includes(opened.panel))close()
 })
 document.addEventListener('focusin',e=>{
  if(opened&&e.target!==opened.trigger&&!e.composedPath().includes(opened.panel))close()
 })
 document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&opened){
   e.preventDefault()
   e.stopImmediatePropagation()
   close(true)
  }
 },true)
 document.addEventListener('close',e=>{
  if(opened&&e.target.contains(opened.panel))close()
 },true)
 document.addEventListener('scroll',e=>{
  if(opened&&!opened.panel.contains(e.target))place()
 },true)
 window.addEventListener('resize',place)
 return {field}
})()
