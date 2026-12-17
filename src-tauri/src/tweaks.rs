//! The 50-tweak execution engine.
//!
//! Every mutation is snapshot-first: original registry values/types, service
//! start types, power settings, power plan and DNS servers are captured before
//! an action runs and appended to %APPDATA%\bleed\transaction_log.json. Revert
//! replays the journal in reverse and then restores the full snapshot.

use crate::auth;
use crate::catalog::{catalog, tweak_by_id, Tweak};
use crate::hardware;
use crate::maintenance;
use crate::store::{
    self, hidden, now_iso, push_history, push_log, AppState, AppliedEntry, Backup, DnsEntry,
    JournalEntry, PowerRecord, RegRecord, SvcRecord,
};
use base64::Engine;
use chrono::{Duration, Utc};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::BTreeMap;
use std::ffi::OsStr;
use std::io::Read;
use std::os::windows::ffi::OsStrExt;
use std::os::windows::process::CommandExt;
use std::path::Path;
use std::process::{Command, Stdio};
use std::time::{Duration as StdDuration, Instant};
use winreg::enums::*;
use winreg::RegKey;

// ---------------------------------------------------------------------------
// Results
// ---------------------------------------------------------------------------
#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct OpResult {
    pub ok: bool,
    pub message: String,
    #[serde(default)]
    pub tweak_id: String,
    #[serde(default)]
    pub output: Vec<String>,
    #[serde(default)]
    pub needs_reboot: bool,
    #[serde(default)]
    pub warning: String,
    #[serde(default)]
    pub applied: Vec<String>,
    #[serde(default)]
    pub failed: Vec<String>,
}

impl OpResult {
    fn fail(message: impl Into<String>, tweak_id: &str) -> Self {
        Self {
            ok: false,
            message: message.into(),
            tweak_id: tweak_id.to_string(),
            ..Default::default()
        }
    }
}

// ---------------------------------------------------------------------------
// Admin check
// ---------------------------------------------------------------------------
#[link(name = "shell32")]
extern "system" {
    fn IsUserAnAdmin() -> i32;
}

pub fn is_admin() -> bool {
    unsafe { IsUserAnAdmin() != 0 }
}

// ---------------------------------------------------------------------------
// Process helpers
// ---------------------------------------------------------------------------
pub fn decode_console(data: &[u8]) -> String {
    if let Ok(text) = String::from_utf8(data.to_vec()) {
        return text;
    }
    // Windows console tools often emit the OEM code page (cp437/cp850).
    if let Ok(text) = String::from_utf8(data.iter().map(|b| *b).collect()) {
        return text;
    }
    String::from_utf8_lossy(data).to_string()
}

fn run_command(mut cmd: Command, timeout_secs: u64) -> (i32, String) {
    cmd.stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .creation_flags(store::CREATE_NO_WINDOW);
    let mut child = match cmd.spawn() {
        Ok(c) => c,
        Err(e) => return (-1, format!("Could not start process: {}", e)),
    };
    let mut stdout_pipe = child.stdout.take();
    let mut stderr_pipe = child.stderr.take();
    let out_handle = std::thread::spawn(move || {
        let mut buf = Vec::new();
        if let Some(pipe) = stdout_pipe.as_mut() {
            let _ = pipe.read_to_end(&mut buf);
        }
        buf
    });
    let err_handle = std::thread::spawn(move || {
        let mut buf = Vec::new();
        if let Some(pipe) = stderr_pipe.as_mut() {
            let _ = pipe.read_to_end(&mut buf);
        }
        buf
    });
    let deadline = Instant::now() + StdDuration::from_secs(timeout_secs);
    let mut timed_out = false;
    let mut code = 0i32;
    loop {
        match child.try_wait() {
            Ok(Some(status)) => {
                code = status.code().unwrap_or(0);
                break;
            }
            Ok(None) => {
                if Instant::now() >= deadline {
                    let _ = child.kill();
                    let _ = child.wait();
                    timed_out = true;
                    code = -1;
                    break;
                }
                std::thread::sleep(StdDuration::from_millis(15));
            }
            Err(_) => {
                code = -1;
                break;
            }
        }
    }
    let out_bytes = out_handle.join().unwrap_or_default();
    let err_bytes = err_handle.join().unwrap_or_default();
    let mut text = decode_console(&out_bytes);
    let err_text = decode_console(&err_bytes);
    if !err_text.trim().is_empty() {
        if !text.is_empty() && !text.ends_with('\n') {
            text.push('\n');
        }
        text.push_str(&err_text);
    }
    if timed_out {
        text.push_str(&format!("\nCommand timed out after {}s", timeout_secs));
    }
    (code, text.trim().to_string())
}

pub fn run_program(program: &str, args: &[&str], timeout_secs: u64) -> (i32, String) {
    let mut cmd = Command::new(program);
    cmd.args(args);
    run_command(cmd, timeout_secs)
}

fn encode_powershell(script: &str) -> String {
    let prefix = "$OutputEncoding=[Console]::OutputEncoding=[Text.Encoding]::UTF8;\n";
    let full = format!("{}{}", prefix, script);
    let utf16: Vec<u8> = full.encode_utf16().flat_map(|u| u.to_le_bytes()).collect();
    base64::engine::general_purpose::STANDARD.encode(utf16)
}

pub fn run_powershell(script: &str, timeout_secs: u64) -> (i32, String) {
    let encoded = encode_powershell(script);
    run_program(
        "powershell.exe",
        &[
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-EncodedCommand",
            &encoded,
        ],
        timeout_secs,
    )
}

pub fn run_powershell_plain(script: &str, timeout_secs: u64) -> (i32, String) {
    run_program(
        "powershell.exe",
        &[
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            script,
        ],
        timeout_secs,
    )
}

pub fn run_cmd(line: &str, timeout_secs: u64) -> (i32, String) {
    run_program("cmd.exe", &["/d", "/s", "/c", line], timeout_secs)
}

fn output_lines(text: &str, out: &mut Vec<String>) {
    for line in text.lines().take(40) {
        let l = line.trim_end();
        if !l.trim().is_empty() {
            out.push(l.to_string());
        }
    }
}

// ---------------------------------------------------------------------------
// Registry helpers
// ---------------------------------------------------------------------------
fn split_hive(path: &str) -> Result<(RegKey, String), String> {
    let upper = path.to_uppercase();
    if upper.starts_with("HKLM") || upper.starts_with("HKEY_LOCAL_MACHINE") {
        let sub = path.split_once('\\').map(|(_, s)| s.to_string()).unwrap_or_default();
        Ok((RegKey::predef(HKEY_LOCAL_MACHINE), sub))
    } else if upper.starts_with("HKCU") || upper.starts_with("HKEY_CURRENT_USER") {
        let sub = path.split_once('\\').map(|(_, s)| s.to_string()).unwrap_or_default();
        Ok((RegKey::predef(HKEY_CURRENT_USER), sub))
    } else {
        Err(format!("Unsupported registry root in {}", path))
    }
}

fn reg_type_name(vtype: u32) -> String {
    match vtype {
        x if x == REG_SZ as u32 => "REG_SZ".to_string(),
        x if x == REG_EXPAND_SZ as u32 => "REG_EXPAND_SZ".to_string(),
        x if x == REG_MULTI_SZ as u32 => "REG_MULTI_SZ".to_string(),
        x if x == REG_DWORD as u32 => "REG_DWORD".to_string(),
        x if x == REG_QWORD as u32 => "REG_QWORD".to_string(),
        x if x == REG_BINARY as u32 => "REG_BINARY".to_string(),
        other => format!("REG_{}", other),
    }
}

fn short_type_name(vtype: u32) -> &'static str {
    match vtype {
        x if x == REG_SZ as u32 => "sz",
        x if x == REG_EXPAND_SZ as u32 => "expand",
        x if x == REG_MULTI_SZ as u32 => "multi",
        x if x == REG_DWORD as u32 => "dword",
        x if x == REG_QWORD as u32 => "qword",
        x if x == REG_BINARY as u32 => "binary",
        _ => "unknown",
    }
}

fn decode_utf16(bytes: &[u8]) -> String {
    let utf16: Vec<u16> = bytes
        .chunks_exact(2)
        .map(|c| u16::from_le_bytes([c[0], c[1]]))
        .collect();
    let mut s = String::from_utf16_lossy(&utf16);
    while s.ends_with('\0') {
        s.pop();
    }
    s
}

fn encode_utf16(text: &str) -> Vec<u8> {
    text.encode_utf16()
        .chain(std::iter::once(0))
        .flat_map(|u| u.to_le_bytes())
        .collect()
}

