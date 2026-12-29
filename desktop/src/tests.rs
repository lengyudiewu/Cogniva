// Offline App Server fixture. The subprocess is this test binary, never Codex.
use super::*;
use std::sync::Mutex;
fn fixture() -> String {
    let dir = env::temp_dir().join("知衍 example project");
    fs::create_dir_all(&dir).unwrap();
    project_path(dir.to_str().unwrap()).unwrap()
}
fn args(words: &[&str]) -> Result<(Vec<String>, bool)> {
    parse_scope(&words.iter().map(|a| a.to_string()).collect::<Vec<_>>())
}
#[test]
fn selected_directory() {
    let root = fixture();
    for (flag, mode) in [("--read-only", true), ("--writable", false)] {
        let (roots, ro) = args(&["--project", &root, flag]).unwrap();
        assert_eq!(ro, mode);
        assert_eq!(
            registration(&roots, ro),
            json!({"roots":[root],"team":false,"readOnly":mode,"memoryVersion":1})
        );
    }
    assert!(args(&["--project", &root]).unwrap().1);
    assert!(!args(&[&root]).unwrap().1);
    assert!(args(&[&root, "--read-only"]).unwrap().1);
    assert_eq!(args(&["--all-projects"]).unwrap().0, ["*"]);
    for invalid in [
        vec!["--project"],
        vec!["--project", "."],
        vec!["--project", "--all-projects"],
        vec!["--project", &root, &root],
        vec!["--project", &root, "--read-only", "--writable"],
        vec!["--project", &root, "--typo"],
        vec!["--all-projects", &root],
    ] {
        assert!(args(&invalid).is_err());
    }
}
#[test]
fn confirm_before_running() {
    let mut pending = None;
    let offer = json!({"job":{"id":"a","prompt":"sample"}});
    for _ in 0..2 {
        assert!(accepted_job(&mut pending, &offer).unwrap().is_none())
    }
    // No state change on transport failure; the next poll carries accepted=a.
    assert_eq!(pending.as_ref().unwrap()["id"], "a");
    assert!(accepted_job(&mut pending, &json!({"busy":"wrong"})).is_err());
    let busy = json!({"busy":"a"});
    assert_eq!(
        accepted_job(&mut pending, &busy).unwrap(),
        Some(offer["job"].clone())
    );
    assert!(accepted_job(&mut pending, &busy).unwrap().is_none());
    assert!(accepted_job(&mut pending, &offer).unwrap().is_none());
    assert!(
        accepted_job(&mut pending, &json!({"stop":"a"}))
            .unwrap()
            .is_some()
    );
    assert!(pending.is_none());
}
fn fake(mode: &str) -> Codex {
    let child = Command::new(env::current_exe().unwrap())
        .args([
            "--exact",
            "tests::fixture_stdio",
            "--nocapture",
            "--test-threads=1",
            "--quiet",
        ])
        .env_clear()
        .env("SystemRoot", env::var_os("SystemRoot").unwrap())
        .env("CV_DESKTOP_TEST", mode)
        .current_dir(fixture())
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::inherit())
        .creation_flags(HIDDEN)
        .spawn()
        .unwrap();
    Codex::from_child(child).unwrap()
}
#[test]
fn fixture_stdio() {
    let Ok(mode) = env::var("CV_DESKTOP_TEST") else {
        return;
    };
    let root = env::current_dir().unwrap().to_str().unwrap().to_owned();
    let item = json!({"id":"local","cwd":root,"name":"sample","section":{"id":"01984de2-8f74-7c91-a3b2-5c5e937cf318"},"status":{"type":"idle"}});
    let mut checked = false;
    let mut opened = false;
    let mut sent = false;
    let readonly = mode != "write";
    let mut queue_checks = 0;
    let mut interrupted = false;
    for line in std::io::stdin().lock().lines() {
        let req: V = serde_json::from_str(&line.unwrap()).unwrap();
        let p = &req["params"];
        let reply = match req["method"].as_str().unwrap() {
            "initialize" => json!({}),
            "initialized" => continue,
            "account/read" => json!({"account":{"type":"chatgpt"}}),
            "thread/queue/add" => {
                json!({"queuedSubmission":{"id":"q","clientUserMessageId":p["clientUserMessageId"]}})
            }
            "thread/queue/delete" => {
                assert_eq!(p["queuedSubmissionId"], "q");
                println!("{}", json!({"id":req["id"],"error":{"message":"started"}}));
                continue;
            }
            "turn/interrupt" => {
                assert_eq!(p["turnId"], "observed");
                assert!(!interrupted);
                interrupted = true;
                json!({})
            }
            "thread/turns/list" => {
                queue_checks += 1;
                assert!(queue_checks <= 3);
                if mode == "queue-race" && queue_checks == 1 {
                    json!({"data":[]})
                } else {
                    let done = interrupted || mode == "queue-interrupted";
                    json!({"data":[{"id":"observed","status":if done {"interrupted"} else {"inProgress"},
                         "completedAt":if done {json!(1)} else {V::Null},
                         "items":[{"type":"userMessage","clientId":"ffffffff-ffff-ffff-ffff-ffffffffffff"}]}]})
                }
            }
            "thread/list" => {
                assert_eq!(p["cwd"], root);
                assert_eq!(p["currentAccountOnly"], true);
                assert_eq!(p["archived"], false);
                assert_eq!(p["useStateDbOnly"], true);
                assert!(p.get("sectionId").is_none());
                if mode == "catalog" {
                    if p["cursor"].is_null() {
                        json!({"nextCursor":"page2","data":[item,{"cwd":"C:\\Elsewhere","id":"foreign","name":"not for sharing"},{"cwd":root,"id":"archive","archived":true},{"cwd":root,"id":"temp","ephemeral":true}]})
                    } else {
                        assert_eq!(p["cursor"], "page2");
                        json!({"data":[{"cwd":root,"id":"second","name":"second"}]})
                    }
                } else {
                    if mode == "foreign" {
                        assert_eq!(p["includedThreadIds"], json!(["foreign"]));
                    } else {
                        assert_eq!(p["includedThreadIds"], json!(["local"]));
                    }
                    checked = true;
                    json!({"data":[item]})
                }
            }
            "thread/read" => {
                assert!(checked && mode != "foreign");
                assert_eq!(p["threadId"], "local");
                assert_eq!(p["includeTurns"], false);
                let mut t = item.clone();
                if mode.ends_with("active") {
                    t["status"]["type"] = json!("active")
                }
                json!({"thread":t})
            }
            "thread/start" | "thread/resume" => {
                if mode.ends_with("occupied") {
                    println!(
                        "{}",
                        json!({"id":req["id"],"error":{"code":-32600,"message":"already has an active writer"}})
                    );
                    continue;
                }
                if req["method"] == "thread/resume" {
                    assert!(checked);
                    assert_eq!(p["threadId"], "local");
                    assert_eq!(p["excludeTurns"], true);
                }
                assert_eq!(p["cwd"], root);
                assert_eq!(p["runtimeWorkspaceRoots"], json!([root]));
                assert_eq!(
                    p["sandbox"],
                    if readonly {
                        "read-only"
                    } else {
                        "workspace-write"
                    }
                );
                assert!(p.get("projectId").is_none());
                opened = true;
                let policy = match mode.as_str() {
                    "wrong-policy" => "dangerFullAccess",
                    "write" => "workspaceWrite",
                    _ => "readOnly",
                };
                json!({"thread":item,"cwd":root,"sandbox":{"type":policy},"runtimeWorkspaceRoots":[],"model":"local-model"})
            }
            "turn/start" => {
                assert!(opened && !sent);
                assert_eq!(p["threadId"], "local");
                assert_eq!(
                    p["sandboxPolicy"]["type"],
                    if readonly {
                        "readOnly"
                    } else {
                        "workspaceWrite"
                    }
                );
                if !readonly {
                    assert_eq!(p["sandboxPolicy"]["writableRoots"], json!([root]))
                }
                assert_eq!(p["sandboxPolicy"]["networkAccess"], false);
                assert_eq!(p["input"][0]["text"], "sample");
                sent = true;
                println!(
                    "{}",
                    json!({"method":"turn/started","params":{"threadId":"local","turn":{"id":"turn"}}})
                );
                json!({"turn":{"id":"turn","status":"inProgress"}})
            }
            _ => panic!("unexpected RPC"),
        };
        println!("{}", json!({"id":req["id"],"result":reply}));
        if sent {
            for method in [
                "thread/status/changed",
                "deprecationNotice",
                "model/verification",
                "turn/moderationMetadata",
                "model/safetyBuffering/updated",
            ] {
                println!(
                    "{}",
                    json!({"method":method,"params":{"threadId":"local","turnId":"turn"}})
                );
            }
            for (tid, answer) in [("other", "not for sharing"), ("local", "sample reply")] {
                println!(
                    "{}",
                    json!({"method":"item/completed","params":{"threadId":tid,"turnId":"turn","item":{"type":"agentMessage","text":answer,"phase":if mode=="commentary" {"commentary"} else {"final_answer"}}}})
                );
                println!(
                    "{}",
                    json!({"method":"turn/completed","params":{"threadId":tid,"turn":{"id":"turn","status":"completed","items":[]}}})
                );
            }
        }
        std::io::stdout().flush().unwrap();
    }
}
#[test]
fn filtered_pages_no_global_pins() {
    let root = fixture();
    let rows = fake("catalog").catalog(&[root], &[]).unwrap();
    assert_eq!(rows.len(), 2);
    assert_eq!(rows[0]["id"], "local");
    assert_eq!(rows[0]["pinned"], false);
    assert_eq!(rows[1]["id"], "second");
    assert!(!json!(rows).to_string().contains("not for sharing"));
}
fn send(mode: &str, tid: &str) -> Result<String> {
    let root = fixture();
    let mut c = fake(mode);
    let job = json!({"id":"mock","root":root,"kind":"send","thread":tid,"prompt":"sample"});
    let mut progress = json!({});
    let reply = c.perform(
        &Mutex::new(json!({})),
        &job,
        &if mode.starts_with("all-") {
            vec!["*".into()]
        } else {
            vec![root]
        },
        mode != "write",
        &AtomicBool::new(false),
        &mut progress,
    )?;
    assert_eq!(progress["thread"], "local");
    assert_eq!(progress["turn"], "turn");
    Ok(reply)
}
#[test]
fn new_and_resume_native() {
    for mode in ["read", "write"] {
        for tid in ["", "local"] {
            assert_eq!(send(mode, tid).unwrap(), "sample reply");
        }
    }
}
#[test]
fn fail_before_submission() {
    for (mode, tid, msg) in [
        ("foreign", "foreign", "未在授权项目"),
        ("active", "local", "无法确认权限"),
        ("wrong-policy", "", "未确认项目范围"),
    ] {
        assert!(send(mode, tid).unwrap_err().to_string().contains(msg));
    }
}

