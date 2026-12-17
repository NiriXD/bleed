//! Cleanup and maintenance helpers shared by the tweak engine and the
//! Startup & Shader Cleaner view: GPU shader cache scanner/purger, Temp cleaner,
//! working-set RAM purge, standby list purge and startup impact auditor.

use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::ffi::c_void;
use std::fs;
use std::path::{Path, PathBuf};
use sysinfo::{ProcessesToUpdate, System};
use winreg::enums::*;
use winreg::RegKey;

// ---------------------------------------------------------------------------
// Privilege + process memory FFI
// ---------------------------------------------------------------------------
#[repr(C)]
struct Luid {
    low: u32,
    high: i32,
}

#[repr(C)]
struct LuidAndAttributes {
    luid: Luid,
    attributes: u32,
}

#[repr(C)]
struct TokenPrivileges {
    count: u32,
    privileges: [LuidAndAttributes; 1],
}

#[link(name = "advapi32")]
extern "system" {
    fn OpenProcessToken(process: *mut c_void, access: u32, token: *mut *mut c_void) -> i32;
    fn LookupPrivilegeValueW(system: *const u16, name: *const u16, luid: *mut Luid) -> i32;
    fn AdjustTokenPrivileges(
        token: *mut c_void,
        disable_all: i32,
        new_state: *const TokenPrivileges,
        buffer_length: u32,
        prev_state: *mut c_void,
        return_length: *mut u32,
    ) -> i32;
}

#[link(name = "kernel32")]
extern "system" {
    fn GetCurrentProcess() -> *mut c_void;
    fn CloseHandle(handle: *mut c_void) -> i32;
    fn OpenProcess(access: u32, inherit: i32, pid: u32) -> *mut c_void;
    fn K32EmptyWorkingSet(process: *mut c_void) -> i32;
}

#[link(name = "ntdll")]
extern "system" {
    fn NtSetSystemInformation(class: u32, info: *mut c_void, length: u32) -> i32;
}

fn wide(text: &str) -> Vec<u16> {
    text.encode_utf16().chain(std::iter::once(0)).collect()
}

pub fn enable_privilege(name: &str) -> bool {
    let mut token: *mut c_void = std::ptr::null_mut();
    unsafe {
        if OpenProcessToken(GetCurrentProcess(), 0x0020 | 0x0008, &mut token) == 0 {
            return false;
        }
        let mut luid = Luid { low: 0, high: 0 };
        let wname = wide(name);
        if LookupPrivilegeValueW(std::ptr::null(), wname.as_ptr(), &mut luid) == 0 {
            CloseHandle(token);
            return false;
        }
        let tp = TokenPrivileges {
            count: 1,
            privileges: [LuidAndAttributes {
                luid,
                attributes: 0x0000_0002,
            }],
        };
        let ok = AdjustTokenPrivileges(token, 0, &tp, 0, std::ptr::null_mut(), std::ptr::null_mut());
        CloseHandle(token);
        ok != 0
    }
}

// ---------------------------------------------------------------------------
// Shader caches
// ---------------------------------------------------------------------------
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct CacheEntry {
    pub vendor: String,
    pub label: String,
    pub path: String,
    pub bytes: u64,
    pub files: u64,
    pub exists: bool,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct CleanResult {
    pub freed_bytes: u64,
    pub removed: u64,
    pub skipped: u64,
    pub message: String,
}

fn local_app_data() -> PathBuf {
    std::env::var_os("LOCALAPPDATA")
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from(r"C:\Users\Public"))
}

fn shader_roots() -> Vec<(String, String, PathBuf)> {
    let base = local_app_data();
    [
        ("NVIDIA", "NVIDIA DXCache", base.join(r"NVIDIA\DXCache")),
        ("NVIDIA", "NVIDIA GLCache", base.join(r"NVIDIA\GLCache")),
        ("NVIDIA", "NVIDIA NV_Cache", base.join(r"NVIDIA Corporation\NV_Cache")),
        ("AMD", "AMD DxCache", base.join(r"AMD\DxCache")),
        ("AMD", "AMD VkCache", base.join(r"AMD\VkCache")),
        ("AMD", "AMD GLCache", base.join(r"AMD\GLCache")),
        ("Intel", "Intel ShaderCache", base.join(r"Intel\ShaderCache")),
        ("Intel", "Intel GraphicsCache", base.join(r"Intel\GraphicsCache")),
        ("DirectX", "DirectX Shader Cache", base.join(r"D3DSCache")),
        ("DirectX", "DirectX Pipeline Cache", base.join(r"DirectXShaderCache")),
        ("DirectX", "Microsoft DirectX Shader Cache", base.join(r"Microsoft\DirectX Shader Cache")),
    ]
    .into_iter()
    .map(|(vendor, label, path)| (vendor.to_string(), label.to_string(), path))
    .collect()
}

