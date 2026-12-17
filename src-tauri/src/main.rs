#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

//! bleed v2.0.0 - native Rust + Tauri backend entry point.

mod auth;
mod catalog;
mod discord;
mod gametools;
mod hardware;
mod maintenance;
mod network;
mod store;
mod tweaks;

use catalog::{catalog, Category, Preset, Tweak};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::sync::Arc;
use tauri::menu::{Menu, MenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Manager, State, WindowEvent};

const CURRENT_VERSION: &str = "2.0.0";
const RELEASES_API: &str = "https://api.github.com/repos/NiriXD/bleed/releases/latest";
const RELEASES_PAGE: &str = "https://github.com/NiriXD/bleed/releases/latest";

type Shared = Arc<store::AppState>;

// ---------------------------------------------------------------------------
// Discord RPC sync
// ---------------------------------------------------------------------------
fn sync_rpc(state: &store::AppState) {
    let (enabled, boosting, details_override) = {
        let Ok(guard) = state.inner.lock() else { return };
        (
            guard.state.settings.discord_rpc,
            guard.boosting.clone(),
            guard.state.settings.free_tier,
        )
    };
    let _ = details_override;
    let sender = state.rpc.lock().ok().and_then(|g| g.clone());
    let Some(tx) = sender else { return };
    if !enabled {
        let _ = tx.send(discord::RpcCommand::Disable);
        return;
    }
    let snapshot = tweaks::status_snapshot(state);
    let active = snapshot.tweaks.values().filter(|v| **v).count();
    let total = snapshot.total_tweaks.max(1);
    let (details, state_line) = match &boosting {
        Some(info) if info.boost_active => (
            format!("Boosting {}", info.game),
            discord::boosting_state(&info.game, active, total),
        ),
        _ => ("bleed v2.0.0".to_string(), discord::idle_state(active, total)),
    };
    let _ = tx.send(discord::RpcCommand::Update {
        details,
        state: state_line,
    });
}

// ---------------------------------------------------------------------------
// Bootstrap payloads
// ---------------------------------------------------------------------------
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Bootstrap {
    pub version: String,
    pub admin: bool,
    pub hwid: String,
    pub license: auth::LicenseInfo,
    pub settings: store::Settings,
    pub watcher: gametools::WatcherStatus,
    pub timer_ms: f64,
    pub system: hardware::SystemInfo,
    pub data_dir: String,
    pub rpc_connected: bool,
}

#[tauri::command]
async fn get_bootstrap(state: State<'_, Shared>) -> Result<Bootstrap, String> {
    let st = state.inner().clone();
    tokio::task::spawn_blocking(move || {
        let license = {
            let guard = st.inner.lock().map_err(|_| "state lock failed".to_string())?;
            guard
                .license
                .clone()
                .unwrap_or_else(|| auth::free_license(auth::get_hwid(false), "Free tier"))
        };
        let (settings, timer_ms) = {
            let guard = st.inner.lock().map_err(|_| "state lock failed".to_string())?;
            (guard.state.settings.clone(), guard.timer_ms)
        };
        let system = hardware::collect_system_info();
        let watcher = gametools::current_status(&st);
        Ok(Bootstrap {
            version: CURRENT_VERSION.to_string(),
            admin: tweaks::is_admin(),
            hwid: license.hwid.clone(),
            license,
            settings,
            watcher,
            timer_ms: if timer_ms > 0.0 { timer_ms } else { system.timer_current_ms },
            system,
            data_dir: store::data_dir().to_string_lossy().to_string(),
            rpc_connected: true,
        })
    })
    .await
    .map_err(|e| e.to_string())?
}

#[derive(Clone, Debug, Serialize)]
struct CatalogPayload {
    tweaks: Vec<Tweak>,
    categories: Vec<Category>,
    presets: Vec<Preset>,
    safe_ids: Vec<String>,
    version: String,
}

#[tauri::command]
fn get_catalog() -> CatalogPayload {
    let cat = catalog();
    CatalogPayload {
        tweaks: cat.tweaks.clone(),
        categories: cat.categories.clone(),
        presets: cat.presets.values().cloned().collect(),
        safe_ids: cat.safe_ids.clone(),
        version: CURRENT_VERSION.to_string(),
    }
}

#[tauri::command]
async fn get_status(state: State<'_, Shared>) -> Result<tweaks::StatusSnapshot, String> {
    let st = state.inner().clone();
    tokio::task::spawn_blocking(move || tweaks::status_snapshot(&st))
        .await
        .map_err(|e| e.to_string())
}

