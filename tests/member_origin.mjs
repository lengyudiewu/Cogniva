// Exercise the real Paperclip preload in an isolated Node process.
import assert from 'node:assert/strict'
import fs from 'node:fs'
import {syncBuiltinESMExports} from 'node:module'
const initial='https://192.0.2.7:8443'
const original=fs.readFileSync
let saved,onChange
fs.readFileSync=(name,...args)=>name==='/site/domain'?saved:original(name,...args)
fs.watchFile=(name,opts,fn)=>{assert.equal(name,'/site/domain');onChange=fn}
syncBuiltinESMExports()
process.env.COGNIVA_SITE='1'
let index=0
for(const [value,expected,http,https] of [
 ['',initial],['demo.example.org','https://demo.example.org:8443'],
 ['http://192.0.2.7:8880'],['https://192.0.2.7'],['https://demo.example.org:8443'],
 ['http://demo.example.org','http://demo.example.org:8080',8080,443],
 ['https://demo.example.org','https://demo.example.org:8443',80,8443],
 ['https://demo.example.org:8443','https://demo.example.org',80,443],
 ['http://demo.example.org:8000','http://demo.example.org',80,443],
 ['demo.example.org','https://demo.example.org',80,443],
 ['http://192.0.2.9',initial],['https://account@demo.example.org',initial]
]){
 if(http){
   process.env.COGNIVA_HTTP_PORT=String(http)
   process.env.COGNIVA_HTTPS_PORT=String(https)
 }else{
   delete process.env.COGNIVA_HTTP_PORT
   delete process.env.COGNIVA_HTTPS_PORT
 }
 saved=value
 process.env.PAPERCLIP_PUBLIC_URL=initial
 await import('../ops/site.mjs?case='+index++)
 assert.equal(process.env.PAPERCLIP_PUBLIC_URL,expected||value)
}
let signals=[]
process.kill=(pid,signal)=>signals.push([pid,signal])
onChange()
assert.deepEqual(signals,[])
saved='demo.example.org'
process.env.COGNIVA_HTTPS_PORT='8443'
process.env.PAPERCLIP_PUBLIC_URL=initial
await import('../ops/site.mjs?case='+index++)
saved='https://demo.example.org:8443'
onChange()
assert.deepEqual(signals,[],'saving an equivalent address must keep Paperclip running')
saved=initial
onChange()
assert.deepEqual(signals,[[process.pid,'SIGTERM']])
console.log(index,'public URL cases and restart signal PASS')
