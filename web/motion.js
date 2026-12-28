// One live portrait. Rosters, message history and reduced-motion views keep the SVG.
window.MotionAvatar=(()=>{
 const reduced=matchMedia('(prefers-reduced-motion: reduce)')
 const path=/^\/motion-(cloud|ghost|octopus)\.svg$/
 let player,canvas,poster,loading,thinking=false,revision=0
 function dispose(){
  revision++
  if(poster)poster.style.removeProperty('display')
  player?.destroy()
  canvas?.remove()
  poster=player=canvas=null
 }
 async function sync(busy=thinking){
  thinking=busy
  const ticket=++revision
  const img=document.querySelector('dialog[open] img[data-motion-preview]:not([hidden])')||
    document.querySelector('.bubble .welcome img.portrait, .talk .welcome img.portrait')||
    document.querySelector('.bubble .identity img.portrait, .talkTop .identity img.portrait, .orb img.portrait')
  const shape=path.exec(img?.getAttribute('src'))?.[1]
  if(!shape||reduced.matches)return dispose()
  try{
   const {mountAvatar}=await (loading??=import('/bloub.js'))
   if(ticket!==revision||!img.isConnected)return
   const state=busy&&!img.hasAttribute('data-motion-preview')?'think':'idle'
   if(poster!==img){
    if(poster)poster.style.removeProperty('display')
    const size=img.offsetWidth
    if(!size)return dispose()
    poster=img
    canvas??=document.createElement('canvas')
    canvas.dataset.size=size
    canvas.className=img.className
    canvas.setAttribute('aria-hidden','true')
    img.before(canvas)
    img.style.display='none'
   }
   canvas.dataset.motion=state
   const active=canvas
   const options={shape,state,material:'flat',size:Number(canvas.dataset.size),follow:true,onRenderStatus(status){
    if(active===canvas&&status!=='ready')queueMicrotask(()=>{if(active===canvas)dispose()})
   }}
   if(player)player.update(options)
   else player=mountAvatar(canvas,options)
  }catch{if(ticket===revision)dispose()}
 }
 reduced.addEventListener('change',()=>sync())
 return {sync,dispose}
})()
