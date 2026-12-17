//! Hardware and kernel telemetry: clean CPU marketing name, multi-adapter GPU
//! probe, RAM, OS build, system drive and real-time NtQueryTimerResolution.

use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::ffi::c_void;
use sysinfo::{Disks, System};
use winreg::enums::*;
use winreg::RegKey;

#[link(name = "ntdll")]
extern "system" {
    fn NtQueryTimerResolution(minimum: *mut u32, maximum: *mut u32, current: *mut u32) -> i32;
    fn NtSetTimerResolution(desired: u32, set: u8, current: *mut u32) -> i32;
}

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct GpuInfo {
    pub name: String,
    pub vram_gb: f64,
}

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct SystemInfo {
    pub cpu: String,
    pub logical_cpus: u32,
    pub physical_cpus: Option<u32>,
    pub gpus: Vec<GpuInfo>,
    pub ram_total_gb: f64,
    pub ram_available_gb: f64,
    pub ram_used_percent: f64,
    pub os_name: String,
    pub os_build: String,
    pub disk_total_gb: f64,
    pub disk_free_gb: f64,
    pub timer_current_ms: f64,
    pub timer_min_ms: f64,
    pub timer_max_ms: f64,
    pub services: u32,
    pub processes: u32,
    pub hostname: String,
    pub specs_text: String,
}

fn collapse_ws(input: &str) -> String {
    input.split_whitespace().collect::<Vec<_>>().join(" ")
}

pub fn cpu_name() -> String {
    let hklm = RegKey::predef(HKEY_LOCAL_MACHINE);
    if let Ok(key) = hklm.open_subkey_with_flags(
        r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
        KEY_READ,
    ) {
        if let Ok(raw) = key.get_raw_value("ProcessorNameString") {
            let bytes: Vec<u8> = raw.bytes;
            let mut utf16: Vec<u16> = bytes
                .chunks_exact(2)
                .map(|c| u16::from_le_bytes([c[0], c[1]]))
                .collect();
            while utf16.last() == Some(&0) {
                utf16.pop();
            }
            let name = String::from_utf16_lossy(&utf16);
            let clean = collapse_ws(&name);
            if !clean.is_empty() {
                return clean;
            }
        }
    }
    let mut sys = System::new();
    sys.refresh_cpu_all();
    let brand = sys.cpus().first().map(|c| c.brand().to_string()).unwrap_or_default();
    collapse_ws(&brand)
}

fn decode_reg_string(bytes: &[u8]) -> String {
    let utf16: Vec<u16> = bytes
        .chunks_exact(2)
        .map(|c| u16::from_le_bytes([c[0], c[1]]))
        .collect();
    String::from_utf16_lossy(&utf16).trim_end_matches('\0').to_string()
}

fn reg_u64(bytes: &[u8], reg_type: u32) -> Option<u64> {
    match reg_type {
        x if x == REG_DWORD as u32 => {
            if bytes.len() >= 4 {
                Some(u32::from_le_bytes([bytes[0], bytes[1], bytes[2], bytes[3]]) as u64)
            } else {
                None
            }
        }
        x if x == REG_QWORD as u32 => {
            if bytes.len() >= 8 {
                let mut arr = [0u8; 8];
                arr.copy_from_slice(&bytes[..8]);
                Some(u64::from_le_bytes(arr))
            } else {
                None
            }
        }
        _ => {
            if bytes.len() == 8 {
                let mut arr = [0u8; 8];
                arr.copy_from_slice(&bytes[..8]);
                Some(u64::from_le_bytes(arr))
            } else if bytes.len() == 4 {
                Some(u32::from_le_bytes([bytes[0], bytes[1], bytes[2], bytes[3]]) as u64)
            } else {
                None
            }
        }
    }
}