#[test]
fn no_readonly_queue() {
    for mode in ["all-active", "all-occupied", "occupied"] {
        assert!(
            send(mode, "local")
                .unwrap_err()
                .to_string()
                .contains("无法确认权限"),
            "{mode}"
        );
    }
}

#[test]
fn withdrawn_before_busy() {
    for key in ["ack", "syncing", "held"] {
        let mut pending = Some(json!({"id":"a"}));
        assert!(accepted_job(&mut pending, &json!({(key):"other"})).is_err());
        assert!(pending.is_some());
        assert!(
            accepted_job(&mut pending, &json!({(key):"a"}))
                .unwrap()
                .is_none()
        );
        assert!(pending.is_none());
        assert!(
            accepted_job(&mut pending, &json!({"busy":"a"}))
                .unwrap()
                .is_none()
        );
        assert!(
            accepted_job(&mut pending, &json!({"job":{"id":"b"}}))
                .unwrap()
                .is_none()
        );
        assert_eq!(
            accepted_job(&mut pending, &json!({"busy":"b"}))
                .unwrap()
                .unwrap()["id"],
            "b"
        );
    }
}

#[test]
fn commentary_is_not_a_reply() {
    assert!(send("commentary", "").is_err());
}
#[test]
fn account_limited_whole_machine() {
    let query = index_query(&["*".into()], &V::Null);
    assert_eq!(query["currentAccountOnly"], true);
    assert!(query["cwd"].is_null());
}

