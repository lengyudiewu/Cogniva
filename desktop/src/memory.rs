use super::*;
use std::{os::windows::fs::MetadataExt, sync::Mutex};

const MARKET: &str = "cogniva";
const PLUGIN: &str = "openviking-memory@cogniva";
// The CLI treats dotted path segments as literal keys, including any quotes.
pub(super) const DISABLE_OVERRIDE: &str = "plugins.openviking-memory@cogniva.enabled=false";
const MANIFEST: &str = ".agents/plugins/marketplace.json";
const PLUGIN_MANIFEST: &str = "plugin/.codex-plugin/plugin.json";
const BUNDLE: &str = include_str!("../openviking.json");
const CONFIG: &str = "memory.json";
const ROOT: &str = "cogniva-memory";
const EVENTS: [&str; 5] = [
    "sessionStart",
    "userPromptSubmit",
    "stop",
    "sessionEnd",
    "preCompact",
];

pub fn home() -> Option<PathBuf> {
    env::var_os("CODEX_HOME")
        .map(PathBuf::from)
        .or_else(|| env::var_os("USERPROFILE").map(|p| PathBuf::from(p).join(".codex")))
        .filter(|p| p.is_absolute())
}

fn token(key: &str) -> Result<String> {
    ensure!(
        key.len() == 64 && key.bytes().all(|b| b.is_ascii_hexdigit()),
        "本机连接身份无效"
    );
    reconnect::digest(format!("cogniva-memory:{key}").as_bytes(), None)
}

pub fn fingerprint(key: &str) -> Result<String> {
    reconnect::digest(token(key)?.as_bytes(), None)
}

pub fn print_token(dir: &Path, device: &Path) -> Result<()> {
    let management = dir.join(ROOT);
    let path = target(&management, CONFIG)?;
    let settings: V = serde_json::from_slice(&fs::read(path)?)?;
    let identity = load(device)?;
    ensure!(
        settings["enabled"] == true && settings["server"] == identity["server"],
        "知衍记忆未启用"
    );
    println!("{}", token(field(&identity, "key")?)?);
    Ok(())
}

pub struct Memory {
    desired: Option<bool>,
    request: mpsc::Sender<bool>,
    status: Arc<Mutex<&'static str>>,
    worker: Option<thread::JoinHandle<()>>,
}

impl Memory {
    pub fn start(exe: &Path, config: &V) -> Self {
        let (request, requests) = mpsc::channel();
        let state = Arc::new(Mutex::new("off"));
        let status = state.clone();
        let exe = exe.to_owned();
        let config = config.clone();
        let worker = thread::spawn(move || {
            let dir = exe.parent().unwrap().join(ROOT);
            let mut enabled = None;
            let mut installed = false;
            let mut interval = Duration::from_secs(15);
            loop {
                match requests.recv_timeout(interval) {
                    Ok(next) => enabled = Some(next),
                    Err(mpsc::RecvTimeoutError::Disconnected) => break,
                    Err(mpsc::RecvTimeoutError::Timeout) => (),
                }
                while let Ok(next) = requests.try_recv() {
                    enabled = Some(next);
                }
                let Some(desired) = enabled else { continue };
                let result = if desired {
                    (|| {
                        if !installed {
                            *status.lock().unwrap() = "setup";
                            install(&dir, &exe, &config)?;
                            installed = true;
                        }
                        hook_status(&dir)
                    })()
                } else {
                    installed = false;
                    disable(&dir, &exe, &config).map(|()| "off")
                };
                if result.as_ref().is_ok_and(|value| *value == "off") {
                    enabled = None;
                }
                let next = result.unwrap_or("error");
                interval = Duration::from_secs(if next == "ready" { 120 } else { 15 });
                *status.lock().unwrap() = next;
            }
        });
        Self {
            desired: None,
            request,
            status: state,
            worker: Some(worker),
        }
    }

    pub fn set(&mut self, enabled: bool) {
        if self.desired != Some(enabled) {
            self.desired = Some(enabled);
            let _ = self.request.send(enabled);
        }
    }

    pub fn status(&self) -> &'static str {
        *self.status.lock().unwrap()
    }

    pub fn finish(self) {
        // The unbound reply queues disable before dropping the sender.
        let Self {
            request, worker, ..
        } = self;
        drop(request);
        if let Some(worker) = worker {
            let _ = worker.join();
        }
    }
}

