from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json,time,urllib.parse
wx,tg=[],[]
bot={"is_bot":True,"first_name":"Test","id":230001,"username":"cogniva_test_bot"}
class Lab(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_POST(self):
        p=self.path.split("?")[0].split("/")[-1]
        raw=self.rfile.read(int(self.headers.get("Content-Length",0)))
        try:data=json.loads(raw)
        except Exception:data=urllib.parse.parse_qs(raw.decode())
        d={"ok":True,"result":True,"ret":0}
        if p=="completions":
            print('model',data.get("model"),len(data.get("messages",[])),"matched",self.headers.get("Authorization")=="Bearer test-"+data.get("model",""))
            d={"id":"chatcmpl-test","model":data["model"],"object":"chat.completion","created":int(time.time()),"choices":[{"index":0,"message":{"role":"assistant","content":"联调收到 73"},"finish_reason":"stop"}],"usage":{"prompt_tokens":30,"completion_tokens":5,"total_tokens":35}}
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
        elif p=="trigger":
            ts=int(time.time())
            wx.append({"from_user_id":"test@im.wechat","to_user_id":"demo@im.bot","message_type":1,"message_state":2,"context_token":"simulated","message_id":ts,"create_time_ms":ts*1000,"item_list":[{"type":1,"text_item":{"text":"微信联调 73"}}]})
            tg.append({"update_id":ts,"message":{"message_id":ts,"date":ts,"from":{"first_name":"test","id":11111,"is_bot":False},"chat":{"id":11111,"type":"private"},"text":"Telegram 联调 73"}})
            print("trigger")
        elif p not in ("getconfig","sendtyping","sendChatAction","setMyCommands","deleteWebhook","editMessageText"):print("other",p[:16])
        self.send_response(200);self.send_header("Content-Type","application/json");self.end_headers()
        self.wfile.write(json.dumps(d).encode())
    do_GET=do_POST
ThreadingHTTPServer(("0.0.0.0",8111),Lab).serve_forever()