fn dir_stats(path: &Path) -> (u64, u64) {
    let mut bytes = 0u64;
    let mut files = 0u64;
    let mut stack = vec![path.to_path_buf()];
    while let Some(dir) = stack.pop() {
        let Ok(entries) = fs::read_dir(&dir) else { continue };
        for entry in entries.flatten() {
            let Ok(meta) = entry.metadata() else { continue };
            if meta.is_dir() {
                stack.push(entry.path());
            } else {
                bytes += meta.len();
                files += 1;
            }
        }
    }
    (bytes, files)
}

pub fn scan_shader_caches() -> Vec<CacheEntry> {
    let mut out = Vec::new();
    for (vendor, label, path) in shader_roots() {
        let exists = path.is_dir();
        let (bytes, files) = if exists { dir_stats(&path) } else { (0, 0) };
        out.push(CacheEntry {
            vendor,
            label,
            path: path.to_string_lossy().to_string(),
            bytes,
            files,
            exists,
        });
    }
    out
}

fn clean_dir(directory: &Path) -> (u64, u64, u64) {
    let mut freed = 0u64;
    let mut removed = 0u64;
    let mut skipped = 0u64;
    if !directory.is_dir() {
        return (0, 0, 0);
    }
    let mut files: Vec<PathBuf> = Vec::new();
    let mut dirs: Vec<PathBuf> = Vec::new();
    let mut stack = vec![directory.to_path_buf()];
    while let Some(dir) = stack.pop() {
        let Ok(entries) = fs::read_dir(&dir) else { continue };
        for entry in entries.flatten() {
            let path = entry.path();
            let Ok(meta) = entry.metadata() else { continue };
            if meta.is_dir() {
                stack.push(path.clone());
                dirs.push(path);
            } else {
                files.push(path);
            }
        }
    }
    for file in files {
        let size = fs::metadata(&file).map(|m| m.len()).unwrap_or(0);
        match fs::remove_file(&file) {
            Ok(_) => {
                freed += size;
                removed += 1;
            }
            Err(_) => skipped += 1,
        }
    }
    // Remove now-empty subdirectories, deepest first.
    dirs.sort_by_key(|p| std::cmp::Reverse(p.components().count()));
    for dir in dirs {
        let _ = fs::remove_dir(&dir);
    }
    (freed, removed, skipped)
}

/// Clean GPU shader caches. When `paths` is None every known cache is cleaned.
pub fn clean_shader_caches(paths: Option<&[String]>) -> CleanResult {
    let mut freed = 0u64;
    let mut removed = 0u64;
    let mut skipped = 0u64;
    let mut cleanable = 0;
    for (_vendor, _label, path) in shader_roots() {
        if let Some(list) = paths {
            let key = path.to_string_lossy().to_lowercase();
            if !list.iter().any(|p| p.to_lowercase() == key) {
                continue;
            }
        }
        if !path.is_dir() {
            continue;
        }
        cleanable += 1;
        let (f, r, s) = clean_dir(&path);
        freed += f;
        removed += r;
        skipped += s;
    }
    let message = if removed == 0 {
        if cleanable == 0 {
            "No shader caches found on this PC.".to_string()
        } else {
            "Nothing to clean - shader caches are already tidy.".to_string()
        }
    } else if skipped > 0 {
        format!(
            "Removed {} files ({:.1} MB freed). {} file(s) were in use and skipped.",
            removed,
            freed as f64 / 1_048_576.0,
            skipped
        )
    } else {
        format!(
            "Removed {} files and freed {:.1} MB of shader cache.",
            removed,
            freed as f64 / 1_048_576.0
        )
    };
    CleanResult {
        freed_bytes: freed,
        removed,
        skipped,
        message,
    }
}

fn temp_dirs(include_explorer: bool) -> Vec<PathBuf> {
    let local = local_app_data();
    let windir = std::env::var_os("WINDIR")
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from(r"C:\Windows"));
    let mut dirs = vec![
        std::env::temp_dir(),
        windir.join("Temp"),
    ];
    if include_explorer {
        dirs.push(local.join(r"Microsoft\Windows\Explorer"));
        dirs.push(local.join(r"Microsoft\Windows\INetCache"));
    }
    dirs.push(local.join(r"D3DSCache"));
    dirs.push(local.join(r"Microsoft\DirectX Shader Cache"));
    dirs.push(local.join(r"NVIDIA\DXCache"));
    dirs.push(local.join(r"NVIDIA\GLCache"));
    dirs.push(local.join(r"AMD\DxCache"));
    dirs.push(local.join(r"AMD\DxcCache"));
    dirs.push(local.join(r"Intel\ShaderCache"));
    dirs
}