fn regular(path: &Path, directory: bool) -> Result<()> {
    match path.symlink_metadata() {
        Ok(info) => ensure!(
            info.file_attributes() & 0x400 == 0
                && if directory {
                    info.is_dir()
                } else {
                    info.is_file()
                },
            "知衍插件目录包含不受支持的链接或文件"
        ),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => (),
        Err(e) => return Err(e.into()),
    }
    Ok(())
}

fn target(root: &Path, name: &str) -> Result<PathBuf> {
    regular(root, true)?;
    let mut path = root.to_owned();
    let mut parts = name.split('/').peekable();
    while let Some(part) = parts.next() {
        ensure!(
            part.bytes()
                .all(|c| c.is_ascii_alphanumeric() || b"._-".contains(&c))
                && !part.is_empty()
                && !part.ends_with('.'),
            "知衍插件包路径无效"
        );
        let stem = part.split('.').next().unwrap().to_ascii_uppercase();
        ensure!(
            !["CON", "PRN", "AUX", "NUL"].contains(&stem.as_str())
                && !(stem.len() == 4
                    && (stem.starts_with("COM") || stem.starts_with("LPT"))
                    && stem.as_bytes()[3].is_ascii_digit()),
            "知衍插件包路径无效"
        );
        path.push(part);
        regular(&path, parts.peek().is_some())?;
    }
    Ok(path)
}

fn settings(root: &Path, exe: &Path, config: &V, enabled: bool) -> Result<()> {
    let path = target(root, CONFIG)?;
    let next = target(root, "memory.new")?;
    let state_base = format!(
        "{}\n{}",
        field(config, "server")?,
        fingerprint(field(config, "key")?)?
    );
    let state = root
        .join("state")
        .join(reconnect::digest(state_base.as_bytes(), None)?);
    regular(&root.join("state"), true)?;
    regular(&state, true)?;
    fs::write(
        &next,
        serde_json::to_vec(&json!({
            "server":config["server"], "roots":config["roots"], "connector":exe,
            "enabled":enabled, "state":state,
        }))?,
    )?;
    fs::rename(next, path)?;
    Ok(())
}

fn codex_cli(root: &Path, args: &[&str]) -> Result<V> {
    let exe = in_path("codex.exe").context("未找到 Codex")?;
    let output = Command::new(exe)
        .args(args)
        .current_dir(root)
        .creation_flags(HIDDEN)
        .stdin(Stdio::null())
        .stderr(Stdio::null())
        .output()?;
    ensure!(output.status.success(), "Codex 插件操作失败");
    Ok(serde_json::from_slice(&output.stdout)?)
}

fn managed_market(root: &Path) -> Result<bool> {
    let reply = codex_cli(root, &["plugin", "marketplace", "list", "--json"])?;
    let markets = reply["marketplaces"]
        .as_array()
        .context("Codex 插件市场列表无效")?;
    if let Some(market) = markets.iter().find(|m| m["name"] == MARKET) {
        let source = Path::new(field(market, "root")?);
        ensure!(
            source.canonicalize()? == root.canonicalize()?,
            "已存在其他知衍插件市场"
        );
        Ok(true)
    } else {
        Ok(false)
    }
}

fn stage_bundle(root: &Path, data: &V, team: bool) -> Result<()> {
    let files = data["files"].as_object().context("知衍插件包格式无效")?;
    ensure!(
        files.len() <= 180 && !field(data, "version")?.is_empty(),
        "知衍插件包无效"
    );
    let market: V = serde_json::from_str(field(&data["files"], MANIFEST)?)?;
    let entries = market["plugins"]
        .as_array()
        .context("知衍插件市场格式无效")?;
    ensure!(
        market["name"] == MARKET
            && entries.len() == 1
            && entries[0]["name"] == "openviking-memory"
            && entries[0]["source"] == json!({"source":"local", "path":"./plugin"}),
        "知衍插件市场格式无效"
    );
    let manifest: V = serde_json::from_str(field(&data["files"], PLUGIN_MANIFEST)?)?;
    ensure!(
        manifest["name"] == "openviking-memory"
            && manifest["hooks"] == "./hosts/codex/hooks.json"
            && manifest["mcpServers"] == "./hosts/codex/.mcp.json",
        "知衍插件清单无效"
    );
    let mut paths = std::collections::HashSet::new();
    let mut pending = Vec::new();
    let mut total = 0usize;
    for (name, text) in files {
        ensure!(
            name == MANIFEST || name.starts_with("plugin/"),
            "知衍插件包路径无效"
        );
        ensure!(
            paths.insert(name.to_ascii_lowercase()),
            "知衍插件包存在重复文件"
        );
        let text = text.as_str().context("知衍插件包包含非法文件")?;
        let text = if !team && name == "plugin/hosts/codex/.mcp.json" {
            r#"{"mcpServers":{}}"#
        } else {
            text
        };
        total += text.len();
        ensure!(total <= 4_000_000, "知衍插件包过大");
        pending.push((target(root, name)?, text, name.ends_with(".mjs")));
    }
    let literal = serde_json::to_string(&root.join(CONFIG))?;
    for (path, text, script) in pending {
        fs::create_dir_all(path.parent().unwrap())?;
        if script {
            fs::write(path, text.replace("__COGNIVA_CONFIG_JSON__", &literal))?;
        } else {
            fs::write(path, text)?;
        }
    }
    Ok(())
}