#[tauri::command]
async fn get_system_info() -> Result<hardware::SystemInfo, String> {
    tokio::task::spawn_blocking(hardware::collect_system_info)
        .await
        .map_err(|e| e.to_string())
}

#[tauri::command]
async fn get_timer_ms() -> Result<f64, String> {
    Ok(hardware::timer_current_ms())
}

// ---------------------------------------------------------------------------
// Tweak commands
// ---------------------------------------------------------------------------
#[tauri::command]
async fn apply_tweak(state: State<'_, Shared>, id: String) -> Result<tweaks::OpResult, String> {
    let st = state.inner().clone();
    let result = tokio::task::spawn_blocking(move || {
        let res = tweaks::apply_tweak(&st, &id);
        res
    })
    .await
    .map_err(|e| e.to_string())?;
    sync_rpc(&state);
    Ok(result)
}

#[tauri::command]
async fn reset_tweak(state: State<'_, Shared>, id: String) -> Result<tweaks::OpResult, String> {
    let st = state.inner().clone();
    let result = tokio::task::spawn_blocking(move || tweaks::reset_single_tweak(&st, &id))
        .await
        .map_err(|e| e.to_string())?;
    sync_rpc(&state);
    Ok(result)
}

#[tauri::command]
async fn revert_all(state: State<'_, Shared>) -> Result<tweaks::OpResult, String> {
    let st = state.inner().clone();
    let result = tokio::task::spawn_blocking(move || tweaks::revert_all(&st))
        .await
        .map_err(|e| e.to_string())?;
    sync_rpc(&state);
    Ok(result)
}

#[tauri::command]
async fn apply_preset(
    state: State<'_, Shared>,
    preset: Value,
) -> Result<tweaks::OpResult, String> {
    let st = state.inner().clone();
    let result = tokio::task::spawn_blocking(move || tweaks::apply_preset(&st, &preset))
        .await
        .map_err(|e| e.to_string())?;
    sync_rpc(&state);
    Ok(result)
}

#[tauri::command]
async fn apply_ids(state: State<'_, Shared>, ids: Vec<String>, label: String) -> Result<tweaks::OpResult, String> {
    let st = state.inner().clone();
    let result = tokio::task::spawn_blocking(move || tweaks::apply_ids(&st, &ids, &label))
        .await
        .map_err(|e| e.to_string())?;
    sync_rpc(&state);
    Ok(result)
}

#[tauri::command]
fn export_profile(state: State<'_, Shared>) -> Result<tweaks::BleedProfile, String> {
    tweaks::export_profile(&state)
}

#[tauri::command]
async fn import_profile(state: State<'_, Shared>, json: String) -> Result<tweaks::OpResult, String> {
    let st = state.inner().clone();
    let result = tokio::task::spawn_blocking(move || tweaks::import_profile(&st, &json))
        .await
        .map_err(|e| e.to_string())??;
    sync_rpc(&state);
    Ok(result)
}

// ---------------------------------------------------------------------------
// Network Lab
// ---------------------------------------------------------------------------
#[tauri::command]
async fn ping_regions() -> Result<Vec<network::PingRow>, String> {
    Ok(network::ping_matrix().await)
}

#[tauri::command]
async fn dns_benchmark() -> Result<Vec<network::DnsRow>, String> {
    Ok(network::dns_benchmark().await)
}

#[tauri::command]
async fn adapter_dns_list() -> Result<Vec<network::AdapterDns>, String> {
    Ok(network::adapter_dns_list().await)
}