/// Clean Windows Temp, Explorer/INet caches and shader caches (the legacy
/// `temp_clean` one-shot tweak).
pub fn clean_temp_files() -> CleanResult {
    let mut freed = 0u64;
    let mut removed = 0u64;
    let mut skipped = 0u64;
    for dir in temp_dirs(true) {
        let (f, r, s) = clean_dir(&dir);
        freed += f;
        removed += r;
        skipped += s;
    }
    let message = if removed == 0 {
        "Nothing to clean - caches are already tidy.".to_string()
    } else {
        format!(
            "Removed {} files ({:.1} MB freed). {} file(s) in use were skipped.",
            removed,
            freed as f64 / 1_048_576.0,
            skipped
        )
    };
    CleanResult {
        freed_bytes: freed,
        removed,
        skipped,
        message,
    }
}

// ---------------------------------------------------------------------------
// RAM purge
// ---------------------------------------------------------------------------
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct RamPurgeResult {
    pub ok: bool,
    pub processes_trimmed: u32,
    pub processes_total: u32,
    pub before_percent: f64,
    pub after_percent: f64,
    pub freed_mb: f64,
    pub message: String,
}

fn memory_snapshot() -> (f64, f64, f64) {
    let mut sys = System::new();
    sys.refresh_memory();
    let total = sys.total_memory() as f64;
    let used = sys.used_memory() as f64;
    let pct = if total > 0.0 { used / total * 100.0 } else { 0.0 };
    (pct, total / 1_048_576.0, used / 1_048_576.0)
}

/// Trim every accessible process working set via EmptyWorkingSet.
pub fn purge_working_sets() -> RamPurgeResult {
    let (before_pct, _total_mb, before_used_mb) = memory_snapshot();
    let _ = enable_privilege("SeDebugPrivilege");
    let _ = enable_privilege("SeProfileSingleProcessPrivilege");
    let mut sys = System::new();
    sys.refresh_processes(ProcessesToUpdate::All, true);
    let mut trimmed = 0u32;
    let mut total = 0u32;
    let mut seen = std::collections::HashSet::new();
    for (_pid, process) in sys.processes() {
        let pid = process.pid().as_u32();
        if pid == 0 || !seen.insert(pid) {
            continue;
        }
        total += 1;
        unsafe {
            // PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_SET_QUOTA
            let handle = OpenProcess(0x1000 | 0x0100, 0, pid);
            if !handle.is_null() {
                if K32EmptyWorkingSet(handle) != 0 {
                    trimmed += 1;
                }
                CloseHandle(handle);
            }
        }
    }
    // Give the memory manager a moment to settle before sampling again.
    std::thread::sleep(std::time::Duration::from_millis(350));
    let (after_pct, _t, after_used_mb) = memory_snapshot();
    let freed_mb = (before_used_mb - after_used_mb).max(0.0);
    let message = if trimmed == 0 {
        "Could not trim any process working sets - run bleed as administrator.".to_string()
    } else {
        format!(
            "Trimmed {} of {} processes. RAM in use {:.1}% -> {:.1}% (about {:.0} MB released).",
            trimmed, total, before_pct, after_pct, freed_mb
        )
    };
    RamPurgeResult {
        ok: trimmed > 0,
        processes_trimmed: trimmed,
        processes_total: total,
        before_percent: before_pct,
        after_percent: after_pct,
        freed_mb,
        message,
    }
}

/// Empty the Windows standby memory list (MemoryPurgeStandbyList = 4).
pub fn purge_standby_list() -> Result<String, String> {
    if !enable_privilege("SeProfileSingleProcessPrivilege") {
        // Keep going: the privilege may already be granted to Administrators.
    }
    let mut command: u32 = 4;
    let status = unsafe {
        NtSetSystemInformation(
            80,
            &mut command as *mut u32 as *mut c_void,
            std::mem::size_of::<u32>() as u32,
        )
    };
    if status < 0 {
        return Err(format!(
            "Standby list purge was refused by Windows (NTSTATUS 0x{:08X}).",
            status as u32
        ));
    }
    Ok("Standby memory list purged.".to_string())
}

