// Paperclip reads its public OAuth URL during startup. Only this container
// restarts on a verified public address change, via its existing restart policy.
import {readFileSync, watchFile} from 'node:fs'
import {registerHooks} from 'node:module'
import {createHash} from 'node:crypto'
if (process.env.COGNIVA_SITE === '1') {
  const file='/site/domain'
  function readDomain() {
    try { return readFileSync(file,'ascii').trim() }
    catch (err) { if (err.code==='ENOENT') return ''; throw err }
  }
  // Match public_site.origin: deployment ports override stored ports, including
  // explicit default ports. A bare domain always means HTTPS.
  const configured = process.env.PAPERCLIP_PUBLIC_URL
  const ports = {'https:':process.env.COGNIVA_HTTPS_PORT, 'http:':process.env.COGNIVA_HTTP_PORT}
  const valid = name => name.length <= 253 && /^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/.test(name)
  function siteOrigin(domain) {
    const base = new URL(configured)
    let selected = base
    if (valid(domain)) {
      selected = new URL('https://'+domain)
      if (base.protocol==='https:') selected.port=base.port
    } else if (/^https?:\/\/[a-z0-9.-]+(?::\d{1,5})?$/.test(domain) && URL.canParse(domain)) {
      const saved = new URL(domain)
      if (saved.origin===domain && saved.port!=='0' && (saved.hostname===base.hostname || valid(saved.hostname))) selected=saved
    }
    const port = ports[selected.protocol]
    if (port) {
      if (!/^\d+$/.test(port) || +port<1 || +port>65535) throw Error('Invalid site port')
      selected.port=port
    }
    return selected.origin
  }
  const origin = siteOrigin(readDomain())
  process.env.PAPERCLIP_PUBLIC_URL=origin
  watchFile(file,{interval:1500,persistent:false},()=>{
    if (siteOrigin(readDomain())!==origin) process.kill(process.pid,'SIGTERM')
  })
}

// Brand the pinned agent connection. Keep the protocol identifier and personal MCP profile.
registerHooks({
  load(url, context, nextLoad) {
    const mod = nextLoad(url, context)
    const route=url.endsWith('/node_modules/@paperclipai/server/dist/routes/public-mcp.js')
    const discovery=url.endsWith('/node_modules/@paperclipai/server/dist/services/public-mcp/discovery.js')
    if (!route && !discovery) return mod
    const expected=route ? '7351ce712def6bf54264405d7993d0759c1b9c2835895ed60780570e4adc6d38' :
      '614cde218dd6eb837f3f1121cbf555068a0b6802d8cdda7e93efe4f1bc7d931c'
    if (createHash('sha256').update(mod.source).digest('hex') !== expected) {
      console.warn('Cogniva: unrecognized Paperclip MCP module, keeping native branding')
      return mod
    }
    const source=mod.source.toString()
    if (discovery) return {...mod, source: source.replace('dot ? "Paperclip agent" : "Paperclip"', 'dot ? "知衍" : "Paperclip"')}
    const info = '{ name: "paperclip", version: "0.1.0" }'
    const branded = `(agentConnection ? { ...${info}, title: "知衍", icons: [
      { src: oauth.config.origin + "/cogniva-3126ce85dab1.png", mimeType: "image/png", sizes: ["256x256"] },
      { src: oauth.config.origin + "/cogniva.svg?v=3126ce85dab1", mimeType: "image/svg+xml", sizes: ["any"] }
    ] } : ${info})`
    return {...mod, source: source.replaceAll(info, branded)}
  }
})