fn install(root: &Path, exe: &Path, config: &V) -> Result<()> {
    let node = in_path("node.exe").context("没有找到 Node.js")?;
    let output = Command::new(node)
        .arg("--version")
        .creation_flags(HIDDEN)
        .stdin(Stdio::null())
        .stderr(Stdio::null())
        .output()?;
    let version = String::from_utf8(output.stdout)?;
    ensure!(
        output.status.success()
            && version
                .trim()
                .trim_start_matches('v')
                .split('.')
                .next()
                .and_then(|n| n.parse::<u32>().ok())
                .is_some_and(|n| n >= 22),
        "需要 Node.js 22 或更高版本"
    );
    regular(root, true)?;
    fs::create_dir_all(root)?;
    let registered = managed_market(root)?;
    settings(root, exe, config, false)?;
    let bundle = serde_json::from_str(BUNDLE)?;
    stage_bundle(root, &bundle, config["roots"] == json!(["*"]))?;
    if !registered {
        codex_cli(
            root,
            &[
                "plugin",
                "marketplace",
                "add",
                root.to_str().context("插件市场路径无效")?,
                "--json",
            ],
        )?;
    }
    let receipt = codex_cli(root, &["plugin", "add", PLUGIN, "--json"])?;
    ensure!(receipt["pluginId"] == PLUGIN, "Codex 未确认插件安装");
    settings(root, exe, config, true)
}

fn disable(root: &Path, exe: &Path, config: &V) -> Result<()> {
    let path = target(root, CONFIG)?;
    if !path.exists() {
        return Ok(());
    }
    settings(root, exe, config, false)?;
    if managed_market(root)? {
        codex_cli(root, &["plugin", "remove", PLUGIN, "--json"])?;
        codex_cli(root, &["plugin", "marketplace", "remove", MARKET, "--json"])?;
    }
    Ok(())
}

