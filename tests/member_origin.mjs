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
for(const [value,expected] of [
 ['',initial],['demo.example.org','https://demo.example.org:8443'],
 ['http://192.0.2.7:8880'],['https://192.0.2.7'],['https://demo.example.org:8443'],
 ['http://demo.example.org'],['https://account@demo.example.org',initial]
]){
 saved=value
 process.env.PAPERCLIP_PUBLIC_URL=initial
 await import('../ops/site.mjs?case='+index++)
 assert.equal(process.env.PAPERCLIP_PUBLIC_URL,expected||value)
}
let signals=[]
process.kill=(pid,signal)=>signals.push([pid,signal])
onChange()
assert.deepEqual(signals,[])
saved=initial
onChange()
assert.deepEqual(signals,[[process.pid,'SIGTERM']])
console.log(index,'public URL cases and restart signal PASS')
