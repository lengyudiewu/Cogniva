//! Opt-in transport for the Codex log source of OpenViking ingest. The computer,
//! never a server-supplied filename, selects the two native history directories.
use super::*;
use std::{
    collections::{HashMap, HashSet},
    io::{self, Read},
    os::windows::fs::MetadataExt,
    sync::Mutex,
    time::SystemTime,
};

#[derive(Clone, Default)]
pub struct Capture {
    enabled: Arc<AtomicBool>,
    progress: Arc<Mutex<[usize; 4]>>,
}

impl Capture {
    pub fn report(&self) -> V {
        let [seen, pending, blocked, sent] = *self.progress.lock().unwrap();
        json!({"seen":seen,"pending":pending,"blocked":blocked,"sent":sent})
    }
    pub fn set(&self, enabled: bool) {
        self.enabled.store(enabled, Ordering::Release)
    }
    pub fn start(url: &str, key: &str) -> Self {
        let handle = Self::default();
        let state = handle.clone();
        let url = url.to_string();
        let key = key.to_string();
        thread::spawn(move || {
            let mut processed = HashMap::new();
            let mut rounds = 0;
            loop {
                thread::sleep(Duration::from_secs(2));
                if !state.active() {
                    rounds = 0;
                    continue;
                }
                if rounds > 0 {
                    rounds -= 1;
                    continue;
                }
                let Some(home) = memory::home() else { continue };
                state.sync(&home, &mut processed, |payload| {
                    ensure!(state.active(), "inactive");
                    let data = post_to(&url, &key, &payload, "archive")?;
                    data["offset"].as_u64().context("receipt")
                });
                rounds = 14;
            }
        });
        handle
    }
    fn active(&self) -> bool {
        self.enabled.load(Ordering::Acquire)
    }
    fn sync<F>(
        &self,
        home: &Path,
        processed: &mut HashMap<PathBuf, (u64, SystemTime)>,
        mut upload: F,
    ) where
        F: FnMut(V) -> Result<u64>,
    {
        let (mut files, _) = history_files(home);
        files.sort_unstable_by_key(|(_, _, (_, stamp))| std::cmp::Reverse(*stamp));
        let seen = files.len();
        files.retain(|(path, _, stamp)| processed.get(path) != Some(stamp));
        let mut counts = [seen, files.len(), 0, 0];
        *self.progress.lock().unwrap() = counts;
        for (path, id, stamp) in files {
            if !self.active() {
                break;
            }
            let result = transfer(&path, &id, &mut upload);
            match result {
                Ok(sent) => {
                    processed.insert(path, stamp);
                    counts[3] += sent as usize;
                }
                Err(_) => {
                    counts[2] += 1;
                }
            }
            counts[1] -= 1;
            *self.progress.lock().unwrap() = counts;
            thread::sleep(Duration::from_millis(100));
        }
    }
}

pub struct History {
    capture: Capture,
    done: Arc<AtomicBool>,
    reconsider: Arc<AtomicBool>,
}

impl History {
    pub fn start(url: &str, key: &str, directory: &Path) -> Self {
        let capture = Capture::default();
        let sync = capture.clone();
        let done = Arc::new(AtomicBool::new(false));
        let completed = done.clone();
        let reconsider = Arc::new(AtomicBool::new(false));
        let retry_blocked = reconsider.clone();
        let journal = directory.join("history.bin");
        let url = url.to_owned();
        let key = key.to_owned();
        thread::spawn(move || {
            let mut last_failure = None;
            let mut blocked = HashSet::new();
            let mut waiting_for_repair = false;
            loop {
                thread::sleep(Duration::from_secs(2));
                if !sync.active() || completed.load(Ordering::Acquire) {
                    last_failure = None;
                    continue;
                }
                if retry_blocked.swap(false, Ordering::AcqRel) {
                    blocked.clear();
                    waiting_for_repair = false;
                }
                if waiting_for_repair
                    || last_failure
                        .is_some_and(|at: Instant| at.elapsed() < Duration::from_secs(15))
                {
                    continue;
                }
                let result = memory::home()
                    .context("找不到 Codex 历史目录")
                    .and_then(|home| {
                        sync.import(&home, &journal, &key, &mut blocked, |body| {
                            ensure!(sync.active(), "历史导入已暂停");
                            post_to(&url, &key, &body, "archive")
                        })
                    });
                match result {
                    Ok(true) => completed.store(true, Ordering::Release),
                    Ok(false) => waiting_for_repair = true,
                    Err(_) => last_failure = Some(Instant::now()),
                }
            }
        });
        Self {
            capture,
            done,
            reconsider,
        }
    }

