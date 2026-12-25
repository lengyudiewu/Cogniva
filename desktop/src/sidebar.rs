//! Read-only desktop presentation metadata omitted by app-server project/list.
//! No histories, account IDs or settings documents leave this module.
use super::*;
use std::{
    collections::HashMap,
    ffi::{CStr, CString, c_char, c_int, c_void},
};

type Callback =
    unsafe extern "C" fn(*mut c_void, c_int, *mut *mut c_char, *mut *mut c_char) -> c_int;
#[link(name = "winsqlite3", kind = "raw-dylib")]
unsafe extern "C" {
    fn sqlite3_open_v2(
        file: *const c_char,
        db: *mut *mut c_void,
        flags: c_int,
        vfs: *const c_char,
    ) -> c_int;
    fn sqlite3_exec(
        db: *mut c_void,
        sql: *const c_char,
        cb: Callback,
        out: *mut c_void,
        err: *mut *mut c_char,
    ) -> c_int;
    fn sqlite3_close(db: *mut c_void) -> c_int;
}
unsafe extern "C" fn collect(
    ctx: *mut c_void,
    n: c_int,
    values: *mut *mut c_char,
    _: *mut *mut c_char,
) -> c_int {
    if n != 2 || values.is_null() {
        return 1;
    }
    // SQLite guarantees two transient column pointers during this synchronous callback.
    let [k, v] = unsafe { [*values, *values.add(1)] };
    if !k.is_null() && !v.is_null() {
        let key = unsafe { CStr::from_ptr(k) }.to_string_lossy();
        if let Ok(data) = serde_json::from_slice::<V>(unsafe { CStr::from_ptr(v) }.to_bytes()) {
            unsafe { &mut *ctx.cast::<Vec<(String, V)>>() }.push((key.into_owned(), data));
        }
    }
    0
}
#[derive(Default)]
pub struct Layout {
    sections: HashMap<String, V>,
    order: HashMap<String, usize>,
    speeds: HashMap<String, String>,
}
impl Layout {
    pub fn read() -> Self {
        let home = env::var_os("CODEX_HOME")
            .map(PathBuf::from)
            .or_else(|| env::var_os("USERPROFILE").map(|h| PathBuf::from(h).join(".codex")));
        let Some(home) = home else {
            return Self::default();
        };
        let path = home.join(".codex-global-state.sqlite");
        if !path.is_file() {
            return Self::default();
        }
        let Ok(file) = CString::new(path.to_string_lossy().as_bytes()) else {
            return Self::default();
        };
        let mut entries = Vec::<(String, V)>::new();
        let mut db = null_mut();
        // SQLITE_OPEN_READONLY. A missing or busy database falls back to app-server order.
        let sql=c"SELECT key,value FROM settings WHERE key IN ('sidebar-custom-sections-v3','app-server-project-id-by-legacy-project-id-by-host','unified-sidebar-project-order-v1','composer-speed-by-model-v1')";
        let ok = unsafe {
            let ok = sqlite3_open_v2(file.as_ptr(), &mut db, 1, null()) == 0
                && sqlite3_exec(
                    db,
                    sql.as_ptr(),
                    collect,
                    (&mut entries as *mut Vec<(String, V)>).cast(),
                    null_mut(),
                ) == 0;
            if !db.is_null() {
                sqlite3_close(db);
            }
            ok
        };
        if !ok {
            return Self::default();
        }
        Self::decode(&home, entries)
    }
    fn decode(home: &Path, entries: Vec<(String, V)>) -> Self {
        let mut out = Self::default();
        let home = format!("local:{}", home.display()).replace('/', "\\");
        let aliases = entries
            .iter()
            .filter(|(k, _)| k == "app-server-project-id-by-legacy-project-id-by-host")
            .filter_map(|(_, v)| v.as_object())
            .flat_map(|x| x.iter())
            .find(|(k, _)| k.eq_ignore_ascii_case(&home))
            .map(|(_, v)| v);
        let resolve = |key: &V| -> Option<String> {
            let id = key.as_str()?.strip_prefix("codex:project:")?;
            Some(
                aliases
                    .and_then(|a| a[id].as_str())
                    .unwrap_or(id)
                    .to_owned(),
            )
        };
        let mut speeds = HashMap::new();
        for (k, v) in &entries {
            match k.as_str() {
                "unified-sidebar-project-order-v1" => {
                    for (pos, item) in v.as_array().into_iter().flatten().enumerate() {
                        if let Some(id) = resolve(item) {
                            out.order.insert(id, pos);
                        }
                    }
                }
                "sidebar-custom-sections-v3" => {
                    for scope in v.as_object().into_iter().flat_map(|x| x.values()) {
                        for section in scope["sections"].as_array().into_iter().flatten() {
                            let (Some(label), Some(sid)) =
                                (section["name"].as_str(), section["id"].as_str())
                            else {
                                continue;
                            };
                            let key = format!("custom:{sid}");
                            let rank = scope["sectionOrder"]
                                .as_array()
                                .and_then(|a| a.iter().position(|x| x == &key))
                                .unwrap_or(999);
                            for (pos, item) in section["itemKeys"]
                                .as_array()
                                .into_iter()
                                .flatten()
                                .enumerate()
                            {
                                if let Some(id) = resolve(item) {
                                    out.sections
                                        .insert(id, json!({"name":label,"rank":rank,"pos":pos}));
                                }
                            }
                        }
                    }
                }
                "composer-speed-by-model-v1" => {
                    for (tuple, speed) in v.as_object().into_iter().flat_map(|x| x.iter()) {
                        let Ok(keys) = serde_json::from_str::<V>(tuple) else {
                            continue;
                        };
                        if keys[4] != "local" || keys[3] != "chatgpt" {
                            continue;
                        }
                        if let (Some(model), Some(tier)) = (keys[6].as_str(), speed.as_str()) {
                            if matches!(
                                tier,
                                "default" | "standard" | "priority" | "fast" | "ultrafast"
                            ) {
                                speeds
                                    .entry(model.to_owned())
                                    .and_modify(|x: &mut String| {
                                        if x != tier {
                                            x.clear()
                                        }
                                    })
                                    .or_insert_with(|| tier.to_owned());
                            }
                        }
                    }
                }
                _ => {}
            }
        }
        out.speeds = speeds;
        out
    }
    pub fn apply(&self, groups: &mut [V], threads: &mut [V]) {
        groups.sort_by_key(|g| {
            self.order
                .get(g["id"].as_str().unwrap_or(""))
                .copied()
                .unwrap_or(usize::MAX)
        });
        for g in groups {
            if let Some(v) = self.sections.get(g["id"].as_str().unwrap_or("")) {
                g["section"] = v.clone()
            }
        }
        for t in threads {
            if let Some(v) = self.speeds.get(t["model"].as_str().unwrap_or("")) {
                t["speedPreference"] = json!(v)
            }
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn local_only() {
        let layout = Layout::decode(
            Path::new("C:/home"),
            vec![
                (
                    "app-server-project-id-by-legacy-project-id-by-host".into(),
                    json!({"local:C:\\home":{"old":"new"}}),
                ),
                (
                    "sidebar-custom-sections-v3".into(),
                    json!({"profile":{"sections":[{"name":"Lab","id":"s","itemKeys":["codex:project:old","chatgpt:project:other"]}],"sectionOrder":["custom:s"]}}),
                ),
            ],
        );
        assert_eq!(layout.sections.len(), 1);
        assert_eq!(layout.sections["new"]["name"], "Lab");
    }
}