#[test]
fn poll_budget_prioritizes_the_original_result() {
    let item = json!({"id":"job","text":"长".repeat(1_333_334)});
    let mut body =
        json!({"threads":[item],"models":["a"],"groups":[],"result":{"id":"job","text":"ok"}});
    fit_poll(&mut body).unwrap();
    assert_eq!(body["catalogStale"], true);
    assert!(body["threads"].is_null() && body["models"].is_null() && body["groups"].is_null());
    assert_eq!(body["result"]["text"], "ok");
    body["result"] = item;
    fit_poll(&mut body).unwrap();
    assert_eq!(body["result"]["oversize"], true);
    assert!(serde_json::to_vec(&body).unwrap().len() < 4_000_000);
    assert_eq!(body["result"]["id"], "job");
    assert!(!body["result"]["text"].as_str().unwrap().is_empty());
}

#[test]
fn queue_removal_race_targets_only_observed_turn() {
    for mode in ["queue-race", "queue-interrupted"] {
        let mut codex = fake(mode);
        let mut progress = json!({});
        let stop = Arc::new(AtomicBool::new(false));
        let request = stop.clone();
        if mode == "queue-race" {
            thread::spawn(move || {
                thread::sleep(Duration::from_millis(100));
                request.store(true, Ordering::Relaxed)
            });
        }
        codex
            .enqueue(
                "local",
                &json!({"id":"f".repeat(32),"prompt":"fixture"}),
                &stop,
                &mut progress,
            )
            .unwrap();
        assert_eq!(progress["state"], "stopped");
        assert_eq!(progress["turn"], "observed");
    }
}