fn hook_status(root: &Path) -> Result<&'static str> {
    let child = Command::new(in_path("codex.exe").context("未找到 Codex")?)
        .arg("app-server")
        .current_dir(root)
        .creation_flags(HIDDEN)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()?;
    let reply = Codex::initialize(child)?.call("hooks/list", json!({"cwds":[root]}))?;
    let data = reply["data"].as_array().context("Codex 钩子状态不可用")?;
    let hooks: Vec<_> = data
        .iter()
        .flat_map(|entry| entry["hooks"].as_array().into_iter().flatten())
        .filter(|hook| hook["pluginId"] == PLUGIN && hook["source"] == "plugin")
        .collect();
    ensure!(
        EVENTS
            .iter()
            .all(|event| hooks.iter().any(|h| h["eventName"] == *event)),
        "Codex 钩子尚未加载"
    );
    if hooks
        .iter()
        .any(|hook| !matches!(hook["trustStatus"].as_str(), Some("trusted" | "managed")))
    {
        Ok("trust")
    } else if hooks.iter().all(|hook| hook["enabled"] == true) {
        Ok("ready")
    } else {
        bail!("Codex 钩子未启用")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bundle_rejects_escape_and_case_aliases() -> Result<()> {
        let root = env::temp_dir().join("cogniva-invalid-bundle");
        let bundle: V = serde_json::from_str(BUNDLE)?;
        for invalid in [
            "plugin/../outside",
            "plugin/test:stream",
            "plugin/CON.mjs",
            "plugin/foo\\escape",
        ] {
            let mut data = bundle.clone();
            data["files"][invalid] = json!("rejected");
            assert!(stage_bundle(&root, &data, true).is_err());
            assert!(!root.exists());
        }
        let mut data = bundle;
        data["files"][PLUGIN_MANIFEST.to_ascii_uppercase()] = json!("collision");
        assert!(stage_bundle(&root, &data, true).is_err());
        assert!(!root.exists());
        Ok(())
    }

    #[test]
    #[ignore = "Requires the real Codex CLI and an explicitly isolated home"]
    fn native_install_and_disable() -> Result<()> {
        let sandbox = PathBuf::from(env::var_os("COGNIVA_MEMORY_LAB").context("requires lab")?);
        let home = home().context("requires test home")?;
        ensure!(
            home == sandbox.join("home") && sandbox.is_absolute(),
            "requires isolated home"
        );
        let exe = sandbox.join("cogniva-codex.exe");
        let root = sandbox.join(ROOT);
        let config = json!({"server":"https://sandbox.example", "roots":["D:\\fixture"], "key":"ab".repeat(32)});
        let device = sandbox.join("device.bin");
        ensure!(exe.is_file(), "requires isolated release executable");
        save(&device, &config)?;
        install(&root, &exe, &config)?;
        assert!(managed_market(&root)?);
        assert_eq!(hook_status(&root)?, "trust");
        let path = root.join(CONFIG);
        let installed: V = serde_json::from_slice(&fs::read(&path)?)?;
        assert_eq!(installed["server"], config["server"]);
        assert_eq!(installed["roots"], config["roots"]);
        assert_eq!(installed["connector"], json!(exe));
        assert_eq!(installed["enabled"], true);
        assert!(Path::new(field(&installed, "state")?).starts_with(root.join("state")));
        assert_eq!(
            fs::read_to_string(root.join("plugin/hosts/codex/.mcp.json"))?,
            r#"{"mcpServers":{}}"#
        );
        let result = Command::new(&exe).arg("--memory-token").output()?;
        ensure!(result.status.success(), "isolated token subprocess failed");
        ensure!(
            String::from_utf8(result.stdout)?.trim() == token(field(&config, "key")?)?,
            "token mismatch"
        );
        let mut global = config.clone();
        global["roots"] = json!(["*"]);
        install(&root, &exe, &global)?;
        let mcp: V = serde_json::from_slice(&fs::read(root.join("plugin/hosts/codex/.mcp.json"))?)?;
        assert!(mcp["mcpServers"]["openviking-memory"].is_object());
        assert_eq!(hook_status(&root)?, "trust");
        let configured = codex_cli(&sandbox, &["mcp", "list", "--json"])?;
        let installed_mcp = configured
            .as_array()
            .context("Codex MCP response")?
            .iter()
            .find(|server| server["name"] == "openviking-memory")
            .context("plugin MCP unavailable")?;
        let transport = &installed_mcp["transport"];
        let cwd = Path::new(field(transport, "cwd")?).canonicalize()?;
        assert!(cwd.starts_with(home.join("plugins/cache").canonicalize()?));
        assert!(cwd.join(".codex-plugin/plugin.json").is_file());
        assert!(cwd.join("cogniva.mjs").is_file());
        assert_eq!(transport["command"], "node");
        assert_eq!(transport["args"], json!(["cogniva.mjs", "mcp"]));
        let isolated_mcp = codex_cli(&sandbox, &["-c", DISABLE_OVERRIDE, "mcp", "list", "--json"])?;
        assert_eq!(isolated_mcp, json!([]));
        let folder = sandbox.to_str().context("sandbox path")?;
        let mut delegated = Codex::initialize(Codex::worker_command(folder, None, true)?.spawn()?)?;
        let hooks = delegated.call("hooks/list", json!({"cwds":[sandbox]}))?;
        let hooks = hooks["data"][0]["hooks"]
            .as_array()
            .context("delegate hooks")?;
        assert!(!hooks.iter().any(|h| h["pluginId"] == PLUGIN));
        let inventory = delegated.call("mcpServerStatus/list", json!({}))?;
        assert_eq!(inventory["data"], json!([]));
        assert_eq!(hook_status(&root)?, "trust");
        let personal = codex_cli(&sandbox, &["mcp", "list", "--json"])?;
        assert_eq!(personal, configured);
        disable(&root, &exe, &config)?;
        assert!(!managed_market(&root)?);
        let disabled: V = serde_json::from_slice(&fs::read(&path)?)?;
        assert_eq!(disabled["enabled"], false);
        assert!(hook_status(&root).is_err());
        let result = Command::new(&exe).arg("--memory-token").output()?;
        assert!(!result.status.success());
        assert!(result.stdout.is_empty());
        fs::remove_file(device)?;
        Ok(())
    }
}
