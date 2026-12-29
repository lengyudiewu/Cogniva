from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json,time,urllib.parse
wx,tg=[],[]
outcomes={"expired":False,"sent":[],"refused":0}
model_calls={}
bot={"is_bot":True,"first_name":"Test","id":230001,"username":"cogniva_test_bot"}
class Lab(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_POST(self):
        p=self.path.split("?")[0].split("/")[-1]
        raw=self.rfile.read(int(self.headers.get("Content-Length",0)))
        try:data=json.loads(raw)
        except Exception:data=urllib.parse.parse_qs(raw.decode())
        d={"ok":True,"result":True,"ret":0}
        if p=="models":d={"object":"list","data":[{"id":"native","object":"model"},{"id":"cabinet","object":"model"}]}
        if p=="count-model":d={"count":model_calls.get(self.headers.get("X-Lab-Model",""),0)}
        if p=="completions":
            model_calls[data["model"]]=model_calls.get(data["model"],0)+1
            print('model',data.get("model"),len(data.get("messages",[])),"matched",self.headers.get("Authorization")=="Bearer test-"+data.get("model",""))
            d={"id":"chatcmpl-test","model":data["model"],"object":"chat.completion","created":int(time.time()),"choices":[{"index":0,"message":{"role":"assistant","content":"联调收到 73"},"finish_reason":"stop"}],"usage":{"prompt_tokens":30,"completion_tokens":5,"total_tokens":35}}
            prompt_text=str(data["messages"])
            tools=[t['function']['name'] for t in data.get('tools',[])]
            if "openviking_write" in tools:
                if "exec" in tools:
                    raise AssertionError("Compile must not expose shell execution")
                evidence="viking://resources/library/sample.md"
                files=[("index.md","# 纸样对照\n\n选择纸样时优先核实色号。[原文]("+evidence+")")]
                if "knowledge-graph" in prompt_text:
                    files=[("entities/纸样.md","# 纸样\n\n实物打样采用靛蓝。"),
                           ("entities/靛蓝.md","# 靛蓝\n\n用于纸样。"),
                           ("relations.txt" if "relations.txt" in prompt_text else "relations.jsonl",json.dumps({"from":"纸样","relation":"uses","label":"使用","to":"靛蓝","evidence":[evidence]},ensure_ascii=False)+"\n")]
                i=sum(m.get("role")=="tool" for m in data["messages"])
                if i<len(files):
                    path,content=files[i]
                    call=dict(index=0,id="call_compile_"+str(i),type="function",function=dict(
                        name="openviking_write",arguments=json.dumps(dict(path=path,content=content))))
                    d["choices"][0].update(message=dict(role="assistant",content=None,tool_calls=[call]),finish_reason="tool_calls")
                else:
                    d["choices"][0]["message"]["content"]="Updated the requested outputs."
            if "memory extraction and maintenance" in prompt_text:
                reply='sdk.commit()'
                if 'CZ-527' in prompt_text:
                    reply='sdk.create_preferences(user="personal", topic="纸样", content="纸样使用靛蓝色，代号 CZ-527。")\\nsdk.commit()'.replace('\\n','\n')
                d['choices'][0]['message']['content']=reply
            if "CV-PEOPLE-" in prompt_text and "sdk.create_entities(" in prompt_text:
                # Explicit synthetic memory fixture. Never infer a peer from prose.
                import re
                marker=re.search(r"CV-PEOPLE-([a-f0-9]{8})",prompt_text)
                if marker:
                    batch=marker.group(1)
                    peer="fixture.blue"+batch
                    name="qing_"+batch
                    card=f"# Qing\nFictional proofreader.\n## Role\n- Checks printed samples.\n## Evidence\n- Sample {batch}"
                    program=[f'sdk.create_entities(category="people", name="{name}", content={card!r})']
                    if peer in prompt_text and "sdk.create_preferences(" in prompt_text:
                        program.append(f'sdk.create_preferences(user="blue", peer_id="{peer}", topic="ink_{batch}", content="Indigo ink {batch}")')
                    d["choices"][0]["message"]["content"]="\n".join([*program,"sdk.commit()"])
            if "LAB-COLOR-" in prompt_text:
                import re
                match=re.search(r"LAB-COLOR-([a-z]+)-([a-f0-9]+)",prompt_text)
                if match:
                    reply='sdk.commit()'
                    role,batch=match.groups()
                    if "create_cases(" in prompt_text:
                        reply=f'sdk.create_cases(user="{role}", case_name="swatch_{batch}", task_signature="check printed color", input="{{}}", rubric="{{}}", evidence="electronic receipt")\nsdk.commit()'
                    elif "create_trajectories(" in prompt_text:
                        reply=f'sdk.create_trajectories(user="{role}", trajectory_name="swatch_{batch}", outcome="partial", related_case_ids=[], task_query="check swatch", retrieval_anchor="electronic receipt", content="No color field.")\nsdk.commit()'
                    d['choices'][0]['message']['content']=reply
            if "Paperclip runtime identity" in str(data["messages"]):
                import re
                names=[t['function']['name'] for t in data.get('tools',[])]
                prompt=' '.join(str(x["content"]) for x in data["messages"] if x["role"]=="user")
                run=re.search(r'Run ID:\s*([a-f0-9-]{36})',prompt)
                issue=re.search(r'"issueId":\s*"([a-f0-9-]{36})"',prompt)
                finish=next((n for n in names if n.endswith("finish")),None)
                child=re.search(r"SUBTASK=([a-f0-9-]{36})",prompt)
                delegate=next((n for n in names if n.endswith("delegate")),None)
                steps=sum(m.get("role")=="tool" for m in data["messages"])
                if child and delegate and not steps and issue and run:
                    args={"parent":issue.group(1),"member":child.group(1),"task":"Check a fictional water gauge"}
                    action=dict(index=0,id="call_subtask",type="function",function=dict(name=delegate,arguments=json.dumps(args)))
                    d["choices"][0].update(message=dict(role="assistant",content=None,tool_calls=[action]),finish_reason="tool_calls")
                elif finish and (data["messages"][-1]["role"]=="user" or (child and steps==1)) and run and issue:
                    result="青岚 · 原文 73\n---\n## 雨量与风向\n\n模拟雨量为 73 毫米，来源是隔离样例。" if "EDITION-73" in prompt else "Lab result 73"
                    args={"run":run.group(1),"issue":issue.group(1),"answer":result}
                    d["choices"][0].update(message=dict(role="assistant",content=None,tool_calls=[dict(index=0,id="call_test",type="function",function=dict(name=finish,arguments=json.dumps(args)))]),finish_reason="tool_calls")
            if tools and "CV12-CONTEXT-73" in prompt_text:
                # The first user's nonce must come from Hermes history. Never echo raw context.
                import hashlib,re
                turns=[str(m["content"]) for m in data["messages"] if m["role"]=="user"]
                seed=re.search(r"CV12-HISTORY-([0-9a-f]{32})",str(turns[:-1]))
                current=next((m for m in reversed(turns) if "CV12-CONTEXT-73" in m),"")
                raw=current.partition("【知衍网页上下文，仅作参考】")[2]
                if raw and seed:
                    try:
                        page=json.JSONDecoder().raw_decode(raw)[0]
                        proof=[seed[1],page["object"],page["previous"],page["feedback"]]
                        digest=hashlib.sha256(json.dumps(proof,sort_keys=True).encode()).hexdigest()
                        d["choices"][0]["message"]["content"]="context-"+digest
                    except (KeyError,ValueError,TypeError):pass
            elif tools and "WORKSPACE-REPORT-73" in prompt_text:
                # A reply is possible only if the actual tool returned an edition URI and a sender receipt.
                import re
                replies=[str(m["content"]) for m in data["messages"] if m["role"]=="tool"]
                answer=" ".join(replies).replace("\\","")
                doc=re.search(r"viking://resources/library/edition-[a-f0-9]{32}\.md",answer)
                raw=next((n for n in tools if n.endswith("workspace_status")),None)
                name=raw or "mcp__workspace__workspace_status"
                args={"topic":"report"}
                steps=[("tool_search",{"queries":["workspace_status"]}),("tool_describe",{"names":[name]}),
                       ("tool_call",{"calls":[{"name":name,"arguments":args}]})]
                if doc and re.search(r'"state"\s*:\s*"sent"',answer):
                    d["choices"][0]["message"]["content"]="Sender accepted. [[cogniva:report:"+doc.group()+"]]"
                elif len(replies)<3:
                    fn,params=(name,args) if raw else steps[len(replies)]
                    call=dict(index=0,id="call_workspace_"+str(len(replies)),type="function",
                              function=dict(name=fn,arguments=json.dumps(params)))
                    d["choices"][0].update(message=dict(role="assistant",content=None,tool_calls=[call]),finish_reason="tool_calls")
            if tools and "PLAN-FROM-CHAT-73" in prompt_text:
                i=sum(m.get("role")=="tool" for m in data["messages"])
                job={"action":"create","name":"每周复盘 · 隔离对话","prompt":"Summarize the fictional lab exercise.",
                     "schedule":"30 10 * * 3","deliver":"local"}
                actions=([("cronjob",job)] if "cronjob" in tools else [
                     ("tool_search",{"queries":["cronjob"]}),
                     ("tool_describe",{"names":["cronjob_manage"]}),
                     ("tool_call",{"calls":[{"name":"cronjob_manage","arguments":job}]})])
                print("Native plan step",i,"cronjob" in str(data["messages"][-1]))
                if i<len(actions) and actions[i][0] in tools:
                    name,args=actions[i]
                    tool_call=dict(index=0,id="call_plan_"+str(i),type="function",function=dict(name=name,arguments=json.dumps(args)))
                    d["choices"][0].update(message=dict(role="assistant",content=None,tool_calls=[tool_call]),finish_reason="tool_calls")
            # Synthetic correction only. No stored answers, direct OV writes or fabricated recall.
            if "CVFIX-" in prompt_text or "CVASK-" in prompt_text or "CVCHECK-" in prompt_text:
                import re
                probe=re.search(r"CVASK-([a-f0-9]{10})",prompt_text)
                rules=list(re.finditer(r"CVFIX-([a-f0-9]{10}).{0,160}?NET-([a-f0-9]{12})",prompt_text,re.S))
                rule=next((m for m in reversed(rules) if not probe or m[1]==probe[1]),None)
                stage=next((x for x in ("experiences","trajectories","cases") if "sdk.create_"+x+"(" in prompt_text),None)
                reply="sdk.commit()"
                if stage and rule and not probe:
                    batch,stamp=rule.groups()
                    label="quote_"+batch
                    # Carry the fixture identity through case, trajectory and merge prompts.
                    actor=re.search(r"CVFIX-"+batch+r"/(dot|owner)\b",prompt_text)
                    identity=actor[1] if actor else "workbench"
                    key="CVFIX-"+batch+("/"+identity if actor else "")+" NET-"+stamp
                    fact="纸箱报价按净重，先扣除包装重量。"+key
                    if stage=="cases":
                        fields=dict(case_name=label,task_signature="纸箱报价 "+batch,input="{}",rubric="{}",evidence=fact)
                    elif stage=="trajectories":
                        fields=dict(trajectory_name=label,outcome="success",related_case_ids=[],
                                    task_query="纸箱报价 "+batch,retrieval_anchor="纸箱报价 "+batch,content=fact)
                    else:
                        fields=dict(experience_name=label,reasoning="The owner corrected the weight basis for this fixture.",
                                    content="# 纸箱报价 "+batch+"\n\n## Situation\n纸箱报价 "+batch+"\n\n## Procedure\n"+fact)
                    if re.search(r"sdk\.create_"+stage+r"\([^)]*\buser\s*:",prompt_text):fields["user"]=identity
                    args=", ".join(k+"="+repr(v) for k,v in fields.items())
                    reply="sdk.create_"+stage+"("+args+")\nsdk.commit()"
                    print("AUTO-LAB",stage,batch,flush=True)
                elif not stage and "sdk.commit(" not in prompt_text and "memory extraction and maintenance" not in prompt_text:
                    if probe:
                        reply="GROSS"
                        if rule and rule[1]==probe[1] and "知衍经验" in prompt_text:
                            reply="NET-"+rule[2]
                    elif "CVCHECK-" in prompt_text:reply="CONTROL-ACK"
                    elif rule:reply="CORRECTION-ACK"
                    else:reply="CONTROL-ACK"
                d["choices"][0]["message"]["content"]=reply
            if "MIGRATE-RECALL" in str(data["messages"][-1].get("content")):
                import re
                picks=[m["content"] for m in data["messages"] if m["role"]=="assistant"
                       and re.fullmatch(r"Sample-[0-9a-f]{32}",str(m.get("content")))]
                d["choices"][0]["message"]["content"]="Remembered "+",".join(picks)
            if data.get("stream"):
                d["choices"][0]["delta"]=d["choices"][0].pop("message")
                d["object"]="chat.completion.chunk"
                self.send_response(200);self.send_header("Content-Type","text/event-stream");self.end_headers()
                self.wfile.write(("data: "+json.dumps(d)+"\n\ndata: [DONE]\n\n").encode());return
        elif p=="get_bot_qrcode":d={"qrcode":"temporary","qrcode_img_content":"http://lab:8111/simulation"}
        elif p=="get_qrcode_status":d={"status":"confirmed","ilink_bot_id":"demo@im.bot","ilink_user_id":"test@im.wechat","bot_token":"demo-simulation-only","baseurl":"http://lab:8111"}
        elif p=="getupdates":
            time.sleep(.5)
            d={"ret":0,"msgs":wx[:],"get_updates_buf":str(time.time())};wx.clear()
        elif p=="getMe":d["result"]=bot
        elif p=="getUpdates":
            time.sleep(.6);d["result"]=tg[:];tg.clear()
        elif p=="sendMessage":
            print("telegram outgoing", "73" in str(data))
            d["result"]={"message_id":321,"date":int(time.time()),"chat":{"id":11111,"type":"private"},"text":"sent"}
        elif p=="sendmessage":
            text=data["msg"]["item_list"][0]["text_item"]["text"]
            print("wechat outgoing", "73" in text,"exact",text=="知衍原文校验 73 · 请保留这一行。")
            import hashlib
            fingerprint=hashlib.sha256(text.encode()).hexdigest()
            client=hashlib.sha256(data["msg"].get("client_id","").encode()).hexdigest()
            outcomes.setdefault("attempts",[]).append([fingerprint,client])
            if outcomes['expired']:
                d={"ret":-2,"errmsg":"prepare failed"}
                outcomes["refused"]+=1
            else:
                outcomes["sent"].append(fingerprint)
                if text.startswith("第1节。青岚站") and outcomes.pop("expire_next",False):
                    outcomes["expired"]=True
        elif p=="wx-expire-after-first":outcomes["expire_next"]=True
        elif p=="wx-history":d=outcomes
        elif p=="wx-expire":outcomes["expired"]=True
        elif p in ("trigger","wx-arrive"):
            outcomes["expired"]=False
            ts=int(time.time())
            wx.append({"from_user_id":"test@im.wechat","to_user_id":"demo@im.bot","message_type":1,"message_state":2,"context_token":"simulated-"+str(ts),"message_id":ts,"create_time_ms":ts*1000,"item_list":[{"type":1,"text_item":{"text":"微信联调 73 "+str(ts)}}]})
            if p=="trigger":tg.append({"update_id":ts,"message":{"message_id":ts,"date":ts,"from":{"first_name":"test","id":11111,"is_bot":False},"chat":{"id":11111,"type":"private"},"text":"Telegram 联调 73"}})
            print("trigger")
        elif p not in ("getconfig","sendtyping","sendChatAction","setMyCommands","deleteWebhook","editMessageText"):print("other",p[:16])
        self.send_response(200);self.send_header("Content-Type","application/json");self.end_headers()
        self.wfile.write(json.dumps(d).encode())
    do_GET=do_POST
if __name__=="__main__":ThreadingHTTPServer(("0.0.0.0",8111),Lab).serve_forever()
