// Direct offline test of the bundled Hermes host, cursor, batching and commit.
import assert from "node:assert/strict";
import { mkdtemp,realpath } from "node:fs/promises";
import { join,resolve } from "node:path";
import host from "../ops/plugins/openviking/node_modules/@openviking/hermes-plugin/host.mjs";
import { capture } from "../ops/plugins/openviking/node_modules/@openviking/hermes-plugin/shared/flow/capture.mjs";
import { runStage } from "../ops/plugins/openviking/node_modules/@openviking/hermes-plugin/shared/flow/index.mjs";

const base=resolve(process.argv[2]);
assert.equal(await realpath(base),base);
const dir=await mkdtemp(join(base,"bridge-"));
const cfg={hookStateDir:join(dir,"hooks"),pendingDir:join(dir,"pending"),
  commitTokenThreshold:20000,commitIdleSeconds:1800,enabled:true,configured:true};
globalThis.fetch=()=>{throw Error("No networking in this fixture")};
import { replayPending } from "../ops/plugins/openviking/node_modules/@openviking/hermes-plugin/shared/pending-queue.mjs";
const calls=[];
let offline=false;
const fetchJSON=async(path,{body})=>{
  if(offline)return {ok:false,status:503};
  calls.push({path,body:JSON.parse(body)});
  return {ok:true,status:200,result:{}};
};
const part={session_id:"sample-01",sender:"weixin.blue",agent:"personal",recall_scope:"peer",
  messages:[{role:"user",content:"纸样联络人林青负责校色。我的纸样使用蓝色。"},
            {role:"assistant",content:"样本编号 FICT-889。"}],message_ids:["a","b"]};
async function send(stage,payload) {
  const read=host.read(stage,payload);
  await capture({host,stage,payload,read,cfg,sessionId:part.session_id,stateKey:part.session_id,
    nativeSessionId:part.session_id,budgetMs:6000,outcome:{},event:stage,fetchJSON,log:()=>{}});
}
assert.equal(host.read("prompt",part).peer,part.sender);
for (const agent_context of ["cron","subagent","flush"]){
  for (const event of ["turnEnd","compactSoon","end"]){
    const outcome={};
    await runStage(host,event,{...part,agent_context},{cfg,outcome});
    assert.equal(outcome.skip,agent_context);
  }
}
await send("turnEnd",part);
await send("turnEnd",part);
await send("turnEnd",{...part,sender:"feishu.blue",message_ids:["c","d"]});
await send("compactSoon",{session_id:part.session_id});
await send("end",{session_id:part.session_id});
const batches=calls.filter(c=>c.path.endsWith("/messages/batch"));
assert.deepEqual(batches.map(c=>c.body.messages.map(m=>m.peer_id)),
  [["weixin.blue","personal"],["feishu.blue","personal"]]);
const open=calls.filter(c=>c.path==="/api/v1/sessions");
assert.equal(open.length,1);
assert.equal(calls[0],open[0]);
assert.equal(calls.filter(c=>c.path.endsWith("/config")).length,1);
const commits=calls.filter(c=>c.path.endsWith("/commit"));
assert.equal(commits.length,1);
assert.deepEqual(commits[0].body,{keep_recent_count:0});
assert.deepEqual(open[0].body.memory_policy.memory_types,["profile","preferences","entities","events"]);
assert.equal(open[0].body.memory_policy.peer.enabled,true);
console.log("PASS two transport peers, repeated turn suppressed, 2 batches, 1 boundary commit, 9 non-primary skips");
console.log(JSON.stringify(calls.map(c=>c.path)));

part.session_id="sample-offline";
offline=true;
await send("turnEnd",part);
await send("end",{session_id:part.session_id});
offline=false;
const denied=[];
const blocked=await replayPending(async(path)=>{
  denied.push(path);
  return {ok:false,status:403};
},()=>{},cfg);
assert.deepEqual(denied,["/api/v1/sessions"]);
assert.equal(blocked.failed,1);
assert.equal(blocked.replayed,0);
const replayed=await replayPending(fetchJSON,()=>{},cfg);
assert.equal(replayed.replayed,3);
assert.equal((await replayPending(fetchJSON,()=>{},cfg)).replayed,0);
assert.deepEqual(calls.slice(-3).map(c=>c.path.split("/").at(-1)),["messages","messages","commit"]);
assert.equal(calls.at(-3).body.peer_id,part.sender);
assert.deepEqual(calls.at(-1).body,{keep_recent_count:0});
assert.equal(calls.at(-4).path,"/api/v1/sessions");
assert.deepEqual(calls.at(-4).body,{session_id:part.session_id,memory_policy:open[0].body.memory_policy});
console.log("PASS offline replay: denial held queue, scoped creation before 2 messages and 1 commit, second replay empty");

part.session_id="sample-existing";
offline=true;
await send("turnEnd",part);
await send("end",{session_id:part.session_id});
offline=false;
const paths=[];
const existing=await replayPending(async(path,options)=>{
  paths.push(path);
  if(path==="/api/v1/sessions")return {ok:false,status:409};
  if(!options)return {ok:true,result:{session_id:part.session_id}};
  return fetchJSON(path,options);
},()=>{},cfg);
assert.deepEqual(paths.slice(0,2),["/api/v1/sessions","/api/v1/sessions/sample-existing"]);
assert.equal(existing.replayed,3);
assert.equal((await replayPending(fetchJSON,()=>{},cfg)).replayed,0);
console.log("PASS existing session confirmed by GET before replay, no policy overwrite");