    pub fn set(&self, enabled: bool) {
        if !enabled {
            self.reconsider.store(true, Ordering::Release);
        }
        self.capture.set(enabled);
    }

    pub fn pause(&self) {
        self.capture.set(false);
    }

    pub fn done(&self) -> bool {
        self.done.load(Ordering::Acquire)
    }

    pub fn report(&self) -> Option<V> {
        (self.capture.active() || self.done()).then(|| self.capture.report())
    }
}

impl Capture {
    fn import(
        &self,
        home: &Path,
        journal: &Path,
        key: &str,
        blocked: &mut HashSet<usize>,
        mut upload: impl FnMut(V) -> Result<V>,
    ) -> Result<bool> {
        ensure!(self.active(), "历史导入已暂停");
        let identity = memory::fingerprint(key)?;
        let mut state = if journal.exists() {
            let previous = load(journal)?;
            ensure!(
                previous["identity"] == identity && previous["home"] == json!(home),
                "历史导入来源已变更"
            );
            previous
        } else {
            let (mut files, scanned) = history_files(home);
            scanned.context("暂时无法完整读取 Codex 历史")?;
            files.sort_unstable_by(|a, b| a.0.cmp(&b.0));
            let files: Vec<_> = files
                .into_iter()
                .map(|(path, id, (len, _))| json!({"file":path,"id":id,"bytes":len}))
                .collect();
            let next = json!({"identity":identity,"home":home,"files":files,"sent":0});
            save(journal, &next)?;
            next
        };
        let seen = state["files"].as_array().context("历史导入记录无效")?.len();
        // Journals written by the first connector build used one contiguous cursor.
        let next = state["next"].as_u64().unwrap_or(0) as usize;
        let mut sent = state["sent"].as_u64().context("历史导入回执无效")? as usize;
        ensure!(next <= seen, "历史导入进度无效");
        let todo: Vec<_> = (next..seen)
            .filter(|i| state["files"][*i]["done"] != true && !blocked.contains(i))
            .collect();
        let mut progress = [seen, todo.len(), blocked.len(), sent];
        *self.progress.lock().unwrap() = progress;
        for index in todo {
            ensure!(self.active(), "历史导入已暂停");
            let mut interrupted = false;
            let result = transfer_history(home, &state["files"][index], |data, generation| {
                let receipt = history_receipt(data, generation, &mut upload);
                interrupted = receipt.is_err();
                receipt?.context("该会话的历史内容不一致或无法导入")
            });
            match result {
                Ok(count) => {
                    sent += count as usize;
                    state["files"][index]["done"] = json!(true);
                    state["sent"] = json!(sent);
                    save(journal, &state)?;
                }
                Err(e) if interrupted => return Err(e),
                Err(_) => {
                    blocked.insert(index);
                }
            }
            progress[1] -= 1;
            progress[2] = blocked.len();
            progress[3] = sent;
            *self.progress.lock().unwrap() = progress;
        }
        Ok(blocked.is_empty())
    }
}

fn transfer_history(
    home: &Path,
    entry: &V,
    mut send: impl FnMut(V, &mut String) -> Result<u64>,
) -> Result<u64> {
    let path = Path::new(field(entry, "file")?);
    let mut parent = home.to_owned();
    for part in path.strip_prefix(home)?.components() {
        parent.push(part);
        ensure!(regular(&parent.symlink_metadata()?), "历史目录或文件已变化");
    }
    let bytes = entry["bytes"].as_u64().context("历史导入文件长度无效")?;
    let mut generation = String::new();
    transfer_inner(path, field(entry, "id")?, Some(bytes), |data| {
        send(data, &mut generation)
    })
}

fn history_receipt(
    mut data: V,
    generation: &mut String,
    upload: &mut impl FnMut(V) -> Result<V>,
) -> Result<Option<u64>> {
    let initial = data["items"].is_null();
    let verifying = data["items"].is_object();
    if initial {
        data["offset"] = json!(0);
        data["items"] = V::Null;
    } else {
        data["generation"] = json!(generation);
    }
    let receipt = upload(data)?;
    if receipt["blocked"] == true {
        return Ok(None);
    }
    if initial {
        *generation = field(&receipt, "generation")?.to_owned();
        ensure!(!generation.is_empty(), "历史导入未获授权");
    }
    receipt[if verifying { "verified" } else { "offset" }]
        .as_u64()
        .map(Some)
        .context("历史导入回执无效")
}

