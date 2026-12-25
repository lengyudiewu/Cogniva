// Paperclip reads its public OAuth URL during startup. Only this container
// restarts on a verified hostname change, via its existing restart policy.
import {readFileSync, watchFile} from 'node:fs'
if (process.env.COGNIVA_SITE === '1') {
  const file='/site/domain'
  function readDomain() {
    try { return readFileSync(file,'ascii').trim() }
    catch (err) { if (err.code==='ENOENT') return ''; throw err }
  }
  const domain=readDomain()
  if (domain && /^[a-z0-9.-]+$/.test(domain)) process.env.PAPERCLIP_PUBLIC_URL='https://'+domain
  watchFile(file,{interval:1500,persistent:false},()=>{
    if (readDomain()!==domain) process.kill(process.pid,'SIGTERM')
  })
}
