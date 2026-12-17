//! Persistent application state: settings, applied tweaks, journal, history and logs.
//! Everything lives under %APPDATA%\bleed so the app is fully portable per user.

use chrono::{SecondsFormat, Utc};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::BTreeMap;
use std::fs;
use std::path::PathBuf;
use std::process::Command;
use std::sync::Mutex;

#[cfg(windows)]
use std::os::windows::process::CommandExt;

#[cfg(windows)]
pub const CREATE_NO_WINDOW: u32 = 0x0800_0000;

pub fn data_dir() -> PathBuf {
    let base = std::env::var_os("APPDATA")
        .map(PathBuf::from)
        .unwrap_or_else(|| std::env::temp_dir());
    base.join("bleed")
}

pub fn ensure_data_dir() -> PathBuf {
    let dir = data_dir();
    let _ = fs::create_dir_all(&dir);
    dir
}

pub fn data_file(name: &str) -> PathBuf {
    ensure_data_dir().join(name)
}

pub fn now_iso() -> String {
    Utc::now().to_rfc3339_opts(SecondsFormat::Secs, true)
}

pub fn hidden(program: &str) -> Command {
    let mut cmd = Command::new(program);
    #[cfg(windows)]
    {
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    cmd
}

pub fn write_json_atomic<T: Serialize>(path: &PathBuf, value: &T) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }
    let text = serde_json::to_string_pretty(value).map_err(|e| e.to_string())?;
    let tmp = path.with_extension("json.tmp");
    fs::write(&tmp, text).map_err(|e| e.to_string())?;
    if path.exists() {
        let _ = fs::remove_file(path);
    }
    fs::rename(&tmp, path).map_err(|e| e.to_string())
}

pub fn read_json<T: for<'de> Deserialize<'de>>(path: &PathBuf) -> Option<T> {
    let text = fs::read_to_string(path).ok()?;
    serde_json::from_str::<T>(&text).ok()
}

// ---------------------------------------------------------------------------
// Settings and applied state
// ---------------------------------------------------------------------------
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(default)]
pub struct Settings {
    pub discord_rpc: bool,
    pub auto_restore: bool,
    pub free_tier: bool,
    pub watch_enabled: bool,
    pub custom_games: Vec<String>,
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            discord_rpc: true,
            auto_restore: true,
            free_tier: true,
            watch_enabled: false,
            custom_games: Vec::new(),
        }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct RegRecord {
    pub path: String,
    pub name: String,
    pub exists: bool,
    #[serde(default)]
    pub value: Option<Value>,
    #[serde(default)]
    pub value_type: Option<String>,
}

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct SvcRecord {
    pub exists: bool,
    pub start: String,
    pub running: bool,
}

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct PowerRecord {
    pub ac: u32,
    pub dc: u32,
}

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct DnsEntry {
    pub index: u32,
    pub servers: Vec<String>,
}

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct Backup {
    #[serde(default)]
    pub reg: BTreeMap<String, RegRecord>,
    #[serde(default)]
    pub svc: BTreeMap<String, SvcRecord>,
    #[serde(default)]
    pub power: BTreeMap<String, PowerRecord>,
    #[serde(default)]
    pub power_plan: Option<String>,
    #[serde(default)]
    pub dns: Vec<DnsEntry>,
}

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct AppliedEntry {
    pub tweak_id: String,
    pub title: String,
    pub applied_at: String,
    #[serde(default)]
    pub backup: Backup,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(default)]
pub struct StateFile {
    pub applied: BTreeMap<String, AppliedEntry>,
    pub settings: Settings,
    pub previous_plan: Option<String>,
    pub last_restore: Option<String>,
}

impl Default for StateFile {
    fn default() -> Self {
        Self {
            applied: BTreeMap::new(),
            settings: Settings::default(),
            previous_plan: None,
            last_restore: None,
        }
    }
}

pub fn state_path() -> PathBuf {
    data_file("state.json")
}
pub fn journal_path() -> PathBuf {
    data_file("transaction_log.json")
}
pub fn history_path() -> PathBuf {
    data_file("history.json")
}
pub fn key_path() -> PathBuf {
    data_file("key.dat")
}

pub fn load_state() -> StateFile {
    read_json::<StateFile>(&state_path()).unwrap_or_default()
}

pub fn save_state(state: &StateFile) -> Result<(), String> {
    write_json_atomic(&state_path(), state)
}