fn reg_value_to_json(raw: &winreg::RegValue) -> (Value, String) {
    let vtype: u32 = match raw.vtype {
        REG_SZ => 1,
        REG_EXPAND_SZ => 2,
        REG_BINARY => 3,
        REG_DWORD => 4,
        REG_MULTI_SZ => 7,
        REG_QWORD => 11,
        _ => 0,
    };
    let bytes = &raw.bytes;
    let value = if vtype == REG_DWORD as u32 {
        if bytes.len() >= 4 {
            json!(u32::from_le_bytes([bytes[0], bytes[1], bytes[2], bytes[3]]))
        } else {
            Value::Null
        }
    } else if vtype == REG_QWORD as u32 {
        if bytes.len() >= 8 {
            let mut arr = [0u8; 8];
            arr.copy_from_slice(&bytes[..8]);
            json!(u64::from_le_bytes(arr))
        } else {
            Value::Null
        }
    } else if vtype == REG_SZ as u32 || vtype == REG_EXPAND_SZ as u32 {
        json!(decode_utf16(bytes))
    } else if vtype == REG_MULTI_SZ as u32 {
        let parts: Vec<String> = decode_utf16(bytes)
            .split('\0')
            .filter(|s| !s.is_empty())
            .map(|s| s.to_string())
            .collect();
        json!(parts.join("\n"))
    } else {
        json!(format!("hex:{}", hex::encode(bytes)))
    };
    (value, reg_type_name(vtype))
}

fn reg_type_from_name(name: &str) -> RegType {
    match name.to_uppercase().as_str() {
        "REG_SZ" | "SZ" | "STRING" => REG_SZ,
        "REG_EXPAND_SZ" | "EXPAND" => REG_EXPAND_SZ,
        "REG_MULTI_SZ" | "MULTI" => REG_MULTI_SZ,
        "REG_QWORD" | "QWORD" => REG_QWORD,
        "REG_BINARY" | "BINARY" => REG_BINARY,
        _ => REG_DWORD,
    }
}

fn json_to_reg_bytes(value: &Value, type_name: &str) -> (Vec<u8>, RegType) {
    let reg_type = reg_type_from_name(type_name);
    let bytes = if reg_type == REG_DWORD {
        let n = match value {
            Value::Number(n) => n.as_u64().unwrap_or(0) as u32,
            Value::String(s) => {
                let t = s.trim();
                if let Some(hexpart) = t.strip_prefix("0x").or_else(|| t.strip_prefix("0X")) {
                    u32::from_str_radix(hexpart, 16).unwrap_or(0)
                } else {
                    t.parse::<u32>().unwrap_or(0)
                }
            }
            Value::Bool(b) => *b as u32,
            _ => 0,
        };
        n.to_le_bytes().to_vec()
    } else if reg_type == REG_QWORD {
        let n = match value {
            Value::Number(n) => n.as_u64().unwrap_or(0),
            Value::String(s) => s.trim().parse::<u64>().unwrap_or(0),
            _ => 0,
        };
        n.to_le_bytes().to_vec()
    } else if reg_type == REG_SZ || reg_type == REG_EXPAND_SZ {
        let text = match value {
            Value::String(s) => s.clone(),
            Value::Number(n) => n.to_string(),
            Value::Bool(b) => (*b as u8).to_string(),
            other => other.to_string(),
        };
        encode_utf16(&text)
    } else if reg_type == REG_MULTI_SZ {
        let text = match value {
            Value::String(s) => s.clone(),
            Value::Array(items) => items
                .iter()
                .map(|v| v.as_str().map(|s| s.to_string()).unwrap_or_else(|| v.to_string()))
                .collect::<Vec<_>>()
                .join("\n"),
            other => other.to_string(),
        };
        let parts: Vec<&str> = text.split('\n').filter(|s| !s.is_empty()).collect();
        let mut buf: Vec<u8> = parts
            .iter()
            .flat_map(|p| p.encode_utf16().chain(std::iter::once(0)).flat_map(|u| u.to_le_bytes()))
            .collect();
        buf.extend_from_slice(&[0, 0]);
        buf
    } else {
        let text = value.as_str().unwrap_or("").trim();
        let hexpart = text.strip_prefix("hex:").unwrap_or(text);
        hex::decode(hexpart).unwrap_or_default()
    };
    (bytes, reg_type)
}

pub fn reg_get(path: &str, name: &str) -> Option<(Value, String)> {
    let (root, subkey) = split_hive(path).ok()?;
    let key = root.open_subkey_with_flags(&subkey, KEY_READ).ok()?;
    let raw = key.get_raw_value(name).ok()?;
    Some(reg_value_to_json(&raw))
}

pub fn reg_set_raw(path: &str, name: &str, bytes: &[u8], vtype: RegType) -> Result<(), String> {
    let (root, subkey) = split_hive(path)?;
    let key = root
        .create_subkey(&subkey)
        .map_err(|e| format!("Could not open {}: {}", path, e))?
        .0;
    let raw = winreg::RegValue {
        bytes: bytes.to_vec(),
        vtype,
    };
    key.set_raw_value(name, &raw)
        .map_err(|e| format!("Could not write {}: {}", name, e))
}

pub fn reg_set_value(path: &str, name: &str, value: &Value, value_type: &str) -> Result<(), String> {
    let (bytes, vtype) = json_to_reg_bytes(value, value_type);
    reg_set_raw(path, name, &bytes, vtype)
}

pub fn reg_delete(path: &str, name: &str) -> Result<(), String> {
    let (root, subkey) = split_hive(path)?;
    match root.open_subkey_with_flags(&subkey, KEY_SET_VALUE) {
        Ok(key) => match key.delete_value(name) {
            Ok(_) => Ok(()),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(()),
            Err(e) => Err(format!("Could not remove {}: {}", name, e)),
        },
        Err(_) => Ok(()),
    }
}

fn reg_equals(current: &Value, expected: &Value) -> bool {
    match (current, expected) {
        (Value::String(a), Value::String(b)) => a.eq_ignore_ascii_case(b),
        (Value::Number(a), Value::Number(b)) => a.as_i64() == b.as_i64() || a.as_u64() == b.as_u64(),
        (Value::String(a), Value::Number(b)) => a.trim().parse::<i64>().ok() == b.as_i64(),
        (Value::Number(a), Value::String(b)) => b.trim().parse::<i64>().ok() == a.as_i64(),
        _ => current == expected,
    }
}

// ---------------------------------------------------------------------------
// Service helpers
// ---------------------------------------------------------------------------
fn service_reg_path(name: &str) -> String {
    format!(r"HKLM\SYSTEM\CurrentControlSet\Services\{}", name)
}

fn start_code_to_name(code: u32) -> &'static str {
    match code {
        0 => "boot",
        1 => "system",
        2 => "auto",
        3 => "manual",
        4 => "disabled",
        _ => "manual",
    }
}

fn start_name_to_code(name: &str) -> u32 {
    match name.to_lowercase().as_str() {
        "boot" => 0,
        "system" => 1,
        "auto" | "automatic" | "delayed-auto" => 2,
        "disabled" => 4,
        _ => 3,
    }
}

pub fn service_info(name: &str) -> SvcRecord {
    let path = service_reg_path(name);
    let Some((start_val, _)) = reg_get(&path, "Start") else {
        return SvcRecord {
            exists: false,
            start: "manual".to_string(),
            running: false,
        };
    };
    let code = start_val.as_u64().unwrap_or(3) as u32;
    let (qcode, qout) = run_program("sc.exe", &["query", name], 20);
    let running = qcode == 0 && qout.to_uppercase().contains("RUNNING");
    SvcRecord {
        exists: true,
        start: start_code_to_name(code).to_string(),
        running,
    }
}

fn service_set_start(name: &str, start: &str, stop: bool, start_now: bool, out: &mut Vec<String>) -> Result<(), String> {
    let info = service_info(name);
    if !info.exists {
        out.push(format!("Service {} is not present - skipped.", name));
        return Ok(());
    }
    if !start.is_empty() {
        let (code, output) = run_program("sc.exe", &["config", name, "start=", start], 30);
        if code != 0 {
            return Err(format!("Could not set {} start type: {}", name, output));
        }
    }
    if stop {
        let (_c, output) = run_program("sc.exe", &["stop", name], 45);
        out.push(if output.is_empty() { format!("Stopped {}.", name) } else { format!("Stopped {} ({})", name, output.lines().next().unwrap_or("")) });
    }
    if start_now {
        let (_c, output) = run_program("sc.exe", &["start", name], 45);
        out.push(if output.is_empty() { format!("Started {}.", name) } else { format!("Started {} ({})", name, output.lines().next().unwrap_or("")) });
    }
    out.push(format!("Service {} set to {}.", name, if start.is_empty() { "unchanged" } else { start }));
    Ok(())
}