fn uuid(s: &str) -> bool {
    s.len() == 36
        && s.bytes().enumerate().all(|(i, b)| {
            if [8, 13, 18, 23].contains(&i) {
                b == b'-'
            } else {
                b.is_ascii_hexdigit()
            }
        })
}
fn regular(m: &fs::Metadata) -> bool {
    // Do not follow Windows junctions or links outside the user's history.
    m.file_attributes() & 0x400 == 0
}
type HistoryFile = (PathBuf, String, (u64, SystemTime));

fn history_files(home: &Path) -> (Vec<HistoryFile>, io::Result<()>) {
    let mut files = Vec::new();
    let mut scanned = fs::metadata(home).and_then(|m| {
        if m.is_dir() {
            Ok(())
        } else {
            Err(io::Error::new(
                io::ErrorKind::NotADirectory,
                "Codex 历史位置不是目录",
            ))
        }
    });
    if scanned.is_ok() {
        for name in ["sessions", "archived_sessions"] {
            scanned = scanned.and(discover(&home.join(name), 0, &mut files));
        }
    }
    (files, scanned)
}

fn discover(dir: &Path, depth: usize, out: &mut Vec<HistoryFile>) -> io::Result<()> {
    let meta = match dir.symlink_metadata() {
        // Codex need not have created either history directory yet.
        Err(e) if depth == 0 && e.kind() == io::ErrorKind::NotFound => return Ok(()),
        other => other?,
    };
    if !regular(&meta) || !meta.is_dir() {
        return Err(io::Error::new(
            io::ErrorKind::NotADirectory,
            "Codex 历史位置不是普通目录",
        ));
    }
    // Continuous capture can use the files it did find. A one-time snapshot
    // must retry the whole scan before it records which files are in scope.
    let mut scanned = Ok(());
    for item in fs::read_dir(dir)? {
        let item = match item {
            Ok(item) => item,
            Err(e) => {
                scanned = scanned.and(Err(e));
                continue;
            }
        };
        let file = item.path();
        let m = match file.symlink_metadata() {
            Ok(m) => m,
            Err(e) => {
                scanned = scanned.and(Err(e));
                continue;
            }
        };
        if !regular(&m) {
            continue;
        }
        let Some(name) = file.file_name().and_then(|x| x.to_str()) else {
            continue;
        };
        if depth < 3 && m.is_dir() && name.len() <= 4 && name.bytes().all(|b| b.is_ascii_digit()) {
            scanned = scanned.and(discover(&file, depth + 1, out));
            continue;
        }
        if !m.is_file() || !name.starts_with("rollout-") {
            continue;
        }
        let Some(stem) = name.strip_suffix(".jsonl") else {
            continue;
        };
        let Some(id) = stem.get(stem.len().saturating_sub(36)..) else {
            continue;
        };
        if uuid(id) {
            match m.modified() {
                Ok(updated) => out.push((file.clone(), id.to_owned(), (m.len(), updated))),
                Err(e) => scanned = scanned.and(Err(e)),
            }
        }
    }
    scanned
}

fn sensitive(text: &str) -> bool {
    let lower = text.to_ascii_lowercase();
    if lower.contains("private key-----")
        || lower.contains("bearer ")
        || lower.contains("github_pat_")
    {
        return true;
    }
    if lower
        .split(|c: char| !c.is_ascii_alphanumeric() && c != '_' && c != '-')
        .any(|word| {
            word.len() >= 19
                && [
                    "sk-", "ghp_", "gho_", "ghu_", "ghs_", "ghr_", "xoxb-", "xoxa-", "xoxp-",
                    "xoxr-", "xoxs-", "akia", "asia",
                ]
                .iter()
                .any(|p| word.starts_with(p))
        })
    {
        return true;
    }
    for k in [
        "api-key",
        "api_key",
        "apikey",
        "password",
        "passwd",
        "access_token",
        "refresh_token",
        "client_secret",
        "secret",
        "私钥",
        "密钥",
        "密码",
    ] {
        for (pos, _) in lower.match_indices(k) {
            if lower[pos + k.len()..]
                .trim_start_matches(['"', '\'', ' ', '\t'])
                .starts_with([':', '=', '：'])
            {
                return true;
            }
        }
    }
    false
}