// ---------------------------------------------------------------------------
// Transaction journal
// ---------------------------------------------------------------------------
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct JournalEntry {
    pub id: String,
    pub tweak_id: String,
    pub tweak_title: String,
    /// "registry" | "service" | "power_plan" | "power" | "dns" | "command"
    pub kind: String,
    #[serde(default)]
    pub hive: Option<String>,
    #[serde(default)]
    pub subkey: Option<String>,
    #[serde(default)]
    pub name: Option<String>,
    #[serde(default)]
    pub before: Option<Value>,
    #[serde(default)]
    pub before_type: Option<String>,
    #[serde(default)]
    pub after: Option<Value>,
    #[serde(default)]
    pub after_type: Option<String>,
    #[serde(default)]
    pub detail: Option<String>,
    pub timestamp: String,
}

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct JournalFile {
    #[serde(default = "default_journal_version")]
    pub version: u32,
    #[serde(default)]
    pub entries: Vec<JournalEntry>,
}

fn default_journal_version() -> u32 {
    2
}

pub fn load_journal() -> JournalFile {
    let mut j = read_json::<JournalFile>(&journal_path()).unwrap_or_default();
    if j.version == 0 {
        j.version = 2;
    }
    j
}

pub fn save_journal(journal: &JournalFile) -> Result<(), String> {
    write_json_atomic(&journal_path(), journal)
}

// ---------------------------------------------------------------------------
// History + activity log
// ---------------------------------------------------------------------------
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct HistoryEntry {
    pub timestamp: String,
    pub action: String,
    pub tweak_id: Option<String>,
    pub title: String,
    pub detail: String,
}

pub fn load_history() -> Vec<HistoryEntry> {
    read_json::<Vec<HistoryEntry>>(&history_path()).unwrap_or_default()
}

pub fn save_history(history: &[HistoryEntry]) -> Result<(), String> {
    write_json_atomic(&history_path(), &history.to_vec())
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct LogEntry {
    pub timestamp: String,
    pub level: String,
    pub text: String,
}

// ---------------------------------------------------------------------------
// Shared app state
// ---------------------------------------------------------------------------
#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct BoostingInfo {
    pub game: String,
    pub exe: String,
    pub started_at: String,
    pub boost_active: bool,
}

pub struct Inner {
    pub state: StateFile,
    pub journal: JournalFile,
    pub history: Vec<HistoryEntry>,
    pub log: Vec<LogEntry>,
    pub license: Option<crate::auth::LicenseInfo>,
    pub boosting: Option<BoostingInfo>,
    #[allow(dead_code)]
    pub watcher: crate::gametools::WatcherStatus,
    pub timer_ms: f64,
    pub busy: bool,
}

pub struct AppState {
    pub inner: Mutex<Inner>,
    pub rpc: Mutex<Option<std::sync::mpsc::Sender<crate::discord::RpcCommand>>>,
}

impl AppState {
    pub fn new() -> Self {
        let state = load_state();
        let journal = load_journal();
        let history = load_history();
        let mut app = Inner {
            state,
            journal,
            history,
            log: Vec::new(),
            license: None,
            boosting: None,
            watcher: crate::gametools::WatcherStatus::default(),
            timer_ms: 0.0,
            busy: false,
        };
        push_log(&mut app, "info", "bleed v2.0.0 backend initialised");
        Self {
            inner: Mutex::new(app),
            rpc: Mutex::new(None),
        }
    }
}

impl Default for AppState {
    fn default() -> Self {
        Self::new()
    }
}

pub fn push_log(inner: &mut Inner, level: &str, text: &str) {
    let entry = LogEntry {
        timestamp: now_iso(),
        level: level.to_string(),
        text: text.to_string(),
    };
    inner.log.push(entry.clone());
    if inner.log.len() > 500 {
        let overflow = inner.log.len() - 500;
        inner.log.drain(0..overflow);
    }
    let line = format!("[{}] [{}] {}\n", entry.timestamp, entry.level.to_uppercase(), entry.text);
    let path = data_file("bleed.log");
    if let Ok(mut f) = fs::OpenOptions::new().create(true).append(true).open(path) {
        use std::io::Write;
        let _ = f.write_all(line.as_bytes());
    }
}

pub fn push_history(inner: &mut Inner, action: &str, tweak_id: Option<&str>, title: &str, detail: &str) {
    inner.history.push(HistoryEntry {
        timestamp: now_iso(),
        action: action.to_string(),
        tweak_id: tweak_id.map(|s| s.to_string()),
        title: title.to_string(),
        detail: detail.to_string(),
    });
    if inner.history.len() > 400 {
        let overflow = inner.history.len() - 400;
        inner.history.drain(0..overflow);
    }
    let _ = save_history(&inner.history);
}
