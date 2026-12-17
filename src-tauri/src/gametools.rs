//! Game Tools: background process watcher, auto-boost (HIGH_PRIORITY_CLASS +
//! 0.5 ms timer + Ultimate Performance) and hardware-scaled launch options.

use crate::hardware;
use crate::store::AppState;
use crate::tweaks;
use serde::{Deserialize, Serialize};
use std::ffi::c_void;
use std::sync::Arc;
use std::time::Duration;
use sysinfo::{ProcessesToUpdate, System};

#[link(name = "kernel32")]
extern "system" {
    fn OpenProcess(access: u32, inherit: i32, pid: u32) -> *mut c_void;
    fn SetPriorityClass(process: *mut c_void, priority: u32) -> i32;
    fn CloseHandle(handle: *mut c_void) -> i32;
}

const PROCESS_SET_INFORMATION: u32 = 0x0200;
const HIGH_PRIORITY_CLASS: u32 = 0x0080;

pub fn set_high_priority(pid: u32) -> bool {
    unsafe {
        let handle = OpenProcess(PROCESS_SET_INFORMATION, 0, pid);
        if handle.is_null() {
            return false;
        }
        let ok = SetPriorityClass(handle, HIGH_PRIORITY_CLASS) != 0;
        CloseHandle(handle);
        ok
    }
}

