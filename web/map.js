'use strict'
// The graph only draws native statements. Geometry is presentation, never a new relation.
function KnowledgeMap(container,{api,focus,t,icon,esc,button,symbol,read:readArticle}){
 const colors=['#4367dc','#009482','#8256ce','#ca8125','#cf5874','#387eac']
 const palette=type=>colors[Array.from(type).reduce((a,c)=>(a*31+c.codePointAt(0))%65521,0)%colors.length]
 let all=[],more=false,offset=0,unreadable=0,filter='',query='',pick='',closed=false,article=0,frame=0
 let start=0,context=null,loading=false
 let observer,move=null,scale=1,x=0,y=0,nodes=[],lines=[],world=null,svg=null
 const $=s=>container.querySelector(s)
 const text=(v,max=18)=>esc(v.length>max?v.slice(0,max-1)+'…':v)
 const zoom=()=>world?.setAttribute('transform',`translate(${x},${y}) scale(${scale})`)
 const fit=()=>{scale=1;x=y=0;zoom()}
 function magnify(n,cx=500,cy=305){
  const s=Math.max(.38,Math.min(5,scale*n))
  x=cx-(cx-x)*s/scale;y=cy-(cy-y)*s/scale;scale=s;zoom()
 }
 function project(e){
  const p=svg.createSVGPoint();p.x=e.clientX;p.y=e.clientY
  return p.matrixTransform(svg.getScreenCTM().inverse())
 }
 function draw(){
  if(closed||!container.isConnected)return
  context=null;article++
  observer?.disconnect()
  cancelAnimationFrame(frame)
  const types=new Map(all.map(e=>[e.type,e.label]))
  let relevant=all.filter(e=>(!filter||filter===e.type)&&(!focus||e.refs.includes(focus)))
  if(query)relevant=relevant.filter(e=>(e.source+' '+e.target).toLocaleLowerCase().includes(query.toLocaleLowerCase()))
  start=Math.min(start,Math.floor(Math.max(0,relevant.length-1)/300)*300)
  const visible=relevant.slice(start,start+300),byName=new Map()
  function point(name,type){
   if(!byName.has(name)){
    const i=byName.size,angle=i*2.399963,r=120+Math.sqrt(i)*15
    byName.set(name,{id:i,name,type,degree:0,x:500+Math.cos(angle)*r,y:305+Math.sin(angle)*r*.65,vx:0,vy:0})
   }
   const v=byName.get(name);v.degree++;return v
  }
  lines=visible.map((e,i)=>({a:point(e.source,e.type),b:point(e.target,e.type),e,i}))
  nodes=[...byName.values()]
  const summary=t('mapCount',{n:nodes.length,m:lines.length})+(unreadable?' · '+t('unparsed',{n:unreadable}):'')
  container.innerHTML=`<div class="aMap">
    <div class="mapControls">
     ${focus?button('map-global',t('global'),'prev'):''}
     <select aria-label="${t('filter')}"><option value="">${t('filter')}</option>${Array.from(types,([k,v])=>`<option value="${esc(k)}" ${k===filter?'selected':''}>${esc(v)}</option>`).join('')}</select>
     <form><input type="search" aria-label="${t('lookup')}" placeholder="${t('lookup')}" value="${esc(query)}"><button aria-label="${t('search')}">${icon('search',16)}</button></form>
     <span></span>${symbol('map-minus','minus','minus')}${button('map-fit',t('center'))}${symbol('map-plus','plus','plus')}
    </div>
    <div class="mapArea"></div>
    <div class="mapLegend"><span>${esc(summary)}</span><div class="mapNext">${start?symbol('map-prev','prev','prev'):''}${start||relevant.length>300?esc(t('range',{start:start+1,end:start+visible.length})):''}${start+300<relevant.length?symbol('map-next','next','next'):more?button('map-more',t('more'),'plus'):''}</div>
     <small>${t('mapHelp')}</small></div>
    </div><div class="aGraphReader" hidden></div>`
  $('.mapControls select').onchange=e=>{filter=e.target.value;start=0;pick='';draw()}
  $('.mapControls form').onsubmit=e=>{e.preventDefault();e.stopPropagation();query=e.target.elements[0].value.trim();start=0;pick='';draw()}
  $('.mapControls input').onsearch=e=>{if(!e.target.value){query='';draw()}}
  if(!nodes.length){
   $('.mapArea').innerHTML=`<div class="aEmpty"><i>${icon('net',26)}</i><strong>${t(more?'partialGraph':!all.length?'noEdges':focus?'noMatch':'noResults')}</strong>${more?'':!all.length?`<p>${t('noEdgesHelp')}</p>${button('compile',t('compile'),'sliders','isBlue')}`:button('map-global',t('global'),'net')}</div>`
   return
  }
  const dense=nodes.length>40
  let width=1000,height=610
  // Anchor well-connected topics around an ellipse first, then let their sources settle.
  const hubs=nodes.filter(n=>n.degree>=3)
  if(dense&&hubs.length>1&&hubs.length<35){
   hubs.forEach((n,i)=>{
    const angle=i*Math.PI*2/hubs.length
    n.x=500+295*Math.cos(angle);n.y=305+155*Math.sin(angle)
   })
   for(const {a,b} of lines)if(a.degree===1||b.degree===1){
    const [p,q]=a.degree===1?[a,b]:[b,a]
    if(q.degree<3)continue
    p.x=q.x+102*Math.cos(p.id*2.4);p.y=q.y+82*Math.sin(p.id*2.4)
   }
  }
  for(const n of nodes)n.radius=Math.min(23,(dense?4:8)+Math.sqrt(n.degree)*2.5)
  $('.mapArea').innerHTML=`<svg class="mapCanvas" aria-label="${t('graph')}">
    <defs><marker id="arrLink" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0 10 5 0 10Z" fill="#7891c5"/></marker></defs>
    <g class="mapWorld">
     ${lines.map(l=>`<g class="mapLine" tabindex="0" role="button" aria-label="${esc(l.e.source+' → '+l.e.label+' → '+l.e.target)}" data-link="${l.i}"><title>${esc(l.e.source+' → '+l.e.label+' → '+l.e.target)}</title>
      <path stroke="${palette(l.e.type)}" marker-end="url(#arrLink)"/><text>${text(l.e.label,14)}</text></g>`).join('')}
     ${nodes.map(n=>`<g class="mapNode" role="button" tabindex="0" aria-label="${esc(n.name)}" data-node="${n.id}">
       <title>${esc(n.name)}</title><circle r="${n.radius+9}" fill="${palette(n.type)}" opacity=".12"/>
       <circle r="${n.radius}" fill="${palette(n.type)}" stroke="#fff" stroke-width="2.3"/>
       <text y="${-n.radius-10}" class="${dense&&n.degree<3?'mapLeaf quiet':''}">${text(n.name)}</text></g>`).join('')}
    </g></svg>`
  svg=$('.mapCanvas');world=$('.mapWorld');fit()
  for(const n of nodes){
   n.el=$('[data-node="'+n.id+'"]')
   n.label=n.el.querySelector('text')
   n.margin=Math.max(n.radius+10,n.label.getComputedTextLength()/2+5)
  }
  const ranked=nodes.slice().sort((a,b)=>b.degree-a.degree)
  function labels(){
   const used=[]
   for(const n of ranked){
    const w=n.margin
    const y=n.cy-n.radius-15
    const covered=used.some(p=>Math.abs(n.cx-p.x)<w+p.w&&Math.abs(y-p.y)<22)||
      nodes.some(p=>p!==n&&Math.abs(n.cx-p.cx)<w+p.radius&&Math.abs(y-p.cy)<p.radius+11)
    n.label.classList.toggle('quiet',covered)
    if(!covered)used.push({x:n.cx,y,w})
   }
  }
  for(const l of lines){
   l.el=$('[data-link="'+l.i+'"]')
   l.path=l.el.querySelector('path');l.text=l.el.querySelector('text')
   if(lines.length>18)l.text.classList.add('quiet')
  }
  const layout=()=>{
   for(const n of nodes){
    const room=width/2-n.margin
    n.cx=500+Math.max(-room,Math.min(room,(n.x-500)*width/1000))
    n.cy=305+(n.y-305)*height/610
    n.el.setAttribute('transform',`translate(${n.cx},${n.cy})`)
   }
   for(const {a,b,path,text,i} of lines){
    const dx=b.cx-a.cx,dy=b.cy-a.cy,d=Math.hypot(dx,dy)||1
    const ox=(a.cx+b.cx)/2-dy*.105,oy=(a.cy+b.cy)/2+dx*.105
    const m=(b.radius+4)/d
    path.setAttribute('d',a===b?`M${a.cx-7} ${a.cy} c-65 -75,65 -75,17 -10`:`M${a.cx} ${a.cy} Q${ox} ${oy} ${b.cx-dx*m} ${b.cy-dy*m}`)
    text.setAttribute('x',(ox+(a.cx+b.cx)/2)/2)
    text.setAttribute('y',a===b?a.cy-65:(oy+(a.cy+b.cy)/2)/2-6)
   }
  }
  let turns=0
  function settle(){
   const count=nodes.length
   const steps=count>160?1:3
   for(let t=0;t<steps;t++){
    const ideal=Math.max(43,Math.min(320,690/Math.sqrt(count)))
    for(let i=0;i<count;i++){
     const a=nodes[i]
     a.vx+=(500-a.x)*(dense ? .004 : .008);a.vy+=(305-a.y)*(dense ? .012 : .014)
     for(let j=0;j<i;j++){
      const b=nodes[j],dx=a.x-b.x,dy=a.y-b.y
      const norm=Math.max(25,dx*dx+dy*dy)
      const force=Math.min(.75,(count<8?42000:count<40?6800:(a.degree>=3&&b.degree>=3?32000:Math.min(3300,260000/count)))/norm/Math.sqrt(norm))
      a.vx+=dx*force;a.vy+=dy*force;b.vx-=dx*force;b.vy-=dy*force
     }
    }
    for(const {a,b} of lines){
     const dx=b.x-a.x,dy=b.y-a.y,d=Math.hypot(dx,dy)||1,k=.036*(d-(dense&&a.degree>=3&&b.degree>=3?ideal*2.7:ideal))/d
     a.vx+=dx*k;a.vy+=dy*k;b.vx-=dx*k;b.vy-=dy*k
    }
    for(const n of nodes){
     n.x=Math.max(78,Math.min(922,n.x+(n.vx*=.70)))
     n.y=Math.max(68,Math.min(565,n.y+(n.vy*=.70)))
    }
    turns++
   }
   layout()
   if(turns<65&&!closed)frame=requestAnimationFrame(settle)
   else labels()
  }
  // Project the same graph into the available space without restarting the simulation.
  observer=new ResizeObserver(()=>{
   width=Math.min(1000,Math.max(340,Math.round(svg.clientWidth*1.2)))
   height=Math.min(610,Math.max(170,Math.round(svg.clientHeight*1.2)))
   svg.setAttribute('viewBox',[500-width/2,305-height/2,width,height].join(' '))
   if(nodes.length===2){
    const vertical=width<height||width*.37<nodes[0].margin+nodes[1].margin
    nodes.forEach((n,i)=>{n.x=vertical?500:315+370*i;n.y=vertical?170+270*i:305})
   }
   layout()
   if(turns>=65)labels()
  })
  observer.observe(svg)
  if(nodes.length===1){nodes[0].x=500;nodes[0].y=305}
  if(nodes.length>2){
   if(matchMedia('(prefers-reduced-motion: reduce)').matches){while(turns<65){settle();cancelAnimationFrame(frame)}}
   else settle()
  }
  svg.onwheel=e=>{e.preventDefault();const p=project(e);magnify(e.deltaY<0?1.13:.89,p.x,p.y)}
  svg.onpointerdown=e=>{
   if(e.target.closest('[data-node],[data-link]'))return
   move=project(e);svg.setPointerCapture(e.pointerId)
  }
  svg.onpointermove=e=>{
   if(!move)return
   const p=project(e);x+=p.x-move.x;y+=p.y-move.y;move=p;zoom()
  }
  svg.onpointerup=svg.onpointercancel=()=>move=null
  svg.onkeydown=e=>{
   if(e.key==='Enter'||e.key===' '){e.preventDefault();activate(e.target);return}
   const delta={ArrowLeft:[40,0],ArrowRight:[-40,0],ArrowUp:[0,40],ArrowDown:[0,-40]}[e.key]
   if(delta){e.preventDefault();x+=delta[0];y+=delta[1];zoom()}
  }
  if(pick&&byName.has(pick))inspect(pick)
 }
 function inspect(name){
  pick=name;article++;context=null
  const box=$('.aGraphReader')
  const selected=lines.filter(l=>l.e.source===name||l.e.target===name)
  box.hidden=false
  const refs=[...new Set(selected.flatMap(l=>l.e.refs))]
  box.innerHTML=`<div class="aArticleBar"><small>${t('links')} · ${selected.length}</small>${symbol('map-close','close','close')}</div>
   <h2>${esc(name)}</h2>${button('map-read',t('openEntity'),'book','tint',name)}
   <div class="mapLinks">${selected.map(({e})=>`<button data-lib="map-node" data-val="${esc(e.source===name?e.target:e.source)}"><span>${esc(e.source)}</span><b>${esc(e.label)} →</b><span>${esc(e.target)}</span></button>`).join('')}</div>
   ${refs.length?`<h3>${t('sources')}</h3>${refs.map((u,i)=>button('map-source','['+(i+1)+'] '+u.split('/').at(-1).replace(/\.md$/,''),'doc','mapProof',u)).join('')}`:''}`
  for(const l of lines)l.el.classList.toggle('mapOn',selected.includes(l))
  for(const n of nodes)n.el.classList.toggle('mapOn',n.name===name)
 }
 async function read(uri){
  const box=$('.aGraphReader'),n=++article
  if(!box)return
  box.hidden=false;context=null
  box.innerHTML=`<div class="aArticleBar">${button('map-node',t('back'),'prev','',pick)}${symbol('map-close','close','close')}</div><div class="mapText">${t('loading')}</div>`
  try{const doc=await readArticle(uri);if(!closed&&n===article&&$('.mapText')){context=doc.context;$('.mapText').innerHTML=doc.html}}
  catch(e){if(!closed&&n===article&&$('.mapText'))$('.mapText').textContent=e.message}
 }
 function activate(target){
  const n=target.closest('[data-node]'),e=target.closest('[data-link]')
  if(n)inspect(nodes[+n.dataset.node].name)
  if(e)inspect(lines[+e.dataset.link].e.source)
 }
 container.onclick=e=>{
  activate(e.target)
  const b=e.target.closest('[data-lib]');if(!b)return
  const v=b.dataset.val
  switch(b.dataset.lib){
   case 'map-global':start=0;focus=query=filter=pick='';return draw()
   case 'map-prev':start=Math.max(0,start-300);pick='';return draw()
   case 'map-next':start+=300;pick='';return draw()
   case 'map-node':return inspect(v)
   case 'map-more':return load()
   case 'map-plus':return magnify(1.25)
   case 'map-minus':return magnify(.80)
   case 'map-fit':return fit()
   case 'map-source':return read(v)
   case 'map-read':return read('viking://resources/compiled/graph/entities/'+v+'.md')
   case 'map-close':context=null;pick='';article++;$('.aGraphReader').hidden=true;container.querySelectorAll('.mapOn').forEach(el=>el.classList.remove('mapOn'))
  }
 }
 async function load(){
  if(closed||loading)return
  loading=true
  if(!all.length)container.innerHTML=`<div class="aLoading"><i></i>${t('loading')}</div>`
  const trigger=$('[data-lib=map-more]')
  const focused=trigger===document.activeElement
  if(trigger)trigger.disabled=true
  $('.mapWarning')?.remove()
  try{
   const page=await api('graph',{offset})
   if(closed)return
   if(all.length&&!query&&!focus&&!filter&&page.edges.length&&all.length%300===0)start=all.length
   all.push(...page.edges);unreadable+=page.unreadable;offset=page.offset;more=page.more
   draw()
  }catch(e){
   if(closed)return
   if(all.length){
    $('.mapLegend').insertAdjacentHTML('afterend',`<p class="aHint mapWarning" role="alert">${esc(e.message)}</p>`)
    if(trigger?.isConnected)trigger.textContent=t('retry')
   }else container.innerHTML=`<div class="aEmpty" role="alert">${esc(e.message)}${button('map-more',t('retry'),'refresh')}</div>`
  }finally{
   loading=false
   if(trigger?.isConnected){
    trigger.disabled=false
    if(focused&&document.activeElement===document.body&&$('.mapWarning'))trigger.focus({preventScroll:true})
   }
  }
 }
 function bookmark(){
  return {focus,query,filter,start,pick,scale,x,y,uri:context?.id,position:$('.aGraphReader')?.scrollTop}
 }
 async function restore(saved){
  if(closed||!saved||!$('.mapArea'))return
  ;({focus,query,filter,start,pick}=saved)
  draw()
  if(svg?.isConnected){
   scale=saved.scale;x=saved.x;y=saved.y;zoom()
   if(saved.uri&&$('.aGraphReader h2'))await read(saved.uri)
   if(!closed&&$('.aGraphReader'))$('.aGraphReader').scrollTop=saved.position||0
  }
 }
 return {load,read,bookmark,restore,current:()=>context,destroy(){closed=true;observer?.disconnect();cancelAnimationFrame(frame);container.onclick=null}}
}