pub fn gpu_adapters() -> Vec<GpuInfo> {
    let mut adapters: Vec<GpuInfo> = Vec::new();
    let hklm = RegKey::predef(HKEY_LOCAL_MACHINE);
    if let Ok(class) = hklm.open_subkey_with_flags(
        r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}",
        KEY_READ,
    ) {
        let mut names: Vec<String> = class.enum_keys().filter_map(|k| k.ok()).collect();
        names.sort();
        for sub in names {
            if sub.len() != 4 || !sub.chars().all(|c| c.is_ascii_digit()) {
                continue;
            }
            let Ok(key) = class.open_subkey_with_flags(&sub, KEY_READ) else {
                continue;
            };
            let name = key
                .get_value::<String, _>("DriverDesc")
                .ok()
                .map(|s| collapse_ws(&s))
                .unwrap_or_default();
            if name.is_empty() {
                continue;
            }
            let mut vram: Option<u64> = None;
            for value_name in ["HardwareInformation.qwMemorySize", "HardwareInformation.MemorySize"] {
                if let Ok(raw) = key.get_raw_value(value_name) {
                    if let Some(bytes) = reg_u64(&raw.bytes, raw.vtype as u32) {
                        vram = Some(bytes);
                        break;
                    }
                }
            }
            let existing = adapters.iter().any(|a| a.name.eq_ignore_ascii_case(&name));
            if !existing {
                adapters.push(GpuInfo {
                    name,
                    vram_gb: vram.map(|b| b as f64 / 1_073_741_824.0).unwrap_or(0.0),
                });
            }
        }
    }
    if adapters.is_empty() {
        // Fallback: WMI/CIM probe returns every physical and virtual adapter.
        let script = "Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | Select-Object Name,AdapterRAM | ConvertTo-Json -Compress";
        if let Ok(out) = crate::store::hidden("powershell")
            .args(["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script])
            .output()
        {
            let text = String::from_utf8_lossy(&out.stdout);
            if let Ok(value) = serde_json::from_str::<serde_json::Value>(text.trim()) {
                let items: Vec<&serde_json::Value> = match &value {
                    serde_json::Value::Array(a) => a.iter().collect(),
                    serde_json::Value::Object(_) => vec![&value],
                    _ => Vec::new(),
                };
                for item in items {
                    let name = item.get("Name").and_then(|v| v.as_str()).unwrap_or("").trim().to_string();
                    if name.is_empty() {
                        continue;
                    }
                    let ram = item.get("AdapterRAM").and_then(|v| v.as_u64()).unwrap_or(0);
                    adapters.push(GpuInfo {
                        name,
                        vram_gb: ram as f64 / 1_073_741_824.0,
                    });
                }
            }
        }
    }
    adapters
}

pub fn query_timer_resolution() -> (f64, f64, f64) {
    let mut min: u32 = 0;
    let mut max: u32 = 0;
    let mut cur: u32 = 0;
    let status = unsafe { NtQueryTimerResolution(&mut min, &mut max, &mut cur) };
    if status < 0 || cur == 0 {
        return (15.625, 0.5, 15.625);
    }
    let min_ms = min as f64 / 10_000.0;
    let max_ms = max as f64 / 10_000.0;
    let cur_ms = cur as f64 / 10_000.0;
    (cur_ms, min_ms, max_ms)
}

pub fn timer_current_ms() -> f64 {
    query_timer_resolution().0
}

/// Lock the system timer to its finest resolution (0.5 ms = 5000 * 100ns).
pub fn set_timer_resolution_ms(desired_ms: f64) -> f64 {
    let mut cur: u32 = 0;
    let desired = if desired_ms <= 0.0 {
        5000
    } else {
        (desired_ms * 10_000.0).round() as u32
    };
    unsafe {
        NtSetTimerResolution(desired, 1, &mut cur);
    }
    timer_current_ms()
}

pub fn reset_timer_resolution() -> f64 {
    // Query without holding a request; Windows returns to its default once no
    // process keeps an elevated resolution request.
    let mut cur: u32 = 0;
    let (_, max_ms, _) = query_timer_resolution();
    let desired = (max_ms * 10_000.0).round() as u32;
    unsafe {
        NtSetTimerResolution(desired, 0, &mut cur);
    }
    timer_current_ms()
}

pub fn count_services() -> u32 {
    let mut count = 0u32;
    let hklm = RegKey::predef(HKEY_LOCAL_MACHINE);
    if let Ok(services) = hklm.open_subkey_with_flags(r"SYSTEM\CurrentControlSet\Services", KEY_READ) {
        for name in services.enum_keys().filter_map(|k| k.ok()) {
            if let Ok(key) = services.open_subkey_with_flags(&name, KEY_READ) {
                if let Ok(start) = key.get_value::<u32, _>("Start") {
                    // 2 = Automatic, 0/1 = boot/system drivers (still active services)
                    if start == 2 {
                        count += 1;
                    }
                }
            }
        }
    }
    count
}

pub fn os_info() -> (String, String) {
    let hklm = RegKey::predef(HKEY_LOCAL_MACHINE);
    let key = hklm
        .open_subkey_with_flags(r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", KEY_READ)
        .ok();
    let (product, build, ubr, display_version, edition) = match key {
        Some(k) => (
            k.get_value::<String, _>("ProductName").unwrap_or_default(),
            k.get_value::<String, _>("CurrentBuildNumber")
                .or_else(|_| k.get_value::<String, _>("CurrentBuild"))
                .unwrap_or_default(),
            k.get_value::<u32, _>("UBR").ok(),
            k.get_value::<String, _>("DisplayVersion").unwrap_or_default(),
            k.get_value::<String, _>("EditionID").unwrap_or_default(),
        ),
        None => (String::new(), String::new(), None, String::new(), String::new()),
    };
    let mut name = if product.is_empty() {
        "Windows".to_string()
    } else {
        product
    };
    // ProductName still says Windows 10 on Windows 11 builds.
    if let Ok(num) = build.parse::<u32>() {
        if num >= 22000 {
            name = name.replace("Windows 10", "Windows 11");
        }
    }
    if !edition.is_empty() && !name.to_lowercase().contains(&edition.to_lowercase()) {
        name = format!("{} {}", name, edition);
    }
    if !display_version.is_empty() && !name.contains(&display_version) {
        name = format!("{} {}", name, display_version);
    }
    let build_str = if build.is_empty() {
        "unknown".to_string()
    } else if let Some(u) = ubr {
        format!("{}.{}", build, u)
    } else {
        build
    };
    (name, build_str)
}

pub fn collect_system_info() -> SystemInfo {
    let mut sys = System::new();
    sys.refresh_memory();
    sys.refresh_cpu_all();
    let total_mem = sys.total_memory();
    let avail_mem = sys.available_memory();
    let logical_cpus = sys.cpus().len() as u32;

    let mut disk_total = 0.0;
    let mut disk_free = 0.0;
    let disks = Disks::new_with_refreshed_list();
    for disk in disks.list() {
        let mount = disk.mount_point().to_string_lossy().to_uppercase();
        if mount.starts_with("C:") {
            disk_total = disk.total_space() as f64 / 1_073_741_824.0;
            disk_free = disk.available_space() as f64 / 1_073_741_824.0;
            break;
        }
    }
    if disk_total == 0.0 {
        // Fallback via GetDiskFreeSpaceExW on the Windows system drive.
        if let Some((total, free)) = disk_space_c() {
            disk_total = total as f64 / 1_073_741_824.0;
            disk_free = free as f64 / 1_073_741_824.0;
        }
    }

    let cpu = cpu_name();
    let gpus = gpu_adapters();
    let (os_name, os_build) = os_info();
    let (timer_current_ms, timer_min_ms, timer_max_ms) = query_timer_resolution();
    let services = count_services();
    let processes = sys.processes().len() as u32;

    let ram_total_gb = total_mem as f64 / 1_073_741_824.0;
    let ram_available_gb = avail_mem as f64 / 1_073_741_824.0;
    let ram_used_percent = if total_mem > 0 {
        (total_mem.saturating_sub(avail_mem)) as f64 / total_mem as f64 * 100.0
    } else {
        0.0
    };

    let hostname = std::env::var("COMPUTERNAME").unwrap_or_else(|_| "PC".to_string());

    let mut specs = String::new();
    specs.push_str(&format!("bleed v2.0.0 - This PC\n"));
    specs.push_str(&format!("OS: {} (build {})\n", os_name, os_build));
    specs.push_str(&format!("CPU: {} ({} logical threads)\n", cpu, logical_cpus));
    specs.push_str(&format!("RAM: {:.2} GB total, {:.2} GB available\n", ram_total_gb, ram_available_gb));
    for (i, gpu) in gpus.iter().enumerate() {
        if gpu.vram_gb > 0.1 {
            specs.push_str(&format!("GPU {}: {} ({:.2} GB VRAM)\n", i + 1, gpu.name, gpu.vram_gb));
        } else {
            specs.push_str(&format!("GPU {}: {}\n", i + 1, gpu.name));
        }
    }
    specs.push_str(&format!("Storage C: {:.2} GB free of {:.2} GB\n", disk_free, disk_total));
    specs.push_str(&format!("Timer resolution: {:.2} ms (range {:.2}-{:.2} ms)\n", timer_current_ms, timer_min_ms, timer_max_ms));
    specs.push_str(&format!("Services (automatic): {}\n", services));

    SystemInfo {
        cpu,
        logical_cpus,
        physical_cpus: None,
        gpus,
        ram_total_gb,
        ram_available_gb,
        ram_used_percent,
        os_name,
        os_build,
        disk_total_gb: disk_total,
        disk_free_gb: disk_free,
        timer_current_ms,
        timer_min_ms,
        timer_max_ms,
        services,
        processes,
        hostname,
        specs_text: specs,
    }
}

#[cfg(windows)]
fn disk_space_c() -> Option<(u64, u64)> {
    use std::ffi::OsStr;
    use std::os::windows::ffi::OsStrExt;
    use windows::core::PCWSTR;
    use windows::Win32::Storage::FileSystem::GetDiskFreeSpaceExW;
    let wide: Vec<u16> = OsStr::new("C:\\").encode_wide().chain(std::iter::once(0)).collect();
    let mut free_available = 0u64;
    let mut total = 0u64;
    let mut total_free = 0u64;
    let ok = unsafe {
        GetDiskFreeSpaceExW(
            PCWSTR(wide.as_ptr()),
            Some(&mut free_available),
            Some(&mut total),
            Some(&mut total_free),
        )
    };
    if ok.is_ok() {
        Some((total, total_free))
    } else {
        None
    }
}

#[cfg(not(windows))]
fn disk_space_c() -> Option<(u64, u64)> {
    None
}

// Keep HashMap + c_void imports used by FFI typings on all toolchains.
#[allow(dead_code)]
fn _type_anchors(_: HashMap<String, c_void>) {}
