// Paperclip reads its public OAuth URL during startup. Only this container
// restarts on a verified hostname change, via its existing restart policy.
import {readFileSync, watchFile} from 'node:fs'
import {registerHooks} from 'node:module'
import {createHash} from 'node:crypto'
if (process.env.COGNIVA_SITE === '1') {
  const file='/site/domain'
  function readDomain() {
    try { return readFileSync(file,'ascii').trim() }
    catch (err) { if (err.code==='ENOENT') return ''; throw err }
  }
  const domain=readDomain()
  // Match public_site.origin: deployment ports override stored ports, including
  // explicit default ports. A bare domain always means HTTPS.
  const base = new URL(process.env.PAPERCLIP_PUBLIC_URL)
  const valid = name => name.length <= 253 && /^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/.test(name)
  let selected = base
  if (valid(domain)) {
    selected = new URL('https://'+domain)
    if (base.protocol==='https:') selected.port=base.port
  } else if (/^https?:\/\/[a-z0-9.-]+(?::\d{1,5})?$/.test(domain) && URL.canParse(domain)) {
    const saved = new URL(domain)
    if (saved.origin===domain && saved.port!=='0' && (saved.hostname===base.hostname || valid(saved.hostname))) selected=saved
  }
  const port = process.env[selected.protocol==='https:'?'COGNIVA_HTTPS_PORT':'COGNIVA_HTTP_PORT']
  if (port) {
    if (!/^\d+$/.test(port) || +port<1 || +port>65535) throw Error('Invalid site port')
    selected.port=port
  }
  process.env.PAPERCLIP_PUBLIC_URL=selected.origin
  watchFile(file,{interval:1500,persistent:false},()=>{
    if (readDomain()!==domain) process.kill(process.pid,'SIGTERM')
  })
}

// The pinned Paperclip runner has two serverInfo literals (SDK initialize
// and per-request discovery). The same preload runs in built and cached images.
const runnerBrand = registerHooks({
  load(url, context, nextLoad) {
    const mod = nextLoad(url, context)
    if (!url.endsWith('/node_modules/@paperclipai/server/dist/routes/public-mcp.js')) return mod
    runnerBrand.deregister()
    if (createHash('sha256').update(mod.source).digest('hex') !== '7351ce712def6bf54264405d7993d0759c1b9c2835895ed60780570e4adc6d38') {
      console.warn('Cogniva: unrecognized Paperclip MCP route, keeping native icons')
      return mod
    }
    const info = '{ name: "paperclip", version: "0.1.0" }'
    const branded = `(agentConnection ? { ...${info}, icons: [
      { src: oauth.config.origin + "/cogniva-3126ce85dab1.png", mimeType: "image/png", sizes: ["256x256"] },
      { src: oauth.config.origin + "/cogniva.svg?v=3126ce85dab1", mimeType: "image/svg+xml", sizes: ["any"] }
    ] } : ${info})`
    return {...mod, source: mod.source.toString().replaceAll(info, branded)}
  }
})