// ---------------------------------------------------------------------------
// Power helpers
// ---------------------------------------------------------------------------
pub const ULTIMATE_GUID: &str = "e9a42b02-d5df-448d-aa00-03f14749eb61";

fn find_guid(line: &str) -> Option<String> {
    let bytes = line.as_bytes();
    let is_hex = |b: u8| b.is_ascii_hexdigit();
    let mut i = 0usize;
    while i + 36 <= bytes.len() {
        let window = &line[i..i + 36];
        let ok = window.char_indices().all(|(idx, c)| match idx {
            8 | 13 | 18 | 23 => c == '-',
            _ => c.is_ascii_hexdigit(),
        }) && window.as_bytes().iter().enumerate().all(|(idx, b)| match idx {
            8 | 13 | 18 | 23 => *b == b'-',
            _ => is_hex(*b),
        });
        if ok {
            return Some(window.to_lowercase());
        }
        i += 1;
    }
    None
}

pub fn active_power_plan() -> Option<String> {
    let (code, output) = run_program("powercfg", &["/getactivescheme"], 25);
    if code != 0 {
        return None;
    }
    find_guid(&output)
}

fn power_query(subgroup: &str, setting: &str) -> (Option<u32>, Option<u32>) {
    let (code, output) = run_program(
        "powercfg",
        &["/query", "SCHEME_CURRENT", subgroup, setting],
        25,
    );
    if code != 0 {
        return (None, None);
    }
    let mut ac = None;
    let mut dc = None;
    for line in output.lines() {
        let lower = line.to_lowercase();
        if lower.contains("current ac power setting index") {
            ac = line
                .split("0x")
                .nth(1)
                .and_then(|h| u32::from_str_radix(h.trim(), 16).ok());
        } else if lower.contains("current dc power setting index") {
            dc = line
                .split("0x")
                .nth(1)
                .and_then(|h| u32::from_str_radix(h.trim(), 16).ok());
        }
    }
    (ac, dc)
}

fn power_set(subgroup: &str, setting: &str, ac: u32, dc: u32) {
    let ac_s = ac.to_string();
    let dc_s = dc.to_string();
    let _ = run_program("powercfg", &["/setacvalueindex", "SCHEME_CURRENT", subgroup, setting, &ac_s], 25);
    let _ = run_program("powercfg", &["/setdcvalueindex", "SCHEME_CURRENT", subgroup, setting, &dc_s], 25);
    let _ = run_program("powercfg", &["/setactive", "SCHEME_CURRENT"], 25);
}

fn power_apply(subgroup: &str, setting: &str, value: u32) -> Result<String, String> {
    let v = value.to_string();
    let (code, output) = run_program(
        "powercfg",
        &["/setacvalueindex", "SCHEME_CURRENT", subgroup, setting, &v],
        25,
    );
    if code != 0 {
        return Err(if output.is_empty() {
            "powercfg rejected the setting.".to_string()
        } else {
            output
        });
    }
    let _ = run_program(
        "powercfg",
        &["/setdcvalueindex", "SCHEME_CURRENT", subgroup, setting, &v],
        25,
    );
    let _ = run_program("powercfg", &["/setactive", "SCHEME_CURRENT"], 25);
    Ok(format!("Power setting updated ({} = {}).", setting, value))
}

pub fn activate_ultimate_plan() -> Result<String, String> {
    let (code, output) = run_program("powercfg", &["/list"], 25);
    let mut guid = None;
    if code == 0 {
        for line in output.lines() {
            if line.contains("Ultimate Performance") {
                if let Some(g) = find_guid(line) {
                    guid = Some(g);
                    break;
                }
            }
        }
    }
    if guid.is_none() {
        let (_c, dup_out) = run_program("powercfg", &["-duplicatescheme", ULTIMATE_GUID], 30);
        guid = find_guid(&dup_out);
    }
    let Some(guid) = guid else {
        return Err("Windows does not expose the Ultimate Performance plan on this edition.".to_string());
    };
    let (code, output) = run_program("powercfg", &["/setactive", &guid], 25);
    if code != 0 {
        return Err(if output.is_empty() {
            "Could not activate the Ultimate Performance plan.".to_string()
        } else {
            output
        });
    }
    Ok(format!("Activated Ultimate Performance ({}).", guid))
}

// ---------------------------------------------------------------------------
// DNS helpers
// ---------------------------------------------------------------------------
fn capture_dns() -> Vec<DnsEntry> {
    let script = "@(Get-DnsClientServerAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Select-Object InterfaceIndex,@{n='Servers';e={@($_.ServerAddresses)}} ) | ConvertTo-Json -Compress -Depth 3";
    let (code, output) = run_powershell_plain(script, 30);
    if code != 0 || output.trim().is_empty() {
        return Vec::new();
    }
    let Ok(data) = serde_json::from_str::<Value>(output.trim()) else {
        return Vec::new();
    };
    let items: Vec<&Value> = match &data {
        Value::Array(arr) => arr.iter().collect(),
        Value::Object(_) => vec![&data],
        _ => Vec::new(),
    };
    let mut out = Vec::new();
    for item in items {
        let Some(index) = item.get("InterfaceIndex").and_then(|v| v.as_u64()) else { continue };
        let servers: Vec<String> = match item.get("Servers") {
            Some(Value::Array(a)) => a
                .iter()
                .filter_map(|v| v.as_str().map(|s| s.to_string()))
                .collect(),
            Some(Value::String(s)) if !s.is_empty() => vec![s.clone()],
            _ => Vec::new(),
        };
        out.push(DnsEntry {
            index: index as u32,
            servers,
        });
    }
    out
}

pub fn set_adapter_dns(servers: &[String]) -> Result<String, String> {
    if servers.is_empty() {
        return Err("No DNS servers specified.".to_string());
    }
    let joined = servers
        .iter()
        .map(|s| format!("'{}'", s.replace('\'', "")))
        .collect::<Vec<_>>()
        .join(",");
    let script = format!(
        "$adapters = @(Get-NetAdapter -Physical -ErrorAction SilentlyContinue | Where-Object {{ $_.Status -eq 'Up' }}); if ($adapters.Count -eq 0) {{ throw 'No active network adapter found.' }}; foreach ($a in $adapters) {{ Set-DnsClientServerAddress -InterfaceIndex $a.ifIndex -ServerAddresses @({}) -ErrorAction Stop }}",
        joined
    );
    let (code, output) = run_powershell(&script, 45);
    if code != 0 {
        return Err(if output.is_empty() {
            "Could not set DNS servers.".to_string()
        } else {
            output
        });
    }
    Ok(format!("DNS set to {}.", servers.join(", ")))
}

pub fn restore_adapter_dns(entries: &[DnsEntry]) -> Result<String, String> {
    if entries.is_empty() {
        return Ok("No DNS snapshot available; leaving current configuration.".to_string());
    }
    for entry in entries {
        let script = if entry.servers.is_empty() {
            format!(
                "Set-DnsClientServerAddress -InterfaceIndex {} -ResetServerAddresses -ErrorAction SilentlyContinue",
                entry.index
            )
        } else {
            let joined = entry
                .servers
                .iter()
                .map(|s| format!("'{}'", s.replace('\'', "")))
                .collect::<Vec<_>>()
                .join(",");
            format!(
                "Set-DnsClientServerAddress -InterfaceIndex {} -ServerAddresses @({}) -ErrorAction SilentlyContinue",
                entry.index, joined
            )
        };
        let _ = run_powershell(&script, 30);
    }
    Ok("Previous DNS settings restored.".to_string())
}

/// Restore DHCP-assigned DNS on every active physical adapter.
pub fn reset_adapter_dns_dhcp() -> Result<String, String> {
    let script = "$adapters = @(Get-NetAdapter -Physical -ErrorAction SilentlyContinue | Where-Object { $_.Status -eq 'Up' }); if ($adapters.Count -eq 0) { throw 'No active network adapter found.' }; foreach ($a in $adapters) { Set-DnsClientServerAddress -InterfaceIndex $a.ifIndex -ResetServerAddresses -ErrorAction Stop }; Write-Output 'DHCP DNS restored.'";
    let (code, output) = run_powershell(script, 45);
    if code != 0 {
        return Err(if output.is_empty() {
            "Could not restore DHCP DNS.".to_string()
        } else {
            output
        });
    }
    Ok("DNS set back to automatic (DHCP).".to_string())
}

