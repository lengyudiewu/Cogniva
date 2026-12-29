//! Local connector. No inbound listener. Discover this machine's projects with the native thread index.
mod memory;
mod reconnect;
mod sidebar;
#[cfg(test)]
mod tests;
mod transcripts;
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
// Keep the full encrypted receipt on disk until the server confirms it.
// The HTTP budget applies to serialized UTF-8, not character counts.
fn fit_poll(body: &mut V) -> Result<()> {
    const LIMIT: usize = 4_000_000;
    if serde_json::to_vec(body)?.len() <= LIMIT {
        return Ok(());
    }
    for name in ["threads", "groups", "models"] {
        body[name] = V::Null
    }
    body["catalogStale"] = json!(true);
    if serde_json::to_vec(body)?.len() > LIMIT && body["result"].is_object() {
        let r = &body["result"];
        body["result"] = json!({"id":r["id"],"turn":r["turn"],"thread":r["thread"],"root":r["root"],
            "state":"failed","oversize":true,"text":"回复过大，已留在本机。请核对原会话，勿重复发送。"});
    }
    ensure!(serde_json::to_vec(body)?.len() <= LIMIT, "心跳内容过大");
    Ok(())
}

fn post(url: &str, key: &str, data: &V) -> Result<V> {
    post_to(url, key, data, "poll")
}
fn post_to(url: &str, key: &str, data: &V, resource: &str) -> Result<V> {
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
        "url = \"{url}/api/desktop/{resource}\"\nheader = \"X-Device: {key}\"\nheader = \"X-Cogniva: 1\"\nheader = \"Content-Type: application/json\"\ndata-binary = {body}\n"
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
fn in_path(name: &str) -> Option<PathBuf> {
    env::split_paths(&env::var_os("PATH")?)
        .filter(|d| d.is_absolute())
        .map(|d| d.join(name))
        .find(|p| p.is_file())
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
        Self::worker(root, None, false)
    }
    fn worker(root: &str, gateway: Option<(&str, &str)>, delegated: bool) -> Result<Self> {
        let child = Self::worker_command(root, gateway, delegated)?.spawn()?;
        Self::from_child(child)
    }
    fn worker_command(
        root: &str,
        gateway: Option<(&str, &str)>,
        delegated: bool,
    ) -> Result<Command> {
        let exe = in_path("codex.exe").context("未找到 Codex，请先安装并登录")?;
        let mut cmd = Command::new(exe);
        cmd.args(["app-server", "--forced-login-method", "chatgpt"]);
        if delegated {
            // A teammate's read-only turn must not inherit this account's private memory.
            cmd.args(["-c", memory::DISABLE_OVERRIDE]);
        }
        if let Some((base, token)) = gateway {
            // Only the current App Server worker receives a turn-scoped credential.
            // Never write to the user's Codex configuration or persist the token.
            let endpoint = serde_json::to_string(&format!("{base}/api/desktop/tools"))?;
            cmd.arg("-c")
                .arg(format!("mcp_servers.cogniva_team.url={endpoint}"))
                .args([
                    "-c",
                    r#"mcp_servers.cogniva_team.bearer_token_env_var="COGNIVA_TURN_TOKEN""#,
                ])
                .env("COGNIVA_TURN_TOKEN", token);
        }
        cmd.current_dir(root)
            .creation_flags(HIDDEN)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null());
        Ok(cmd)
    }
    fn from_child(child: Child) -> Result<Self> {
        let mut c = Self::initialize(child)?;
        let account = c.call("account/read", json!({"refreshToken":false}))?;
        ensure!(
            account["account"]["type"] == "chatgpt",
            "请先登录 Codex 的 ChatGPT 账号"
        );
        Ok(c)
    }
    fn initialize(mut child: Child) -> Result<Self> {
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
            let r = self.call("thread/list", index_query(roots, &cursor))?;
            for t in r["data"].as_array().context("读取会话失败")? {
                let (Some(cwd), Some(id)) = (t["cwd"].as_str(), t["id"].as_str()) else {
                    continue;
                };
                if !listed(t) {
                    continue;
                }
                let cwd = cwd.trim_start_matches(r"\\?\");
                let root = if roots == ["*"] {
                    if !local_path(cwd) {
                        continue;
                    }
                    cwd
                } else {
                    let Some(matched) = roots.iter().find(|r| matches_root(&t["cwd"], r)) else {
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
                let owned = roots == ["*"] && desktop_owned(t);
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
                let row = json!({"id":id,"name":title.chars().take(90).collect::<String>(),"root":root,"archived":false,"desktop":owned,"pinned":roots==["*"] && t["section"]["id"]==PINNED,"effort":t["reasoningEffort"],"updated":updated,"status":status,"model":t["model"],"group":project.map(|p|&p["path"]),"unread":!r["readStates"][id]["firstUnread"].is_null()});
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
        if roots == ["*"] && all.iter().any(|t| t["pinned"] == true) {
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
        let mut delete_attempted = false;
        let mut interrupt_attempted = false;
        let mut stop_requested = None;
        loop {
            if stop.load(Ordering::Relaxed) {
                ensure!(
                    stop_requested.get_or_insert_with(Instant::now).elapsed()
                        < Duration::from_secs(90),
                    "未确认停止，请到桌面核对原会话。"
                );
            }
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
                let observed = field(t, "id")?;
                ensure!(
                    !observed.is_empty()
                        && (progress["turn"].is_null() || progress["turn"] == observed),
                    "原会话轮次已改变，请到桌面核对。"
                );
                progress["thread"] = json!(tid);
                progress["turn"] = t["id"].clone();
                match t["status"].as_str() {
                    Some("completed") if !t["completedAt"].is_null() => {
                        return answer(t).context("原会话已完成，没有文字答复");
                    }
                    Some("failed") => bail!("原会话执行失败，请查看本机 Codex。"),
                    // A second reader may report an unfinished live turn as interrupted.
                    Some("interrupted") if !t["completedAt"].is_null() => {
                        progress["state"] = json!("stopped");
                        return Ok("已停止".into());
                    }
                    _ => {}
                }
                if stop.load(Ordering::Relaxed) && !interrupt_attempted {
                    interrupt_attempted = true;
                    self.call("turn/interrupt", json!({"threadId":tid,"turnId":t["id"]}))
                        .context("该轮由桌面运行，请在桌面停止。")?;
                }
            } else if stop.load(Ordering::Relaxed) && !delete_attempted {
                delete_attempted = true;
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
        if job["kind"] == "send" && roots == ["*"] {
            let dir = Path::new(root);
            ensure!(
                dir.is_dir() && dir.parent().is_some(),
                "电脑上找不到该项目目录，请检查路径。"
            );
            project_path(root)?;
        }
        let tid = field(job, "thread")?;
        let scoped = roots != ["*"];
        if scoped {
            ensure!(project_path(root)? == root, "授权目录已变化，请重新确认");
            ensure!(
                matches!(field(job, "kind")?, "send" | "read" | "history"),
                "不支持的任务"
            );
            ensure!(!tid.is_empty() || job["kind"] == "send", "读取需要指定会话");
            ensure!(
                (job["project"].is_null() || job["project"] == "") && job["delegated"] != true,
                "单目录不接受其他项目"
            );
        }
        let chosen = job["model"].as_str().filter(|x| !x.is_empty());
        let effort = job["effort"].as_str().filter(|v| !v.is_empty());
        let speed = job["speed"].as_str().filter(|v| !v.is_empty());
        let customized = chosen.is_some() || effort.is_some() || speed.is_some();
        let mut opts = json!({"cwd":root,"sandbox":if readonly{"read-only"}else{"workspace-write"},"approvalPolicy":"on-request","historyMode":"paginated"});
        if scoped {
            opts["runtimeWorkspaceRoots"] = json!([root]);
        } else if let Some(pid) = job["project"].as_str().filter(|s| !s.is_empty()) {
            opts["projectId"] = json!(pid);
        }
        let mut method = "thread/start";
        if !tid.is_empty() {
            let read = job["kind"] != "send";
            {
                // Check the active index before requesting any thread by ID.
                let mut query = index_query(&[root.to_owned()], &V::Null);
                query["includedThreadIds"] = json!([tid]);
                let page = self.call("thread/list", query)?;
                ensure!(
                    page["data"].as_array().is_some_and(|rows| rows
                        .iter()
                        .any(|t| listed(t) && t["id"] == tid && matches_root(&t["cwd"], root))),
                    "原会话未在授权项目中，未发送"
                );
            }
            let check = self.call("thread/read", json!({"threadId":tid,"includeTurns":false}))?;
            let t = &check["thread"];
            ensure!(
                t["id"] == tid
                    && if scoped {
                        listed(t) && matches_root(&t["cwd"], root)
                    } else {
                        listed(t) && same(&t["cwd"], root)
                    },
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
                    !scoped && !readonly,
                    "桌面正在使用原会话，无法确认权限，未发送。"
                );
                ensure!(
                    !customized,
                    "桌面正在使用原会话，无法覆盖模型、思考或速度。本条未发送，请使用桌面设置再发。"
                );
                return self.enqueue(tid, job, stop, progress);
            }
            // A scoped resume must reapply local permissions, never inherit a broader session.
            if scoped {
                opts.as_object_mut().unwrap().remove("historyMode");
                opts["threadId"] = json!(tid);
                opts["excludeTurns"] = json!(true);
            } else {
                opts = json!({"threadId":tid,"excludeTurns":true});
            }
            if !scoped && readonly {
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
            ensure!(!scoped && !readonly, "原会话被占用，无法确认权限，未发送。");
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
        if readonly {
            ensure!(
                opened["sandbox"]["type"] == "readOnly",
                "Codex 未确认项目范围或权限，未发送。"
            );
        }
        if scoped {
            let sandbox = &opened["sandbox"];
            ensure!(
                matches_root(&opened["cwd"], root)
                    && matches_root(&opened["thread"]["cwd"], root)
                    && extra_roots_ok(&opened["runtimeWorkspaceRoots"], root)
                    && sandbox["type"]
                        == if readonly {
                            "readOnly"
                        } else {
                            "workspaceWrite"
                        }
                    && extra_roots_ok(&sandbox["writableRoots"], root),
                "Codex 未确认项目范围或权限，未发送。"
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
        if scoped {
            options["runtimeWorkspaceRoots"] = json!([root]);
        }
        if scoped || readonly {
            options["sandboxPolicy"] = if readonly {
                json!({"type":"readOnly","networkAccess":false})
            } else {
                json!({"type":"workspaceWrite","writableRoots":[root],"networkAccess":false,
                    "excludeTmpdirEnvVar":true,"excludeSlashTmp":true})
            };
        }
        let started = self.call("turn/start", options)?;
        let turn = field(&started["turn"], "id")?;
        progress["turn"] = json!(turn);
        *live.lock().unwrap() = json!({"job":job["id"],"thread":id,"root":root,"turn":turn});
        let submitted = Instant::now();
        let mut interrupt: Option<(u64, Instant)> = None;
        let mut last = None;
        let mut steering: Option<(u64, V)> = None;
        let mut counted = None;
        progress["actualModel"] = opened["model"].clone();
        loop {
            ensure!(
                submitted.elapsed() < Duration::from_secs(3500),
                "尚未确认完成，请到原会话核对，勿重发。"
            );
            if let Some((_, at)) = interrupt {
                ensure!(
                    at.elapsed() < Duration::from_secs(90),
                    "未确认停止，请到本机核对原会话。"
                );
            }
            if steering.is_none() && !stop.load(Ordering::Relaxed) {
                let msg = live.lock().unwrap()["pending"].take();
                if let Some(text) = msg["prompt"].as_str() {
                    self.seq += 1;
                    self.send(json!({"id":self.seq,"method":"turn/steer","params":{"threadId":id,"expectedTurnId":turn,"clientUserMessageId":msg["id"],"input":[{"type":"text","text":text}]}}))?;
                    steering = Some((self.seq, msg["id"].clone()));
                }
            }
            if stop.load(Ordering::Relaxed)
                && interrupt.is_none()
                && submitted.elapsed() >= Duration::from_millis(450)
            {
                self.seq += 1;
                interrupt = Some((self.seq, Instant::now()));
                self.send(json!({"id":self.seq,"method":"turn/interrupt","params":{"threadId":id,"turnId":turn}}))?;
            }
            let e = self.recv(Duration::from_millis(300))?;
            if interrupt.is_some_and(|(seq, _)| e["id"] == seq) {
                ensure!(e["error"].is_null(), "未能停止，请到本机核对原会话。");
                continue;
            }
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
            if e["method"] == "thread/tokenUsage/updated" && p["turnId"] == turn {
                let report = &p["tokenUsage"];
                if let Some(total) = report["total"]["totalTokens"].as_u64() {
                    if counted != Some(total) && report["last"].is_object() {
                        counted = Some(total);
                        for name in ["inputTokens", "cachedInputTokens", "outputTokens"] {
                            let before = progress["usage"][name].as_u64().unwrap_or(0);
                            let extra = report["last"][name].as_u64().unwrap_or(0);
                            progress["usage"][name] = json!(before.saturating_add(extra));
                        }
                    }
                }
            }
            if e["method"] == "item/completed" && p["turnId"] == turn && final_message(&p["item"]) {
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
fn final_message(item: &V) -> bool {
    item["type"] == "agentMessage"
        && item["phase"] != "commentary"
        && item["text"]
            .as_str()
            .is_some_and(|text| !text.trim().is_empty())
}
fn answer(t: &V) -> Option<String> {
    t["items"]
        .as_array()?
        .iter()
        .rev()
        .find(|x| final_message(x))?["text"]
        .as_str()
        .map(String::from)
}

fn project_path(name: &str) -> Result<String> {
    let path = Path::new(name);
    if path.is_absolute() {
        use std::os::windows::fs::MetadataExt;
        for part in path.ancestors().collect::<Vec<_>>().into_iter().rev() {
            ensure!(
                part.symlink_metadata()?.file_attributes() & 0x400 == 0,
                "请选择项目实际路径，不经过目录链接"
            );
        }
    }
    let dir = path.canonicalize()?;
    ensure!(dir.is_dir() && dir.parent().is_some(), "请选择有效项目目录");
    let path = dir
        .to_str()
        .context("无效项目路径")?
        .trim_start_matches(r"\\?\");
    ensure!(local_path(path), "请使用本机目录");
    Ok(path.to_owned())
}
fn parse_scope(args: &[String]) -> Result<(Vec<String>, bool)> {
    let explicit = args.first().is_some_and(|s| s == "--project");
    let mut roots = vec![];
    let mut readonly = None;
    for arg in &args[usize::from(explicit)..] {
        match arg.as_str() {
            "--read-only" | "--writable" => {
                ensure!(readonly.is_none(), "只能指定一种权限");
                readonly = Some(arg == "--read-only")
            }
            "--all-projects" if !explicit && roots.is_empty() => roots.push("*".to_owned()),
            path => {
                ensure!(!path.starts_with("--"), "未知参数");
                if explicit {
                    ensure!(
                        local_path(path) && roots.is_empty(),
                        "请指定一个本机项目绝对路径"
                    )
                }
                let root = project_path(path)?;
                if !roots.contains(&root) {
                    roots.push(root)
                }
            }
        }
    }
    ensure!(
        !roots.is_empty() && roots.len() <= 32 && (roots[0] != "*" || roots.len() == 1),
        "需要 1 到 32 个项目"
    );
    Ok((roots, readonly.unwrap_or(explicit)))
}
fn matches_root(value: &V, root: &str) -> bool {
    value
        .as_str()
        .is_some_and(|p| p.trim_start_matches(r"\\?\").replace('/', r"\") == root)
}
fn extra_roots_ok(paths: &V, root: &str) -> bool {
    paths.is_null()
        || paths
            .as_array()
            .is_some_and(|paths| paths.iter().all(|p| matches_root(p, root)))
}
fn listed(t: &V) -> bool {
    t["attachedToThreadId"].is_null() && t["ephemeral"] != true && t["archived"] != true
}
fn index_query(roots: &[String], cursor: &V) -> V {
    let mut query = json!({"cursor":cursor,"limit":100,"archived":false,
       "sortKey":"recency_at","sortDirection":"desc","useStateDbOnly":true,
       "sourceKinds":["vscode","cli","appServer"],"includeAttachedThreads":false});
    if roots != ["*"] {
        query["cwd"] = if roots.len() == 1 {
            json!(roots[0])
        } else {
            json!(roots)
        };
    }
    query["currentAccountOnly"] = json!(true);
    query
}
fn registration(roots: &[String], readonly: bool) -> V {
    json!({"roots":roots,"readOnly":readonly,"team":roots==["*"],"memoryVersion":1})
}
// A queued job is only an offer. Re-poll with its ID until the server owns
// the transition to working. On restart, no unconfirmed turn is replayed.
fn accepted_job(pending: &mut Option<V>, reply: &V) -> Result<Option<V>> {
    if let Some(job) = pending.as_ref() {
        // The server may settle a withdrawn model assignment before acceptance.
        if reply["ack"] == job["id"] || reply["held"] == job["id"] || reply["syncing"] == job["id"]
        {
            *pending = None;
            return Ok(None);
        }
        if reply["busy"] == job["id"] || reply["stop"] == job["id"] {
            return Ok(pending.take());
        }
        ensure!(
            reply.get("job") == Some(job),
            "接单状态未确认，请核对原任务"
        );
    } else if let Some(job) = reply.get("job") {
        ensure!(!field(job, "id")?.is_empty(), "任务编号无效");
        *pending = Some(job.clone());
    }
    Ok(None)
}
// The index has its own App Server. Never wait on model/project/thread RPCs
// in the device heartbeat loop, and publish only complete snapshots.
fn index_worker(
    home: String,
    roots: Vec<String>,
    initial: Codex,
) -> (mpsc::Sender<()>, mpsc::Receiver<Result<V>>) {
    let (request, requests) = mpsc::channel();
    let (send, receive) = mpsc::channel();
    thread::spawn(move || {
        let mut client = Some(initial);
        for () in requests {
            let result = (|| -> Result<V> {
                if client.is_none() {
                    client = Some(Codex::new(&home)?)
                }
                let c = client.as_mut().unwrap();
                let models = c.models()?;
                let mut groups = if roots == ["*"] {
                    c.projects()?
                } else {
                    Vec::new()
                };
                let mut items = c.catalog(&roots, &groups)?;
                if roots == ["*"] {
                    sidebar::Layout::read().apply(&mut groups, &mut items);
                }
                Ok(json!({"threads":items,"groups":groups,"models":models}))
            })();
            if result.is_err() {
                client = None
            }
            if send.send(result).is_err() {
                break;
            }
        }
    });
    (request, receive)
}

fn main() -> Result<()> {
    let args = env::args().skip(1).collect::<Vec<_>>();
    let exe = env::current_exe()?;
    let dir = exe.parent().unwrap().to_path_buf();
    let file = dir.join("device.bin");
    if args == ["--memory-token"] {
        return memory::print_token(&dir, &file);
    }
    let receipt = dir.join("result.bin");
    let lock = fs::OpenOptions::new()
        .create(true)
        .write(true)
        .truncate(false)
        .open(dir.join("desktop.lock"))?;
    lock.try_lock().context("本机连接已经启动")?;
    let mut join = false;
    let moving = args.first().is_some_and(|a| a == "--reconnect");
    if moving {
        ensure!(
            args.len() == 2,
            "请使用 --reconnect https://新地址，不添加项目或权限参数"
        );
    } else if !args.is_empty() {
        ensure!(
            args[0] == "--connect",
            "请使用 --connect、--reconnect 或无参数恢复原连接"
        );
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
        let (roots, readonly) = parse_scope(&args[2..])?;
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
    let mut config = load(&file).context("请在原连接器目录运行，首次接入请使用工作台指引")?;
    let roots: Vec<String> = serde_json::from_value(config["roots"].clone())?;
    let readonly = config["readonly"].as_bool().context("缺少本机权限")?;
    let team = roots == ["*"];
    if !team {
        ensure!(!roots.is_empty(), "缺少项目");
        for root in &roots {
            ensure!(project_path(root)? == *root, "授权目录已变化")
        }
    }
    if moving {
        reconnect::verify_and_move(&mut config, &args[1], post_to)?;
        save(&file, &config)?;
    }
    let url = field(&config, "server")?;
    let key = field(&config, "key")?;
    let fingerprint = memory::fingerprint(key)?;
    let machine = env::var("COMPUTERNAME").unwrap_or("Windows".into());
    let working_dir = if roots == ["*"] {
        dir.to_string_lossy().into_owned()
    } else {
        roots[0].clone()
    };
    println!("正在启动本地 Codex / Starting Codex...");
    let codex = Codex::new(&working_dir)?;
    let (request, index) = index_worker(working_dir.clone(), roots.clone(), codex);
    println!("正在连接 / Connecting to {url}");
    let live = Arc::new(std::sync::Mutex::new(json!({})));
    let mut catalog: Option<V> = None;
    let mut stale = true;
    let mut fetching: Option<Instant> = None;
    let mut updated = Instant::now();
    type Task = (String, Arc<AtomicBool>, thread::JoinHandle<V>);
    let mut current: Option<Task> = None;
    let mut pending: Option<V> = None;
    let mut outcome = if receipt.exists() {
        Some(load(&receipt)?)
    } else {
        None
    };
    let mut connected = false;
    let mut notified = String::new();
    let mut last_error = String::new();
    let capture = (roots == ["*"] && !readonly).then(|| transcripts::Capture::start(url, key));
    let history = (roots == ["*"]).then(|| transcripts::History::start(url, key, &dir));
    let mut memory = memory::Memory::start(&exe, &config);
    let mut refresh = true;
    loop {
        if current.as_ref().is_some_and(|c| c.2.is_finished()) {
            let (_, _, worker) = current.take().unwrap();
            let result = worker.join().map_err(|_| anyhow::anyhow!("本地执行中断"))?;
            save(&receipt, &result)?;
            outcome = Some(result);
        }
        let idle = current.is_none() && pending.is_none() && outcome.is_none();
        if let Some(start) = fetching {
            match index.try_recv() {
                Ok(reply) => {
                    fetching = None;
                    updated = Instant::now();
                    if idle && !refresh {
                        stale = reply.is_err();
                        if stale {
                            eprintln!("暂时未能同步本机目录，将自动重试。");
                        }
                        catalog = reply.ok();
                    }
                }
                Err(mpsc::TryRecvError::Empty) => {
                    if start.elapsed() > Duration::from_secs(30) {
                        stale = true
                    }
                }
                Err(mpsc::TryRecvError::Disconnected) => {
                    bail!("目录读取进程已退出，请重启连接器。")
                }
            }
        }
        if connected
            && idle
            && fetching.is_none()
            && catalog.is_none()
            && (refresh || updated.elapsed() > Duration::from_secs(12))
        {
            request.send(())?;
            fetching = Some(Instant::now());
            refresh = false;
        }
        let mut pulse = live.lock().unwrap().clone();
        pulse["pending"] = V::Null;
        let accepted = current
            .as_ref()
            .map(|c| c.0.as_str())
            .or_else(|| pending.as_ref()?.get("id")?.as_str());
        let mut body = registration(&roots, readonly);
        body["memoryStatus"] = json!(memory.status());
        body["memoryFingerprint"] = json!(fingerprint);
        body["historyDone"] = json!(history.as_ref().is_some_and(|h| h.done()));
        body["transcripts"] = capture.as_ref().map(|c| c.report()).unwrap_or(V::Null);
        if let Some(worker) = &history
            && let Some(report) = worker.report()
        {
            body["transcripts"] = report;
        }
        body["live"] = pulse;
        if let Some(snapshot) = catalog.as_ref() {
            for name in ["threads", "groups", "models"] {
                body[name] = snapshot[name].clone();
            }
        }
        body["catalogStale"] = json!(stale);
        body["join"] = json!(join);
        body["machine"] = json!(machine);
        body["result"] = json!(outcome);
        body["accepted"] = json!(accepted);
        fit_poll(&mut body)?;
        if !stale && body["catalogStale"] == true {
            stale = true;
            catalog = None;
            eprintln!("目录过大，暂未同步。请缩小接入范围。");
        }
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
                if let Some(worker) = &capture {
                    worker.set(false)
                }
                if let Some(worker) = &history {
                    worker.pause()
                }
                connected = false;
                notified.clear();
                thread::sleep(Duration::from_secs(3));
                continue;
            }
        };
        let bound = r["waiting"] != true && r["unbound"] != true;
        let use_memory = bound && r["memory"] == true;
        let import = bound && r["historyImport"] == true;
        memory.set(use_memory);
        if let Some(worker) = &capture {
            worker.set(bound && !use_memory && !import && r["capture"] == true);
        }
        if let Some(worker) = &history {
            worker.set(import);
        }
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
            memory.finish();
            println!("已断开。");
            break;
        }
        if !connected {
            println!("Codex 已连接");
            connected = true
        }
        join = false;
        catalog = None;
        if let Some(result) = outcome.as_ref()
            && (r["ack"] == result["id"] || r["held"] == result["id"])
        {
            if r["held"] == result["id"] || body["result"]["oversize"] == true {
                let tag = getrandom::u64().map_err(|_| anyhow::anyhow!("无法生成留存编号"))?;
                let name = format!("result-{tag:016x}.bin");
                fs::rename(&receipt, dir.join(&name))?;
                eprintln!(
                    "原任务 {} 回执未确认，已加密保留 {name}。请核对原会话，勿重发。",
                    field(result, "id")?
                );
            } else {
                fs::remove_file(&receipt)?;
            }
            *live.lock().unwrap() = json!({});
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
        } else if outcome.is_none()
            && let Some(job) = accepted_job(&mut pending, &r)?
        {
            if r["stop"] == job["id"] {
                let stopped = json!({"id":job["id"],"state":"stopped","text":"发送前已取消"});
                save(&receipt, &stopped)?;
                outcome = Some(stopped);
                continue;
            }
            let id = field(&job, "id")?.to_owned();
            let flag = Arc::new(AtomicBool::new(false));
            let stop = flag.clone();
            let projects = roots.clone();
            let home = working_dir.clone();
            *live.lock().unwrap() = json!({});
            let channel = live.clone();
            let base = url.to_owned();
            let delegated = job["delegated"] == true;
            let readonly = readonly || delegated;
            let worker = thread::spawn(move || {
                let mut result = json!({"id":job["id"],"state":"done","receiptVersion":2});
                let gateway = job["gateway"]
                    .as_str()
                    .filter(|_| team)
                    .map(|token| (base.as_str(), token));
                let action = Codex::worker(&home, gateway, delegated).and_then(|mut c| {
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
        thread::sleep(Duration::from_millis(
            if current.is_some() || pending.is_some() {
                600
            } else {
                1800
            },
        ));
    }
    Ok(())
}