// ---------------------------------------------------------------------------
// Startup impact auditor
// ---------------------------------------------------------------------------
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct StartupEntry {
    pub id: String,
    pub name: String,
    pub command: String,
    pub hive: String,
    pub key_path: String,
    pub scope: String,
    pub exists: bool,
    pub impact: String,
    pub impact_score: u32,
    pub reason: String,
    pub publisher: String,
}

const HIGH_IMPACT: &[(&str, &str)] = &[
    ("discord", "Electron app with heavy background usage"),
    ("edge", "Browser preload keeps background processes alive"),
    ("msedge", "Browser preload keeps background processes alive"),
    ("onedrive", "Cloud sync runs continuously in the background"),
    ("adobe", "Creative Cloud services run continuously"),
    ("creative", "Creative Cloud services run continuously"),
    ("icue", "Peripheral RGB service polls devices constantly"),
    ("rgb", "RGB lighting service polls devices constantly"),
    ("razer", "Peripheral suite runs multiple background services"),
    ("synapse", "Peripheral suite runs multiple background services"),
    ("gigabyte", "Motherboard utility runs background helpers"),
    ("msi", "Vendor utility runs background helpers"),
    ("aura", "Lighting service runs in the background"),
    ("nvidia", "GPU helper/overlay runs in the background"),
    ("overwolf", "Game overlay runs continuously"),
    ("epic", "Launcher preloads and keeps helpers alive"),
    ("webhelper", "Chromium helper processes stay resident"),
    ("dropbox", "Cloud sync runs continuously in the background"),
    ("spotify", "Music client preloads on sign-in"),
    ("steam", "Launcher preloads on sign-in"),
    ("teamviewer", "Remote access agent runs continuously"),
    ("skype", "Chat client preloads on sign-in"),
    ("teams", "Chat client preloads on sign-in"),
    ("docker", "Container runtime keeps a VM resident"),
    ("wallpaper", "Wallpaper engine renders continuously"),
];

const MEDIUM_IMPACT: &[(&str, &str)] = &[
    ("update", "Updater checks run in the background"),
    ("helper", "Background helper process"),
    ("launcher", "Launcher preloads at sign-in"),
    ("tray", "Resident tray utility"),
    ("cloud", "Sync client"),
    ("sync", "Sync client"),
    ("security", "Security helper"),
    ("driver", "Vendor helper"),
    ("service", "Background service"),
    ("monitor", "Hardware monitor polls sensors"),
];

fn impact_of(name: &str, command: &str) -> (String, u32, String, String) {
    let hay = format!("{} {}", name, command).to_lowercase();
    let mut score = 0u32;
    let mut reason = String::new();
    for (kw, why) in HIGH_IMPACT {
        if hay.contains(kw) {
            score += 3;
            if reason.is_empty() {
                reason = why.to_string();
            }
            break;
        }
    }
    if score == 0 {
        for (kw, why) in MEDIUM_IMPACT {
            if hay.contains(kw) {
                score += 1;
                reason = why.to_string();
                break;
            }
        }
    }
    let level = if score >= 3 {
        "high"
    } else if score >= 1 {
        "medium"
    } else {
        "low"
    };
    if reason.is_empty() {
        reason = if command.trim().is_empty() {
            "Entry has no command line".to_string()
        } else {
            "Small single-purpose entry".to_string()
        };
    }
    let publisher = exe_from_command(command)
        .and_then(|p| {
            Path::new(&p)
                .file_stem()
                .map(|s| s.to_string_lossy().to_string())
        })
        .unwrap_or_else(|| "Unknown".to_string());
    (level.to_string(), score, reason, publisher)
}

pub fn exe_from_command(command: &str) -> Option<String> {
    let trimmed = command.trim();
    if trimmed.is_empty() {
        return None;
    }
    if let Some(rest) = trimmed.strip_prefix('"') {
        if let Some(end) = rest.find('"') {
            return Some(rest[..end].to_string());
        }
    }
    let lower = trimmed.to_lowercase();
    if let Some(idx) = lower.find(".exe") {
        return Some(trimmed[..idx + 4].to_string());
    }
    if let Some(idx) = lower.find(".bat") {
        return Some(trimmed[..idx + 4].to_string());
    }
    if let Some(idx) = lower.find(".cmd") {
        return Some(trimmed[..idx + 4].to_string());
    }
    trimmed.split_whitespace().next().map(|s| s.to_string())
}