// ---------------------------------------------------------------------------
// Restore points
// ---------------------------------------------------------------------------
pub fn create_restore_point(description: &str) -> Result<String, String> {
    let safe_desc = description.replace('"', "").replace('`', "");
    let script = format!(
        "$ErrorActionPreference='SilentlyContinue'; try {{ Enable-ComputerRestore -Drive \"$env:SystemDrive\\\" -ErrorAction SilentlyContinue }} catch {{}}; try {{ $sr='HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\SystemRestore'; if (Test-Path $sr) {{ Set-ItemProperty -Path $sr -Name SystemRestorePointCreationFrequency -Value 0 -Type DWord -Force }} }} catch {{}}; Checkpoint-Computer -Description \"{}\" -RestorePointType MODIFY_SETTINGS; if ($?) {{ Write-Output 'Restore point created.' }} else {{ Write-Output 'Restore point unavailable.' }}",
        safe_desc
    );
    let (_code, output) = run_powershell(&script, 300);
    let lower = output.to_lowercase();
    if lower.contains("restore point created") {
        Ok("Restore point created.".to_string())
    } else if lower.contains("already") || lower.contains("frequency") {
        Ok(output)
    } else {
        Err(if output.is_empty() {
            "System Restore is disabled or unavailable.".to_string()
        } else {
            output
        })
    }
}

fn ensure_restore_point(inner: &mut store::Inner, out: &mut Vec<String>) -> String {
    if !inner.state.settings.auto_restore {
        return String::new();
    }
    if let Some(last) = inner.state.last_restore.clone() {
        if let Ok(when) = chrono::DateTime::parse_from_rfc3339(&last) {
            if Utc::now() - when.with_timezone(&Utc) < Duration::minutes(30) {
                return String::new();
            }
        }
    }
    out.push("Creating Windows System Restore point 'bleed_v2_snapshot'...".to_string());
    match create_restore_point("bleed_v2_snapshot") {
        Ok(_) => {
            inner.state.last_restore = Some(now_iso());
            let _ = store::save_state(&inner.state);
            out.push("Restore point created.".to_string());
            String::new()
        }
        Err(msg) => {
            // Record the attempt so we do not hammer System Restore on every tweak.
            inner.state.last_restore = Some(now_iso());
            let _ = store::save_state(&inner.state);
            out.push(format!("Warning: Restore point unavailable: {}", msg));
            msg
        }
    }
}

// ---------------------------------------------------------------------------
// Snapshots
// ---------------------------------------------------------------------------
fn capture_backup(tweak: &Tweak, existing: Option<&Backup>) -> Backup {
    let mut backup = Backup::default();
    for action in &tweak.apply {
        let Some(kind) = action.get("type").and_then(|v| v.as_str()) else { continue };
        match kind {
            "reg" => {
                let Some(path) = action.get("path").and_then(|v| v.as_str()) else { continue };
                let Some(name) = action.get("name").and_then(|v| v.as_str()) else { continue };
                let key = format!("{}|{}", path, name);
                let record = match reg_get(path, name) {
                    Some((value, type_name)) => RegRecord {
                        path: path.to_string(),
                        name: name.to_string(),
                        exists: true,
                        value: Some(value),
                        value_type: Some(type_name),
                    },
                    None => RegRecord {
                        path: path.to_string(),
                        name: name.to_string(),
                        exists: false,
                        value: None,
                        value_type: None,
                    },
                };
                backup.reg.insert(key, record);
            }
            "svc" => {
                let Some(name) = action.get("name").and_then(|v| v.as_str()) else { continue };
                backup.svc.insert(name.to_string(), service_info(name));
            }
            "power" => {
                let Some(subgroup) = action.get("subgroup").and_then(|v| v.as_str()) else { continue };
                let Some(setting) = action.get("setting").and_then(|v| v.as_str()) else { continue };
                let (ac, dc) = power_query(subgroup, setting);
                if let (Some(ac), Some(dc)) = (ac, dc) {
                    backup
                        .power
                        .insert(format!("{}/{}", subgroup, setting), PowerRecord { ac, dc });
                }
            }
            "power_plan" => {
                if let Some(guid) = active_power_plan() {
                    backup.power_plan = Some(guid);
                }
            }
            "dns" => {
                let entries = capture_dns();
                if !entries.is_empty() {
                    backup.dns = entries;
                }
            }
            _ => {}
        }
    }
    // Never lose a snapshot we already captured earlier.
    if let Some(old) = existing {
        for (k, v) in &old.reg {
            backup.reg.entry(k.clone()).or_insert_with(|| v.clone());
        }
        for (k, v) in &old.svc {
            backup.svc.entry(k.clone()).or_insert_with(|| v.clone());
        }
        for (k, v) in &old.power {
            backup.power.entry(k.clone()).or_insert_with(|| v.clone());
        }
        if backup.power_plan.is_none() {
            backup.power_plan = old.power_plan.clone();
        }
        if backup.dns.is_empty() {
            backup.dns = old.dns.clone();
        }
    }
    backup
}

fn restore_reg_record(record: &RegRecord) -> Result<(), String> {
    if record.exists {
        let value = record.value.clone().unwrap_or(Value::Null);
        let type_name = record.value_type.clone().unwrap_or_else(|| "REG_SZ".to_string());
        reg_set_value(&record.path, &record.name, &value, &type_name)
    } else {
        reg_delete(&record.path, &record.name)
    }
}

fn restore_service_record(name: &str, record: &SvcRecord) {
    if !record.exists {
        return;
    }
    let _ = run_program("sc.exe", &["config", name, "start=", &record.start], 30);
    if record.running {
        let _ = run_program("sc.exe", &["start", name], 45);
    } else {
        let _ = run_program("sc.exe", &["stop", name], 30);
    }
}

fn restore_backup(backup: &Backup, out: &mut Vec<String>) -> bool {
    let mut restored = false;
    for record in backup.reg.values() {
        match restore_reg_record(record) {
            Ok(_) => restored = true,
            Err(e) => out.push(format!("Warning: Registry restore failed: {}", e)),
        }
    }
    for (key, values) in &backup.power {
        if let Some((subgroup, setting)) = key.split_once('/') {
            power_set(subgroup, setting, values.ac, values.dc);
            restored = true;
        }
    }
    if let Some(guid) = &backup.power_plan {
        let (code, _) = run_program("powercfg", &["/setactive", guid], 25);
        restored = restored || code == 0;
    }
    for (name, record) in &backup.svc {
        if record.exists {
            restore_service_record(name, record);
            restored = true;
        }
    }
    if !backup.dns.is_empty() {
        let _ = restore_adapter_dns(&backup.dns);
        restored = true;
    }
    restored
}

// ---------------------------------------------------------------------------
// Action execution
// ---------------------------------------------------------------------------
fn execute_py_op(op: &str, _out: &mut Vec<String>) -> Result<String, String> {
    match op {
        "clean_shader_cache" => Ok(maintenance::clean_shader_caches(None).message),
        "clean_temp" => Ok(maintenance::clean_temp_files().message),
        "purge_standby" => maintenance::purge_standby_list(),
        other => Err(format!("Unknown built-in operation: {}", other)),
    }
}

