//! Opt-in transport for the Codex log source of OpenViking ingest. The computer,
//! never a server-supplied filename, selects the two native history directories.
use super::*;
use std::{
    collections::HashMap, io::Read, os::windows::fs::MetadataExt, sync::Mutex, time::SystemTime,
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
                let dirs = env::var_os("CODEX_HOME").map(PathBuf::from).or_else(|| {
                    env::var_os("USERPROFILE").map(|p| PathBuf::from(p).join(".codex"))
                });
                let Some(home) = dirs else { continue };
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
        let mut files = Vec::new();
        for name in ["sessions", "archived_sessions"] {
            discover(&home.join(name), 0, &mut files);
        }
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
fn discover(dir: &Path, depth: usize, out: &mut Vec<(PathBuf, String, (u64, SystemTime))>) {
    if !dir
        .symlink_metadata()
        .is_ok_and(|m| regular(&m) && m.is_dir())
    {
        return;
    }
    let Ok(items) = fs::read_dir(dir) else { return };
    for item in items.flatten() {
        let file = item.path();
        let Ok(m) = item.metadata() else { continue };
        if !regular(&m) {
            continue;
        }
        let Some(name) = file.file_name().and_then(|x| x.to_str()) else {
            continue;
        };
        if depth < 3 && m.is_dir() && name.len() <= 4 && name.bytes().all(|b| b.is_ascii_digit()) {
            discover(&file, depth + 1, out);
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
        if uuid(id)
            && let Ok(updated) = m.modified()
        {
            out.push((file.clone(), id.to_owned(), (m.len(), updated)));
        }
    }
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
    let file = fs::File::open(path)?;
    let info = file.metadata()?;
    ensure!(regular(&info) && info.is_file(), "Invalid file");
    let mut reader = BufReader::new(file);
    let mut line = Vec::new();
    let mut initial = None;
    let mut cursor = 0u64;
    let mut offset = 0u64;
    let mut batch = Vec::new();
    let mut size = 0;
    let mut session = String::new();
    let flush = |session: &str,
                 offset: &mut u64,
                 batch: &mut Vec<V>,
                 send: &mut dyn FnMut(V) -> Result<u64>|
     -> Result<()> {
        if batch.is_empty() {
            return Ok(());
        }
        let expected = *offset + batch.len() as u64;
        let ack = send(json!({"id":session,"offset":*offset,"items":batch}))?;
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
            offset = send(json!({"id":session}))?;
            initial = Some(offset);
            continue;
        }
        if let Some(message) = visible(&row)? {
            cursor += 1;
            if cursor <= offset {
                continue;
            }
            let bytes = serde_json::to_vec(&message)?.len();
            if batch.len() == 80 || size + bytes > 245000 {
                flush(&session, &mut offset, &mut batch, &mut send)?;
                size = 0;
            }
            size += bytes;
            batch.push(message)
        }
    }
    ensure!(cursor >= offset, "Shorter than prior copy");
    flush(&session, &mut offset, &mut batch, &mut send)?;
    Ok(offset - initial.context("Missing header")?)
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