fn visible(row: &V) -> Result<Option<V>> {
    let p = &row["payload"];
    if row["type"] != "response_item"
        || p["type"] != "message"
        || !(p["role"] == "user" || p["role"] == "assistant")
    {
        return Ok(None);
    }
    let msg = p["content"]
        .as_array()
        .into_iter()
        .flatten()
        .filter(|c| c["type"] == "output_text" || c["type"] == "input_text")
        .filter_map(|c| c["text"].as_str())
        .collect::<Vec<_>>()
        .join("\n");
    if msg.trim().is_empty()
        || [
            "<environment_context>",
            "<permissions instructions>",
            "<system_",
            "# AGENTS.md instructions",
            "<developer_instructions>",
        ]
        .iter()
        .any(|pre| msg.trim_start().starts_with(pre))
    {
        return Ok(None);
    }
    ensure!(
        !sensitive(&msg) && msg.len() < 210000,
        "Check message locally"
    );
    Ok(Some(
        json!({"timestamp":row["timestamp"],"text":msg,"role":p["role"]}),
    ))
}

fn transfer(path: &Path, id: &str, mut send: impl FnMut(V) -> Result<u64>) -> Result<u64> {
    transfer_inner(path, id, None, &mut send)
}

fn transfer_inner(
    path: &Path,
    id: &str,
    limit: Option<u64>,
    mut send: impl FnMut(V) -> Result<u64>,
) -> Result<u64> {
    let file = fs::File::open(path)?;
    let info = file.metadata()?;
    ensure!(regular(&info) && info.is_file(), "Invalid file");
    ensure!(
        limit.is_none_or(|end| info.len() >= end),
        "History file was shortened"
    );
    let mut reader = BufReader::new(file.take(limit.unwrap_or(u64::MAX)));
    let mut line = Vec::new();
    let mut initial = None;
    let mut cursor = 0u64;
    let mut offset = 0u64;
    let mut remote = 0u64;
    let mut batch = Vec::new();
    let mut size = 0;
    let mut session = String::new();
    let flush = |session: &str,
                 remote: u64,
                 offset: &mut u64,
                 batch: &mut Vec<V>,
                 send: &mut dyn FnMut(V) -> Result<u64>|
     -> Result<()> {
        if batch.is_empty() {
            return Ok(());
        }
        let expected = *offset + batch.len() as u64;
        let items = if *offset < remote {
            json!({"verify":batch})
        } else {
            json!(batch)
        };
        let ack = send(json!({"id":session,"offset":*offset,"items":items}))?;
        ensure!(ack == expected, "Cursor changed");
        *offset = ack;
        batch.clear();
        Ok(())
    };
    loop {
        line.clear();
        let n = reader
            .by_ref()
            .take(16 * 1024 * 1024)
            .read_until(b'\n', &mut line)?;
        if n == 0 {
            break;
        }
        if line.last() != Some(&b'\n') && limit.is_some() && reader.fill_buf()?.is_empty() {
            // A writer may have been in the middle of the last JSON line at consent time.
            break;
        }
        ensure!(line.last() == Some(&b'\n'), "Unfinished record");
        if line.iter().all(u8::is_ascii_whitespace) {
            continue;
        }
        let row: V = serde_json::from_slice(&line)?;
        if initial.is_none() {
            ensure!(row["type"] == "session_meta", "Missing session");
            let sid = field(&row["payload"], "id")?;
            ensure!(uuid(sid), "Unknown session");
            session = if sid == id {
                id.to_string()
            } else {
                ensure!(
                    path.file_name().unwrap().to_string_lossy().contains(sid),
                    "Invalid session"
                );
                format!("{sid}_{id}")
            };
            let current = send(json!({"id":session}))?;
            if limit.is_some() {
                remote = current;
            } else {
                offset = current;
            }
            initial = Some(offset);
            continue;
        }
        if let Some(message) = visible(&row)? {
            cursor += 1;
            if cursor <= offset {
                continue;
            }
            let bytes = serde_json::to_vec(&message)?.len();
            if batch.len() == 80 || size + bytes > 245000 || (cursor > remote && offset < remote) {
                flush(&session, remote, &mut offset, &mut batch, &mut send)?;
                size = 0;
            }
            size += bytes;
            batch.push(message)
        }
    }
    ensure!(cursor >= offset, "Shorter than prior copy");
    flush(&session, remote, &mut offset, &mut batch, &mut send)?;
    Ok(offset.saturating_sub(initial.context("Missing header")?.max(remote)))
}