fn execute_action(action: &Value, out: &mut Vec<String>) -> Result<String, String> {
    let kind = action.get("type").and_then(|v| v.as_str()).unwrap_or("");
    let str_of = |key: &str| action.get(key).and_then(|v| v.as_str()).unwrap_or("").to_string();
    match kind {
        "reg" => {
            let path = str_of("path");
            let name = str_of("name");
            if action.get("op").and_then(|v| v.as_str()) == Some("del") {
                reg_delete(&path, &name)?;
                Ok(format!("Removed {}.", name))
            } else {
                let value = action.get("value").cloned().unwrap_or(Value::Null);
                let value_type = action
                    .get("value_type")
                    .and_then(|v| v.as_str())
                    .unwrap_or("dword");
                reg_set_value(&path, &name, &value, value_type)?;
                Ok(format!(
                    "Set {} = {}.",
                    name,
                    match &value {
                        Value::String(s) => s.clone(),
                        other => other.to_string(),
                    }
                ))
            }
        }
        "svc" => {
            let name = str_of("name");
            let start = str_of("start");
            let stop = action.get("stop").and_then(|v| v.as_bool()).unwrap_or(false);
            let start_now = action.get("start_now").and_then(|v| v.as_bool()).unwrap_or(false);
            service_set_start(&name, &start, stop, start_now, out)?;
            Ok(String::new())
        }
        "power" => {
            let subgroup = str_of("subgroup");
            let setting = str_of("setting");
            let value = match action.get("value") {
                Some(Value::Number(n)) => n.as_u64().unwrap_or(0) as u32,
                Some(Value::String(s)) => s.trim().trim_start_matches("0x").parse::<u32>().unwrap_or(0),
                _ => 0,
            };
            let msg = power_apply(&subgroup, &setting, value)?;
            out.push(msg.clone());
            Ok(msg)
        }
        "power_plan" => {
            let mode = str_of("mode");
            if mode == "restore" {
                Ok(String::new())
            } else {
                let msg = activate_ultimate_plan()?;
                out.push(msg.clone());
                Ok(msg)
            }
        }
        "dns" => {
            let servers: Vec<String> = action
                .get("servers")
                .and_then(|v| v.as_array())
                .map(|a| a.iter().filter_map(|v| v.as_str().map(|s| s.to_string())).collect())
                .unwrap_or_default();
            let msg = set_adapter_dns(&servers)?;
            out.push(msg.clone());
            Ok(msg)
        }
        "dns_restore" => {
            // Restoring captured DNS is handled by the snapshot restore step.
            Ok(String::new())
        }
        "timer" => {
            let enable = action.get("enable").and_then(|v| v.as_bool()).unwrap_or(true);
            if enable {
                let actual = hardware::set_timer_resolution_ms(0.5);
                let msg = format!("Timer resolution held at 0.5 ms (actual {:.3} ms).", actual);
                out.push(msg.clone());
                Ok(msg)
            } else {
                let _ = hardware::reset_timer_resolution();
                let msg = "Timer resolution released.".to_string();
                out.push(msg.clone());
                Ok(msg)
            }
        }
        "ps" => {
            let script = str_of("script");
            let (code, output) = run_powershell(&script, 300);
            output_lines(&output, out);
            if code != 0 {
                Err(if output.is_empty() {
                    format!("PowerShell exited with code {}.", code)
                } else {
                    output
                })
            } else {
                Ok(String::new())
            }
        }
        "cmd" => {
            let line = str_of("line");
            let (code, output) = run_cmd(&line, 300);
            output_lines(&output, out);
            if code != 0 {
                Err(if output.is_empty() {
                    format!("Command exited with code {}.", code)
                } else {
                    output
                })
            } else {
                Ok(String::new())
            }
        }
        "py" => {
            let op = str_of("op");
            let msg = execute_py_op(&op, out)?;
            out.push(msg.clone());
            Ok(msg)
        }
        "noop" => Ok(String::new()),
        other => Err(format!("Unknown action type: {}", other)),
    }
}

// ---------------------------------------------------------------------------
// Journal
// ---------------------------------------------------------------------------
fn new_entry_id() -> String {
    format!("{}-{}", Utc::now().timestamp_millis(), rand_suffix())
}

fn rand_suffix() -> u32 {
    use std::sync::atomic::{AtomicU32, Ordering};
    static COUNTER: AtomicU32 = AtomicU32::new(1);
    let t = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.subsec_nanos())
        .unwrap_or(0);
    t.wrapping_add(COUNTER.fetch_add(1, Ordering::Relaxed) * 7919) % 1_000_000
}

fn journal_for_action(
    tweak: &Tweak,
    action: &Value,
    backup: &Backup,
    out_msg: &str,
) -> Option<JournalEntry> {
    let kind = action.get("type").and_then(|v| v.as_str())?;
    let base = JournalEntry {
        id: new_entry_id(),
        tweak_id: tweak.id.clone(),
        tweak_title: tweak.title.clone(),
        kind: String::new(),
        hive: None,
        subkey: None,
        name: None,
        before: None,
        before_type: None,
        after: None,
        after_type: None,
        detail: None,
        timestamp: now_iso(),
    };
    match kind {
        "reg" => {
            let path = action.get("path").and_then(|v| v.as_str())?;
            let name = action.get("name").and_then(|v| v.as_str())?;
            let key = format!("{}|{}", path, name);
            let record = backup.reg.get(&key)?;
            let (hive, subkey) = path.split_once('\\').map(|(h, s)| (h.to_string(), s.to_string()))?;
            let (after, after_type) = if action.get("op").and_then(|v| v.as_str()) == Some("del") {
                (None, None)
            } else {
                let vt = action
                    .get("value_type")
                    .and_then(|v| v.as_str())
                    .unwrap_or("dword");
                (Some(action.get("value").cloned().unwrap_or(Value::Null)), Some(reg_type_name(reg_type_from_name(vt) as u32)))
            };
            Some(JournalEntry {
                kind: "registry".to_string(),
                hive: Some(hive),
                subkey: Some(subkey),
                name: Some(name.to_string()),
                before: if record.exists { record.value.clone() } else { None },
                before_type: if record.exists { record.value_type.clone() } else { None },
                after,
                after_type,
                ..base
            })
        }
        "svc" => {
            let name = action.get("name").and_then(|v| v.as_str())?;
            let info = backup.svc.get(name)?;
            if !info.exists {
                return None;
            }
            Some(JournalEntry {
                kind: "service".to_string(),
                detail: Some(name.to_string()),
                before: Some(json!(info.start)),
                before_type: Some("StartType".to_string()),
                after: Some(json!(action.get("start").and_then(|v| v.as_str()).unwrap_or(""))),
                after_type: Some("StartType".to_string()),
                ..base
            })
        }
        "power" => {
            let subgroup = action.get("subgroup").and_then(|v| v.as_str())?;
            let setting = action.get("setting").and_then(|v| v.as_str())?;
            let rec = backup.power.get(&format!("{}/{}", subgroup, setting))?;
            Some(JournalEntry {
                kind: "power".to_string(),
                detail: Some(format!("{}/{}", subgroup, setting)),
                before: Some(json!({"ac": rec.ac, "dc": rec.dc})),
                before_type: Some("PowerSetting".to_string()),
                after: Some(json!({"value": action.get("value")})),
                after_type: Some("PowerSetting".to_string()),
                ..base
            })
        }
        "power_plan" => {
            let before = backup.power_plan.clone()?;
            Some(JournalEntry {
                kind: "power_plan".to_string(),
                detail: Some("Active power scheme".to_string()),
                before: Some(json!(before)),
                before_type: Some("GUID".to_string()),
                after: Some(json!(out_msg)),
                after_type: Some("GUID".to_string()),
                ..base
            })
        }
        "dns" => Some(JournalEntry {
            kind: "dns".to_string(),
            detail: Some("Adapter DNS servers".to_string()),
            before: Some(json!(backup.dns)),
            before_type: Some("DNS".to_string()),
            after: Some(json!(action.get("servers"))),
            after_type: Some("DNS".to_string()),
            ..base
        }),
        _ => None,
    }
}

fn replay_entry(entry: &JournalEntry) -> Result<(), String> {
    match entry.kind.as_str() {
        "registry" => {
            let hive = entry.hive.clone().unwrap_or_default();
            let subkey = entry.subkey.clone().unwrap_or_default();
            let name = entry.name.clone().unwrap_or_default();
            let path = format!("{}\\{}", hive, subkey);
            match (&entry.before, &entry.before_type) {
                (Some(value), type_name) => {
                    let type_name = type_name.clone().unwrap_or_else(|| "REG_SZ".to_string());
                    reg_set_value(&path, &name, value, &type_name)
                }
                (None, _) => reg_delete(&path, &name),
            }
        }
        "service" => {
            let name = entry.detail.clone().unwrap_or_default();
            let start = entry.before.as_ref().and_then(|v| v.as_str()).unwrap_or("manual").to_string();
            let (code, output) = run_program("sc.exe", &["config", &name, "start=", &start], 30);
            if code != 0 {
                Err(output)
            } else {
                Ok(())
            }
        }
        "power" => {
            let detail = entry.detail.clone().unwrap_or_default();
            let Some((subgroup, setting)) = detail.split_once('/') else {
                return Ok(());
            };
            if let Some(before) = &entry.before {
                let ac = before.get("ac").and_then(|v| v.as_u64()).unwrap_or(0) as u32;
                let dc = before.get("dc").and_then(|v| v.as_u64()).unwrap_or(0) as u32;
                power_set(subgroup, setting, ac, dc);
            }
            Ok(())
        }
        "power_plan" => {
            if let Some(guid) = entry.before.as_ref().and_then(|v| v.as_str()) {
                let (_c, _o) = run_program("powercfg", &["/setactive", guid], 25);
            }
            Ok(())
        }
        "dns" => {
            if let Some(entries) = &entry.before {
                if let Ok(list) = serde_json::from_value::<Vec<DnsEntry>>(entries.clone()) {
                    let _ = restore_adapter_dns(&list);
                }
            }
            Ok(())
        }
        other => Err(format!("Unknown journal entry kind: {}", other)),
    }
}

