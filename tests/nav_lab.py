"""Run with Python 3, an isolated headless Chromium binary and a scratch directory."""
import ast
import html as markup
import json
import os
from pathlib import Path
import re
import subprocess
import sys

web = Path(__file__).resolve().parents[1] / "web"
browser, scratch = map(Path, sys.argv[1:])
scratch = scratch.resolve()
scratch.mkdir(exist_ok=True)
packs = {p.stem: json.loads(p.read_text("utf8")) for p in (web/"locales").glob("*.json")}
module = ast.parse((web.parent/"studio.py").read_text("utf8"))
roles = next(ast.literal_eval(n.value) for n in module.body if isinstance(n, ast.Assign)
             and getattr(n.targets[0], "id", "") == "roles")
template = (web/"index.html").read_text("utf8")
scripts = re.findall(r'src="/(.*?\.js)"', template)
styles = re.findall(r'href="/(.*?\.css)"', template)
html = '<!doctype html><meta charset=utf-8><style>' + '\n'.join((web/f).read_text("utf8") for f in styles)
html += '</style><div id="root"></div><script>const languagePacks='+json.dumps(packs)+'</script>'
for f in scripts:
    if f != "locales.js":
        html += '<script src="'+(web/f).as_uri()+'"></script>'
html += """<script>window.onerror=(m,f,l)=>document.documentElement.dataset.error=m+' '+l</script><script>

;(()=>{
const fixture={step:'home',zone:'UTC',zones:[],assistant:{active:true,model:{id:'mock'},profile:{name:'mock'}}}
const messages=[],errors=[]
const roles=ROLES_FIXTURE
let selection='',automatic=false
let release,answer='',context
window.onerror=(message,file,line)=>errors.push(message+' '+file+':'+line)
window.onunhandledrejection=e=>errors.push(e.reason?.stack||String(e.reason))
view='settings'
const handleError=error;error=e=>{if(e.message!==msg('ui.target_missing'))errors.push(e.stack);handleError(e)}
api=async (path,data={})=>{
 switch(path){
 case 'state':return fixture
 case 'studio/info':return {catalog:{},roles}
 case 'knowledge/vector':return {local:true,stage:'ready'}
 case 'knowledge/settings':return {ready:true,model:selection,modelId:selection,mode:selection?'fixed':'off',
  models:[{key:'existing',name:'Example',provider:'Fixture'}],automatic}
 case 'knowledge/jobs':return {jobs:{},available:true}
 case 'knowledge/recent-learning':return {items:[],memories:[]}
 case 'knowledge/automatic':automatic=data.enable==='1';return {}
 case 'studio/model':
  if(data.role!=='extract'||data.mode!=='fixed'||data.reuse!=='existing')throw Error('Unexpected model change')
  selection=data.reuse;return fixture
 case 'studio/chat-list':return {items:[{id:'c',title:'Chat',created:1}],folders:[]}
 case 'studio/chat-new':return {id:'c'}
 case 'studio/chat-read':return {messages:messages.slice()}
 case 'studio/chat-say':
  context=JSON.parse(data.page)
  if(!answer)await new Promise(resolve=>release=resolve)
  messages.push({question:data.value,answer})
  return {answer}
 case 'portal/task':return {id:data.id,title:'Task',messages:[],children:[],status:'done',at:'2026-12-20'}
 case 'portal/home':return {people:['a','b'].map(id=>({id,name:'Sam',role:'dot',status:'busy'})),activity:[],missing:[],layout:{paused:true}}
 case 'plans/targets':return {members:[]}
 case 'plans/list':return {jobs:[{id:'j'+data.page,name:'Job',target:{kind:'agent'},state:'paused'}],page:+data.page,more:data.page==='1',total:11}
 case 'knowledge/list':return {items:[],total:0}
 case 'knowledge/read':return {uri:data.uri,kind:'report',role:'owner',time:100,title:'Result',content:'Document'}
 default:return {}
 }
}
const pause=()=>new Promise(resolve=>setTimeout(resolve,20))
const verify=(a,label)=>{if(!a)throw Error(label+' '+errors.join(' ')+' '+document.body.innerText.slice(-400))}
async function run(){
 await pause()
 verify(state,$('#error')?.textContent||'startup')
 const base=workFeatures
 let title='Alpha',enabled=true,nav=true
 workFeatures=()=>({...base(),...enabled?{extra:{name:title,nav,icon:'home',render:()=>'<h2 id="extra">OK</h2>'}}:{}})
 for(const label of ['Alpha','Beta','Moved','Disabled']){
  title=label;enabled=label!=='Disabled';nav=label!=='Moved'
  await workspace()
  verify(!!$('[data-act=extra]')===(enabled&&nav),'nav '+label)
  verify(pageActions().extra===(enabled?title:undefined),'actions '+label)
  $('[data-hub=search]').click();await pause()
  const hit=[...document.querySelectorAll('.hHit')].find(b=>b.textContent===title)
  verify(!!hit===enabled,'search '+label)
  if(label==='Beta'){
   const field=$('.hSearchInput input')
   field.value='Bet';field.dispatchEvent(new Event('input'));await new Promise(r=>setTimeout(r,300))
   verify($('.hHit')?.textContent==='Beta','filtered search')
   $('.hHit').click();await pause();verify($('#extra'),'filtered result');view='settings';continue
  }
  if(hit){hit.click();await pause();verify($('#extra'),'destination '+label);view='settings'}
 }
 workFeatures=base
 await workspace()
 $('[data-x=float]').click();await pause()
 verify($('.bubble')&&!$('.suggest'),'empty')
 const bubble=$('.bubble')
 const send=async text=>{
  answer=text
  const input=$('.composer textarea');input.value='?';input.form.requestSubmit();await pause()
 }
 await send('[[navigate:team:b]]')
 verify(currentObject()?.id==='b'&&$('.navResult')&&current==='c'&&bubble===$('.bubble'),'same name')
 verify(context.actions.home&&context.view==='settings','context')
 $('[data-x=pageBack]').click();await pause()
 verify(view==='settings'&&current==='c','back')
 await send('')
 $('[data-act=schedule]').click();await pause()
 answer='[[navigate:team:a]]';release();await pause()
 verify(view==='schedule'&&$('.pageAction')&&bubble===$('.bubble'),'late')
 $('.pageAction').click();await pause()
 verify(currentObject()?.id==='a','manual')
 verify(await showPanel('schedule:j2')&&document.activeElement.dataset.v==='j2','pagination')
 verify(!await showPanel('schedule:removed')&&$('.navFailure'),'missing')
 verify(await showPanel('report:viking://resources/r.md')&&currentObject()?.type==='report'&&$('.aArticle').innerText.includes('Document'),'report')
 verify(await showPanel('channels:weixin')&&$('#dot-weixin')&&bubble===$('.bubble'),'channel')
 verify(!await showPanel('channels:invalid'),'invalid')
 const realApi=api
 let deferred
 api=(path,data)=>path==='state'?new Promise(resolve=>deferred=resolve):realApi(path,data)
 const opening=showPanel('channels:feishu')
 await pause()
 await showPanel('schedule')
 deferred(fixture);api=realApi
 verify(!await opening&&view==='schedule'&&!$('.channelList'),'late channel response')
 verify(!automaticTarget('[[navigate:team:a]] [[navigate:team:b]]'),'ambiguous')
 verify(!automaticTarget('[[cogniva:home]]'),'consult')
 const choices=assistantReply('[[cogniva:team:a]] [[cogniva:team:b]]',77)
 verify(choices.includes('Agent · a')&&choices.includes('Agent · b'),'disambiguation')
 verify(!assistantReply('[[cogniva:__proto__]]',77).includes('pageAction'),'unknown')
 await showPanel('settings')
 await send('')
 const input=$('.composer textarea');input.value='draft';input.dispatchEvent(new Event('input',{bubbles:true}))
 answer='[[navigate:team:b]]';release();await pause()
 verify(view==='settings'&&$('.composer textarea').value==='draft','typing')
 await send('[[cogniva:team:b]]')
 verify(view==='settings'&&$('.pageAction'),'advice')
 $('[data-x=expand-chat]').click();await pause()
 verify(view==='chat'&&current==='c'&&!floating,'full chat')
 await send('[[navigate:team:b]]')
 verify(floating&&currentObject()?.id==='b'&&current==='c','from full')
 $('[data-x=pageBack]').click();await pause()
 verify(view==='chat'&&!floating&&current==='c','back full')
 await send('[[navigate:schedule:j2]]')
 verify(floating&&document.activeElement.dataset.v==='j2','from full schedule')
 await send('[[navigate:team:b]]')
 $('[data-x=pageBack]').click();await pause()
 verify(view==='schedule'&&$('[data-plan=about]').dataset.v==='j2','restore page 2')
 verify(await showPanel('task:t1')&&currentObject()?.id==='t1','task')
 $('dialog[open]').close();await pause()
 verify(!await showPanel('team:gone')&&!currentObject(),'removed')
 await showPanel('settings')
 const roleFocus=()=>document.activeElement.closest('[data-model-role]')?.dataset.modelRole
 const entries=pageActions()
 verify(entries.model===msg('ui.model_settings')&&entries.learning===msg('lib.learning'),'page names')
 const find=async name=>{
  $('[data-hub=search]').click();await pause()
  const field=$('.hSearchInput input')
  field.value=name;field.dispatchEvent(new Event('input'));await new Promise(r=>setTimeout(r,300))
  const hit=[...document.querySelectorAll('.hHit')].find(b=>b.textContent===name)
  verify(hit,'missing search '+name);hit.click();await pause()
 }
 await find(msg('ui.extraction_model'))
 verify(roleFocus()==='extract'&&$('#modelPanel'),'real model panel')
 const rows=[...document.querySelectorAll('[data-model-role]')]
 verify(rows.length===roles.length+3,'all roles rendered')
 for(const row of rows){
  const key='model:'+row.dataset.modelRole
  verify(entries[key]===row.querySelector('b').textContent,'shared caption '+key)
  verify(await showPanel(key)&&roleFocus()===row.dataset.modelRole,'focus '+key)
 }
 $('#modelPanel [data-x=manage]').click();await pause()
 await find(msg('ui.role_vision'))
 verify(roleFocus()==='vision'&&$('#roles').closest('details').open,'nested role search')
 $('#modelPanel [data-x=manage]').click();await pause()
 await find(msg('lib.learning'))
 verify($('dialog[open] [data-learning]').disabled,'learning needs model')
 $('dialog[open]').close();await pause()
 await showPanel('settings')
 const chatBubble=$('.bubble')
 await send('[[navigate:learning]]')
 verify(context.actions['model:extract']===msg('ui.extraction_model')&&context.actions.learning,'context targets')
 verify($('dialog[open] [data-learning]').disabled,'assistant to switch')
 $('[data-lib=models]').click();await pause()
 verify(roleFocus()==='extract','from learning to extraction')
 $('[data-model-role=extract] button').click();await pause()
 verify($('.roleModal[open]')&&floating&&current==='c','edit without losing chat')
 $('#extractChoice').value='existing';$('#extractChoice').dispatchEvent(new Event('change'))
 $('[data-x=saveExtract]').click();await pause()
 verify(selection==='existing'&&roleFocus()==='extract'&&currentObject()?.id==='extract','save and focus')
 verify($('.setup .subtle [data-x=manage]').textContent===msg('ui.back'),'return label')
 $('#modelPanel [data-x=manage]').click();await pause()
 const toggle=$('dialog[open] [data-learning]')
 verify(toggle&&!toggle.disabled&&!toggle.checked&&document.activeElement===toggle,'resume learning after save')
 toggle.click();await pause();verify(automatic,'can continue')
 $('dialog[open]').close();await pause()
 verify(chatBubble===$('.bubble')&&current==='c','same bubble')
 $('[data-x=pageBack]').click();await pause()
 verify(view==='settings','return before learning')
 await send('[[navigate:model:extract]]')
 verify(roleFocus()==='extract','direct assistant model')
 $('[data-model-role=extract] button').click();await pause()
 $('[data-x=roleBack]').click();await pause()
 $('#modelPanel [data-x=manage]').click();await pause()
 verify(view==='settings'&&chatBubble===$('.bubble')&&current==='c','return after editing')
 await send('[[navigate:model:workbench]]')
 verify(roleFocus()==='workbench','workbench model')
 $('[data-x=min]').click();await pause()
 $('#modelPanel [data-x=manage]').click();await pause()
 verify(view==='settings'&&$('#desk')&&!floating,'manual collapse keeps source')
 $('[data-x=float]').click();await pause()
 verify(current==='c','reopen same workbench conversation')
 await closeFloat();fixture.assistant={active:false};await workspace()
 verify(!$('#float')&&!pageActions().channels&&pageActions().model,'disabled')
 verify(!await showPanel('channels:weixin'),'old channel')
 verify(!chatTabs().includes('to-workbench')&&!chatTabs().includes('to-hermes'),'disabled chat options')
 verify(!pageActions()['model:workbench']&&!pageActions()['model:main']&&pageActions()['model:extract'],'only knowledge roles')
 verify(!await showPanel('model:workbench'),'disabled old target')
 verify(await showPanel('model:search')&&roleFocus()==='search','knowledge')
 $('#modelPanel [data-x=manage]').click();await pause()
 await showPanel('library')
 $('[data-lib=compile]').click();await pause()
 $('[data-lib=models]').click();await pause()
 verify(roleFocus()==='extract'&&!floating,'manual knowledge')
 $('#modelPanel [data-x=manage]').click();await pause()
 verify(view==='library'&&$('dialog[open] [data-learning]')?.checked,'manual resume without assistant')
 $('dialog[open]').close();await pause()
 fixture.assistant={active:true,model:{id:'mock'},profile:{name:'mock'}}
 await workspace()
 verify($('#float')&&pageActions().channels,'reenabled')
 verify(!errors.length,'errors')
 verify(innerWidth===expectedWidth,'width '+innerWidth)
}
window.addEventListener('load',()=>run().then(()=>parent.postMessage('PASS','*')).catch(e=>parent.postMessage(e.stack,'*')))
})()
</script>"""
html = html.replace("ROLES_FIXTURE", json.dumps(roles))
file = scratch/"nav.html"
for width, language in [(1366, "zh-CN"), (390, "en")]:
    frame = html.replace("view='settings'", "const expectedWidth="+str(width)+";locale='"+language+"';view='settings'", 1)
    outer = """<!doctype html><meta charset=utf-8><body><script>onmessage=e=>{
 document.body.innerHTML='<pre></pre>';document.querySelector('pre').textContent=e.data
}</script>"""
    file.write_text(outer+f'<iframe width="{width}" height="840" srcdoc="{markup.escape(frame)}"></iframe>', "utf8")
    result = subprocess.run([str(browser), "--headless", "--no-first-run", "--disable-background-networking",
        "--disable-sync", "--disable-extensions", "--disable-gpu", "--disable-crash-reporter",
        "--host-resolver-rules=MAP * ~NOTFOUND", "--user-data-dir="+str(scratch/"profile"),
        "--window-size="+str(width)+",840", "--virtual-time-budget=6500", "--dump-dom", file.as_uri()],
        env=dict(os.environ, TEMP=str(scratch), TMP=str(scratch)), cwd=scratch, capture_output=True, timeout=30)
    output = result.stdout.decode("utf8","replace")
    print(width, language, "PASS" if "<body><pre>PASS</pre>" in output else "FAIL")
    if "<body><pre>PASS</pre>" not in output:
        print(output[:180],re.findall("<title>(.*?)</title>",output),output[output.find('<body>'):][:700])
        print(result.stderr.decode("utf8","replace")[-400:])
        sys.exit(1)