#[cfg(test)]
mod tests {
    use super::*;

    const ID: &str = "b8a791ca-bc9f-4145-8c68-407bd7f73fab";
    fn message(role: &str, text: &str) -> V {
        json!({"type":"response_item","payload":{"type":"message","role":role,
            "content":[{"type":"input_text","text":text}]}})
    }
    fn fixture() -> Result<PathBuf> {
        let mut bytes = [0u8; 8];
        getrandom::fill(&mut bytes).map_err(|_| anyhow::anyhow!("test directory"))?;
        let dir = env::temp_dir().join(format!("cv-transcripts-{}", u64::from_le_bytes(bytes)));
        fs::create_dir(&dir)?;
        let path = dir.join(format!("rollout-test-{ID}.jsonl"));
        let mut f = fs::File::create_new(&path)?;
        writeln!(f, "{}", json!({"type":"session_meta","payload":{"id":ID}}))?;
        for m in [
            message("user", "# AGENTS.md instructions for Test"),
            message("user", "CZ Archive 73"),
            message("assistant", "Visible answer"),
            message("developer", "must not leave"),
        ] {
            writeln!(f, "{m}")?;
        }
        Ok(path)
    }

    #[test]
    fn only_visible_text() {
        assert!(visible(&message("user", "password: mock-secret")).is_err());
        assert!(visible(&message("assistant", "Bearer mock-test")).is_err());
        assert!(
            visible(&message("user", "<environment_context>bad"))
                .unwrap()
                .is_none()
        );
        assert!(visible(&message("developer", "no")).unwrap().is_none());
        assert!(
            visible(&json!({"type":"event_msg","payload":{"role":"user"}}))
                .unwrap()
                .is_none()
        );
        assert!(
            visible(&message("user", "Is spring here?"))
                .unwrap()
                .is_some()
        );
    }
    #[test]
    fn resume_after_interrupted_batch() -> Result<()> {
        let path = fixture()?;
        let mut sent = vec![];
        let mut write = |data: V| -> Result<u64> {
            if let Some(batch) = data["items"].as_array() {
                assert_eq!(data["offset"], sent.len());
                sent.extend(batch.iter().cloned());
            }
            Ok(sent.len() as u64)
        };
        assert_eq!(transfer(&path, ID, &mut write)?, 2);
        assert_eq!(transfer(&path, ID, &mut write)?, 0);
        let mut file = fs::OpenOptions::new().append(true).open(&path)?;
        write!(file, "{}", message("user", "Third"))?;
        assert!(transfer(&path, ID, &mut write).is_err());
        writeln!(file)?;
        assert_eq!(transfer(&path, ID, &mut write)?, 1);
        assert_eq!(sent.len(), 3);
        assert_eq!(sent[2]["text"], "Third");
        drop(file);
        fs::remove_file(&path)?;
        fs::remove_dir(path.parent().unwrap())?;
        Ok(())
    }

    #[test]
    fn history_retries_an_incomplete_scan_before_writing_the_snapshot() -> Result<()> {
        use std::os::windows::fs::OpenOptionsExt;

        let path = fixture()?;
        let home = path.parent().context("fixture home")?;
        let locked = home.join("sessions").join("2026");
        fs::create_dir_all(&locked)?;
        let archive = home.join("archived_sessions");
        fs::create_dir(&archive)?;
        let incoming = archive.join(path.file_name().context("fixture filename")?);
        fs::rename(&path, &incoming)?;
        let journal = home.join("history.bin");
        let capture = Capture::default();
        capture.set(true);
        let mut blocked = HashSet::new();
        let key = "ab".repeat(32);

        // An exclusive Windows directory handle denies enumeration until closed.
        const FILE_FLAG_BACKUP_SEMANTICS: u32 = 0x0200_0000;
        let hold = fs::OpenOptions::new()
            .read(true)
            .share_mode(0)
            .custom_flags(FILE_FLAG_BACKUP_SEMANTICS)
            .open(&locked)?;
        assert_eq!(fs::read_dir(&locked).unwrap_err().raw_os_error(), Some(32));
        let (files, scanned) = history_files(home);
        assert!(scanned.is_err());
        assert_eq!(
            files.len(),
            1,
            "continuous capture keeps the readable archive"
        );
        assert!(
            capture
                .import(home, &journal, &key, &mut blocked, |_| {
                    panic!("incomplete scan must not send any history")
                })
                .is_err()
        );
        assert!(!journal.exists());
        drop(hold);

        let mut messages = Vec::new();
        assert!(
            capture.import(home, &journal, &key, &mut blocked, |payload| {
                assert_eq!(payload["id"], ID);
                if payload["items"].is_null() {
                    return Ok(json!({"offset":0,"generation":"fake-generation"}));
                }
                messages.extend_from_slice(payload["items"].as_array().context("messages")?);
                Ok(json!({"offset":messages.len()}))
            })?
        );
        assert_eq!(messages.len(), 2);
        assert_eq!(messages[1]["text"], "Visible answer");
        fs::remove_file(journal)?;
        fs::remove_file(incoming)?;
        fs::remove_dir(archive)?;
        fs::remove_dir(locked)?;
        fs::remove_dir(home.join("sessions"))?;
        fs::remove_dir(home)?;
        Ok(())
    }