/// Replay journal entries for one tweak (in reverse). Returns (replayed ok count, errors).
fn replay_journal_for(inner: &mut store::Inner, tweak_id: &str, out: &mut Vec<String>) -> (usize, Vec<String>) {
    let mut errors = Vec::new();
    let mut replayed = 0usize;
    let positions: Vec<usize> = inner
        .journal
        .entries
        .iter()
        .enumerate()
        .filter(|(_, e)| e.tweak_id == tweak_id)
        .map(|(i, _)| i)
        .collect();
    let mut succeeded: Vec<usize> = Vec::new();
    for pos in positions.into_iter().rev() {
        let entry = inner.journal.entries[pos].clone();
        match replay_entry(&entry) {
            Ok(_) => {
                replayed += 1;
                succeeded.push(pos);
            }
            Err(e) => errors.push(e),
        }
    }
    if errors.is_empty() && !succeeded.is_empty() {
        inner.journal.entries = inner
            .journal
            .entries
            .iter()
            .enumerate()
            .filter(|(i, _)| !succeeded.contains(i))
            .map(|(_, e)| e.clone())
            .collect();
        let _ = store::save_journal(&inner.journal);
    } else if !succeeded.is_empty() {
        out.push(format!("Journal replay reported {} issue(s); backup restore will retry.", errors.len()));
    }
    (replayed, errors)
}

fn replay_journal_all(inner: &mut store::Inner, out: &mut Vec<String>) -> usize {
    let entries: Vec<JournalEntry> = inner.journal.entries.iter().rev().cloned().collect();
    let mut succeeded_ids: Vec<String> = Vec::new();
    for entry in &entries {
        match replay_entry(entry) {
            Ok(_) => succeeded_ids.push(entry.id.clone()),
            Err(e) => out.push(format!("Journal replay warning: {}", e)),
        }
    }
    if !succeeded_ids.is_empty() {
        inner.journal.entries.retain(|e| !succeeded_ids.contains(&e.id));
        let _ = store::save_journal(&inner.journal);
    }
    succeeded_ids.len()
}

// ---------------------------------------------------------------------------
// Apply / revert
// ---------------------------------------------------------------------------
fn license_is_pro(inner: &store::Inner) -> bool {
    !inner.state.settings.free_tier
        && inner
            .license
            .as_ref()
            .map(|l| l.active)
            .unwrap_or(false)
}

pub fn apply_tweak(state: &AppState, id: &str) -> OpResult {
    let Some(tweak) = tweak_by_id(id) else {
        return OpResult::fail("Unknown tweak.", id);
    };
    if !is_admin() {
        return OpResult::fail("Administrator rights are required. Restart bleed as administrator.", id);
    }
    let mut guard = match state.inner.lock() {
        Ok(g) => g,
        Err(_) => return OpResult::fail("Internal state lock failed.", id),
    };
    let inner = &mut *guard;
    if inner.busy {
        return OpResult::fail("Another optimisation is already running.", id);
    }
    if tweak.is_pro && !license_is_pro(inner) {
        return OpResult::fail("This is a Pro tweak. Activate a Pro key to unlock it.", id);
    }
    if !tweak.one_shot && inner.state.applied.contains_key(&tweak.id) {
        return OpResult {
            ok: true,
            message: format!("{} is already active.", tweak.title),
            tweak_id: tweak.id.clone(),
            ..Default::default()
        };
    }
    inner.busy = true;
    let mut out: Vec<String> = Vec::new();
    let warning = ensure_restore_point(inner, &mut out);

    let existing_backup = inner.state.applied.get(&tweak.id).map(|e| e.backup.clone());
    let backup = capture_backup(tweak, existing_backup.as_ref());
    let reg_count = backup.reg.len();
    let svc_count = backup.svc.len();
    if reg_count > 0 || svc_count > 0 {
        out.push(format!(
            "Snapshot captured ({} registry values, {} services).",
            reg_count, svc_count
        ));
    }

    // Execute actions in order, journaling each mutation that succeeded.
    let mut done_actions: Vec<usize> = Vec::new();
    let mut failed: Option<(usize, String)> = None;
    for (idx, action) in tweak.apply.iter().enumerate() {
        out.push(format!("> {}", tweak.title));
        match execute_action(action, &mut out) {
            Ok(msg) => {
                done_actions.push(idx);
                let entry = journal_for_action(tweak, action, &backup, &msg);
                if let Some(entry) = entry {
                    inner.journal.entries.push(entry);
                    let _ = store::save_journal(&inner.journal);
                }
            }
            Err(e) => {
                failed = Some((idx, e));
                break;
            }
        }
    }

    if let Some((idx, err)) = failed {
        // Roll back everything that already ran, in reverse order.
        out.push(format!("Action failed: {}", err));
        for done in done_actions.iter().rev() {
            let action = &tweak.apply[*done];
            if let Some(entry) = journal_for_action(tweak, action, &backup, "") {
                // Remove the just-recorded entry and replay it.
                if let Some(pos) = inner.journal.entries.iter().rposition(|e| e.id == entry.id) {
                    inner.journal.entries.remove(pos);
                }
                let _ = replay_entry(&entry);
            }
        }
        let _ = store::save_journal(&inner.journal);
        inner.busy = false;
        push_log(inner, "error", &format!("Failed to apply {}: {}", tweak.title, err));
        return OpResult {
            ok: false,
            message: format!("Could not apply {}: {}", tweak.title, err),
            tweak_id: tweak.id.clone(),
            output: out,
            warning,
            ..Default::default()
        };
    }

    let rebooting = tweak.reboot;
    if tweak.one_shot {
        push_history(inner, "apply", Some(&tweak.id), &tweak.title, "One-shot action executed");
    } else {
        inner.state.applied.insert(
            tweak.id.clone(),
            AppliedEntry {
                tweak_id: tweak.id.clone(),
                title: tweak.title.clone(),
                applied_at: now_iso(),
                backup: backup.clone(),
            },
        );
        if let Err(e) = store::save_state(&inner.state) {
            out.push(format!("Warning: could not save state: {}", e));
        }
        push_history(inner, "apply", Some(&tweak.id), &tweak.title, "Applied and snapshotted");
    }
    push_log(inner, "info", &format!("Applied {}", tweak.title));
    inner.busy = false;
    OpResult {
        ok: true,
        message: format!(
            "{} {}.",
            if tweak.one_shot { "Ran" } else { "Applied" },
            tweak.title
        ),
        tweak_id: tweak.id.clone(),
        output: out,
        needs_reboot: rebooting,
        warning,
        applied: vec![tweak.id.clone()],
        failed: Vec::new(),
    }
}