#[tauri::command]
async fn set_dns(servers: Vec<String>) -> Result<String, String> {
    tokio::task::spawn_blocking(move || network::set_dns(&servers))
        .await
        .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn reset_dhcp_dns() -> Result<String, String> {
    tokio::task::spawn_blocking(network::restore_dhcp_dns)
        .await
        .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn flush_dns_reset() -> Result<String, String> {
    tokio::task::spawn_blocking(network::flush_dns_and_reset)
        .await
        .map_err(|e| e.to_string())?
}

// ---------------------------------------------------------------------------
// Maintenance
// ---------------------------------------------------------------------------
#[tauri::command]
async fn scan_shader_caches() -> Result<Vec<maintenance::CacheEntry>, String> {
    tokio::task::spawn_blocking(maintenance::scan_shader_caches)
        .await
        .map_err(|e| e.to_string())
}

#[tauri::command]
async fn clean_shader_caches(paths: Option<Vec<String>>) -> Result<maintenance::CleanResult, String> {
    tokio::task::spawn_blocking(move || maintenance::clean_shader_caches(paths.as_deref()))
        .await
        .map_err(|e| e.to_string())
}

#[tauri::command]
async fn clean_temp_files() -> Result<maintenance::CleanResult, String> {
    tokio::task::spawn_blocking(maintenance::clean_temp_files)
        .await
        .map_err(|e| e.to_string())
}

#[tauri::command]
async fn purge_ram() -> Result<maintenance::RamPurgeResult, String> {
    tokio::task::spawn_blocking(maintenance::purge_working_sets)
        .await
        .map_err(|e| e.to_string())
}

#[tauri::command]
async fn purge_standby() -> Result<String, String> {
    tokio::task::spawn_blocking(maintenance::purge_standby_list)
        .await
        .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn scan_startup() -> Result<Vec<maintenance::StartupEntry>, String> {
    tokio::task::spawn_blocking(maintenance::scan_startup_entries)
        .await
        .map_err(|e| e.to_string())
}

#[tauri::command]
async fn restart_explorer() -> Result<String, String> {
    tokio::task::spawn_blocking(maintenance::restart_explorer)
        .await
        .map_err(|e| e.to_string())?
}

// ---------------------------------------------------------------------------
// Game Tools
// ---------------------------------------------------------------------------
#[tauri::command]
fn game_list() -> Vec<gametools::GameInfo> {
    gametools::supported_games()
}

#[tauri::command]
fn launch_options(game_id: String, threads: Option<u32>, ram_gb: Option<u32>) -> gametools::LaunchOptions {
    gametools::generate_launch_options(&game_id, threads, ram_gb)
}

#[tauri::command]
fn watcher_status(state: State<'_, Shared>) -> gametools::WatcherStatus {
    gametools::current_status(&state)
}

#[tauri::command]
async fn set_watcher(
    state: State<'_, Shared>,
    enabled: bool,
    custom_games: Option<Vec<String>>,
) -> Result<gametools::WatcherStatus, String> {
    let st = state.inner().clone();
    let status = tokio::task::spawn_blocking(move || gametools::set_watch_enabled(&st, enabled, custom_games))
        .await
        .map_err(|e| e.to_string())??;
    sync_rpc(&state);
    Ok(status)
}

// ---------------------------------------------------------------------------
// Auth / licensing
// ---------------------------------------------------------------------------
#[tauri::command]
fn license_status(state: State<'_, Shared>) -> Result<auth::LicenseInfo, String> {
    let guard = state.inner.lock().map_err(|_| "state lock failed".to_string())?;
    Ok(guard
        .license
        .clone()
        .unwrap_or_else(|| auth::free_license(auth::get_hwid(false), "Free tier")))
}

#[tauri::command]
async fn activate_key(state: State<'_, Shared>, key: String) -> Result<auth::LicenseInfo, String> {
    let info = auth::verify_key_remote(&key).await?;
    {
        let mut guard = state.inner.lock().map_err(|_| "state lock failed".to_string())?;
        guard.license = Some(info.clone());
        guard.state.settings.free_tier = false;
        let _ = store::save_state(&guard.state);
        store::push_log(&mut guard, "info", &format!("Pro licence activated ({})", info.key_masked));
    }
    sync_rpc(&state);
    Ok(info)
}

#[tauri::command]
fn deactivate_key(state: State<'_, Shared>) -> Result<auth::LicenseInfo, String> {
    let info = auth::deactivate();
    {
        let mut guard = state.inner.lock().map_err(|_| "state lock failed".to_string())?;
        guard.license = Some(info.clone());
        guard.state.settings.free_tier = true;
        let _ = store::save_state(&guard.state);
        store::push_log(&mut guard, "info", "Pro licence deactivated on this PC");
    }
    sync_rpc(&state);
    Ok(info)
}

// ---------------------------------------------------------------------------
// Settings + activity
// ---------------------------------------------------------------------------
#[tauri::command]
fn get_settings(state: State<'_, Shared>) -> Result<store::Settings, String> {
    let guard = state.inner.lock().map_err(|_| "state lock failed".to_string())?;
    Ok(guard.state.settings.clone())
}

#[tauri::command]
fn set_setting(state: State<'_, Shared>, key: String, value: bool) -> Result<store::Settings, String> {
    {
        let mut guard = state.inner.lock().map_err(|_| "state lock failed".to_string())?;
        match key.as_str() {
            "discord_rpc" => guard.state.settings.discord_rpc = value,
            "auto_restore" => guard.state.settings.auto_restore = value,
            "free_tier" => {
                if !value {
                    let active = guard.license.as_ref().map(|l| l.active).unwrap_or(false);
                    if !active {
                        return Err("Activate a Pro key before switching to the Pro tier.".to_string());
                    }
                }
                guard.state.settings.free_tier = value;
            }
            other => return Err(format!("Unknown setting: {}", other)),
        }
        store::save_state(&guard.state)?;
        store::push_log(&mut guard, "info", &format!("Setting {} set to {}", key, value));
    }
    sync_rpc(&state);
    let guard = state.inner.lock().map_err(|_| "state lock failed".to_string())?;
    Ok(guard.state.settings.clone())
}

#[derive(Clone, Debug, Serialize)]
struct ActivityPayload {
    log: Vec<store::LogEntry>,
    history: Vec<store::HistoryEntry>,
    journal_count: usize,
    log_path: String,
    data_dir: String,
}

#[tauri::command]
fn get_activity(state: State<'_, Shared>) -> Result<ActivityPayload, String> {
    let guard = state.inner.lock().map_err(|_| "state lock failed".to_string())?;
    Ok(ActivityPayload {
        log: guard.log.clone(),
        history: guard.history.clone(),
        journal_count: guard.journal.entries.len(),
        log_path: store::data_file("bleed.log").to_string_lossy().to_string(),
        data_dir: store::data_dir().to_string_lossy().to_string(),
    })
}

#[tauri::command]
fn clear_history(state: State<'_, Shared>) -> Result<(), String> {
    let mut guard = state.inner.lock().map_err(|_| "state lock failed".to_string())?;
    guard.history.clear();
    let _ = store::save_history(&guard.history);
    store::push_log(&mut guard, "info", "Activity history cleared");
    Ok(())
}

// ---------------------------------------------------------------------------
// Updater + links
// ---------------------------------------------------------------------------
#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct UpdateInfo {
    pub available: bool,
    pub current: String,
    pub latest: String,
    pub url: String,
    pub notes: String,
    pub published_at: String,
    pub error: String,
}

fn version_tuple(text: &str) -> (u64, u64, u64) {
    let cleaned = text.trim().trim_start_matches(['v', 'V']);
    let core = cleaned.split('-').next().unwrap_or(cleaned);
    let mut parts = core.split('.').map(|p| p.parse::<u64>().unwrap_or(0));
    (parts.next().unwrap_or(0), parts.next().unwrap_or(0), parts.next().unwrap_or(0))
}

#[tauri::command]
async fn check_update() -> Result<UpdateInfo, String> {
    let mut info = UpdateInfo {
        current: CURRENT_VERSION.to_string(),
        url: RELEASES_PAGE.to_string(),
        ..Default::default()
    };
    let client = match reqwest::Client::builder()
        .timeout(std::time::Duration::from_secs(8))
        .user_agent("bleed/2.0 (Windows)")
        .build()
    {
        Ok(c) => c,
        Err(e) => {
            info.error = e.to_string();
            return Ok(info);
        }
    };
    let response = match client
        .get(RELEASES_API)
        .header("Accept", "application/vnd.github+json")
        .send()
        .await
    {
        Ok(r) => r,
        Err(e) => {
            info.error = e.to_string();
            return Ok(info);
        }
    };
    if !response.status().is_success() {
        info.error = format!("GitHub returned HTTP {}", response.status().as_u16());
        return Ok(info);
    }
    let body = match response.json::<Value>().await {
        Ok(b) => b,
        Err(e) => {
            info.error = e.to_string();
            return Ok(info);
        }
    };
    let tag = body.get("tag_name").and_then(|v| v.as_str()).unwrap_or("").to_string();
    info.latest = tag.trim_start_matches(['v', 'V']).to_string();
    info.url = body
        .get("html_url")
        .and_then(|v| v.as_str())
        .unwrap_or(RELEASES_PAGE)
        .to_string();
    info.notes = body
        .get("body")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .chars()
        .take(1200)
        .collect();
    info.published_at = body
        .get("published_at")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .to_string();
    info.available = !info.latest.is_empty()
        && version_tuple(&info.latest) > version_tuple(CURRENT_VERSION);
    Ok(info)
}

#[tauri::command]
fn open_link(url: String) -> Result<(), String> {
    let allowed = ["https://getbleed.surge.sh", "https://github.com/NiriXD/bleed"];
    if !allowed.iter().any(|prefix| url.starts_with(prefix)) {
        return Err("That link is not on the bleed allowlist.".to_string());
    }
    store::hidden("cmd.exe")
        .args(["/d", "/s", "/c", "start", "", &url])
        .spawn()
        .map(|_| ())
        .map_err(|e| e.to_string())
}

// ---------------------------------------------------------------------------
// Window helpers
// ---------------------------------------------------------------------------
#[tauri::command]
fn minimize_to_tray(window: tauri::WebviewWindow) -> Result<(), String> {
    window.hide().map_err(|e| e.to_string())
}

#[tauri::command]
fn show_main_window(app: AppHandle) -> Result<(), String> {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.show();
        let _ = window.unminimize();
        let _ = window.set_focus();
    }
    Ok(())
}

#[tauri::command]
fn quit_app(app: AppHandle) {
    app.exit(0);
}

// ---------------------------------------------------------------------------
// App entry point
// ---------------------------------------------------------------------------
#[cfg_attr(mobile, tauri::mobile_entry_point)]
fn run() {
    let state: Shared = Arc::new(store::AppState::new());

    tauri::Builder::default()
        .manage(state.clone())
        .invoke_handler(tauri::generate_handler![
            get_bootstrap,
            get_catalog,
            get_status,
            get_system_info,
            get_timer_ms,
            apply_tweak,
            reset_tweak,
            revert_all,
            apply_preset,
            apply_ids,
            export_profile,
            import_profile,
            ping_regions,
            dns_benchmark,
            adapter_dns_list,
            set_dns,
            reset_dhcp_dns,
            flush_dns_reset,
            scan_shader_caches,
            clean_shader_caches,
            clean_temp_files,
            purge_ram,
            purge_standby,
            scan_startup,
            restart_explorer,
            game_list,
            launch_options,
            watcher_status,
            set_watcher,
            license_status,
            activate_key,
            deactivate_key,
            get_settings,
            set_setting,
            get_activity,
            clear_history,
            check_update,
            open_link,
            minimize_to_tray,
            show_main_window,
            quit_app
        ])
        .setup(move |app| {
            // Discord RPC worker.
            let rpc_tx = discord::spawn_worker();
            if let Ok(mut slot) = state.rpc.lock() {
                *slot = Some(rpc_tx);
            }
            // Load licence cache + timer state.
            {
                let mut guard = state.inner.lock().map_err(|_| "state lock failed")?;
                guard.license = Some(
                    auth::load_cached_license()
                        .unwrap_or_else(|| auth::free_license(auth::get_hwid(false), "Free tier")),
                );
                guard.timer_ms = hardware::timer_current_ms();
            }
            // Game watcher background task.
            gametools::spawn_watcher(state.clone());
            // Initial Rich Presence push.
            let state_for_rpc = state.clone();
            tauri::async_runtime::spawn(async move {
                tokio::time::sleep(std::time::Duration::from_millis(900)).await;
                let st = state_for_rpc.clone();
                let _ = tokio::task::spawn_blocking(move || sync_rpc(&st)).await;
            });

            // System tray icon with Show / Quit.
            let show_item = MenuItem::with_id(app, "tray_show", "Show bleed", true, None::<&str>)?;
            let quit_item = MenuItem::with_id(app, "tray_quit", "Quit bleed", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&show_item, &quit_item])?;
            let mut tray = TrayIconBuilder::with_id("bleed-tray")
                .tooltip("bleed v2.0.0")
                .menu(&menu)
                .show_menu_on_left_click(false)
                .on_menu_event(|app, event| match event.id.as_ref() {
                    "tray_show" => {
                        if let Some(window) = app.get_webview_window("main") {
                            let _ = window.show();
                            let _ = window.unminimize();
                            let _ = window.set_focus();
                        }
                    }
                    "tray_quit" => {
                        app.exit(0);
                    }
                    _ => {}
                })
                .on_tray_icon_event(|tray, event| {
                    if let TrayIconEvent::Click {
                        button: MouseButton::Left,
                        button_state: MouseButtonState::Up,
                        ..
                    } = event
                    {
                        let app = tray.app_handle();
                        if let Some(window) = app.get_webview_window("main") {
                            let _ = window.show();
                            let _ = window.unminimize();
                            let _ = window.set_focus();
                        }
                    }
                });
            if let Some(icon) = app.default_window_icon() {
                tray = tray.icon(icon.clone());
            }
            let _ = tray.build(app);

            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                // Closing hides to tray; quit from the tray menu instead.
                api.prevent_close();
                let _ = window.hide();
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running bleed");
}

fn main() {
    run();
}