    #[test]
    fn history_finishes_with_an_empty_directory() -> Result<()> {
        let path = fixture()?;
        let home = path.parent().context("fixture home")?;
        fs::remove_file(path.as_path())?;
        let sessions = home.join("sessions");
        fs::create_dir(&sessions)?;
        let journal = home.join("history.bin");
        let capture = Capture::default();
        capture.set(true);
        let key = "ab".repeat(32);
        let mut blocked = HashSet::new();
        assert!(
            capture.import(home, &journal, &key, &mut blocked, |_| panic!(
                "no histories"
            ))?
        );
        assert_eq!(load(&journal)?["files"], json!([]));
        fs::remove_file(journal)?;
        fs::remove_dir(sessions)?;
        fs::remove_dir(home)?;
        Ok(())
    }

    #[test]
    fn history_keeps_original_range_and_verifies_existing_prefix() -> Result<()> {
        let path = fixture()?;
        let home = path.parent().context("fixture home")?;
        let sessions = home.join("sessions");
        fs::create_dir(&sessions)?;
        let incoming = sessions.join(path.file_name().context("fixture filename")?);
        fs::rename(&path, &incoming)?;
        let journal = home.join("history.bin");
        let capture = Capture::default();
        capture.set(true);
        let key = "ab".repeat(32);
        let mut imported = Vec::new();
        let mut blocked = HashSet::new();
        let mut replies = Vec::new();
        for retry in [false, true] {
            let result = capture.import(home, &journal, &key, &mut blocked, |payload| {
                assert_eq!(payload["id"], ID);
                if payload["items"].is_null() {
                    assert_eq!(payload["offset"], 0);
                    return Ok(json!({"offset":1,"generation":"fake-generation"}));
                }
                assert_eq!(payload["generation"], "fake-generation");
                if let Some(items) = payload["items"]["verify"].as_array() {
                    assert_eq!(payload["offset"], 0);
                    assert_eq!(items.len(), 1);
                    assert_eq!(items[0]["text"], "CZ Archive 73");
                    return Ok(json!({"offset":1,"verified":1}));
                }
                assert_eq!(payload["offset"], 1);
                if !retry {
                    bail!("synthetic network failure");
                }
                imported.extend(
                    payload["items"]
                        .as_array()
                        .context("expected batch")?
                        .iter()
                        .cloned(),
                );
                Ok(json!({"offset":2}))
            });
            replies.push(result.unwrap_or(false));
            if !retry {
                let mut file = fs::OpenOptions::new().append(true).open(&incoming)?;
                writeln!(
                    file,
                    "{}",
                    message("user", "Written after the authorized snapshot")
                )?;
            }
        }
        assert_eq!(replies, [false, true]);
        assert_eq!(imported.len(), 1);
        assert_eq!(imported[0]["text"], "Visible answer");
        assert!(capture.import(home, &journal, &key, &mut blocked, |_| {
            panic!("completed import repeated")
        })?);
        fs::remove_file(journal)?;
        fs::remove_file(incoming)?;
        fs::remove_dir(sessions)?;
        fs::remove_dir(home)?;
        Ok(())
    }
    #[test]
    fn history_leaves_bad_files_blocked_and_imports_the_rest() -> Result<()> {
        const SENSITIVE: &str = "b0000000-0000-4000-8000-000000000001";
        const INVALID: &str = "b0000000-0000-4000-8000-000000000002";
        const CONFLICT: &str = "b0000000-0000-4000-8000-000000000003";
        let path = fixture()?;
        let home = path.parent().context("fixture home")?;
        let sessions = home.join("sessions");
        fs::create_dir(&sessions)?;
        let good = sessions.join(format!("rollout-c-{ID}.jsonl"));
        fs::rename(path.as_path(), &good)?;
        let sensitive = sessions.join(format!("rollout-a-{SENSITIVE}.jsonl"));
        let invalid = sessions.join(format!("rollout-b-{INVALID}.jsonl"));
        let conflict = sessions.join(format!("rollout-bb-{CONFLICT}.jsonl"));
        for (file, id, row) in [
            (
                &conflict,
                CONFLICT,
                message("user", "local text").to_string(),
            ),
            (
                &sensitive,
                SENSITIVE,
                message("user", "password: fake").to_string(),
            ),
            (&invalid, INVALID, "{broken json}".to_owned()),
        ] {
            let mut fixture = fs::File::create_new(file)?;
            writeln!(
                fixture,
                "{}",
                json!({"type":"session_meta","payload":{"id":id}})
            )?;
            writeln!(fixture, "{row}")?;
        }
        let journal = home.join("history.bin");
        let capture = Capture::default();
        capture.set(true);
        let mut blocked = HashSet::new();
        let key = "ab".repeat(32);
        assert!(
            capture
                .import(home, &journal, &key, &mut blocked, |payload| {
                    if payload["id"] == CONFLICT {
                        if payload["items"].is_null() {
                            return Ok(json!({"offset":1,"generation":"fake-generation"}));
                        }
                        assert!(payload["items"]["verify"].is_array());
                        return Ok(json!({"blocked":true}));
                    }
                    assert!(payload["items"].is_null());
                    if payload["id"] == ID {
                        bail!("synthetic network interruption");
                    }
                    Ok(json!({"offset":0,"generation":"fake-generation"}))
                })
                .is_err()
        );
        assert_eq!(
            capture.report(),
            json!({"seen":4,"pending":1,"blocked":3,"sent":0})
        );
        assert!(
            !capture.import(home, &journal, &key, &mut blocked, |payload| {
                assert_eq!(payload["id"], ID);
                if payload["items"].is_null() {
                    return Ok(json!({"offset":0,"generation":"fake-generation"}));
                }
                assert_eq!(
                    payload["items"].as_array().context("expected batch")?.len(),
                    2
                );
                Ok(json!({"offset":2}))
            })?
        );
        assert_eq!(
            capture.report(),
            json!({"seen":4,"pending":0,"blocked":3,"sent":2})
        );
        assert!(
            !capture.import(home, &journal, &key, &mut blocked, |_| panic!(
                "settled files repeated"
            ))?
        );
        for file in [journal, good, sensitive, invalid, conflict] {
            fs::remove_file(file)?;
        }
        fs::remove_dir(sessions)?;
        fs::remove_dir(home)?;
        Ok(())
    }
    #[test]
    #[ignore = "Needs the standalone native Docker lab; only loopback and generated test identity"]
    fn isolated_transport() -> Result<()> {
        let url = env::var("COGNIVA_DISPOSABLE_SITE")?;
        let port = url
            .strip_prefix("http://127.0.0.1:")
            .context("Local lab required")?
            .parse::<u16>()?;
        ensure!(port > 1024, "Loopback test server only");
        let mut key = String::new();
        std::io::stdin().read_line(&mut key)?;
        let key = key.trim();
        ensure!(
            key.len() == 64 && key.bytes().all(|b| b.is_ascii_hexdigit()),
            "Test identity"
        );
        let mut send = |data: V| {
            post_to(&url, key, &data, "archive")?["offset"]
                .as_u64()
                .context("receipt")
        };
        let path = fixture()?;
        let initial = send(json!({"id":ID}))?;
        ensure!(initial == 0, "Fresh fixture needed");
        assert_eq!(transfer(&path, ID, &mut send)?, 2);
        assert_eq!(transfer(&path, ID, &mut send)?, 0);
        let mut f = fs::OpenOptions::new().append(true).open(&path)?;
        writeln!(f, "{}", message("user", "Additional message 74"))?;
        drop(f);
        assert_eq!(transfer(&path, ID, &mut send)?, 1);
        fs::remove_file(&path)?;
        fs::remove_dir(path.parent().unwrap())?;
        Ok(())
    }
}