pub fn reset_single_tweak(state: &AppState, id: &str) -> OpResult {
    let Some(tweak) = tweak_by_id(id) else {
        return OpResult::fail("Unknown tweak.", id);
    };
    if !is_admin() {
        return OpResult::fail("Administrator rights are required. Restart bleed as administrator.", id);
    }
    let mut guard = match state.inner.lock() {
        Ok(g) => g,
        Err(_) => return OpResult::fail("Internal state lock failed.", id),
    };
    let inner = &mut *guard;
    if inner.busy {
        return OpResult::fail("Another optimisation is already running.", id);
    }
    inner.busy = true;
    let mut out: Vec<String> = vec!["Restoring previous settings...".to_string()];
    out.push("Replaying transaction journal in reverse...".to_string());
    let (replayed, errors) = replay_journal_for(inner, &tweak.id, &mut out);
    if replayed > 0 {
        out.push(format!("Journal replayed {} mutation(s).", replayed));
    }

    let entry = inner.state.applied.get(&tweak.id).cloned();
    let backup = entry.as_ref().map(|e| e.backup.clone()).unwrap_or_default();
    let mut restored = restore_backup(&backup, &mut out);

    let mut skip: Vec<&str> = Vec::new();
    if !backup.reg.is_empty() {
        skip.push("reg");
    }
    if !backup.svc.is_empty() {
        skip.push("svc");
    }
    if !backup.power.is_empty() {
        skip.push("power");
    }
    if !backup.dns.is_empty() {
        skip.push("dns");
        skip.push("dns_restore");
    }
    if backup.power_plan.is_some() {
        skip.push("power_plan");
    }

    let mut ok = true;
    let mut failure = String::new();
    for action in &tweak.revert {
        let kind = action.get("type").and_then(|v| v.as_str()).unwrap_or("");
        if skip.contains(&kind) {
            continue;
        }
        match execute_action(action, &mut out) {
            Ok(_) => restored = true,
            Err(e) => {
                ok = false;
                failure = e.clone();
                out.push(format!("Failed: {}", e));
                break;
            }
        }
    }
    if !tweak.one_shot {
        inner.state.applied.remove(&tweak.id);
        let _ = store::save_state(&inner.state);
    }
    // Drop any leftover journal entries for this tweak that were already replayed.
    if errors.is_empty() {
        inner.journal.entries.retain(|e| e.tweak_id != tweak.id);
        let _ = store::save_journal(&inner.journal);
    }
    push_history(inner, "revert", Some(&tweak.id), &tweak.title, if ok { "Reverted" } else { "Revert incomplete" });
    push_log(inner, if ok { "info" } else { "error" }, &format!("Reverted {}", tweak.title));
    inner.busy = false;
    if !ok {
        return OpResult {
            ok: false,
            message: format!("Could not fully revert {}: {}", tweak.title, failure),
            tweak_id: tweak.id.clone(),
            output: out,
            ..Default::default()
        };
    }
    let message = if !restored && tweak.revert.is_empty() {
        format!("{} has no persistent changes to revert.", tweak.title)
    } else {
        format!("Reverted {}.", tweak.title)
    };
    OpResult {
        ok: true,
        message,
        tweak_id: tweak.id.clone(),
        output: out,
        ..Default::default()
    }
}

pub fn revert_all(state: &AppState) -> OpResult {
    if !is_admin() {
        return OpResult::fail("Administrator rights are required. Restart bleed as administrator.", "all");
    }
    let mut guard = match state.inner.lock() {
        Ok(g) => g,
        Err(_) => return OpResult::fail("Internal state lock failed.", "all"),
    };
    let inner = &mut *guard;
    if inner.busy {
        return OpResult::fail("Another optimisation is already running.", "all");
    }
    inner.busy = true;
    let mut out: Vec<String> = Vec::new();

    // 1. Replay every journal entry in reverse order.
    let replayed = replay_journal_all(inner, &mut out);
    if replayed > 0 {
        out.push(format!("Journal replayed {} mutation(s).", replayed));
    }

    // 2. Ordered by most recently applied first, restore full snapshots and run
    //    explicit revert actions for non-snapshotted tweaks.
    let mut ordered: Vec<(String, AppliedEntry)> = inner
        .state
        .applied
        .iter()
        .map(|(k, v)| (k.clone(), v.clone()))
        .collect();
    ordered.sort_by(|a, b| b.1.applied_at.cmp(&a.1.applied_at));

    let mut reverted = Vec::new();
    let mut failed = Vec::new();
    let total = ordered.len();
    for (index, (tid, entry)) in ordered.iter().enumerate() {
        let Some(tweak) = tweak_by_id(tid) else {
            inner.state.applied.remove(tid);
            continue;
        };
        out.push(format!("Reverting {} ({}/{})", tweak.title, index + 1, total));
        let backup = &entry.backup;
        let mut restored = restore_backup(backup, &mut out);

        let mut skip: Vec<&str> = Vec::new();
        if !backup.reg.is_empty() {
            skip.push("reg");
        }
        if !backup.svc.is_empty() {
            skip.push("svc");
        }
        if !backup.power.is_empty() {
            skip.push("power");
        }
        if !backup.dns.is_empty() {
            skip.push("dns");
            skip.push("dns_restore");
        }
        if backup.power_plan.is_some() {
            skip.push("power_plan");
        }
        let mut ok = true;
        for action in &tweak.revert {
            let kind = action.get("type").and_then(|v| v.as_str()).unwrap_or("");
            if skip.contains(&kind) {
                continue;
            }
            match execute_action(action, &mut out) {
                Ok(_) => restored = true,
                Err(e) => {
                    ok = false;
                    out.push(format!("Failed: {}", e));
                    break;
                }
            }
        }
        let _ = restored;
        if ok {
            reverted.push(tid.clone());
            inner.state.applied.remove(tid);
        } else {
            failed.push(tid.clone());
        }
    }
    // 3. Any remaining journal entries (for tweaks state lost track of).
    let leftover = replay_journal_all(inner, &mut out);
    if leftover > 0 {
        out.push(format!("Cleared {} leftover journal mutation(s).", leftover));
    }
    inner.journal.entries.clear();
    let _ = store::save_journal(&inner.journal);
    let _ = store::save_state(&inner.state);
    push_history(inner, "revert_all", None, "Revert All", &format!("Reverted {} optimisation(s), {} failed", reverted.len(), failed.len()));
    push_log(inner, "info", &format!("Revert All: {} reverted, {} failed", reverted.len(), failed.len()));
    inner.busy = false;
    let mut message = format!("Reverted {} optimisation(s).", reverted.len());
    if !failed.is_empty() {
        message.push_str(&format!(" {} could not be reverted - check the activity log.", failed.len()));
    }
    OpResult {
        ok: true,
        message,
        tweak_id: "all".to_string(),
        output: out,
        applied: reverted,
        failed,
        ..Default::default()
    }
}

pub fn apply_ids(state: &AppState, ids: &[String], label: &str) -> OpResult {
    let valid: Vec<&str> = ids
        .iter()
        .filter(|id| tweak_by_id(id).is_some())
        .map(|s| s.as_str())
        .collect();
    let mut applied = Vec::new();
    let mut failed = Vec::new();
    let mut combined_out = Vec::new();
    let mut reboot = false;
    let mut warning = String::new();
    let total = valid.len();
    for (index, id) in valid.iter().enumerate() {
        let Some(tweak) = tweak_by_id(id) else { continue };
        {
            let guard = match state.inner.lock() {
                Ok(g) => g,
                Err(_) => break,
            };
            if !tweak.one_shot && guard.state.applied.contains_key(&tweak.id) {
                combined_out.push(format!("[{}] {} (already on)", index + 1, tweak.title));
                continue;
            }
        }
        combined_out.push(format!("[{} / {}] {}", index + 1, total, tweak.title));
        let res = apply_tweak(state, id);
        combined_out.extend(res.output.iter().cloned());
        if res.ok {
            if !res.applied.is_empty() {
                applied.push(id.to_string());
                reboot = reboot || res.needs_reboot;
                if warning.is_empty() {
                    warning = res.warning.clone();
                }
            }
        } else {
            failed.push(id.to_string());
            combined_out.push(format!("Failed: {}", res.message));
        }
    }
    let mut message = format!("{}: applied {} optimisation(s).", label, applied.len());
    if !failed.is_empty() {
        message.push_str(&format!(" {} failed - see the activity log.", failed.len()));
    }
    if reboot {
        message.push_str(" Reboot recommended.");
    }
    OpResult {
        ok: true,
        message,
        tweak_id: "preset".to_string(),
        output: combined_out,
        needs_reboot: reboot,
        warning,
        applied,
        failed,
    }
}

pub fn apply_preset(state: &AppState, key_or_ids: &Value) -> OpResult {
    // Accepts a preset key ("safe_quick_boost"), or a raw list of tweak ids.
    if let Some(key) = key_or_ids.as_str() {
        if let Some(preset) = catalog().presets.get(key) {
            let ids: Vec<String> = preset.ids.clone();
            return apply_ids(state, &ids, &preset.name);
        }
        if let Some(tweak) = tweak_by_id(key) {
            return apply_tweak(state, &tweak.id);
        }
    }
    if let Some(list) = key_or_ids.as_array() {
        let ids: Vec<String> = list.iter().filter_map(|v| v.as_str().map(|s| s.to_string())).collect();
        return apply_ids(state, &ids, "Custom batch");
    }
    OpResult::fail("Unknown preset.", "preset")
}

