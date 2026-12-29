import './jszip.js'

// Bound actual output, including files whose ZIP directory reports a smaller size.
function readEntry(entry,limit){
 return new Promise((resolve,reject)=>{
  const chunks=[]
  const stream=entry.internalStream('uint8array')
  stream.on('data',chunk=>{
   limit-=chunk.length
   if(limit<0){
    stream.pause()
    reject(new RangeError())
   }else chunks.push(chunk)
  }).on('error',reject).on('end',()=>resolve(new Blob(chunks))).resume()
 })
}

export async function unpack(file,limits){
 if(file.size>8*1024*1024)throw new RangeError()
 const archive=await window.JSZip.loadAsync(await file.arrayBuffer())
 const entries=Object.values(archive.files)
 if(entries.length>256)throw new RangeError()
 const files=[]
 let remaining=limits.total*4
 for(const entry of entries){
  if(entry.dir)continue
  const path=entry.name.split(/[\\/]/)
  if(path.some(part=>part.startsWith('.')||part==='__MACOSX'))continue
  const name=path.at(-1)
  if(name.includes('.')&&!/\.(pem|crt|cer|cert|der|key|pfx|p12|p7b|ca-bundle)$/i.test(name))continue
  const blob=await readEntry(entry,Math.min(limits.single,remaining))
  remaining-=blob.size
  if(blob.size)files.push({file:new File([blob],name),source:path.join('/')})
 }
 return files
}