pub const DEFAULT_EXES: &[(&str, &str)] = &[
    ("cs2.exe", "Counter-Strike 2"),
    ("valorant.exe", "Valorant"),
    ("FortniteClient-Win64-Shipping.exe", "Fortnite"),
    ("GTA5.exe", "Grand Theft Auto V"),
    ("r5apex.exe", "Apex Legends"),
];

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct WatcherStatus {
    pub watching: bool,
    pub boost_active: bool,
    pub active_games: Vec<String>,
    pub active_pids: Vec<u32>,
    pub boosted_pids: Vec<u32>,
    pub previous_plan: Option<String>,
    pub timer_ms: f64,
    pub status_text: String,
    pub last_event: String,
    pub watch_list: Vec<String>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct LaunchOption {
    pub flag: String,
    pub explanation: String,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct LaunchOptions {
    pub game: String,
    pub game_name: String,
    pub threads: u32,
    pub ram_gb: u32,
    pub flags: String,
    pub explanations: Vec<LaunchOption>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct GameInfo {
    pub id: String,
    pub name: String,
    pub exe: String,
}

pub fn supported_games() -> Vec<GameInfo> {
    vec![
        GameInfo { id: "cs2".into(), name: "Counter-Strike 2".into(), exe: "cs2.exe".into() },
        GameInfo { id: "valorant".into(), name: "Valorant".into(), exe: "valorant.exe".into() },
        GameInfo { id: "fortnite".into(), name: "Fortnite".into(), exe: "FortniteClient-Win64-Shipping.exe".into() },
        GameInfo { id: "apex".into(), name: "Apex Legends".into(), exe: "r5apex.exe".into() },
        GameInfo { id: "gtav".into(), name: "GTA V".into(), exe: "GTA5.exe".into() },
    ]
}

fn normalize_exe(entry: &str) -> String {
    let trimmed = entry.trim().trim_matches('"');
    if trimmed.is_empty() {
        return String::new();
    }
    let path = std::path::Path::new(trimmed);
    path.file_name()
        .map(|n| n.to_string_lossy().to_lowercase())
        .unwrap_or_else(|| trimmed.to_lowercase())
}

fn watch_list(settings: &crate::store::Settings) -> Vec<String> {
    let mut list: Vec<String> = DEFAULT_EXES.iter().map(|(e, _)| e.to_lowercase()).collect();
    for custom in &settings.custom_games {
        let norm = normalize_exe(custom);
        if !norm.is_empty() && !list.contains(&norm) {
            list.push(norm);
        }
    }
    list
}

fn display_name(exe: &str, custom: &[String]) -> String {
    for (e, name) in DEFAULT_EXES {
        if e.eq_ignore_ascii_case(exe) {
            return name.to_string();
        }
    }
    custom
        .iter()
        .find(|c| normalize_exe(c).eq_ignore_ascii_case(exe))
        .map(|c| {
            std::path::Path::new(c.trim().trim_matches('"'))
                .file_stem()
                .map(|s| s.to_string_lossy().to_string())
                .unwrap_or_else(|| c.clone())
        })
        .unwrap_or_else(|| exe.to_string())
}

/// Run one watcher tick. Returns the new status.
pub fn watcher_tick(app: &AppState) -> WatcherStatus {
    let (watching, list, custom) = {
        let Ok(guard) = app.inner.lock() else {
            return WatcherStatus::default();
        };
        (
            guard.state.settings.watch_enabled,
            watch_list(&guard.state.settings),
            guard.state.settings.custom_games.clone(),
        )
    };
    let mut status = {
        let Ok(guard) = app.inner.lock() else {
            return WatcherStatus::default();
        };
        guard.watcher.clone()
    };
    status.watching = watching;
    status.watch_list = list.clone();
    let was_boosting = status.boost_active;
    if !watching {
        // If boosting was active when the user disabled the watcher, release.
        if status.boost_active {
            release_boost(app, &mut status);
        }
        status.active_games.clear();
        status.active_pids.clear();
        status.status_text = "Auto-boost is off. Enable the watcher to boost games automatically.".to_string();
        status.timer_ms = hardware::timer_current_ms();
        store_status(app, &status);
        return status;
    }

    let mut sys = System::new();
    sys.refresh_processes(ProcessesToUpdate::All, true);
    let mut running: Vec<(u32, String)> = Vec::new();
    for (pid, process) in sys.processes() {
        let name = process.name().to_string_lossy().to_lowercase();
        if list.iter().any(|exe| exe == &name) {
            running.push((pid.as_u32(), name));
        }
    }
    let mut names: Vec<String> = running.iter().map(|(_, n)| display_name(n, &custom)).collect();
    names.sort();
    names.dedup();
    status.active_pids = running.iter().map(|(p, _)| *p).collect();

    if running.is_empty() {
        if status.boost_active {
            release_boost(app, &mut status);
            status.last_event = format!(
                "{} - boost reverted",
                chrono::Local::now().format("%H:%M:%S")
            );
            status.status_text = "Idle - no boosted games running.".to_string();
        } else {
            status.status_text = "Watching for games... nothing running right now.".to_string();
        }
        status.active_games.clear();
        status.timer_ms = hardware::timer_current_ms();
        store_status(app, &status);
        if was_boosting != status.boost_active {
            crate::sync_rpc(app);
        }
        return status;
    }

    status.active_games = names.clone();
    if !status.boost_active {
        status.previous_plan = tweaks::active_power_plan();
    }
    // Boost every new game process.
    for (pid, _) in &running {
        if !status.boosted_pids.contains(pid) && set_high_priority(*pid) {
            status.boosted_pids.push(*pid);
        }
    }
    if !status.boost_active {
        let actual = hardware::set_timer_resolution_ms(0.5);
        status.timer_ms = actual;
        let plan_msg = match tweaks::activate_ultimate_plan() {
            Ok(_) => "Ultimate Performance".to_string(),
            Err(e) => format!("power plan unchanged ({})", e),
        };
        status.boost_active = true;
        status.last_event = format!(
            "{} - boost engaged for {} ({}, 0.5 ms timer, {})",
            chrono::Local::now().format("%H:%M:%S"),
            names.join(", "),
            format!("{:.3} ms", actual),
            plan_msg
        );
    } else {
        status.timer_ms = hardware::timer_current_ms();
    }
    status.status_text = format!(
        "Boosting {} - high priority, 0.5 ms timer, Ultimate Performance.",
        names.join(", ")
    );
    store_status(app, &status);
    if was_boosting != status.boost_active {
        crate::sync_rpc(app);
    }
    status
}

fn release_boost(app: &AppState, status: &mut WatcherStatus) {
    let _ = hardware::reset_timer_resolution();
    if let Some(previous) = status.previous_plan.take() {
        let _ = tweaks::run_program("powercfg", &["/setactive", &previous], 25);
    }
    status.boost_active = false;
    status.boosted_pids.clear();
    status.timer_ms = hardware::timer_current_ms();
    store_status(app, status);
}

fn store_status(app: &AppState, status: &WatcherStatus) {
    if let Ok(mut guard) = app.inner.lock() {
        guard.watcher = status.clone();
        guard.timer_ms = status.timer_ms;
        if status.boost_active {
            guard.boosting = Some(crate::store::BoostingInfo {
                game: status.active_games.join(", "),
                exe: status.watch_list.join(", "),
                started_at: crate::store::now_iso(),
                boost_active: true,
            });
        } else {
            guard.boosting = None;
        }
    }
}

pub fn current_status(app: &AppState) -> WatcherStatus {
    let Ok(guard) = app.inner.lock() else {
        return WatcherStatus::default();
    };
    let mut status = guard.watcher.clone();
    status.watching = guard.state.settings.watch_enabled;
    status.watch_list = watch_list(&guard.state.settings);
    if status.status_text.is_empty() {
        status.status_text = if status.watching {
            "Watching for games...".to_string()
        } else {
            "Auto-boost is off. Enable the watcher to boost games automatically.".to_string()
        };
    }
    status.timer_ms = hardware::timer_current_ms();
    status
}

pub fn set_watch_enabled(app: &AppState, enabled: bool, custom_games: Option<Vec<String>>) -> Result<WatcherStatus, String> {
    {
        let mut guard = app.inner.lock().map_err(|_| "state lock failed".to_string())?;
        guard.state.settings.watch_enabled = enabled;
        if let Some(custom) = custom_games {
            let mut cleaned: Vec<String> = Vec::new();
            for entry in custom {
                let trimmed = entry.trim().trim_matches('"').to_string();
                if trimmed.is_empty() || !trimmed.to_lowercase().ends_with(".exe") {
                    continue;
                }
                if !cleaned.iter().any(|c: &String| c.eq_ignore_ascii_case(&trimmed)) {
                    cleaned.push(trimmed);
                }
            }
            guard.state.settings.custom_games = cleaned;
        }
        crate::store::save_state(&guard.state)?;
        if !enabled {
            guard.state.settings.watch_enabled = false;
        }
    }
    if !enabled {
        let mut status = current_status(app);
        if status.boost_active {
            release_boost(app, &mut status);
        }
        status.watching = false;
        status.status_text = "Auto-boost is off. Enable the watcher to boost games automatically.".to_string();
        store_status(app, &status);
        return Ok(status);
    }
    Ok(watcher_tick(app))
}

/// Background loop: ticks the watcher every 2 s. Also releases boost when the
/// watcher is toggled off. Cheap when disabled (one mutex lock + read).
pub fn spawn_watcher(app: Arc<AppState>) {
    tauri::async_runtime::spawn(async move {
        let mut ticker = tokio::time::interval(Duration::from_secs(2));
        ticker.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Skip);
        loop {
            ticker.tick().await;
            let app_for_tick = app.clone();
            let result = tokio::task::spawn_blocking(move || watcher_tick(&app_for_tick)).await;
            if let Ok(status) = result {
                if status.watching || status.boost_active {
                    let _ = status;
                }
            }
        }
    });
}

// ---------------------------------------------------------------------------
// Launch-option generator
// ---------------------------------------------------------------------------
fn detect_hardware() -> (u32, u32) {
    let mut sys = System::new();
    sys.refresh_memory();
    sys.refresh_cpu_all();
    let threads = (sys.cpus().len() as u32).max(2);
    let ram_gb = ((sys.total_memory() as f64) / 1_073_741_824.0).round().max(4.0) as u32;
    (threads, ram_gb)
}

pub fn generate_launch_options(game_id: &str, threads: Option<u32>, ram_gb: Option<u32>) -> LaunchOptions {
    let (auto_threads, auto_ram) = detect_hardware();
    let threads = threads.unwrap_or(auto_threads).max(2);
    let ram_gb = ram_gb.unwrap_or(auto_ram).max(2);
    let games = supported_games();
    let info = games
        .iter()
        .find(|g| g.id == game_id)
        .cloned()
        .unwrap_or_else(|| games[0].clone());
    let rules: Vec<(&str, &str)> = match info.id.as_str() {
        "valorant" => vec![
            ("-threads {threads}", "Optional: binds the game to {threads} CPU threads (Valorant manages its own threads)."),
            ("-high", "Requests high priority for the process (the game may ignore it; harmless)."),
            ("-fullscreen", "Forces exclusive fullscreen for the lowest input latency path."),
            ("-novid", "Skips the intro splash so you reach the menu faster."),
        ],
        "fortnite" => vec![
            ("-USEALLAVAILABLECORES", "Tells the engine every CPU core is available, preventing a thread count cap."),
            ("-threads {threads}", "Uses {threads} CPU threads for physics and rendering tasks."),
            ("-high", "Raises process priority above background apps."),
            ("-window-mode=borderless", "Borderless mode for instant alt-tabbing with low latency."),
        ],
        "apex" => vec![
            ("+fps_max 0", "Removes the FPS cap so the engine runs uncapped."),
            ("-high", "High process priority for smoother frame delivery."),
            ("-threads {threads}", "Uses {threads} CPU threads for simulation and rendering."),
            ("-dev", "Dev mode: disables intro videos for a faster launch."),
        ],
        "gtav" => vec![
            ("-high", "High process priority for the game process."),
            ("-cpuLoadRebalance", "Balances work across CPU cores to reduce per-core bottlenecks."),
            ("-threads {threads}", "Uses {threads} CPU threads for game logic."),
            ("-ignoreDifferentVideoCard", "Prevents 'different video card' warnings after driver updates."),
        ],
        _ => vec![
            ("-threads {threads}", "Uses {threads} CPU threads so the game spreads its work across your cores."),
            ("-high", "Sets high process priority - less background contention for frame time."),
            ("+cl_forcepreload 1", "Preloads game assets at map start to cut mid-game stutter."),
            ("+fps_max 400", "Raises the FPS cap so the game never artificially limits your monitor."),
        ],
    };
    let mut flags: Vec<String> = Vec::new();
    let mut explanations: Vec<LaunchOption> = Vec::new();
    for (flag, text) in rules {
        let rendered = flag.replace("{threads}", &threads.to_string());
        flags.push(rendered.clone());
        explanations.push(LaunchOption {
            flag: rendered,
            explanation: text.replace("{threads}", &threads.to_string()),
        });
    }
    // Legacy/32-bit engines get a heap hint sized to half of system RAM.
    if matches!(info.id.as_str(), "cs2" | "gtav" | "apex") {
        let mb = (ram_gb * 1024 / 2).clamp(2048, 8192);
        let heap = format!("-heapsize {}", mb);
        flags.push(heap.clone());
        explanations.push(LaunchOption {
            flag: heap,
            explanation: format!(
                "Reserves {} MB of memory for the engine, reducing allocation hitches.",
                mb
            ),
        });
    }
    LaunchOptions {
        game: info.id.clone(),
        game_name: info.name.clone(),
        threads,
        ram_gb,
        flags: flags.join(" "),
        explanations,
    }
}