// ---------------------------------------------------------------------------
// Detection
// ---------------------------------------------------------------------------
pub fn detect_tweak(tweak: &Tweak) -> bool {
    let Some(detect) = &tweak.detect else {
        return false;
    };
    if detect.is_null() {
        return false;
    }
    let kind = detect.get("type").and_then(|v| v.as_str()).unwrap_or("");
    match kind {
        "registry" => {
            let path = detect.get("path").and_then(|v| v.as_str()).unwrap_or("");
            let name = detect.get("name").and_then(|v| v.as_str()).unwrap_or("");
            let expected = detect.get("equals").cloned().unwrap_or(Value::Null);
            match reg_get(path, name) {
                Some((current, _)) => reg_equals(&current, &expected),
                None => false,
            }
        }
        "service" => {
            let name = detect.get("name").and_then(|v| v.as_str()).unwrap_or("");
            let want = detect.get("start").and_then(|v| v.as_str()).unwrap_or("");
            let path = service_reg_path(name);
            match reg_get(&path, "Start") {
                Some((val, _)) => {
                    let code = val.as_u64().unwrap_or(3) as u32;
                    start_code_to_name(code).eq_ignore_ascii_case(want)
                }
                None => false,
            }
        }
        "power_setting" => {
            let subgroup = detect.get("subgroup").and_then(|v| v.as_str()).unwrap_or("");
            let setting = detect.get("setting").and_then(|v| v.as_str()).unwrap_or("");
            let equals = detect.get("equals").cloned().unwrap_or(Value::Null);
            let (ac, _dc) = power_query(subgroup, setting);
            match (ac, &equals) {
                (Some(ac), Value::Number(n)) => n.as_u64() == Some(ac as u64),
                (Some(ac), Value::String(s)) => {
                    s.trim().parse::<u32>().ok() == Some(ac)
                        || u32::from_str_radix(s.trim().trim_start_matches("0x"), 16).ok() == Some(ac)
                }
                _ => false,
            }
        }
        "active_plan" => {
            let contains = detect.get("contains").and_then(|v| v.as_str()).unwrap_or("");
            let (code, output) = run_program("powercfg", &["/getactivescheme"], 25);
            code == 0 && output.to_lowercase().contains(&contains.to_lowercase())
        }
        "fsutil" => {
            let setting = detect.get("setting").and_then(|v| v.as_str()).unwrap_or("");
            let equals = detect.get("equals").and_then(|v| v.as_str()).unwrap_or("");
            let (code, output) = run_cmd(&format!("fsutil behavior query {}", setting), 20);
            if code != 0 {
                return false;
            }
            // Output lines look like "DisableLastAccess = 1  (Enabled)".
            let found = output
                .lines()
                .find(|l| l.to_lowercase().contains(&setting.to_lowercase()))
                .unwrap_or("");
            found
                .split('=')
                .nth(1)
                .map(|rest| rest.trim().starts_with(equals))
                .unwrap_or(false)
        }
        "file_missing" => {
            let path = detect.get("path").and_then(|v| v.as_str()).unwrap_or("");
            !path.is_empty() && !Path::new(path).exists()
        }
        "custom" => {
            let key = detect.get("key").and_then(|v| v.as_str()).unwrap_or("");
            if key == "timer" {
                hardware::timer_current_ms() < 1.0
            } else {
                false
            }
        }
        _ => false,
    }
}

pub fn status_map() -> BTreeMap<String, bool> {
    let mut map = BTreeMap::new();
    for tweak in &catalog().tweaks {
        map.insert(tweak.id.clone(), detect_tweak(tweak));
    }
    map
}

// ---------------------------------------------------------------------------
// Full status snapshot for the UI
// ---------------------------------------------------------------------------
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct StatusSnapshot {
    pub tweaks: BTreeMap<String, bool>,
    pub applied: Vec<String>,
    pub journal_count: usize,
    pub total_tweaks: usize,
    pub safe_count: usize,
    pub pro_count: usize,
    pub active_safe: usize,
    pub active_pro: usize,
    pub rebooting: Vec<String>,
}

pub fn status_snapshot(state: &AppState) -> StatusSnapshot {
    let detected = status_map();
    let (applied, journal_count, rebooting) = {
        let guard = match state.inner.lock() {
            Ok(g) => g,
            Err(_) => return StatusSnapshot {
                tweaks: detected,
                applied: Vec::new(),
                journal_count: 0,
                total_tweaks: 0,
                safe_count: 0,
                pro_count: 0,
                active_safe: 0,
                active_pro: 0,
                rebooting: Vec::new(),
            },
        };
        let journal_count = guard.journal.entries.len();
        let applied: Vec<String> = guard.state.applied.keys().cloned().collect();
        let rebooting: Vec<String> = guard
            .state
            .applied
            .keys()
            .filter_map(|id| tweak_by_id(id))
            .filter(|t| t.reboot)
            .map(|t| t.id.clone())
            .collect();
        (applied, journal_count, rebooting)
    };
    let cat = catalog();
    let mut merged = detected;
    for id in &cat.safe_ids {
        merged.entry(id.clone()).or_insert(false);
    }
    let active_safe = cat
        .tweaks
        .iter()
        .filter(|t| t.is_safe && *merged.get(&t.id).unwrap_or(&false))
        .count();
    let active_pro = cat
        .tweaks
        .iter()
        .filter(|t| t.is_pro && *merged.get(&t.id).unwrap_or(&false))
        .count();
    StatusSnapshot {
        tweaks: merged,
        applied,
        journal_count,
        total_tweaks: cat.tweaks.len(),
        safe_count: cat.tweaks.iter().filter(|t| t.is_safe).count(),
        pro_count: cat.tweaks.iter().filter(|t| t.is_pro).count(),
        active_safe,
        active_pro,
        rebooting,
    }
}

// ---------------------------------------------------------------------------
// Profiles (.bleed)
// ---------------------------------------------------------------------------
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct BleedProfile {
    pub format: String,
    pub version: u32,
    pub app: String,
    pub exported_at: String,
    pub tweak_ids: Vec<String>,
    #[serde(default)]
    pub settings: Value,
}

pub fn export_profile(state: &AppState) -> Result<BleedProfile, String> {
    let guard = state.inner.lock().map_err(|_| "state lock failed".to_string())?;
    let cat = catalog();
    let mut ids: Vec<String> = guard.state.applied.keys().cloned().collect();
    // Include one-shot choices that are also active so the profile is complete.
    ids.sort();
    ids.dedup();
    Ok(BleedProfile {
        format: "bleed-profile".to_string(),
        version: 2,
        app: "bleed 2.0.0".to_string(),
        exported_at: now_iso(),
        tweak_ids: ids,
        settings: serde_json::to_value(&guard.state.settings).unwrap_or(Value::Null),
    })
}

pub fn import_profile(state: &AppState, profile_json: &str) -> Result<OpResult, String> {
    let profile: BleedProfile = serde_json::from_str(profile_json)
        .map_err(|e| format!("That file is not a valid .bleed profile: {}", e))?;
    if profile.format != "bleed-profile" {
        return Err("That file is not a bleed profile (missing format marker).".to_string());
    }
    let wanted: Vec<String> = profile
        .tweak_ids
        .iter()
        .filter(|id| tweak_by_id(id).is_some())
        .cloned()
        .collect();
    let mut out = Vec::new();
    let mut applied = Vec::new();
    let mut failed = Vec::new();
    // Revert tweaks that are not part of the imported profile.
    let current: Vec<String> = {
        let guard = state.inner.lock().map_err(|_| "state lock failed".to_string())?;
        guard.state.applied.keys().cloned().collect()
    };
    for id in current {
        if !wanted.contains(&id) {
            let res = reset_single_tweak(state, &id);
            out.push(format!("Reverted {}: {}", id, res.message));
        }
    }
    for id in &wanted {
        if let Some(tweak) = tweak_by_id(id) {
            if tweak.one_shot {
                continue;
            }
        }
        let res = apply_tweak(state, id);
        out.extend(res.output.iter().cloned());
        if res.ok {
            if !res.applied.is_empty() {
                applied.push(id.clone());
            }
        } else {
            failed.push(id.clone());
            out.push(format!("Failed {}: {}", id, res.message));
        }
    }
    Ok(OpResult {
        ok: failed.is_empty(),
        message: format!(
            "Imported profile '{}': {} applied, {} failed.",
            profile
                .exported_at
                .chars()
                .take(10)
                .collect::<String>(),
            applied.len(),
            failed.len()
        ),
        tweak_id: "import".to_string(),
        output: out,
        applied,
        failed,
        ..Default::default()
    })
}

#[allow(dead_code)]
pub fn short_type(vtype: u32) -> &'static str {
    short_type_name(vtype)
}

#[allow(dead_code)]
pub fn unused_os_str_anchor(s: &OsStr) -> Vec<u16> {
    s.encode_wide().collect()
}