fn startup_sources() -> Vec<(RegKey, &'static str, &'static str, &'static str)> {
    vec![
        (
            RegKey::predef(HKEY_CURRENT_USER),
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            "HKCU",
            "Current user",
        ),
        (
            RegKey::predef(HKEY_LOCAL_MACHINE),
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run",
            "HKLM",
            "All users",
        ),
        (
            RegKey::predef(HKEY_LOCAL_MACHINE),
            r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run",
            "HKLM",
            "All users (32-bit)",
        ),
        (
            RegKey::predef(HKEY_CURRENT_USER),
            r"Software\Microsoft\Windows\CurrentVersion\RunOnce",
            "HKCU",
            "Current user (once)",
        ),
        (
            RegKey::predef(HKEY_LOCAL_MACHINE),
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\RunOnce",
            "HKLM",
            "All users (once)",
        ),
    ]
}

pub fn scan_startup_entries() -> Vec<StartupEntry> {
    let mut out: Vec<StartupEntry> = Vec::new();
    let mut seen: HashMap<String, usize> = HashMap::new();
    for (root, path, hive, scope) in startup_sources() {
        let Ok(key) = root.open_subkey_with_flags(path, KEY_READ) else { continue };
        for item in key.enum_values().flatten() {
            let (name, value) = item;
            let command = match &value.vtype {
                t if *t == REG_SZ || *t == REG_EXPAND_SZ => {
                    value.to_string()
                }
                _ => String::new(),
            };
            let (impact, score, reason, publisher) = impact_of(&name, &command);
            let dedupe = format!("{}|{}", path, name).to_lowercase();
            if seen.contains_key(&dedupe) {
                continue;
            }
            let id = format!("{}|{}", path, name);
            seen.insert(dedupe, out.len());
            out.push(StartupEntry {
                id,
                name,
                command,
                hive: hive.to_string(),
                key_path: path.to_string(),
                scope: scope.to_string(),
                exists: true,
                impact,
                impact_score: score,
                reason,
                publisher,
            });
        }
    }
    // Startup folders: report files that auto-run at sign-in.
    let roaming = std::env::var_os("APPDATA").map(PathBuf::from);
    let program_data = std::env::var_os("PROGRAMDATA").map(PathBuf::from);
    let folders = [
        roaming.map(|p| p.join(r"Microsoft\Windows\Start Menu\Programs\Startup")),
        program_data.map(|p| p.join(r"Microsoft\Windows\Start Menu\Programs\Startup")),
    ];
    for (idx, folder) in folders.into_iter().flatten().enumerate() {
        let Ok(entries) = fs::read_dir(&folder) else { continue };
        for entry in entries.flatten() {
            let path = entry.path();
            if !path.is_file() {
                continue;
            }
            if path
                .file_name()
                .map(|n| n.to_string_lossy().eq_ignore_ascii_case("desktop.ini"))
                .unwrap_or(false)
            {
                continue;
            }
            let name = path
                .file_name()
                .map(|n| n.to_string_lossy().to_string())
                .unwrap_or_default();
            let command = path.to_string_lossy().to_string();
            let (impact, score, reason, publisher) = impact_of(&name, &command);
            out.push(StartupEntry {
                id: format!("folder|{}|{}", idx, name),
                name,
                command,
                hive: if idx == 0 { "HKCU" } else { "HKLM" }.to_string(),
                key_path: folder.to_string_lossy().to_string(),
                scope: "Startup folder".to_string(),
                exists: true,
                impact,
                impact_score: score,
                reason,
                publisher,
            });
        }
    }
    out.sort_by(|a, b| {
        b.impact_score
            .cmp(&a.impact_score)
            .then_with(|| a.name.to_lowercase().cmp(&b.name.to_lowercase()))
    });
    out
}

// ---------------------------------------------------------------------------
// Explorer restart
// ---------------------------------------------------------------------------
pub fn restart_explorer() -> Result<String, String> {
    let mut sys = System::new();
    sys.refresh_processes(ProcessesToUpdate::All, true);
    let mut killed = 0u32;
    for (_pid, process) in sys.processes() {
        if process.name().eq_ignore_ascii_case("explorer.exe") {
            if process.kill() {
                killed += 1;
            }
        }
    }
    std::thread::sleep(std::time::Duration::from_millis(900));
    let started = crate::store::hidden("explorer.exe").spawn();
    match started {
        Ok(_) => Ok(format!(
            "Restarted Windows Explorer ({} process{} refreshed).",
            killed,
            if killed == 1 { "" } else { "es" }
        )),
        Err(e) => Err(format!("Explorer was stopped but could not be relaunched: {}", e)),
    }
}
