//! Local connector. No inbound listener. Discover this machine's projects with the native thread index.
mod sidebar;
use anyhow::{Context, Result, bail, ensure};
use serde_json::{Value as V, json};
use std::{
    env, fs,
    io::{BufRead, BufReader, Write},
    os::windows::process::CommandExt,
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    ptr::{null, null_mut},
    sync::{
        Arc,
        atomic::{AtomicBool, Ordering},
        mpsc,
    },
    thread,
    time::{Duration, Instant},
};
use windows_sys::Win32::{Foundation::LocalFree, Security::Cryptography::*};
const HIDDEN: u32 = 0x08000000;
fn blob(mut bytes: Vec<u8>, seal: bool) -> Result<Vec<u8>> {
    let input = CRYPT_INTEGER_BLOB {
        cbData: bytes.len() as u32,
        pbData: bytes.as_mut_ptr(),
    };
    let mut out = CRYPT_INTEGER_BLOB::default();
    // DPAPI allocates the output. Copy before releasing it with LocalFree.
    unsafe {
        let ok = if seal {
            CryptProtectData(
                &input,
                null(),
                null(),
                null(),
                null(),
                CRYPTPROTECT_UI_FORBIDDEN,
                &mut out,
            )
        } else {
            CryptUnprotectData(
                &input,
                null_mut(),
                null(),
                null(),
                null(),
                CRYPTPROTECT_UI_FORBIDDEN,
                &mut out,
            )
        };
        ensure!(ok != 0, "无法读取当前用户的连接身份");
        let bytes = std::slice::from_raw_parts(out.pbData, out.cbData as usize).to_vec();
        LocalFree(out.pbData.cast());
        Ok(bytes)
    }
}
fn save(file: &Path, value: &V) -> Result<()> {
    let tmp = file.with_extension("new");
    fs::write(&tmp, blob(serde_json::to_vec(value)?, true)?)?;
    fs::rename(tmp, file)?;
    Ok(())
}
fn load(file: &Path) -> Result<V> {
    Ok(serde_json::from_slice(&blob(fs::read(file)?, false)?)?)
}
fn field<'a>(v: &'a V, k: &str) -> Result<&'a str> {
    v[k].as_str().context("响应格式无效")
}
fn post(url: &str, key: &str, data: &V) -> Result<V> {
    let mut proc = Command::new(
        PathBuf::from(env::var_os("SystemRoot").context("Windows")?).join("System32/curl.exe"),
    )
    .args([
        "-q",
        "-fsS",
        "--max-time",
        "20",
        "--connect-timeout",
        "5",
        "--config",
        "-",
    ])
    .creation_flags(HIDDEN)
    .stdin(Stdio::piped())
    .stdout(Stdio::piped())
    .stderr(Stdio::null())
    .spawn()?;
    let text = serde_json::to_string(data)?;
    let body = serde_json::to_string(&text)?;
    let cfg = format!(
        "url = \"{url}/api/desktop/poll\"\nheader = \"X-Device: {key}\"\nheader = \"X-Cogniva: 1\"\nheader = \"Content-Type: application/json\"\ndata-binary = {body}\n"
    );
    proc.stdin.take().unwrap().write_all(cfg.as_bytes())?;
    let o = proc.wait_with_output()?;
    if !o.status.success() {
        let reason = match o.status.code() {
            Some(6) => "域名解析失败 / DNS failed",
            Some(7) => "无法连接服务器 / Connection failed",
            Some(22) => "工作台拒绝请求，请核对地址 / Server rejected request",
            Some(28) => "请求超时，请检查网络和代理 / Request timed out",
            Some(35 | 60) => "HTTPS 握手或证书校验失败 / TLS verification failed",
            _ => "工作台暂不可达 / Workbench unreachable",
        };
        anyhow::bail!("{reason} (curl {})", o.status.code().unwrap_or(-1))
    }
    Ok(serde_json::from_slice(&o.stdout)?)
}
struct Codex {
    child: Child,
    rx: mpsc::Receiver<V>,
    seq: u64,
}
impl Drop for Codex {
    fn drop(&mut self) {
        drop(self.child.stdin.take());
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}
impl Codex {
    fn new(root: &str) -> Result<Self> {
        let exe = env::split_paths(&env::var_os("PATH").context("PATH")?)
            .filter(|d| d.is_absolute())
            .map(|d| d.join("codex.exe"))
            .find(|p| p.is_file())
            .context("未找到 Codex，请先安装并登录")?;
        let mut child = Command::new(exe)
            .args(["app-server", "--forced-login-method", "chatgpt"])
            .current_dir(root)
            .creation_flags(HIDDEN)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()?;
        let output = child.stdout.take().unwrap();
        let (tx, rx) = mpsc::channel();
        thread::spawn(move || {
            for line in BufReader::new(output).lines().map_while(Result::ok) {
                if let Ok(v) = serde_json::from_str(&line) {
                    if tx.send(v).is_err() {
                        break;
                    }
                }
            }
        });
        let mut c = Self { child, rx, seq: 0 };
        c.call("initialize",json!({"clientInfo":{"name":"cogniva","version":env!("CARGO_PKG_VERSION")},"capabilities":{"experimentalApi":true}}))?;
        c.send(json!({"method":"initialized"}))?;
        let account = c.call("account/read", json!({"refreshToken":false}))?;
        ensure!(
            account["account"]["type"] == "chatgpt",
            "请先登录 Codex 的 ChatGPT 账号"
        );
        Ok(c)
    }
    fn send(&mut self, v: V) -> Result<()> {
        let s = self.child.stdin.as_mut().unwrap();
        writeln!(s, "{v}")?;
        s.flush()?;
        Ok(())
    }
    fn recv(&mut self, wait: Duration) -> Result<V> {
        let v = match self.rx.recv_timeout(wait) {
            Ok(v) => v,
            Err(mpsc::RecvTimeoutError::Timeout) => return Ok(V::Null),
            Err(_) => bail!("Codex 已关闭"),
        };
        if v.get("method").is_some() && v.get("id").is_some() {
            self.send(json!({"id":v["id"],"error":{"code":-32601,"message":"Approval requires the local user"}}))?;
            return Ok(V::Null);
        }
        Ok(v)
    }
    fn call(&mut self, method: &str, params: V) -> Result<V> {
        self.seq += 1;
        let id = self.seq;
        self.send(json!({"id":id,"method":method,"params":params}))?;
        let start = Instant::now();
        while start.elapsed() < Duration::from_secs(45) {
            let mut v = self.recv(Duration::from_secs(1))?;
            if v["id"] == id {
                if let Some(error) = v.get("error") {
                    if method == "thread/resume"
                        && error["code"] == -32600
                        && error["message"]
                            .as_str()
                            .is_some_and(|m| m.contains("already has an active writer"))
                    {
                        return Ok(json!({"occupied":true}));
                    }
                    bail!("Codex 未接受 {method} 请求（{}）", error["code"]);
                }
                return Ok(v["result"].take());
            }
        }
        bail!("Codex 接口超时，未重发")
    }
    fn models(&mut self) -> Result<Vec<V>> {
        let mut choices = Vec::new();
        let mut cursor = V::Null;
        loop {
            let response = self.call(
                "model/list",
                json!({"cursor":cursor,"limit":100,"includeHidden":false}),
            )?;
            for item in response["data"].as_array().context("读取模型列表失败")? {
                if item["hidden"] == true {
                    continue;
                }
                if let Some(name) = item["model"].as_str().or_else(|| item["id"].as_str()) {
                    if !name.is_empty() && !choices.iter().any(|x: &V| x["name"] == name) {
                        let efforts = item["supportedReasoningEfforts"]
                            .as_array()
                            .into_iter()
                            .flatten()
                            .filter_map(|i| i["reasoningEffort"].as_str())
                            .collect::<Vec<_>>();
                        let tiers = item["serviceTiers"]
                            .as_array()
                            .into_iter()
                            .flatten()
                            .filter_map(|i| i["id"].as_str())
                            .collect::<Vec<_>>();
                        choices.push(json!({"name":name,"default":item["isDefault"],"efforts":efforts,"reasoning":item["defaultReasoningEffort"],"tiers":tiers}))
                    }
                }
            }
            cursor = response["nextCursor"].clone();
            if !cursor.is_string() {
                break;
            }
        }
        Ok(choices)
    }
    fn projects(&mut self) -> Result<Vec<V>> {
        let mut rows = Vec::new();
        let mut cursor = V::Null;
        loop {
            let res = self.call(
                "project/list",
                json!({"limit":100,"cursor":cursor,"sortKey":"position","sortDirection":"asc"}),
            )?;
            for p in res["data"].as_array().context("项目列表不可用")? {
                for root in p["roots"].as_array().into_iter().flatten() {
                    let path = root["path"]
                        .as_str()
                        .unwrap_or("")
                        .trim_start_matches(r"\\?\");
                    if local_path(path) {
                        rows.push(json!({"id":p["id"],"name":p["name"],"path":path}));
                    }
                }
            }
            cursor = res["nextCursor"].clone();
            if !cursor.is_string() {
                break;
            }
        }
        Ok(rows)
    }
    fn catalog(&mut self, roots: &[String], projects: &[V]) -> Result<Vec<V>> {
        // Built-in section UUID is shared by independent Codex homes. User sections can have the same name.
        const PINNED: &str = "01984de2-8f74-7c91-a3b2-5c5e937cf318";
        let mut all = Vec::<V>::new();
        let mut cursor = V::Null;
        let mut seen = std::collections::HashMap::<String, usize>::new();
        loop {
            let r = self.call(
                "thread/list",
                json!({"cursor":cursor,"limit":100,"archived":false,
               "sortKey":"recency_at","sortDirection":"desc","useStateDbOnly":true,
               "sourceKinds":["vscode","cli","appServer"],"includeAttachedThreads":false}),
            )?;
            for t in r["data"].as_array().context("读取会话失败")? {
                let (Some(cwd), Some(id)) = (t["cwd"].as_str(), t["id"].as_str()) else {
                    continue;
                };
                if !t["attachedToThreadId"].is_null() || t["ephemeral"] == true {
                    continue;
                }
                let cwd = cwd.trim_start_matches(r"\\?\");
                let root = if roots == ["*"] {
                    if !local_path(cwd) {
                        continue;
                    }
                    cwd
                } else {
                    let Some(matched) = roots.iter().find(|r| same(&t["cwd"], r)) else {
                        continue;
                    };
                    matched
                };
                let updated = t["updatedAt"].as_i64().unwrap_or(0);
                if let Some(&i) = seen.get(id) {
                    if all[i]["updated"].as_i64().unwrap_or(0) >= updated {
                        continue;
                    }
                }
                let project = projects
                    .iter()
                    .find(|p| t["projectId"] == p["id"] && t["projectId"].is_string())
                    .or_else(|| {
                        projects
                            .iter()
                            .find(|p| same(&t["cwd"], p["path"].as_str().unwrap_or("")))
                    });
                let title = t["name"]
                    .as_str()
                    .filter(|x| !x.is_empty())
                    .or(t["preview"].as_str())
                    .unwrap_or("未命名会话");
                let owned = desktop_owned(t);
                let mut status = t["status"]["type"].clone();
                if owned && status != "active" {
                    if let Ok(last) = self.call(
                        "thread/turns/list",
                        json!({"threadId":id,"limit":1,"deferImages":true}),
                    ) {
                        let turn = &last["data"][0];
                        if turn["status"] == "inProgress"
                            || (turn["status"] == "interrupted" && turn["completedAt"].is_null())
                        {
                            status = json!("active")
                        }
                    }
                }
                let row = json!({"id":id,"name":title.chars().take(90).collect::<String>(),"root":root,"archived":false,"desktop":owned,"pinned":t["section"]["id"]==PINNED,"effort":t["reasoningEffort"],"updated":updated,"status":status,"model":t["model"],"group":project.map(|p|&p["path"]),"unread":!r["readStates"][id]["firstUnread"].is_null()});
                if let Some(&i) = seen.get(id) {
                    all[i] = row
                } else {
                    seen.insert(id.into(), all.len());
                    all.push(row)
                }
            }
            cursor = r["nextCursor"].clone();
            if !cursor.is_string() {
                break;
            }
        }
        if all.iter().any(|t| t["pinned"] == true) {
            let mut order = std::collections::HashMap::new();
            let mut next = V::Null;
            loop {
                let Ok(page)=self.call("thread/list",json!({"sectionId":PINNED,"limit":100,"cursor":next,"sortKey":"section_position","sortDirection":"asc","archived":false,"useStateDbOnly":true,"includeAttachedThreads":false})) else {break};
                for t in page["data"].as_array().into_iter().flatten() {
                    if let Some(id) = t["id"].as_str() {
                        order.insert(id.to_owned(), order.len());
                    }
                }
                next = page["nextCursor"].clone();
                if !next.is_string() {
                    break;
                }
            }
            all.sort_by_key(|t| {
                order
                    .get(t["id"].as_str().unwrap_or_default())
                    .copied()
                    .unwrap_or(usize::MAX)
            });
        }
        Ok(all)
    }
    fn enqueue(
        &mut self,
        tid: &str,
        job: &V,
        stop: &AtomicBool,
        progress: &mut V,
    ) -> Result<String> {
        if stop.load(Ordering::Relaxed) {
            progress["state"] = json!("stopped");
            return Ok("发送前已取消".into());
        }
        let id = field(job, "id")?;
        ensure!(
            id.len() == 32 && id.bytes().all(|b| b.is_ascii_hexdigit()),
            "任务编号无效"
        );
        let cid = format!(
            "{}-{}-{}-{}-{}",
            &id[..8],
            &id[8..12],
            &id[12..16],
            &id[16..20],
            &id[20..]
        );
        let receipt=self.call("thread/queue/add",json!({"threadId":tid,"clientUserMessageId":cid,"input":[{"type":"text","text":job["prompt"]}]}))?;
        let q = &receipt["queuedSubmission"];
        ensure!(
            q["clientUserMessageId"] == cid,
            "未确认原会话接收，请先检查桌面。"
        );
        let qid = field(q, "id")?;
        let started = Instant::now();
        let mut attempt = false;
        loop {
            thread::sleep(Duration::from_millis(1250));
            let r = self.call(
                "thread/turns/list",
                json!({"threadId":tid,"limit":12,"deferImages":true}),
            )?;
            let turns = r["data"]
                .as_array()
                .context("原会话已收单，暂时无法读取结果")?;
            let found = turns.iter().rev().find(|t| {
                t["items"].as_array().is_some_and(|items| {
                    items
                        .iter()
                        .any(|m| m["type"] == "userMessage" && m["clientId"] == cid)
                })
            });
            if let Some(t) = found {
                progress["turn"] = t["id"].clone();
                match t["status"].as_str() {
                    Some("completed") if !t["completedAt"].is_null() => {
                        return answer(t).context("原会话已完成，没有文字答复");
                    }
                    Some("failed") => bail!("原会话执行失败，请查看本机 Codex。"),
                    // A second reader may report an unfinished live turn as interrupted.
                    Some("interrupted") if attempt && !t["completedAt"].is_null() => {
                        progress["state"] = json!("stopped");
                        return Ok("已停止".into());
                    }
                    _ => {}
                }
                if stop.load(Ordering::Relaxed) && !attempt {
                    attempt = true;
                    self.call("turn/interrupt", json!({"threadId":tid,"turnId":t["id"]}))
                        .context("该轮由桌面运行，请在桌面停止。")?;
                }
            } else if stop.load(Ordering::Relaxed) && !attempt {
                attempt = true;
                if self
                    .call(
                        "thread/queue/delete",
                        json!({"threadId":tid,"queuedSubmissionId":qid}),
                    )
                    .is_ok()
                {
                    progress["state"] = json!("stopped");
                    return Ok("已从队列撤回".into());
                }
            }
            ensure!(
                started.elapsed() < Duration::from_secs(3500),
                "已送入桌面队列，请到原会话核对完成情况。"
            );
        }
    }
    fn perform(
        &mut self,
        live: &std::sync::Mutex<V>,
        job: &V,
        roots: &[String],
        readonly: bool,
        stop: &AtomicBool,
        progress: &mut V,
    ) -> Result<String> {
        let mut job = job.clone();
        if job["root"] == ":recent"
            && job["thread"] == ""
            && roots == ["*"]
            && job["kind"] == "send"
        {
            let key = field(&job, "id")?;
            ensure!(
                key.len() == 32 && key.bytes().all(|c| c.is_ascii_hexdigit()),
                "无效编号"
            );
            let dir = env::current_exe()?
                .parent()
                .unwrap()
                .join("recent")
                .join(key);
            fs::create_dir_all(&dir)?;
            let path = dir.canonicalize()?;
            job["root"] = json!(path.to_string_lossy().trim_start_matches(r"\\?\"));
            progress["root"] = job["root"].clone();
        }
        let job = &job;
        let root = field(job, "root")?;
        ensure!(
            local_path(root) && (roots == ["*"] || roots.iter().any(|x| x == root)),
            "未授权项目"
        );
        if job["kind"] == "send" {
            let dir = Path::new(root);
            ensure!(
                dir.is_dir() && dir.parent().is_some(),
                "电脑上找不到该项目目录，请检查路径。"
            );
            let target = dir.canonicalize()?;
            ensure!(
                local_path(target.to_string_lossy().trim_start_matches(r"\\?\")),
                "请使用本机项目目录"
            );
        }
        let tid = field(job, "thread")?;
        let chosen = job["model"].as_str().filter(|x| !x.is_empty());
        let effort = job["effort"].as_str().filter(|v| !v.is_empty());
        let speed = job["speed"].as_str().filter(|v| !v.is_empty());
        let customized = chosen.is_some() || effort.is_some() || speed.is_some();
        let mut opts = json!({"cwd":root,"sandbox":if readonly{"read-only"}else{"workspace-write"},"approvalPolicy":"on-request","historyMode":"paginated"});
        if let Some(pid) = job["project"].as_str().filter(|s| !s.is_empty()) {
            opts["projectId"] = json!(pid);
        }
        let mut method = "thread/start";
        if !tid.is_empty() {
            let read = job["kind"] != "send";
            let check = self.call("thread/read", json!({"threadId":tid,"includeTurns":false}))?;
            let t = &check["thread"];
            ensure!(
                t["id"] == tid && same(&t["cwd"], root),
                "会话不属于已选项目"
            );
            let recent = if read {
                self.call(
                    "thread/turns/list",
                    json!({"threadId":tid,"limit":24,"deferImages":true}),
                )?
            } else {
                V::Null
            };
            if job["kind"] == "history" {
                let mut rows = Vec::new();
                let mut bytes = 0;
                for turn in recent["data"].as_array().context("读取会话失败")?.iter() {
                    let items = turn["items"].as_array().context("读取消息失败")?;
                    let prompt = items
                        .iter()
                        .filter(|x| x["type"] == "userMessage")
                        .flat_map(|x| x["content"].as_array().into_iter().flatten())
                        .filter_map(|x| x["text"].as_str())
                        .collect::<Vec<_>>()
                        .join("\n");
                    let reply = answer(turn).unwrap_or_default();
                    if prompt.is_empty() && reply.is_empty() {
                        continue;
                    }
                    let row = json!({"question":prompt,"answer":reply,"turn":turn["id"]});
                    bytes += row.to_string().len();
                    if bytes > 1000000 {
                        break;
                    }
                    rows.push(row);
                }
                rows.reverse();
                return Ok(serde_json::to_string(&rows)?);
            }
            if read {
                for turn in recent["data"].as_array().context("缺少会话原文")?.iter() {
                    if let Some(s) = answer(turn) {
                        return Ok(s);
                    }
                }
                bail!("会话还没有答复")
            }
            if t["status"]["type"] == "active" {
                ensure!(
                    !customized,
                    "桌面正在使用原会话，无法覆盖模型、思考或速度。本条未发送，请使用桌面设置再发。"
                );
                return self.enqueue(tid, job, stop, progress);
            }
            // Resumption keeps the original session's sandbox and approval policy.
            opts = json!({"threadId":tid,"excludeTurns":true});
            if readonly {
                opts["sandbox"] = json!("read-only");
                opts["approvalPolicy"] = json!("on-request")
            }
            method = "thread/resume";
        }
        if let Some(model) = chosen {
            opts["model"] = json!(model)
        }
        let opened = self.call(method, opts)?;
        if opened["occupied"] == true {
            ensure!(
                !customized,
                "桌面正在使用原会话，无法覆盖模型、思考或速度。本条未发送，请使用桌面设置再发。"
            );
            return self.enqueue(tid, job, stop, progress);
        }
        if let Some(model) = chosen {
            ensure!(
                opened["model"] == model,
                "Codex 返回的模型与选择不符，消息未发送。"
            );
        }
        let t = &opened["thread"];
        let id = field(t, "id")?;
        ensure!(
            (tid.is_empty() || tid == id) && same(&t["cwd"], root),
            "Codex 返回了其他会话"
        );
        progress["thread"] = json!(id);
        if stop.load(Ordering::Relaxed) {
            progress["state"] = json!("stopped");
            return Ok("已在发送前取消。".into());
        }
        let mut options = json!({"threadId":id,"input":[{"type":"text","text":job["prompt"]}]});
        if let Some(model) = chosen {
            options["model"] = json!(model)
        }
        if let Some(e) = effort {
            options["effort"] = json!(e)
        }
        if let Some(tier) = speed {
            options["serviceTierForTurn"] = json!(tier)
        }
        let started = self.call("turn/start", options)?;
        let turn = field(&started["turn"], "id")?;
        progress["turn"] = json!(turn);
        *live.lock().unwrap() = json!({"job":job["id"],"thread":id,"root":root,"turn":turn});
        let submitted = Instant::now();
        let mut interrupted = false;
        let mut last = None;
        let mut steering: Option<(u64, V)> = None;
        loop {
            if steering.is_none() {
                let msg = live.lock().unwrap()["pending"].take();
                if let Some(text) = msg["prompt"].as_str() {
                    self.seq += 1;
                    self.send(json!({"id":self.seq,"method":"turn/steer","params":{"threadId":id,"expectedTurnId":turn,"clientUserMessageId":msg["id"],"input":[{"type":"text","text":text}]}}))?;
                    steering = Some((self.seq, msg["id"].clone()));
                }
            }
            if stop.load(Ordering::Relaxed)
                && !interrupted
                && submitted.elapsed() >= Duration::from_millis(450)
            {
                interrupted = true;
                self.seq += 1;
                self.send(json!({"id":self.seq,"method":"turn/interrupt","params":{"threadId":id,"turnId":turn}}))?;
            }
            let e = self.recv(Duration::from_millis(300))?;
            if let Some((seq, ref key)) = steering {
                if e["id"] == seq {
                    let ack =
                        json!({"id":key,"ok":e["error"].is_null()&&e["result"]["turnId"]==turn});
                    live.lock().unwrap()["ack"] = ack.clone();
                    progress["ack"] = ack;
                    steering = None;
                    continue;
                }
            }
            let p = &e["params"];
            if p["threadId"] != id {
                continue;
            }
            if e["method"] == "item/completed"
                && p["turnId"] == turn
                && p["item"]["type"] == "agentMessage"
            {
                last = p["item"]["text"].as_str().map(String::from)
            }
            if e["method"] == "turn/completed" && p["turn"]["id"] == turn {
                match p["turn"]["status"].as_str() {
                    Some("completed") => {
                        return answer(&p["turn"]).or(last).context("本轮没有文字回复");
                    }
                    Some("interrupted") => {
                        progress["state"] = json!("stopped");
                        return Ok("已停止本轮任务。".into());
                    }
                    _ => bail!("Codex 本轮未完成，请在本机核对额度、登录和权限"),
                }
            }
        }
    }
}
// A read-only Windows sharing check, not a claim on the session.
fn desktop_owned(t: &V) -> bool {
    use std::os::windows::fs::OpenOptionsExt;
    if t["status"]["type"] == "active" {
        return true;
    }
    let Some(file) = t["path"].as_str() else {
        return false;
    };
    let name = file.trim_start_matches(r"\\?\");
    if !local_path(name) || !name.ends_with(".jsonl") {
        return false;
    }
    fs::OpenOptions::new()
        .read(true)
        .share_mode(5)
        .open(name)
        .is_err_and(|e| e.raw_os_error() == Some(32))
}
fn local_path(s: &str) -> bool {
    let b = s.as_bytes();
    b.len() >= 3
        && b[0].is_ascii_alphabetic()
        && b[1] == b':'
        && matches!(b[2], b'\\' | b'/')
        && !s[2..].contains(':')
}
fn same(value: &V, root: &str) -> bool {
    value.as_str().is_some_and(|p| {
        p.trim_start_matches(r"\\?\") == root
            || Path::new(p)
                .canonicalize()
                .is_ok_and(|d| Path::new(root).canonicalize().is_ok_and(|r| r == d))
    })
}
fn answer(t: &V) -> Option<String> {
    t["items"]
        .as_array()?
        .iter()
        .rev()
        .find(|x| x["type"] == "agentMessage" && x["phase"] != "commentary")?["text"]
        .as_str()
        .map(String::from)
}

fn main() -> Result<()> {
    let args = env::args().skip(1).collect::<Vec<_>>();
    let dir = env::current_exe()?.parent().unwrap().to_path_buf();
    let file = dir.join("device.bin");
    let receipt = dir.join("result.bin");
    let lock = fs::OpenOptions::new()
        .create(true)
        .write(true)
        .truncate(false)
        .open(dir.join("desktop.lock"))?;
    lock.try_lock().context("本机连接已经启动")?;
    let mut join = false;
    if args.first().is_some_and(|s| s == "--connect") {
        ensure!(args.len() >= 3, "需要工作台地址和项目目录");
        let base = args[1].trim_end_matches('/');
        let host = base
            .strip_prefix("https://")
            .or_else(|| {
                base.strip_prefix("http://")
                    .filter(|v| v.starts_with("127.0.0.1:") || v.starts_with("localhost:"))
            })
            .context("请使用 HTTPS 或本机地址")?;
        ensure!(
            !host.is_empty()
                && host
                    .bytes()
                    .all(|c| c.is_ascii_alphanumeric() || b".-:".contains(&c)),
            "地址无效"
        );
        let mut roots = Vec::new();
        if args[2] == "--all-projects" {
            roots.push("*".to_owned());
        }
        for name in args
            .iter()
            .skip(2)
            .filter(|s| *s != "--read-only" && *s != "--all-projects")
        {
            let d = Path::new(name).canonicalize()?;
            ensure!(d.is_dir() && d.parent().is_some(), "请选择有效项目目录");
            let path = d.to_string_lossy().trim_start_matches(r"\\?\").to_string();
            ensure!(path.as_bytes().get(1) == Some(&b':'), "请使用本机目录");
            if !roots.contains(&path) {
                roots.push(path)
            }
        }
        ensure!(
            !roots.is_empty() && roots.len() <= 32 && (roots[0] != "*" || roots.len() == 1),
            "需要 1 到 32 个项目"
        );
        let readonly = args.iter().any(|s| s == "--read-only");
        let mut bytes = [0u8; 32];
        getrandom::fill(&mut bytes).map_err(|_| anyhow::anyhow!("无法生成连接身份"))?;
        let key = bytes.iter().map(|b| format!("{b:02x}")).collect::<String>();
        let mut next = json!({"server":base,"roots":roots,"key":key,"readonly":readonly});
        if file.exists() {
            let prev = load(&file)?;
            ensure!(
                prev["server"] == base
                    && prev["roots"] == next["roots"]
                    && prev["readonly"] == readonly,
                "已有其他授权范围，请使用单独目录"
            );
            next = prev;
        }
        save(&file, &next)?;
        join = true
    }
    let config = load(&file).context("请先使用工作台生成的接入指引")?;
    let url = field(&config, "server")?;
    let key = field(&config, "key")?;
    let roots: Vec<String> = serde_json::from_value(config["roots"].clone())?;
    let readonly = config["readonly"] == true;
    let machine = env::var("COMPUTERNAME").unwrap_or("Windows".into());
    let working_dir = if roots == ["*"] {
        dir.to_string_lossy().into_owned()
    } else {
        roots[0].clone()
    };
    println!("正在启动本地 Codex / Starting Codex...");
    let mut codex = Codex::new(&working_dir)?;
    println!("正在连接 / Connecting to {url}");
    let mut catalog = None;
    let mut groups: Option<Vec<V>> = None;
    let live = Arc::new(std::sync::Mutex::new(json!({})));
    let mut models = Vec::new();
    let mut model_check: Option<Instant> = None;
    let mut updated = Instant::now();
    type Task = (String, Arc<AtomicBool>, thread::JoinHandle<V>);
    let mut current: Option<Task> = None;
    let mut outcome = if receipt.exists() {
        Some(load(&receipt)?)
    } else {
        None
    };
    let mut connected = false;
    let mut notified = String::new();
    let mut last_error = String::new();
    let mut refresh = true;
    loop {
        if current.as_ref().is_some_and(|c| c.2.is_finished()) {
            let (_, _, worker) = current.take().unwrap();
            let result = worker.join().map_err(|_| anyhow::anyhow!("本地执行中断"))?;
            save(&receipt, &result)?;
            outcome = Some(result);
        }
        if connected
            && current.is_none()
            && (refresh || updated.elapsed() > Duration::from_secs(12))
        {
            if model_check.is_none_or(|t| {
                t.elapsed() > Duration::from_secs(if models.is_empty() { 30 } else { 600 })
            }) {
                if let Ok(items) = codex.models() {
                    models = items
                }
                model_check = Some(Instant::now());
            }
            if roots == ["*"] {
                if let Ok(projects) = codex.projects() {
                    groups = Some(projects)
                }
            }
            if let Ok(mut items) = codex.catalog(&roots, groups.as_deref().unwrap_or_default()) {
                if roots == ["*"] {
                    sidebar::Layout::read()
                        .apply(groups.as_deref_mut().unwrap_or_default(), &mut items);
                }
                catalog = Some(items)
            } else if codex.child.try_wait()?.is_some() {
                codex = Codex::new(&working_dir)?
            }
            updated = Instant::now();
            refresh = false;
        }
        let mut pulse = live.lock().unwrap().clone();
        pulse["pending"] = V::Null;
        let body = json!({"live":pulse,"groups":if connected&&catalog.is_some(){groups.as_ref()}else{None},"join":join,"machine":machine,"roots":roots,"threads":catalog,"models":if connected && catalog.is_some(){Some(&models)}else{None},"result":outcome,"accepted":current.as_ref().map(|c|&c.0)});
        let r = match post(url, key, &body) {
            Ok(r) => {
                last_error.clear();
                r
            }
            Err(err) => {
                let message = err.to_string();
                if last_error != message {
                    eprintln!("{message}，3 秒后重试 / Retrying in 3s. Ctrl+C 退出");
                    last_error = message;
                }
                connected = false;
                notified.clear();
                thread::sleep(Duration::from_secs(3));
                continue;
            }
        };
        if r["waiting"] == true {
            let code = r["code"].as_str().unwrap_or("-");
            if notified != code {
                if code == "-" {
                    println!("已有其他连接等待确认 / Another request is pending");
                } else {
                    println!("请返回知衍确认本机编号 / Confirm in Cogniva: {code}");
                }
                notified = code.to_owned();
            }
            thread::sleep(Duration::from_secs(2));
            continue;
        }
        if r["unbound"] == true {
            println!("已断开。");
            break;
        }
        if !connected {
            println!("Codex 已连接");
            connected = true
        }
        join = false;
        catalog = None;
        if outcome.as_ref().is_some_and(|v| r["ack"] == v["id"]) {
            fs::remove_file(&receipt)?;
            outcome = None;
            refresh = true;
        }
        if let Some((id, flag, _)) = &current {
            if let Some(msg) = r.get("steer") {
                let mut state = live.lock().unwrap();
                if state["job"] == *id && state["last"] != msg["id"] {
                    state["last"] = msg["id"].clone();
                    state["pending"] = msg.clone();
                }
            }
            if r["stop"] == *id {
                flag.store(true, Ordering::Relaxed)
            }
        } else if let Some(job) = r.get("job") {
            let job = job.clone();
            let id = field(&job, "id")?.to_owned();
            let flag = Arc::new(AtomicBool::new(false));
            let stop = flag.clone();
            let projects = roots.clone();
            let home = working_dir.clone();
            *live.lock().unwrap() = json!({});
            let channel = live.clone();
            let worker = thread::spawn(move || {
                let mut result = json!({"id":job["id"],"state":"done"});
                let action = Codex::new(&home).and_then(|mut c| {
                    c.perform(&channel, &job, &projects, readonly, &stop, &mut result)
                });
                result["text"] = match action {
                    Ok(t) => json!(t),
                    Err(e) => {
                        result["state"] = json!("failed");
                        json!(e.to_string())
                    }
                };
                result
            });
            current = Some((id, flag, worker))
        }
        thread::sleep(Duration::from_millis(if current.is_some() {
            600
        } else {
            1800
        }));
    }
    Ok(())
}
