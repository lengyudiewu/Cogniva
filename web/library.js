'use strict'
// The library and cabinet share navigation, dialogs and pagination. Their content never
// crosses storage boundaries. Only the user can quote a selection in a message. There is no automatic document or credential context.
window.Library=(()=>{
 Object.assign(paths,{
   book:'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14',
   plus:'M12 4v16M4 12h16',minus:'M4 12h16',list:'M8 6h13M8 12h13M8 18h13M3 6h.2M3 12h.2M3 18h.2',
   star:'m12 2 3 6.5 7 .9-5.1 5 .9 7.1-5.8-3.3-6.3 3.3 1.2-7.1-5.1-5 7.1-.9z',
   net:'M15 5a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM8 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0Zm14 0a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM10.4 7.6 6.5 15M13.6 7.6l4 7.4M8 18h8',
   doc:'M6 3h8l5 5v13H5V3Zm7 0v6h6M8 13h8m-8 4h6',
   maximize:'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5',
   key:'M14 13a6 6 0 1 0-3-3l-8 8v3h4v-3h3v-3h2l2-2ZM17 6h.1',
   trash:'M4 6h16M9 3h6M6 6l1 15h10l1-15M10 10v7m4-7v7',
   download:'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5', copy:'M8 8h12v13H8zM4 16V3h12',
   prev:'M15 5 8 12l7 7',next:'M9 5l7 7-7 7',forward:'M7 17 17 7M7 7h10v10',
   verify:'m4 12 5 5L20 6',refresh:'M20 10a8 8 0 1 0 0 5m0-11v6h-6'
 })
 const t=(key,props)=>msg('lib.'+key,props)
 const known=key=>Object.hasOwn(languagePacks[locale].messages,'lib.'+key)?t(key):key
 const safe=v=>esc(String(v??''))
 const button=(act,txt,glyph='',cls='',value='',extra='')=>`<button type="button" class="aBtn ${cls}" data-lib="${act}" data-val="${safe(value)}" ${extra}>${glyph?icon(glyph,16):''}${safe(txt)}</button>`
 const symbol=(a,key,ic,v='',cls='')=>button(a,'',ic,'aIcon '+cls,v,`aria-label="${safe(t(key))}" title="${safe(t(key))}"`)
 const pick=(k,items,current,label=k)=>`<select data-pick="${k}" aria-label="${safe(t(label))}">${items.map(i=>{const [v,s]=Array.isArray(i)?i:[i,known(i)];return `<option value="${safe(v)}" ${v===current?'selected':''}>${safe(s)}</option>`}).join('')}</select>`
 const title=row=>row.folder?known(row.title):row.uri?.includes('/compiled/briefing/')&&/^index$/i.test(row.title)?t('briefing'):row.title
 const kinds=['reference','knowledge','report','experience']
 const profiles=['personal','workbench','archive']
 const learners=['hermes','codex','dot','grok']
 const roots=['all','library','notes','stars','briefing','wiki','analysis','graph','skills']
 const derived=['briefing','wiki','analysis','graph']
 const documentIcons={reference:'doc',knowledge:'trend',report:'book',experience:'book',memory:'chat',session:'archive',entity:'team',skill:'sliders'}
 const renderTime=(when,full=false)=>{
  if(!when)return ''
  const date=new Date(when)
  if(isNaN(+date))return ''
  return date.toLocaleString(locale,{timeZone:state.zone||undefined,year:full?'numeric':undefined,month:'short',day:'numeric',...(full?{hour:'2-digit',minute:'2-digit'}:{})})
 }
 const spinner=()=>`<div class="aLoading" role="status"><i></i>${t('loading')}</div>`
 window.addEventListener('resize',()=>{
  if(!S||!host?.isConnected)return
  const narrow=innerWidth<=840
  if(narrow!==S.narrow){
   S.narrow=narrow
   S.hidden=innerWidth<1210
   S.reading=false
   if(!S.graph)draw()
  }
 })
 let S,host,listEpoch=0,readEpoch=0,noticeTimer,pollTimer,graph=null,modal=null
 const send=(name,payload={})=>api((S.lock?'cabinet/':'knowledge/')+name,Object.fromEntries(Object.entries(payload).map(([k,v])=>[k,''+v])))
 function leave(){
  clearTimeout(pollTimer);clearTimeout(noticeTimer)
  readEpoch++;listEpoch++
  graph?.destroy();graph=null
  modal?.close()
  S=null;host=null
 }
 function page(){
  return '<div id="assetDesk"></div>'
 }
 async function mount(){
  host=$('#assetDesk')
  if(!host)return
  const vault=view==='lock'
  S={lock:vault,role:'owner',author:'',shelf:'all',filter:'all',kind:'',sort:'newest',query:'',folder:'',trail:[],
     page:1,size:20,hidden:innerWidth<1210,narrow:innerWidth<=840,graph:false,focus:'',selected:null,reading:false,detail:null,trailDoc:[]}
  host.onclick=click
  host.onchange=change
  host.onsubmit=e=>{e.preventDefault(); const form=e.target
   if(form.id==='aSearch'){S.query=form.query.value.trim();refresh(true)}

  }
  host.oninput=e=>{if(e.target.name==='query'&&!e.target.value&&S.query){S.query='';refresh(true)}}
  await refresh()
 }
 function notice(text){
  if(!host)return
  const box=host.querySelector('.aNotice')
  if(!box)return
  clearTimeout(noticeTimer)
  box.textContent=text;box.hidden=false
  noticeTimer=setTimeout(()=>box.hidden=true,3200)
 }
 function blank(heading,description='',cta='',ic='book'){
  return `<div class="aEmpty"><i>${icon(ic,25)}</i><strong>${safe(heading)}</strong>${description?`<p>${safe(description)}</p>`:''}${cta}</div>`
 }
 function dialog(name,html,style=''){
  modal?.close()
  const el=document.createElement('dialog')
  modal=el;el.className='aModal '+style
  el.setAttribute('aria-labelledby','aHeading')
  el.innerHTML=`<header><h2 id="aHeading">${safe(name)}</h2>${symbol('dismiss','close','close')}</header><div class="aModalBody">${html}</div><div class="aError" role="alert" hidden></div>`
  el.querySelector('[data-lib=dismiss]').onclick=()=>el.close()
  el.addEventListener('close',()=>{if(modal===el){modal=null;clearTimeout(pollTimer)}el.replaceChildren();el.remove()},{once:true})
  document.body.append(el)
  el.showModal()
  return el
 }
 function problem(el,e){
  if(!el?.isConnected)return
  const b=el.querySelector('.aError')
  if(!b)return error(e)
  b.textContent=e?.message||t('error');b.hidden=false
 }
 async function run(el,b,callback){
  if(b?.disabled)return
  const err=el?.querySelector('.aError')
  if(err)err.hidden=true
  if(b){b.disabled=true;b.setAttribute('aria-busy','true')}
  try{await callback()}catch(e){problem(el,e)}
  finally{if(b&&b.isConnected){b.disabled=false;b.removeAttribute('aria-busy')}}
 }
 function formDialog(name,fields,onSave,style='',save='save'){
  const box=dialog(name,`<form autocomplete="off">${fields}<footer>${button('cancel',t('cancel'))}<button class="aBtn isBlue" type="submit">${t(save)}</button></footer></form>`,style)
  box.querySelector('[data-lib=cancel]').onclick=()=>box.close()
  box.querySelector('form').onsubmit=e=>{
   e.preventDefault()
   const data=Object.fromEntries(new FormData(e.target))
   run(box,e.submitter||box.querySelector('[type=submit]'),async()=>{await onSave(data,box);box.close()})
  }
  return box
 }
 const notebookLabel=role=>({grok:'grokShared',hermes:'hermesShared'}[role]||role)
 function shelfLabel(k){return t(k==='library'?'libraryOnly':k)}
 function sideGroup(keys,role){
  return keys.map(k=>{
   const v=role+':'+k
   const selected=S.lock?S.filter===k:S.shelf===k&&S.role===role
   const glyph=S.lock?secretIcon(k):({all:'library',library:'folder',notes:'team',stars:'star',sessions:'archive',peers:'team',briefing:'doc',wiki:'book',analysis:'trend',notebook:'book',memory:'chat',skills:'sliders',graph:'net'}[k])
   return button('shelf',S.lock?vLabel(k):shelfLabel(k),glyph,'treeItem '+(selected?'aSelected':''),v,`aria-pressed="${selected}"`)
  }).join('')
 }
 function side(){
  if(S.hidden||S.graph)return ''
  let inner
  if(S.lock){
   inner=sideGroup(['all','stars'],'owner')+`<h3>${t('category')}</h3>`+sideGroup(Object.keys(S.data?.types||{}),'owner')+`<div class="aBottom">${sideGroup(['trash'],'owner')}</div>`
  }else{
   inner=sideGroup(['all','stars','library','notes','skills'],'owner')+`<h3>${t('compiled')}</h3>`+sideGroup(derived,'owner')
   inner+=learners.map(role=>`<details ${S.role===role?'open':''}><summary>${icon('expand',14)}${safe(t(notebookLabel(role)))}</summary>${sideGroup(['notebook','memory','peers','skills','sessions'],role)}</details>`).join('')
   inner+=Portal.profileBtn()+profiles.map(role=>`<details ${role===S.role?'open':''}><summary>${icon('expand',14)}${safe(t(role))}</summary>${sideGroup(role==='archive'?['sessions','memory','peers']:['memory','peers','skills','sessions'],role)}</details>`).join('')
  }
  return `<div class="aFolders" aria-label="${t('category')}">${inner}</div>`
 }
 function top(){
  const skill=S.shelf==='skills'&&S.role==='owner'&&!S.graph
  const actions=S.lock?button('add',t('add'),'plus','isBlue','',S.data?'':'disabled'):button('import',t('capture'),'archive')+button('compile',t('compile'),'sliders')+(skill?button('register',t('register'),'plus','isBlue'):button('add',t('new'),'plus','isBlue'))
  return `<header class="aTop"><h1>${t(S.lock?'lock':'library')}</h1><div class="aTools">${actions}</div></header>
   <div class="aNotice" role="status" hidden></div><div class="aError" role="alert" hidden></div>`
 }
 function bar(){
  const key=S.hidden?'show':'toggle'
  const search=S.lock?'searchSecret':S.shelf==='stars'?'searchSaved':'search'
  const query=!S.graph&&S.shelf!=='sessions'
  const viewButtons=S.lock?'':`<div class="aViews" aria-label="${t('views')}">${['entries','network'].map((key,i)=>button('view',t(key),i?'net':'list',S.graph===!!i?'aSelected':'',key,`aria-pressed="${S.graph===!!i}"`)).join('')}</div>`
  const style=S.lock?['newest','oldest','name','expires']:['newest','oldest','name']
  const caption=S.lock?vLabel(S.filter):shelfLabel(S.shelf)
  const compact=S.graph?'':symbol('folders',key,'collapse')
  return `<div class="aBar">${compact}<b class="aCaption">${S.graph?t('graph'):safe(caption)}</b>
   ${query?`<form id="aSearch" role="search">${icon('search',16)}<input type="search" name="query" value="${safe(S.query)}" placeholder="${t(search)}" aria-label="${t(search)}" maxlength="600" autocomplete="off"></form>`:''}
   <div class="aTools">${S.graph||S.query||S.shelf==='stars'?'':pick('sort',style,S.sort,'newest')}${viewButtons}</div></div>`
 }
 function tabs(){
  if(S.graph||S.lock)return ''
  if(S.shelf==='stars')return ''
  if(!['all','notes','library'].includes(S.shelf)){
   return `<div class="aTrail">${S.role!=='owner'?safe(t(S.role))+' / ':''}${button('folder',shelfLabel(S.shelf),'','',-1)}${S.trail.map((r,i)=>icon('next',13)+button('folder',title(r),'','',i)).join('')}</div>`
  }
  const choices=[['',t('authors')],...['owner','hermes','codex','dot','grok'].map(k=>[k,known(k)])]
  return `<div class="aLineFilters"><div class="aTabs">${['',...kinds].map(k=>button('kind',t(k||'all'),'',S.kind===k?'aSelected':'',k,`aria-pressed="${S.kind===k}"`)).join('')}</div>${pick('author',choices,S.author)}</div>`
 }
 function pager({size,page:p,data:{total,more,items}},compact=false){
  const max=total==null?Math.min(100000,p+(more?1:0)):Math.min(100000,Math.max(1,Math.ceil(total/size)))
  if(p===1&&(!items.length||(!more&&items.length<=10)))return ''
  const pages=[1,p-2,p-1,p,p+1,p+2,max].filter((v,i,a)=>v>0&&v<=max&&a.indexOf(v)===i).sort((a,b)=>a-b)
  const numbers=pages.map((v,i)=>(i&&pages[i-1]+1<v?' … ':'')+button('page',''+v,'',p===v?'aSelected':'',v,p===v?'aria-current="page"':'')).join('')
  const step=(dir,n,disabled)=>symbol('page',dir,dir,n,'step'+(disabled?' inactive':''))
  return `<footer class="aPager"><small>${items.length?t('range',{start:(p-1)*size+1,end:(p-1)*size+items.length}):''} ${total!=null?t('total',{n:total}):''}</small>
    ${pick('size',[10,20,50,100].map(n=>[n,t('size',{n})]),size,'entries')}
    ${p===1&&!more?'':`<div class="aPages">${step('prev',p-1,p===1)}${numbers}${step('next',p+1,!more||p>=max)}</div>
    <form class="aJump"><input name="number" aria-label="${t('jump')}" type="number" min="1" max="${total==null?100000:max}" required value="${p}"><button class="aBtn">${t('jump')}</button></form>`}</footer>`
 }
 // All list views share the same controls. A service that returns only a
 // continuation flag never gets a made-up total or last-page shortcut.
 function bindPages(root,update){
  const bar=root.querySelector('.aPager')
  if(!bar)return
  const size=bar.querySelector('[data-pick=size]')
  bar.querySelectorAll('.inactive').forEach(b=>b.disabled=true)
  bar.onclick=e=>{
   const target=e.target.closest('[data-lib=page]')
   if(!target)return
   e.stopPropagation()
   if(!target.disabled&&!target.hasAttribute('aria-current'))update(+target.dataset.val,+size.value)
  }
  bar.onchange=e=>{
   if(e.target!==size)return
   e.stopPropagation();update(1,+size.value)
  }
  bar.onsubmit=e=>{
   e.preventDefault();e.stopPropagation()
   const input=e.target.elements.namedItem('number')
   if(input?.checkValidity()&&Number.isInteger(+input.value))update(+input.value,+size.value)
  }
 }
 function draw(){
  if(!host)return
  host.className=(S.hidden||S.graph?'noFolders ':'')+(S.reading?'aReading ':'')+(S.narrow&&S.detail?'aMobileArticle ':'')+(S.lock?'isVault ':'')+(S.graph?'isGraph':'')
  host.innerHTML=top()+`<div class="aWorkspace">${side()}<div class="aCenter">${bar()}${tabs()}<div class="aContent"></div>${S.data&&!S.graph?pager(S):''}</div></div>`
  bindPages(host,(p,n)=>{S.page=p;S.size=n;refresh()})
  if(S.graph)return renderMap()
  const area=host.querySelector('.aContent')
  if(!S.data){area.innerHTML=spinner();return}
  if(!S.data.items.length){
   const first=S.page===1&&!S.query&&(S.lock?S.filter==='all':S.shelf==='all'&&!S.kind&&!S.author)
   area.innerHTML=first?blank(t(S.lock?'noVault':'noKnowledge'),t(S.lock?'noVaultDetail':'noKnowledgeDetail'),button('add',t(S.lock?'add':'new'),'plus','isBlue'),S.lock?'lock':'book'):blank(t(S.query?'noResults':'noRecords'),'',S.query||S.author||S.kind||S.page>1?button('reset',t('reset'),'refresh'):derived.includes(S.shelf)?button('compile',t('compile'),'sliders'):'')
   return
  }
  area.innerHTML=`<div class="aRows"></div><article class="aArticle"></article>`
  rows()
  detail()
 }
 function rows(){
  const list=host.querySelector('.aRows')
  if(!list)return
  const rect=list.scrollTop
  list.innerHTML=S.data.items.map((r,i)=>{
   const label=S.lock?r.name:title(r)
   const glyph=S.lock?secretIcon(r.kind):r.folder?'folder':documentIcons[r.kind]||'doc'
   const meta=S.lock?[vLabel(r.kind),expiry(r)||renderTime(r.updated)]:[r.folder?'':t(r.kind),r.role==='owner'?known(r.author):t(r.role),renderTime(r.time)]
   return `<button data-lib="row" data-val="${i}" title="${safe(label)}" class="aRow ${S.selected===i?'aCurrent':''}" aria-pressed="${S.selected===i}">
     <i class="aMark mark-${safe(glyph)}">${icon(glyph,18)}</i><span><b>${safe(label)}</b><small>${safe(meta.filter(Boolean).join(' · '))}</small></span>
     ${r.folder?icon('next',15):(r.starred||r.favorite)?`<i class="aStar">${icon('star',14)}</i>`:''}</button>`
  }).join('')
  list.scrollTop=rect
 }
 async function refresh(reset=false,want='',direct=null){
  const epoch=++listEpoch
  readEpoch++
  if(reset)S.page=1
  S.selected=null;S.detail=null;S.data=null;S.reading=false;S.trailDoc=[]
  graph?.destroy();graph=null
  draw()
  if(S.graph)return
  try{
   const {page,size,query,filter,sort,role,shelf,kind,folder,author}=S
   const data=await send('list',{page,size,query,filter,sort,role,shelf,kind,folder,author})
   if(epoch!==listEpoch)return
   if(direct&&!data.items.length&&!direct.folder){
    // A search hit may be a compiled output or an older entry outside the list window.
    // Its content and access are rechecked with the ordinary read endpoint.
    S.query='';S.data={items:[direct],total:1,more:false};draw();return select(0)
   }
   S.data=data
   if(S.graph)return
   draw()
   const i=want?data.items.findIndex(x=>(x.id||x.uri)===want):data.items.findIndex(x=>!x.folder)
   if(i>=0&&(want||!S.narrow))await select(i)
   else if(i<0&&direct&&!direct.folder)await read(direct)
  }catch(e){
   if(epoch!==listEpoch)return
   host.querySelector('.aContent').innerHTML=blank(t('error'),e.message,button('retry',t('retry'),'refresh'))
  }
 }
 async function select(i){
  const r=S.data.items[i]
  if(!r)return
  if(r.folder){
   S.trail.push(r);S.folder=r.uri;S.query=''
   return refresh(true)
  }
  S.trailDoc=[];S.selected=i;rows()
  if(S.lock&&r.removed){readEpoch++;S.detail=r;if(S.narrow)host.classList.add('aMobileArticle');return detail()}
  await read(r)
 }
 async function read(r,params={}){
  const epoch=++readEpoch
  const pane=host.querySelector('.aArticle')
  if(!pane)return
  if(S.narrow)host.classList.add('aMobileArticle')
  pane.innerHTML=spinner()
  try{
   const row=await send('read',S.lock?{id:r.id}:{uri:r.uri,role:r.role,...params})
   if(epoch!==readEpoch)return
   if(S.lock)row.favorite=r.favorite
   S.detail=row
   detail()
  }catch(e){
   if(epoch===readEpoch)pane.innerHTML=blank(t('error'),e.message,button('back',t('back'),'prev')+button('retry',t('retry'),'refresh'))
  }
 }
 function detail(){
  const pane=host.querySelector('.aArticle')
  if(!pane)return
  const row=S.detail
  if(!row){pane.innerHTML=blank(t('choose'));return}
  const back=!row.history&&(S.narrow||S.trailDoc.length)?symbol('back','back','prev'):''
  pane.innerHTML=back+(S.lock?vaultDetail(row):article(row))
  pane.scrollTop=0
 }

 // Markdown remains text unless it matches a supported formatting token. Raw HTML,
 // images and non-HTTPS schemes never become live page content.
 function markdown(text,base='',role='owner',heading=''){
  const refs=[]
  function link(label,url){
   const external=/^https?:\/\/[^\s]+$/i.test(url)
   if(external)return `<a href="${safe(url)}" rel="noopener noreferrer" target="_blank">${safe(label)}${icon('forward',13)}</a>`
   let uri=url
   if(!uri.startsWith('viking://')){
    if(!base||/[:?#\\]/.test(url))return safe(label)
    try{uri=decodeURI(new URL(url,base).href)}catch{return safe(label)}
   }
   return `<button class="aInline" type="button" data-lib="ref" data-val="${safe(uri)}" data-owner="${safe(role)}">${safe(label)}</button>`
  }
  function inline(line){
   let html='',start=0
   const rx=/\[([^\]\n]{1,300})\]\(([^)\s]{1,1500})\)|\[\[([^\]\n]{1,300})\]\]|\*\*([^*\n]{1,500})\*\*|\x60([^\x60\n]+)\x60/g
   for(const m of line.matchAll(rx)){
    html+=safe(line.slice(start,m.index))
    if(m[1]){
     let num=refs.findIndex(r=>r.url===m[2])
     if(num<0){refs.push({label:m[1],url:m[2]});num=refs.length-1}
     html+=link(m[1],m[2])+`<sup><button class="aCitation" data-lib="cite" data-val="${num}">[${num+1}]</button></sup>`
    }else if(m[3]){
     const [file,label]=m[3].split('|')
     html+=link(label||file,file.endsWith('.md')?file:file+'.md')
    }else if(m[4])html+='<b>'+safe(m[4])+'</b>'
    else html+='<code>'+safe(m[5])+'</code>'
    start=m.index+m[0].length
   }
   return html+safe(line.slice(start))
  }
  const lines=String(text||'').replace(/\r\n/g,'\n').split('\n')
  let html='',code=null,list='',table=false,paragraph=[]
  function close(){
   if(paragraph.length)html+='<p>'+paragraph.map(inline).join('<br>')+'</p>'
   paragraph=[]
   if(list)html+='</'+list+'>'
   if(table)html+='</table></div>'
   list='';table=false
  }
  for(const line of lines){
   if(/^\x60{3}/.test(line)){
    close()
    if(code){html+='<pre>'+safe(code.join('\n'))+'</pre>';code=null}else code=[]
    continue
   }
   if(code){code.push(line);continue}
   if(!line.trim()){close();continue}
   const head=line.match(/^(#{1,6})\s+(.+)/),item=line.match(/^\s{0,6}([-*+]|\d+\.)\s+(.+)/)
   if(head){close();if(head[2].trim()!==heading)html+='<h3>'+inline(head[2])+'</h3>';continue}
   if(/^>\s*/.test(line)){close();html+='<blockquote>'+inline(line.slice(1).trim())+'</blockquote>';continue}
   if(/^\|.*\|\s*$/.test(line)){
    if(!table){close();table=true;html+='<div class="aTable"><table>'}
    if(!/^\|[|:\-\s]+\|$/.test(line))html+='<tr>'+line.trim().slice(1,-1).split('|').map(x=>'<td>'+inline(x.trim())+'</td>').join('')+'</tr>'
    continue
   }
   if(item){
    const type=item[1].endsWith('.')?'ol':'ul'
    if(list!==type){close();list=type;html+='<'+type+'>'}
    html+='<li>'+inline(item[2])+'</li>';continue
   }
   if(list||table)close()
   paragraph.push(line)
  }
  close()
  if(code)html+='<pre>'+safe(code.join('\n'))+'</pre>'
  return html+(refs.length?`<div class="aSources"><h4>${t('sources')}</h4>${refs.map((r,i)=>`<p><span>[${i+1}]</span>${link(r.label,r.url)}</p>`).join('')}</div>`:'')
 }
 function changes(text){
  const lines=(text||'').split('\n')
  if(lines[0]?.startsWith('--- ')&&lines[1]?.startsWith('+++ '))lines.splice(0,2)
  const out=lines.filter(l=>l&&!l.startsWith('\\ ')).map(l=>{
   if(l.startsWith('@@'))return '<hr>'
   const kind=l[0]==='+'?'add':l[0]==='-'?'remove':'same'
   return `<p class="${kind}"><span>${safe(l[0])}</span>${safe(l.slice(1))}</p>`
  }).join('')
  return out?`<div class="aChanges">${out}</div>`:`<p class="aHint">${t('same')}</p>`
 }
 function versionPage(r){
  const h=r.history
  const dates=h.items.map((v,i)=>{
   const date=new Date(v.time).toLocaleString(locale,{timeZone:state.zone||undefined,dateStyle:'medium',timeStyle:'medium'})
   return [i,date+' · '+(i===1?t('previousSave'):i?t('earlier',{n:i}):t('current'))]
  })
  const body=h.diff!=null?changes(h.diff):`<div class="aBody">${markdown(h.content??r.content,r.uri,r.role,r.title)}</div>`
  return `<div class="aArticleBar">${button('live',t('readLive'),'prev')}<small>${t('history')}</small></div>
    <h2>${safe(r.title)}</h2>
    <div class="aRevisions">${pick('revision',dates,h.i,'history') }
     ${h.more?button('earlier',t('more')):''}
     ${h.i?button('diff',t(h.diff!=null?'snapshot':'compare'),'','tint'):''}</div>
    ${h.diff!=null?`<div class="aLegend"><span>− ${t('oldText')}</span><span>+ ${t('newText')}</span></div>`:''}
    ${body}`
 }
 async function versions(r,op,index){
  if(!r?.editable)return
  const epoch=++readEpoch
  const current=()=>S?.detail===r&&epoch===readEpoch
  const h=op==='history'?{items:[],more:'',i:0}:{...r.history}
  if(op==='history'||op==='earlier'){
   const before=h.more
   const data=await send('revisions',{uri:r.uri,before})
   if(!current())return
   if(!data.items.length||(!before&&data.items.length===1&&!data.more))return notice(t('noRevisions'))
   h.i=before?h.items.length:1
   h.items=[...h.items,...data.items.map(v=>({...v,before}))]
   h.more=data.more
  }else if(op==='choose'){h.i=index}
  const item=h.items[h.i]
  if(!item)return
  const compare=op==='diff'&&h.diff==null&&h.i
  if(h.i){
   const data=await send('revisions',{uri:r.uri,revision:item.id,before:item.before,diff:compare?1:0})
   h.content=data.content;h.diff=data.diff
  }else{delete h.diff;delete h.content}
  if(!current())return
  r.history=h
  detail()
  host.querySelector('.aRevisions select')?.focus({preventScroll:true})
 }
 // Hide only the native daily header followed by its matching Markdown heading.
 function briefingBody(r){
  if(r.role!=='owner'||r.kind!=='report'||r.managed!==false||r.editable!==false||
     !/^viking:\/\/resources\/compiled\/briefing\/(?:[^./?#%\\]+\/)*[^./?#%\\]+\.md$/.test(r.uri))return r.content
  return r.content.replace(/^\uFEFF?---\r?\ntype: daily-report\r?\ntitle: ([^\r\n]+)\r?\ndescription: [^\r\n]+\r?\ndate: \d{4}-\d{2}-\d{2}\r?\n---\r?\n(?=(?:\r?\n)*# \1(?:\r?\n|$))/,'')
 }
 function article(r){
  if(r.history)return versionPage(r)
  const favorite=symbol('star',r.starred?'unstar':'star','star','',r.starred?'aStar':'')
  const expand=symbol('expand',S.reading?'shrink':'open',S.reading?'collapse':'maximize')
  if(r.kind==='session'){
   const options=[['',t('live')],...r.segments.map(x=>[x,t('chapter',{n:+x.split('_')[1]})])]
   return `<div class="aArticleBar"><b>${t(r.role)}</b><div class="aTools">${pick('segment',options,r.segment,'sessions')}${button('sessionReport',t('sessionReport'),'trend')}${expand}</div></div>
    <div class="aTranscript">${r.messages.map(m=>`<div class="${m.role==='user'?'aMine':''}"><small>${t(m.role==='user'?'me':'assistant')} · ${safe(renderTime(m.time,true))}</small><p>${safe(m.text)}</p></div>`).join('')||blank(t('messages'),'','','chat')}</div>
    <div class="aTools">${r.page>1?button('segmentPage',t('prev'),'prev','',r.page-1):''}${r.more?button('segmentPage',t('next'),'next','',r.page+1):''}</div>`
  }
  const note=r.uri.includes('/resources/notebook/')
  const info=[known(r.author),renderTime(r.time,true),note?t(({grok:'grokScope',hermes:'hermesScope'})[r.role]||'notebookScope'):r.managed||r.registered?t(r.shared?'shared':'private'):''].filter(Boolean).join(' · ')
  const body=r.registered?r.content.replace(/^---\n[\s\S]*?\n---\n/,''):briefingBody(r)
  const heading=/^(?:index|README|SKILL)$/i.test(r.title)?r.content?.match(/^#\s+(.+)$/m)?.[1]||r.title:r.title
  const relate=r.role==='owner'&&r.kind!=='skill'?button('related',t('related'),'net'):''
  const share=r.deliveryTag?button('forwardBriefing',t('forwardBriefing'),'forward'):note?button('copyNote',t('copyNote'),'copy'):r.managed?button('share',t(r.shared?'unshare':'share')):r.role!=='owner'&&!r.registered?button('excerpt',t('copyAs'),'copy'):''
  const trackAction=r.registered||r.uri.includes('/memories/experiences/')?button('track',t(r.registered?'skillLog':'lineage'),'clock'):''
  return `<div class="aArticleBar"><small>${t(r.kind)}</small><div class="aTools">${favorite}${expand}${r.editable?symbol('edit','edit','compose')+symbol('revisions','history','clock'):''}${r.issue?button('issue',msg('cal.openTask'),'doc'):''}${relate}${share}${trackAction}</div></div>
   <div class="aTrack" hidden></div><h2>${safe(heading)}</h2><small>${safe(info)}</small>
   <div class="aBody">${markdown(body,r.uri,r.role,heading)}</div>`
 }
 function skillForm(){
  const el=formDialog(t('register'),`<p class="aHint">${t('skillShare')}</p>
    <label class="aAttach">${icon('doc',16)}${t('chooseSkill')}<input type="file" accept=".md"></label>
    <label>SKILL.md<textarea name="text" rows="12" required spellcheck="false" placeholder="${t('skillExample')}"></textarea></label>`,
    async d=>{
     const result=await send('register',d)
     if(!el.open||!S)return
     Object.assign(S,{shelf:'skills',author:'',role:'owner',folder:'',trail:[],query:'',kind:'',graph:false,sort:'newest'})
     await refresh(true,result.uri);notice(t('skillStored'))
    },'aWide')
  el.querySelector('[type=file]').onchange=e=>run(el,e.target,async()=>{
   const f=e.target.files[0]
   if(!f)return
   if(f.size>180000||!/\.md$/i.test(f.name))throw Error(msg('api.skill_invalid'))
   el.querySelector('textarea').value=(await f.text()).replace(/\r\n/g,'\n')
  })
 }
 async function track(row,node,page=1){
  const audit=row.registered
  node.innerHTML=spinner()
  const data=await send(audit?'audit':'lineage',{role:row.role,uri:row.uri,page})
  if(!node.isConnected||S?.detail!==row)return
  const summary=audit?'':data.counts.filter(r=>r.count).map(r=>`${safe(known(r.outcome))} ${r.count}`).join(' · ')
  node.innerHTML=(summary?`<p class="aHint">${summary}</p>`:'')+data.items.map(r=>`<div class="aProcess">
    ${audit?`<strong>${safe(known(r.action))} · ${safe(known(r.user))}</strong>`:button('ref',r.title,'doc','',r.uri,`data-owner="${safe(row.role)}"`)}<small>${safe(renderTime(r.time,true))}</small></div>`).join('')+
   (data.items.length?'':`<p class="aHint">${t(audit?'noRecords':'lineageNone')}</p>`)+
   (page>1?button('tracePage',t('prev'),'prev','',page-1):'')+(data.more?button('tracePage',t('next'),'next','',page+1):'')
 }
 function documentForm(old,excerpt=null){
  return formDialog(t(excerpt?'copyAs':old?'edit':'new'),`${excerpt?`<p class="aHint">${t('privateCopy')}</p>`:''}<label>${t('title')}<input name="title" required maxlength="70" value="${safe(old?.title||excerpt?.title)}" ${old?'readonly':'autofocus'}></label>
   <label>${t('category')}<select name="kind">${kinds.map(k=>`<option value="${k}" ${k===old?.kind?'selected':''}>${t(k)}</option>`).join('')}</select></label>
   <label>${t('text')}<textarea name="text" rows="12" required placeholder="${t('bodyHint')}">${safe(old?.content||excerpt?.content)}</textarea></label>`,
   async d=>{
    if(old&&!old.documentTag)throw Error(msg('api.object_conflict'))
    const result=await send('save',{...d,...(old?{uri:old.uri,version:old.version,documentTag:old.documentTag}:{})})
    Object.assign(S,{shelf:'library',author:'',role:'owner',folder:'',trail:[],query:'',kind:'',graph:false,sort:'newest'})
    await refresh(true,result.uri)
    notice(t('changed'))
   },'aWide')
 }
 async function sessionReport(r){
  const el=dialog(t('sessionReport'),spinner(),'aWide')
  const body=el.querySelector('.aModalBody'),args={role:r.role,uri:r.uri}
  async function load(){
   if(!el.open)return
   const data=await send('report-status',args)
   if(!el.open)return
   const waiting=['pending','queued','running','cancelling'].includes(data.status)
   const receipt=known(data.status)+(data.time?' · '+renderTime(data.time*1000,true):'')
   body.innerHTML=`<div class="aProcess"><b role="status">${safe(receipt)}</b>
     ${waiting?spinner():button('analyze',t(data.content?'analyzeAgain':'run'),'trend','tint')}</div>
     ${data.content?`<div class="aBody">${markdown(data.content)}</div>`:`<p>${t('reportTip')}</p>`}`
   if(waiting){pollTimer=setTimeout(()=>load().catch(e=>problem(el,e)),3500);return}
   const submit=body.querySelector('[data-lib=analyze]')
   submit.onclick=()=>run(el,submit,async()=>{
    if(!await askConfirm(t('sessionReport'),t('reportConsent'),t('run'))||!el.open)return
    await send('report-run',{...args,request:crypto.randomUUID()})
    await load()
   })
  }
  await load().catch(e=>problem(el,e))
 }
 async function jobs(){
  const el=dialog(t('compile'),spinner(),'aWide')
  const body=el.querySelector('.aModalBody')
  let config
  function saveLearning(enable){
   const save=async()=>{
    const result=await send('automatic',{enable:enable?'1':'0'})
    if(result?.automatic!==enable)throw Error(msg('api.operation_failed'))
   }
   // Track the confirmed write separately from the subsequent panel refresh.
   return typeof trackedAction==='function'?trackedAction({type:'learning'},save):save()
  }
  async function showLearning(){
   if(!el.open)return
   config=await send('settings')
   if(!el.open)return
   const m=config.extraction||config.models.find(x=>x.key===config.model)
   const model=[m?.name,m?.provider].filter(Boolean).join(' · ')||t('chooseExtraction')
   const on=config.automatic||config.legacy
   const mode=config.documentSearch||'combined'
   body.innerHTML=`<section style="overflow-wrap:anywhere">
     <label class="aCheck"><input type="checkbox" role="switch" data-learning ${on?'checked':''} ${!on&&(!config.ready||!config.model)?'disabled':''}><strong>${t('learning')}</strong></label>
     <p><small>${t('learningTip')}</small></p>
     <div>${t('processingModel')} ${button('models',model,'forward')}</div>
     ${!config.model?`<small>${t(config.paused?'pausedModel':'modelTip')}</small>`:''}
     <p><small>${t('learningScope')}</small></p>
     ${config.legacy?`<p>${t('legacyLearning')} ${button('upgradeLearning',t('learning'),'refresh')}</p>`:''}
     <details data-receipts ${on?'open':''}><summary>${t('learningHistory')}</summary><div aria-live="polite">${spinner()}</div></details>
    </section>
    <section class="aProcess"><div><label for="aDocumentSearch"><strong>${t('documentSearch')}</strong></label>
    <small id="aSearchHelp">${t('documentSearchHint')}</small></div>
    <select id="aDocumentSearch" aria-describedby="aSearchHelp">${['combined','literal'].map(k=>`<option value="${k}" ${mode===k?'selected':''}>${t('search_'+k)}</option>`).join('')}</select>
    <small role="status" data-search-status></small></section>
    <h3>${t('workflows')}</h3><small>${t('workflowTip')}</small><div class="aProcesses">${spinner()}</div>`
   const toggle=body.querySelector('[data-learning]')
   toggle.onchange=()=>run(el,toggle,async()=>{
    const enable=toggle.checked
    try{await saveLearning(enable)}
    catch(e){toggle.checked=!enable;throw e}
    notice(t('changed'))
    await showLearning()
   })
   const selector=body.querySelector('#aDocumentSearch')
   const feedback=body.querySelector('[data-search-status]')
   selector.onchange=()=>run(el,selector,async()=>{
    const wanted=selector.value
    feedback.textContent=''
    try{
     const saved=await send('document-search',{mode:wanted})
     if(saved.documentSearch!==wanted)throw Error(msg('api.operation_failed'))
     config.documentSearch=wanted
     feedback.textContent=t('changed')
     if(S?.query&&!S.lock&&!S.graph&&['all','library','notes'].includes(S.shelf))await refresh(true)
    }catch(e){selector.value=config.documentSearch||'combined';throw e}
   })
   const receipts=body.querySelector('[data-receipts] div')
   const experience=m=>button('learned',(m.change?t('memory_'+m.change)+' · ':'')+m.title,'book','',m.uri,'data-owner="'+safe(m.role)+'"')
   async function loadReceipts(){
    const {items,memories}=await send('recent-learning')
    if(!receipts.isConnected)return
    const linked=new Set(items.flatMap(r=>(r.changes||[]).map(m=>m.uri)))
    const others=memories.filter(m=>!linked.has(m.uri))
    receipts.innerHTML=(items.length?`<small>${t('learningResults')}</small>`+button('reloadReceipts',t('reloadReceipts'),'refresh'):t('noRecords'))+
     items.map(r=>`<div class="aProcess"><div><strong>${safe(r.source)}</strong><small>${safe([known(r.role),t(r.kind),renderTime(r.time,true),known(r.state)].join(' · '))}</small>
      ${r.changes?.length===0?`<small>${t('noExperienceChange')}</small>`:''}
      ${(r.changes||[]).map(experience).join('')}</div>
      ${r.state!=='unconfirmed'?button('learnSource',t('learnSource'),'forward','',r.session):''}</div>`).join('')+
     (others.length?`<small>${t('otherExperience')}</small>`:'')+
     others.map(m=>`<div class="aProcess">${experience(m)}<small>${safe(known(m.role))}</small></div>`).join('')
   }
   receipts.onclick=e=>{
    const reload=e.target.closest('[data-lib=reloadReceipts]')
    if(reload){e.stopPropagation();run(el,reload,loadReceipts)}
   }
   loadReceipts().catch(e=>{receipts.textContent=e.message})
   await loadJobs()
  }
  async function loadJobs(){
   if(!el.open)return
   if(!config.ready){body.querySelector('.aProcesses').textContent=msg('api.knowledge_missing');return}
   const {jobs:items,available}=await send('jobs')
   if(!el.open)return
   let watch=false
   const section=()=>Object.entries(items).map(([key,val])=>{
    const latest=val.runs[0]
    const waiting=['pending','queued','running','cancelling'].includes(latest?.status)
    watch||=waiting
    const enabled=!!config.model&&available
    const stamp=latest?renderTime(latest.time*1000,true):''
    const count=latest?Object.values(latest.counts).reduce((a,n)=>a+n,0):0
    return `<section class="aProcess"><div><strong>${t(key)}</strong>
       <small class="${waiting?'isWorking':''}">${safe(known(latest?.status||'notStarted'))}${stamp?' · '+safe(stamp):''}${latest?.status==='completed'?' · '+t('outputs',{n:count}):''}</small>
       ${val.auto?`<small>${t('scheduled')} ${safe(renderTime(val.next,true))}</small>`:''}</div>
       <div class="aTools">${button('auto',t(val.auto?'pauseAuto':'daily'),'clock','',key,val.auto?'data-pause="1"':enabled?'':'disabled')}
       ${button('run',t('run'),'refresh','tint',key,enabled&&!waiting?'':'disabled')}</div></section>`
   }).join('')
   const list=`<div class="aProcesses">${section()}</div>`
   body.querySelector('.aProcesses').outerHTML=list
   clearTimeout(pollTimer)
   if(watch)pollTimer=setTimeout(()=>loadJobs().catch(e=>problem(el,e)),4500)
  }
  body.onclick=e=>{
   const b=e.target.closest('[data-lib]')
   if(!b)return
   run(el,b,async()=>{
    if(b.dataset.lib==='models'){
     if(!await showPanel('model:extract')&&el.open)throw Error(msg('ui.target_missing'))
     return
    }
    if(b.dataset.lib==='upgradeLearning'){await saveLearning(true);return showLearning()}
    if(['learnSource','learned'].includes(b.dataset.lib)){
     const panel=b.closest('.aProcess')
     const old=panel.nextElementSibling
     if(old?.classList.contains('aLearningText')){
      old.remove()
      if(old.dataset.ref===b.dataset.val)return
     }
     panel.pendingSource=b
     const source=b.dataset.lib==='learned'?await send('learned-experience',{role:b.dataset.owner,uri:b.dataset.val}):await send('learning-source',{session:b.dataset.val})
     if(!el.open||panel.pendingSource!==b)return
     panel.insertAdjacentHTML('afterend',`<div class="aLearningText" data-ref="${safe(b.dataset.val)}">${source.messages.map(m=>`<p style="white-space:pre-wrap;overflow-wrap:anywhere">${safe(m.text)}</p>`).join('')||t('noRecords')}</div>`)
     return
    }
    const job=b.dataset.val,manual=b.dataset.lib==='run',pausing=b.dataset.lib==='auto'&&b.dataset.pause==='1'
    if(!pausing&&!await askConfirm(t(job),t('compileConsent'),t(manual?'run':'daily')))return
    const args=manual?{request:crypto.randomUUID()}:{auto:pausing?'0':'1'}
    await send('compile',{job,...args})
    await loadJobs()
   })
  }
  await run(el,null,showLearning)
  if(!el.open)return
  const toggle=body.querySelector('[data-learning]')
  return toggle?.disabled?toggle.closest('label'):toggle
 }

 const vLabel=k=>k==='knowledge'?t('library'):k==='private'?t('privateKey'):known(k)
 function secretIcon(k){
  return {all:'lock',login:'team',stars:'star',trash:'trash',database:'server',ssh:'server',note:'doc',certificate:'shield',webhook:'forward',custom:'sliders'}[k]||'key'
 }
 function expiry(r){
  return r.expires?r.expires<S.data.today?t('expired'):t('expiry',{date:r.expires}):''
 }
 function specifications(type,values){
  const defs=S.data.types[type]||[]
  if(type==='api')return defs.slice(0,2).concat(S.data.auth[values.auth||'bearer'])
  if(type==='ssh'&&values.method==='private')return defs.slice(0,-1).concat(['*private','*passphrase'])
  return defs
 }
 function vaultForm(old){
  const types=Object.keys(S.data.types)
  const nameField=`<label>${t('vname')}<input autocomplete="off" autofocus maxlength="90" required name="vname" value="${safe(old?.name)}"></label>`
  const fields=`<div class="aPair"><label>${t('category')}<select name="kind" ${old?'disabled':''}>${types.map(v=>`<option value="${safe(v)}" ${v===old?.kind?'selected':''}>${safe(vLabel(v))}</option>`).join('')}</select></label>${nameField}</div>
   <div class="secretGrid"></div>
   <div class="aPair aExpiry"><label>${t('expireAt')}<input type="date" name="expires" value="${safe(old?.expires)}"></label>
   <label>${t('purpose')}<input name="purpose" maxlength="260" autocomplete="off" placeholder="${t('vnote')}" value="${safe(old?.purpose)}"></label></div>
   ${old?`<small>${t('keyChange')}</small>`:''}`
  const box=formDialog(t(old?'edit':'add'),fields,async d=>{
   const kind=old?.kind||d.kind,values={}
   for(const [name,value] of Object.entries(d)){
    if(!name.startsWith('item-'))continue
    const key=name.slice(5)
    if(!value&&old?.filled?.includes(key))continue
    values[key]=value
   }
   const saved=await send('save',{id:old?.id||'',version:old?.version||0,name:d.vname,kind,expires:d.expires,purpose:d.purpose,values:JSON.stringify(values)})
   Object.assign(S,{filter:'all',sort:'newest',query:''})
   await refresh(true,saved.id);notice(t('changed'))
  },'aWide')
  const form=box.querySelector('form'),grid=form.querySelector('.secretGrid')
  function paint(values){
   const type=form.kind.value
   const fields=specifications(type,values)
   const paired=['username','password','access','secret','host','port','client','driver','database','region','model','field','parameter','header']
   grid.innerHTML=fields.map(raw=>{
    const secret=raw.startsWith('*')
    const k=secret?raw.slice(1):raw
    const keep=old?.filled.includes(k)
    const tag='item-'+k
    const hint=keep?t('keep'):k==='private'?t('privateHint'):''
    const value=secret?'':safe(values[k]||'')
    const mandatory=secret?!keep&&!['passphrase','refresh'].includes(k):['username','host','client','field','parameter','header'].includes(k)
    const common=`name="${tag}" ${mandatory?'required':''} placeholder="${safe(hint)}"`
    const menu=k==='method'?['password','private']:k==='auth'?Object.keys(S.data.auth):null
    const large=['private','certificate','note','value'].includes(k)
    const file=k==='private'||k==='certificate'
    const input=menu?`<select name="${tag}">${menu.map(x=>`<option value="${x}" ${x===values[k]?'selected':''}>${safe(vLabel(x))}</option>`).join('')}</select>`:
     large?`<textarea rows="${k==='note'?6:4}" class="aSensitive" autocomplete="off" spellcheck="false" maxlength="150000" ${common}></textarea>`:
     `<input ${secret?secretAttrs:'type="'+(['site','endpoint','issuer'].includes(k)?'url':'text')+'" autocomplete="off"'} value="${value}" ${common} maxlength="${secret?80000:500}" ${k==='port'?'inputmode="numeric"':''}>`
    return `<div class="aField ${paired.includes(k)&&!large?'':'full'}"><label><span>${safe(vLabel(k))}${mandatory?' <em>*</em>':''}</span>${input}</label>${file?`<label class="aAttach">${icon('download',14)}${t('upload')}<input type="file" data-file="${k}"></label>`:''}</div>`
   }).join('')+(type==='api'&&(values.auth||'bearer')==='bearer'?`<small class="full">${t('useModel')}</small>`:'')
  }
  form.kind.onchange=()=>paint({})
  grid.onchange=async e=>{
   const el=e.target
   if(['item-auth','item-method'].includes(el.name)){
    const values={}
    for(const name of ['method','auth','host','port','username','endpoint']){
      const input=form.elements.namedItem('item-'+name)
      if(input)values[name]=input.value
    }
    paint(values)
   }
   if(el.dataset.file&&el.files.length)await run(box,null,async()=>{
    const file=el.files[0]
    if(file.size>150000)throw Error(t('invalidFile'))
    const data=await file.text()
    if(!data.includes('-----BEGIN ')||!data.includes('-----END '))throw Error(t('invalidFile'))
    form.elements.namedItem('item-'+el.dataset.file).value=data
    el.closest('label').classList.add('attached')
   })
  }
  paint(old?.values||{})
 }
 function vaultDetail(r){
  const meta=`<div class="aArticleBar"><small>${safe(vLabel(r.kind))}</small><div class="aTools">`
  const heading=`<h2>${safe(r.name)}</h2>`
  if(r.removed)return meta+button('undelete',t('restore'),'refresh')+'</div></div>'+heading+`<p class="aHint">${t('undeletePrompt')}</p>`
  const v=r.values,model=r.kind==='api'&&v.auth==='bearer'&&v.model
  const actions=symbol('star',r.favorite?'unstar':'star','star','',r.favorite?'aStar':'')+button('edit',t('edit'),'compose')+
    button('history',t('history'),'clock')+symbol('delete','delete','trash','','danger')
  const rows=specifications(r.kind,v).map(raw=>{
   const hidden=raw.startsWith('*'),k=hidden?raw.slice(1):raw,value=v[k]
   if(!value&&!r.filled.includes(k))return ''
   let text=hidden?'••••••••••':safe(['method','auth'].includes(k)?vLabel(value):value)
   if(['site','endpoint','issuer'].includes(k)&&/^https?:\/\//i.test(value))text=`<a href="${safe(value)}" rel="noopener noreferrer" target="_blank">${safe(value)}${icon('forward',14)}</a>`
   return `<div class="aKeyRow"><dt>${safe(vLabel(k))}</dt><dd>${text}</dd>${['method','auth'].includes(k)?'':symbol(hidden?'protected':'copy','copy','copy',k)}</div>`
  }).join('')
  const grants=r.grants.map(vLabel).join('、')
  return meta+actions+'</div></div>'+heading+`<small>${t('version',{n:r.version})} · ${safe(expiry(r)||t('noExpire'))}</small>
   <dl class="aKeyBox">${rows}</dl>${r.purpose?`<p class="aHint">${safe(r.purpose)}</p>`:''}
   <div class="aProcess"><div><strong>${t('use')}</strong><small>${safe(grants||t('onlyMe'))}</small></div>
   ${model?`<div class="aTools">${button('verify',t('verify'),'verify')}${button('grant',t('use'),'shield','tint')}</div>`:''}</div>`
 }
 async function copy(value){
  try{await navigator.clipboard.writeText(value)}catch{throw Error(t('copyBlocked'))}
  notice(t('copied'))
 }
 function protect(r,field){
  const text=`<small>${t('copyHint')}</small><label>${t('recheck')}<input type="password" name="password" autocomplete="current-password" autofocus required></label>`
  return formDialog(t('secretCopy'),text,async d=>{
    const p=await send('reveal',{...d,id:r.id,version:r.version,field})
    await copy(p.value);p.value=''
  },'','copy')
 }
 function grant(r){
  const fields=S.data.actors.map(actor=>`<label class="aCheck"><input type="checkbox" name="${safe(actor)}" value="1" ${r.grants.includes(actor)?'checked':''}>${safe(vLabel(actor))}</label>`).join('')
  return formDialog(t('use'),`<small>${t('useHint')}</small><fieldset>${fields}</fieldset>`,async d=>{
    await send('grant',{...d,id:r.id,version:r.version})
    await refresh(false,r.id);notice(t('changed'))
  })
 }
 async function history(r){
  const el=dialog(t('history'),spinner())
  await run(el,null,async()=>{
   const res=await send('history',{id:r.id})
   if(!el.open)return
   el.querySelector('.aModalBody').innerHTML=res.items.map(v=>`<section class="aProcess"><div><strong>${t('version',{n:v.version})}</strong>
     <small>${safe(renderTime(v.created,true))}</small></div>${v.version===r.version?`<small>${t('current')}</small>`:v.removed||v.destroyed?t('unavailable'):button('restore',t('restore'),'refresh','',v.version)}</section>`).join('')
   el.querySelector('.aModalBody').onclick=e=>{
    const b=e.target.closest('button')
    if(!b)return
    run(el,b,async()=>{
     if(!await askConfirm(t('restore'),t('restorePrompt'),t('restore')))return
     await send('restore',{id:r.id,version:r.version,target:b.dataset.val})
     el.close();await refresh(false,r.id);notice(t('changed'))
    })
   }
  })
 }

 const sensitive=/-----BEGIN [^-\n]*PRIVATE KEY-----|(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-)[a-zA-Z0-9_\-]{16,}|(?:bearer\s+|(?:api[_-]?key|password|passwd|access_token|refresh_token|client_secret|secret|私钥|密钥|密码)["']?\s*[:=：]\s*["']?)[^\s]{4,}/i
 async function transfer(file,box){
  if(!/^rollout-.+\.jsonl$/i.test(file.name))throw Error(t('format'))
  const enc=new TextEncoder()
  async function* contents(){
   let hold=''
   const source=file.stream().pipeThrough(new TextDecoderStream()).getReader()
   try{
    while(true){
     const {done,value}=await source.read()
     if(!box.open)return
     const lines=(hold+(value||'')).split('\n');hold=lines.pop()
     for(const line of lines)if(line.trim())yield JSON.parse(line)
     if(done){if(hold.trim())yield JSON.parse(hold);break}
    }
   }finally{await source.cancel()}
  }
  let id='',cursor=0,offset=0,batch=[],bytes=0
  async function flush(){
   if(!batch.length||!box.open)return
   const result=await send('import',{id,offset,items:JSON.stringify(batch)})
   if(result.offset!==offset+batch.length)throw Error(msg('api.object_conflict'))
   offset=result.offset;batch=[];bytes=0
  }
  for await(const row of contents()){
   const p=row.payload||{}
   if(row.type==='session_meta'&&!id){
    const ids=file.name.match(/[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}/ig)||[]
    if(!p.id||!ids.includes(p.id))throw Error(t('format'))
    id=[p.id,...ids.filter(x=>x!==p.id)].join('_')
    offset=(await send('import',{id})).offset
   }
   if(!id||row.type!=='response_item'||p.type!=='message'||!['user','assistant'].includes(p.role))continue
   const text=(p.content||[]).filter(x=>['input_text','output_text'].includes(x.type)&&typeof x.text==='string').map(x=>x.text).join('\n')
   if(!text.trim()||/^\s*(?:<(?:environment_context|permissions instructions|system_|developer_instructions)|# AGENTS\.md instructions)/.test(text))continue
   if(++cursor<=offset)continue
   if(sensitive.test(text))throw Error(t('unsafe'))
   const doc={role:p.role,text,timestamp:row.timestamp}
   const size=enc.encode(JSON.stringify(JSON.stringify(doc))).length+2
   if(size>=210000)throw Error(t('oversize'))
   if(size+bytes>245000||batch.length>=80)await flush()
   batch.push(doc);bytes+=size
  }
  if(!id||!cursor)throw Error(t('format'))
  await flush()
 }
 async function archivePanel(){
  const el=dialog(t('capture'),spinner(),'aWide')
  const body=el.querySelector('.aModalBody')
  async function render(){
   if(!el.open)return
   const [data,options]=await Promise.all([send('archive'),send('settings')])
   if(!el.open)return
   const active=data.enabled&&data.state!=='failed',device=data.device
   const ready=device?.available
   const progress=ready&&device.enabled?(device.online?t('deviceProgress',{n:device.seen,p:device.pending,b:device.blocked}):t('syncDisconnected')):''
   body.innerHTML=`<p class="aHint">${t('syncNotice')}</p>
    <div class="aProcess"><div><strong>${t(data.state)}</strong><small>${t('sessionsCount',{n:data.sessions})} · ${t('messagesCount',{n:data.messages})} · ${t('uncommitted',{n:data.pending})}</small></div>
    <div class="aTools">${symbol('status','retry','refresh')}${button('switch',t(active?'pauseSync':'startSync'),'',active?'':'isBlue',active?'0':'1',!active&&!options.model?'disabled':'')}</div></div>
    ${!options.model?`<p class="aHint">${msg('api.knowledge_model')}</p>`:''}
    ${active?`<div class="aProcess"><div><strong>${safe(device?.machine||t('syncDevice'))}</strong>
    <small>${progress||t(ready?device.online?'syncDevice':'syncDisconnected':'syncLegacy')}</small>
    ${progress&&device.blocked?`<small>${t('syncBlocked')}</small>`:''}</div>
    ${ready?button('sync',t(device.enabled?'syncOff':'syncOn'),'',device.enabled?'':'tint',device.enabled?'0':'1',!device.enabled&&!device.online?'disabled':''):''}</div>
    <form class="syncForm" data-machine="${safe(device?.device)}" hidden autocomplete="off"><p class="aHint">${t('syncConsent')}</p>
     <label>${t('recheck')}<input name="password" type="password" required autocomplete="current-password"></label>
     <footer>${button('abort',t('cancel'))}<button class="aBtn isBlue" type="submit">${t('syncOn')}</button></footer>
    </form>
    <h3>${t('syncImport')}</h3><p class="aHint">${t('syncExplain')}</p><label class="aAttach">${icon('doc',16)}${t('files')}<input type="file" multiple accept=".jsonl"></label><p role="status"></p>`:''}`
  }
  body.onclick=e=>{
   const b=e.target.closest('button[data-lib]');if(!b)return
   const form=body.querySelector('form')
   if(b.dataset.lib==='sync'&&b.dataset.val==='1'){form.hidden=false;form.password.focus();return}
   if(b.dataset.lib==='abort'){form.reset();form.hidden=true;return}
   run(el,b,async()=>{
    if(b.dataset.lib==='sync')await send('sync-device',{enable:'0'})
    if(b.dataset.lib==='switch')await send('capture',{enable:b.dataset.val})
    await render()
   })
  }
  body.onsubmit=e=>{
   e.preventDefault()
   const form=e.target
   run(el,e.submitter,async()=>{
    await send('sync-device',{enable:'1',device:form.dataset.machine,password:form.password.value})
    form.reset();await render()
   })
  }
  body.onchange=e=>e.target.files&&run(el,e.target,async()=>{
   const files=[...e.target.files]
   const status=body.querySelector('[role=status]')
   for(const [i,file] of files.entries()){
    if(!el.open)return
    status.textContent=t('uploading',{i:i+1,n:files.length})
    try{await transfer(file,el)}
    catch(e){status.textContent='';throw e instanceof SyntaxError?Error(t('format')):e}
   }
   status.textContent=t('savedFile',{n:files.length})
   e.target.value=''
  })
  await run(el,null,render)
 }
 async function renderMap(){
  const here=host.querySelector('.aContent')
  graph?.destroy()
  graph=KnowledgeMap(here,{api:send,focus:S.focus,t,icon,esc,button,symbol,read:async uri=>{
   const data=await send('read',{role:'owner',uri})
   return `<h2>${safe(data.title)}</h2><div class="aBody">${markdown(briefingBody(data),uri,'owner',data.title)}</div>`
  }})
  await graph.load()
 }
 function change(e){
  const key=e.target.dataset.pick
  if(!key)return
  const v=e.target.value
  if(key==='revision')return run(host,e.target,()=>versions(S.detail,'choose',+v))
  if(key==='segment')return read(S.detail,{segment:v,page:1})
  if(key==='sort'||key==='author'){S[key]=v;return refresh(true)}
 }
 async function click(e){
  const b=e.target.closest('[data-lib]')
  if(!b||b.disabled||!host?.contains(b))return
  const a=b.dataset.lib,v=b.dataset.val
  if(!a||a.startsWith('map-'))return
  const r=S.detail
  return run(host,b,async()=>{
   if(a==='row')return select(+v)
   if(a==='retry')return refresh()
   if(a==='live'){readEpoch++;delete r.history;return detail()}
   if(a==='revisions'||a==='diff'||a==='earlier')return versions(r,a==='revisions'?'history':a)
   if(a==='issue'&&r?.issue)return Portal.detail(r.issue,b)
   if(a==='reset'){S.author='';S.kind='';S.query='';return refresh(true)}
   if(a==='compile')return jobs()
   if(a==='import')return archivePanel()
   if(a==='register')return skillForm()
   if(a==='view'||a==='related'){
    const next=a==='related'||v==='network'
    if(next===S.graph)return
    readEpoch++
    S.focus=a==='related'?r.uri:'';S.graph=next;S.reading=false
    if(!next){graph?.destroy();graph=null;if(!S.data)return refresh()}
    return draw()
   }
   if(a==='back'){
    if(S.trailDoc.length)return read(S.trailDoc.pop())
    S.reading=false;S.detail=null;S.selected=null;return draw()
   }
   if(a==='cite'){
    const area=b.closest('.aBody')
    const item=area?.querySelectorAll('.aSources p')[+v]
    if(item){item.scrollIntoView({block:'nearest'});item.querySelector('button,a')?.focus({preventScroll:true})}
    return
   }
   if(a==='ref'){
    if(S.graph)return graph?.read(v)
    if(S.detail)S.trailDoc.push(S.detail)
    return read({role:b.dataset.owner||'owner',uri:v})
   }
   if(a==='shelf'){
    const [role,key]=v.split(':')
    S.role=role;S.query='';S.kind='';S.author='';S.folder='';S.trail=[]
    if(S.lock)S.filter=key
    else S.shelf=key
    if(S.narrow)S.hidden=true
    return refresh(true)
   }
   if(a==='kind'){S.kind=v;return refresh(true)}
   if(a==='folder'){
    S.trail=S.trail.slice(0,+v+1);S.folder=S.trail.at(-1)?.uri||'';S.query=''
    return refresh(true)
   }
   if(a==='expand'){S.reading=!S.reading;return draw()}
   if(a==='folders'){S.hidden=!S.hidden;return draw()}
   if(a==='add'&&S.lock&&!S.data)return
   if(a==='add'||a==='edit')return S.lock?vaultForm(a==='edit'?r:null):documentForm(a==='edit'?r:null)
   if(!r)return
   if(a==='copyNote')return copy(r.content)
   if(a==='forwardBriefing'){
    if(!await askConfirm(t('forwardBriefing'),t('confirmBriefing',{channel:({weixin:msg('ui.wechat'),feishu:msg('ui.feishu'),telegram:'Telegram'})[r.channel]||r.channel}),t('forwardBriefing')))return
    const reply=await send('forward-briefing',{uri:r.uri,role:r.role,tag:r.deliveryTag})
    notice(t('deliveryProgress')+' · '+msg('cal.'+reply.status))
    return
   }
   if(a==='sessionReport')return sessionReport(r)
   if(a==='excerpt')return documentForm(null,r)
   if(a==='track'||a==='tracePage'){
    const node=host.querySelector('.aTrack')
    if(a==='track'&&!node.hidden){node.hidden=true;return}
    node.hidden=false;return track(r,node,+v||1)
   }
   if(a==='segmentPage')return read(r,{segment:r.segment,page:+v})
   if(a==='star'){
    const data=S.lock?{id:r.id,value:r.favorite?0:1}:{uri:r.uri,role:r.role,value:r.starred?0:1}
    await send('star',data)
    if(!S)return
    if(S.shelf==='stars'||S.filter==='stars')return refresh()
    if(S.lock)r.favorite=!!data.value;else r.starred=!!data.value
    const row=S.data.items.find(x=>S.lock?x.id===r.id:x.uri===r.uri)
    if(row)Object.assign(row,S.lock?{favorite:r.favorite}:{starred:r.starred})
    rows();detail();return
   }
   if(a==='share'){
    if(!r.shared&&!r.documentTag)throw Error(msg('api.object_conflict'))
    const action=t(r.shared?'unshare':'share')
    if(!await askConfirm(action,t(r.shared?'stopShare':'grantShare'),action))return
    const next=await send('share',{uri:r.uri,role:r.role,value:r.shared?0:1,documentTag:r.documentTag})
    if(S?.detail===r){S.detail=next;detail()}
    return
   }
   if(a==='copy')return copy(r.values[v])
   if(a==='protected')return protect(r,v)
   if(a==='history')return history(r)
   if(a==='grant')return grant(r)
   if(a==='delete'||a==='undelete'){
    const restore=a==='undelete',action=t(restore?'restore':'delete')
    if(!await askConfirm(action,t(restore?'undeletePrompt':'deletePrompt'),action))return
    await send(a,{id:r.id,version:r.version})
    if(!S)return
    if(restore)S.filter='all'
    await refresh(restore,restore?r.id:'')
    return notice(t(restore?'changed':'deleted'))
   }
   if(a==='verify'&&await askConfirm(t('verify'),t('verifyAsk'),t('verify'))){
    const response=await send('verify',{id:r.id,version:r.version})
    notice(t(response.matched?'verifiedModel':'verifyMissing'))
   }
  })
 }
 async function output(shelf){
  if(!S||S.lock||!derived.includes(shelf))return
  Object.assign(S,{shelf,role:'owner',author:'',query:'',folder:'',trail:[],kind:'',graph:shelf==='graph',focus:''})
  await refresh(true)
 }
 async function fromMember(author){
  if(!S||S.lock)return
  Object.assign(S,{author,query:'',role:'owner',shelf:'all',folder:'',trail:[],kind:'',graph:false})
  await refresh(true)
 }
 async function saved(query='',want='',direct=null){
  if(!S)return
  if(S.lock)S.filter='stars'
  else S.shelf='stars'
  Object.assign(S,{query,author:'',role:'owner',folder:'',trail:[],kind:'',graph:false})
  await refresh(true,want,direct)
 }
 async function locate(r){
  if(!S||!r)return
  const id=r.id||r.uri
  if(r.starred||r.favorite)await saved(r.title||r.name||'',id,r)
  else{
   if(!S.lock&&r.role&&r.role!=='owner'){S.role=r.role;S.shelf=r.uri?.includes('/resources/notebook/')?'notebook':'memory'}
   if(r.name)S.query=r.name
   else if(r.title&&S.role==='owner')S.query=r.title
   await refresh(true,id,r)
  }
 }
 async function documentAt(uri,valid,report=false){
  const ctx=S
  await locate({uri,role:'owner',kind:report?'report':'knowledge'})
  if(valid()&&ctx===S&&S?.detail?.uri===uri&&(!report||S.detail.kind==='report'))return host.querySelector('.aArticle')
 }
 async function reports(){
  await output('briefing')
  return S?.shelf==='briefing'&&S.data&&host.querySelector('.aContent')
 }
 function current(){
  if(!S||S.lock||!S.detail?.uri||S.narrow&&!host.classList.contains('aMobileArticle'))return null
  return {type:S.detail.kind==='report'?'report':'library',id:S.detail.uri}
 }
 function bookmark(){
  if(!S||S.lock)return
  const {role,shelf,author,query,folder,trail,kind,graph,focus,sort,page,size,filter}=S
  const row=S.detail
  const position=host.querySelector('.aArticle')?.scrollTop
  const list=host.querySelector('.aRows')?.scrollTop
  const article=host.classList.contains('aMobileArticle')
  const learning=!!(modal?.open&&modal.querySelector('[data-learning]'))
  return async valid=>{
   Object.assign(S,{role,shelf,author,query,folder,trail,kind,graph,focus,sort,page,size,filter})
   await refresh(false,row?.uri,row)
   if(!valid())return
   host.classList.toggle('aMobileArticle',article)
   if(position&&host.querySelector('.aArticle'))host.querySelector('.aArticle').scrollTop=position
   if(list&&host.querySelector('.aRows'))host.querySelector('.aRows').scrollTop=list
   if(learning){
    const toggle=await jobs()
    if(valid()&&toggle?.isConnected){
     if(toggle.tabIndex<0)toggle.tabIndex=-1
     toggle.focus({preventScroll:true});toggle.scrollIntoView({block:'nearest'})
    }
   }
  }
 }
 return {current,bookmark,documentAt,reports,reportAt:(uri,valid)=>documentAt(uri,valid,true),page,mount,leave,markdown,locate,pager,bindPages,saved,fromMember,output,jobs}
})()
