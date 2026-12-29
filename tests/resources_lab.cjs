const { chromium }=require('playwright'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path')
const web=path.resolve(__dirname,'../web')
const app=fs.readFileSync(path.join(web,'app.js'),'utf8')
const head=app.slice(app.indexOf('function fieldHelp('),app.indexOf('function showCertDialog('))+app.slice(app.indexOf('const paths='),app.indexOf('const $='))
const library=fs.readFileSync(path.join(web,'library.js'),'utf8')
const libraryIcons=library.slice(library.indexOf(' Object.assign(paths,{'),library.indexOf(' const t=(key'))
;(async()=>{
 const browser=await chromium.launch({executablePath:process.env.HEADLESS_SHELL,args:['--disable-background-networking']})
 try{
 for(const [width,locale] of [[1366,'zh-CN'],[390,'en'],[320,'zh-CN']]){
  const localePack=JSON.parse(fs.readFileSync(path.join(web,'locales',locale+'.json'))).messages
  const fixture={
   items:['demo.png','notes.pdf','unused.txt'].map((name,i)=>({id:i+1,name,bytes:1123,type:i?'document':'image',group:0,tags:[],fav:false,gone:false,refs:i?[]:['personal','member:grok_test'],source:'upload',created:1})),
   groups:[{id:0,name:'Default',parent:0}],tags:[],rules:[],locations:[{id:'local',free:10500000},{id:'extra',free:7500000}],location:'local',refNames:{'member:grok_test':'Fixture Grok'}
  }
  let fixtureCalls=[],uploadFailures=1,rejectTags=false
  const pickerWrites=[]
  let releasePickerUpload
  const pickerUpload=new Promise(resolve=>{releasePickerUpload=resolve})
  let p=await browser.newPage({viewport:{width,height:850},isMobile:width<800,hasTouch:width<800})
  p.setDefaultTimeout(3800)
  const errors=[]
  p.on('pageerror',e=>errors.push(e.message))
  p.on('console',m=>{if(m.type()==='error')errors.push(m.text())})
  await p.exposeFunction('callFixture',(action,d)=>{
   fixtureCalls.push([action,d])
   const selected=()=>fixture.items.filter(x=>d.ids.includes(x.id))
   if(action==='list')return fixture
   const save=(rows,d)=>{if(d.id){Object.assign(rows.find(x=>x.id===d.id),d);return {id:d.id}} const id=rows.length+1;rows.push({...d,id});return {id}}
   switch(action){
    case 'group':{
     const row=save(fixture.groups,d)
     if(row.id===3)fixture.groups.push(
      {id:101,name:'Gamma',parent:3},{id:102,name:'Delta',parent:3},
      {id:103,name:'Zeta',parent:2},{id:104,name:'Omega',parent:0},
      {id:105,name:'长名称分组 · Long folder name',parent:103},{id:106,name:'Other designs',parent:103}
     )
     return row
    }
    case 'tag':return save(fixture.tags,d)
    case 'rule':return save(fixture.rules,d)
    case 'favorite':selected().forEach(f=>f.fav=d.fav);break
    case 'tags':
     if(rejectTags)throw Error('Fixture tag save rejected')
     selected().forEach(f=>f.tags=[...d.tags,...f.tags.filter(id=>d.keep?.includes(id)&&!d.tags.includes(id))])
     break
    case 'move':selected().forEach(f=>f.group=d.group);break
    case 'trash':selected().forEach(f=>{assert(!f.refs.length);f.gone=true});break
    case 'restore':selected().forEach(f=>f.gone=false);break
    case 'storage':fixture.location=d.location;break
    case 'classify':selected().forEach(f=>f.group=3);break
    default:throw Error(action)
   }
   return {}
  })
  await p.exposeFunction('uploadFixture',async(name,bytes)=>{
   if(uploadFailures-->0)throw Error('Fixture retry')
   fixture.items.push({id:4,name,bytes,type:'document',group:0,tags:[],fav:false,gone:false,refs:[],source:'upload',created:2})
   return {id:4,reused:false}
  })
  await p.route('**/*',async r=>{
   const u=new URL(r.request().url())
   if(u.hostname!=='res.fixture')return r.abort()
   const f=u.pathname.slice(1)
   if(!f)return r.fulfill({contentType:'text/html',headers:{'Content-Security-Policy':"style-src 'self'; script-src 'self'; img-src 'self' data: blob:"},body:'<!doctype html><html lang="'+locale+'"><head><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1"><title>Resources fixture</title><link rel=stylesheet href="/app.css"><link rel=stylesheet href="/library.css"><link rel=stylesheet href="/resources.css"><link rel=stylesheet href="/studio.css"></head><body><div id="desk"><aside></aside><main></main></div><script src="/fixture.js"></script><script src="/resources-ui.js"></script><script src="/resources.js"></script><script src="/resource-api.js"></script><script src="/mount.js"></script></body></html>'})
   if(f==='fixture.js')return r.fulfill({contentType:'application/javascript',body:head+'\n'+libraryIcons+'\nconst locale='+JSON.stringify(locale)+'; const dict='+JSON.stringify(localePack)+';const msg=(k,p={})=>(dict[k]||k).replace(/\\{(\\w+)\\}/g,(_,n)=>p[n]??""); const esc=v=>String(v).replace(/[&<>"\']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;","\\\"":"&quot;","\'":"&#39;"}[c])); const ResourceAPI={call: callFixture,url:(id,download=false)=>"/media/"+id+(download?"?download=1":""),upload:async (file,onProgress)=>{onProgress(35);await new Promise(r=>setTimeout(r,500));onProgress(100);return uploadFixture(file.name,file.size)}};'})
   if(f==='mount.js')return r.fulfill({contentType:'application/javascript',body:'const api=(name,d)=>callFixture(name.split("/")[1],d);document.querySelector("main").innerHTML=Resources.page();Resources.mount()'})
   if(f==='api/resources/upload'){
    const name=decodeURIComponent(r.request().headers()['x-file-name'])
    pickerWrites.push(name)
    await pickerUpload
    const item={id:200+pickerWrites.length,name,type:'image',group:0,bytes:100,tags:[]}
    fixture.items.push(item)
    return r.fulfill({json:item})
   }
   if(/^api\/resources\/\d+$/.test(f))return r.fulfill({contentType:'image/webp',path:path.join(web,'mountains.webp')})
   if(f.startsWith('media/'))return r.fulfill({contentType:'image/webp',path:path.join(web,'mountains.webp')})
   if(/^[\w.-]+$/.test(f)&&fs.existsSync(path.join(web,f)))return r.fulfill({path:path.join(web,f)})
   return r.fulfill({status:204})
  })
  const L=s=>p.locator(s)
  const act=(name,id)=>L('[data-r="'+name+'"]'+(id!==undefined?'[data-v="'+id+'"]':'')).first().click()
  const dialog=s=>L('dialog[open] '+s)
  const submit=()=>dialog('[type=submit]').click()
  const count=async n=>{for(let i=0;i<30;i++){if(await L('[data-resource]').count()===n)return;await p.waitForTimeout(50)}assert.equal(await L('[data-resource]').count(),n,JSON.stringify(errors)+' '+await p.locator('body').innerText())}
  const folders=async()=>{if(width<780&&!(await L('.rGroups').isVisible()))await act('folders')}
  const branch=async id=>{await folders();await act('scope',id)}
  const saveShot=async n=>{assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));if(process.env.RESOURCE_SCREENSHOTS)await p.screenshot({path:path.join(process.env.RESOURCE_SCREENSHOTS,width+'-'+n+'.png')})}
  await p.goto('http://res.fixture/');assert.equal(await p.title(),'Resources fixture');await count(3);await saveShot('library')
  await act('upload')
  assert.equal(await dialog('[name=group]').inputValue(),'0')
  assert.equal(await dialog('[name=group] option[value="-1"]').count(),0)
  await act('close')
  const order=()=>L('[data-resource]').evaluateAll(rows=>rows.map(el=>Number(el.dataset.resource)))
  const orderOption=async(selector)=>{
   await L('.rSortLabel').click()
   await L('.rOrderMenu '+selector).click()
  }
  const sortedBy=key=>orderOption('[data-r-sort="'+key+'"]')
  assert.deepEqual(await order(),[3,2,1])
  await L('.rFlipOrder').click()
  assert.deepEqual(await order(),[1,2,3])
  await sortedBy('name')
  assert.deepEqual(await order(),[1,2,3])
  await orderOption('[data-r-dir=desc]')
  assert.deepEqual(await order(),[3,2,1])
  await sortedBy('size')
  assert.deepEqual(await order(),[3,2,1])
  await sortedBy('type')
  const typeOrder=await order()
  await L('.rFlipOrder').click()
  assert.deepEqual(await order(),typeOrder.slice().reverse())
  await sortedBy('date')
  const firstPick=L('[data-resource="1"] [data-r=pick]')
  await firstPick.focus()
  await p.keyboard.press('Space')
  assert.equal(await firstPick.getAttribute('aria-pressed'),'true')
  assert(await firstPick.evaluate(button=>button===document.activeElement),'keyboard focus was lost when selecting a file')
  const view=which=>L('[data-r-view="'+which+'"]').click()
  await view('list');await L('.rList').waitFor()
  assert.equal(await L('[data-r-view=list]').getAttribute('aria-pressed'),'true')
  assert.equal(await L('[data-v="1"][data-r=pick]').getAttribute('aria-pressed'),'true')
  await view('grid')
  await act('unselect')
  await L('.rSortLabel').click()
  await saveShot('sort-view')
  await p.keyboard.press('Escape')
  await act('detail',1);assert.match(await L('dialog').innerText(),/Fixture Grok/)
  assert.equal(await dialog('[download]').getAttribute('href'),'/media/1?download=1')
  await act('close');await folders();await L('.rGroups [data-r=group-new]').click()
  await dialog('[name=name]').fill('Alpha');await submit();await count(0)
  await folders();await L('.rGroups [data-r=group-new]').click()
  assert.equal(await dialog('[name=parent]').inputValue(),'2')
  await dialog('[name=name]').fill('Beta');await submit();await count(0)
  await folders()
  const nested=L('.rBranches:not(.rChildren) > li:has(> .rTree [data-v="2"]) > .rChildren > li:has(> .rTree [data-v="3"]) > .rChildren')
  assert.equal(await nested.locator(':scope > li').count(),2)
  assert.equal(await L('.rGroups [data-v="3"]').getAttribute('aria-pressed'),'true')
  assert.equal(await L('.rGroups [style]').count(),0)
  const branchLengths=await nested.locator(':scope > li').evaluateAll(rows=>rows.map(row=>({
   vertical:parseFloat(getComputedStyle(row,'::before').height),horizontal:parseFloat(getComputedStyle(row,'::after').width)
  })))
  assert(branchLengths[0].vertical>branchLengths[1].vertical)
  assert(branchLengths[1].vertical>0&&branchLengths[1].vertical<20)
  const toggle=L('[data-r=fold][data-node="3"]')
  await toggle.click()
  assert(await nested.isHidden())
  assert.equal(await toggle.getAttribute('aria-expanded'),'false')
  await toggle.focus()
  await p.keyboard.press('Enter')
  assert(await nested.isVisible())
  assert.equal(await toggle.getAttribute('aria-expanded'),'true')
  assert(branchLengths.every(x=>x.horizontal>0))
  const footer=await L('.rGroupFooter').locator('button').evaluateAll(buttons=>buttons.map(x=>x.dataset.r+':'+x.dataset.v))
  assert.deepEqual(footer,['tags-manager:','rules:','storage:','scope:trash'])
  await saveShot('group-tree')
  await p.setViewportSize({width,height:440})
  const container=L('.rGroupContent'),trash=L('.rGroupFooter [data-v=trash]')
  const start=await trash.boundingBox()
  assert((await container.evaluate(x=>x.scrollHeight>x.clientHeight))&&start.y+start.height<=440)
  await container.evaluate(x=>x.scrollTop=x.scrollHeight)
  assert(await container.evaluate(x=>x.scrollTop>0))
  assert.deepEqual(await trash.boundingBox(),start)
  await saveShot('group-tree-scrolled')
  await p.setViewportSize({width,height:850})
  await branch('all');await count(3)
  await act('upload');await dialog('input[type=file]').setInputFiles({name:'fixture.webp',mimeType:'image/webp',buffer:fs.readFileSync(path.join(web,'mountains.webp'))})
  await submit();await dialog('.rTransfer[aria-valuenow="35"]').waitFor()
  assert.equal(await dialog('.rTransfer span').textContent(),'35%')
  assert.match(await dialog('.rPreviewColor').evaluate(el=>getComputedStyle(el).backgroundImage),/^url\("blob:/)
  await saveShot('upload-progress')
  await dialog('.rInvalid').waitFor();assert.match(await dialog('.rInvalid').innerText(),/Fixture retry/)
  await saveShot('upload-retry');await submit();await count(4)
  await folders();await act('tags-manager');await act('new');await dialog('[name=name]').fill('Reviewed');await submit();await dialog('[data-r=new]').waitFor();await act('close')
  await act('pick',4);await act('tags');await dialog('input[value="1"]').check();await submit();await L('.rBulk').waitFor({state:'hidden'})
  await act('filter-tag',1);await count(1)
  assert.equal(await L('[name=rTag]').innerText(),'Reviewed')
  await act('filter-tag',1);await count(4)
  const openTags=async()=>{await L('[name=rTag]').click();await L('#rTagFilter').waitFor()}
  const choice=id=>L('[name=rTagChoice][value="'+id+'"]')
  await openTags();await choice(1).check();await count(1)
  await p.keyboard.press('Escape')
  await L('#rTagFilter').waitFor({state:'hidden'})
  await act('pick',4);await act('move');await dialog('[name=group]').selectOption('3');await submit();await L('.rBulk').waitFor({state:'hidden'});assert.equal(fixture.items.find(f=>f.id===4).group,3)
  await branch('all');await count(4)
  await folders();await act('rules');await act('new');await dialog('[name=field]').selectOption('name')
  await dialog('[name=value]').fill('fixture');await dialog('[name=group]').selectOption('3');await submit();await dialog('[data-r=edit]').waitFor();await act('close')
  await act('pick',4);await act('classify');await submit();await L('.rBulk').waitFor({state:'hidden'})
  await act('pick',1);await act('pick',2);await L('.rBulk [data-r=trash]').click();assert.match(await L('dialog').innerText(),/demo.png/);await submit();await count(3)
  await branch('trash');await count(1);await act('pick',2);await act('restore');await submit();await count(0)
  await folders();await act('storage');await dialog('[name=location]').selectOption('extra');await saveShot('storage');await submit();assert.equal(fixture.location,'extra')
  assert(fixtureCalls.some(([a])=>a==='classify'))
  fixture.tags.push({id:2,name:'Team'},...Array.from({length:22},(_,i)=>({id:i+3,name:'Section-'+String(i+3).padStart(2,'0')})))
  fixture.tags[2].name='标'.repeat(60)
  fixture.tags[3].name='A'.repeat(60)
  fixture.items[0].tags=[1,2]
  fixture.items[1].tags=[2]
  fixture.items[2].tags=fixture.tags.slice(2).map(t=>t.id)
  await branch('all')
  await act('favorite',1)
  await choice(24).waitFor({state:'attached'})
  const tagWrites=()=>fixtureCalls.filter(([name])=>name==='tags')
  const beforeTags=tagWrites().length
  await act('pick',1);await act('pick',2);await act('tags')
  assert(await dialog('[name=tag][value="1"]').evaluate(el=>el.indeterminate))
  await dialog('[name=tag][value="5"]').check()
  rejectTags=true
  await submit()
  await dialog('.rError').waitFor()
  assert.deepEqual(fixture.items.slice(0,2).map(f=>f.tags),[[1,2],[2]])
  rejectTags=false
  await submit()
  await L('.rBulk').waitFor({state:'hidden'})
  assert.equal(tagWrites().length,beforeTags+2)
  for(const [,d] of tagWrites().slice(beforeTags)){
   assert.deepEqual(d.ids,[1,2]);assert.deepEqual(d.tags,[2,5]);assert.deepEqual(d.keep,[1])
  }
  assert.deepEqual(fixture.items.slice(0,2).map(f=>f.tags.map(Number).sort()),[[1,2,5],[2,5]])
  await openTags();await choice(1).check();await count(2)
  await choice(2).check();await count(1)
  await saveShot('match-all')
  await act('tag-mode','any');await count(3)
  await act('tag-mode','all');await count(1)
  await choice(3).check();await count(0)
  await act('clear-tags');await count(4)
  await L('[name=rTagSearch]').fill('missing-tag')
  assert(await L('#rTagFilter p').isVisible())
  await L('[name=rTagSearch]').fill('Section-24')
  assert(await L('#rTagFilter p').isHidden())
  assert.equal(await L('.rTagOptions label:visible').count(),1)
  await choice(24).check();await count(1)
  if(width<780)await L('.rShowMatches').click()
  else await p.keyboard.press('Escape')
  await L('#rTagFilter').waitFor({state:'hidden'})
  assert(await L('[data-r=filter-tag][data-v="24"]').isVisible())
  await view('list');await count(1);await view('grid')
  await act('filter-tag',24);await count(4)
  assert.equal(await L('[data-resource="3"] .rTagLinks [data-r=detail]').innerText(),'+20')
  await L('[data-resource="3"] .rTagLinks [data-r=detail]').click()
  assert.equal(await dialog('.rAllTags span').count(),22)
  assert(await dialog('.rAllTags').evaluate(el=>el.scrollWidth<=el.clientWidth+1))
  await saveShot('tag-detail');await act('close')
  fixture.items.push(...Array.from({length:25},(_,i)=>({
   ...fixture.items[0],id:101+i,bytes:i+2000000,name:'Sorted-'+(i+1)+'.png',tags:[],fav:false
  })))
  await act('favorite',1)
  await count(24)
  await sortedBy('size')
  assert.deepEqual((await order()).slice(0,3),[125,124,123])
  await L('.rFlipOrder').click()
  assert.equal((await order()).at(-1),120)
  await act('page',2)
  assert.deepEqual(await order(),[121,122,123,124,125])
  await p.evaluate(()=>{
   const parent=document.createElement('dialog')
   document.body.append(parent)
   parent.showModal()
   window.ResourceAPI.chooseImage(parent,()=>{})
  })
  const chooser=L('.assetChooser[open]')
  const closeButtons=chooser.locator('[data-action=close]')
  await chooser.locator('[data-id="1"]').click()
  const picture=name=>({name,mimeType:'image/webp',buffer:fs.readFileSync(path.join(web,'mountains.webp'))})
  await chooser.locator('[type=file]').setInputFiles([picture('first.webp'),picture('second.webp')])
  try{
   await chooser.locator('[data-progress=uploading]').waitFor()
   assert(await closeButtons.first().isDisabled())
   assert(await closeButtons.last().isDisabled())
   assert(await chooser.locator('[data-action=use]').isDisabled())
   await p.keyboard.press('Escape')
   await p.mouse.click(1,1)
   assert(await chooser.isVisible())
  }finally{releasePickerUpload()}
  await chooser.locator('[data-id="202"]').waitFor()
  await closeButtons.last().click()
  await chooser.waitFor({state:'hidden'})
  assert.deepEqual(pickerWrites,['first.webp','second.webp'])
  assert.deepEqual(errors,[]);console.log(width,locale,'PASS')
  await p.close()
 }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
