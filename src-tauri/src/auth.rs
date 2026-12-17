//! HWID generation and Cloudflare Worker key verification.
//! Preserves the exact v1 legacy salt so existing keys stay bound to the same
//! hardware fingerprint. Tokens are cached in a HMAC-signed key.dat file.

use crate::store::{data_dir, ensure_data_dir, hidden, key_path, now_iso, write_json_atomic};
use base64::Engine;
use chrono::{DateTime, Duration, Utc};
use hmac::{Hmac, Mac};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};

pub const APP_SALT: &str = "NovaOptimizer::license::v1";
pub const VERIFY_URL: &str = "https://bleed-auth.koki-kn17.workers.dev/v1/verify";
pub const USER_AGENT: &str = "Bleed/2.0";
pub const KEY_TTL_HOURS: i64 = 24;

type HmacSha256 = Hmac<Sha256>;

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct LicenseInfo {
    pub active: bool,
    pub key_masked: String,
    pub plan: String,
    pub expires_at: Option<String>,
    pub hwid: String,
    pub message: String,
    pub source: String,
}

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
struct CachePayload {
    #[serde(default)]
    key: String,
    #[serde(default)]
    hwid: String,
    #[serde(default)]
    plan: String,
    #[serde(default)]
    source: String,
    #[serde(default)]
    issued_at: String,
    #[serde(default)]
    expires_at: String,
    #[serde(default)]
    last_seen: String,
}

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
struct CacheFile {
    #[serde(default)]
    v: u32,
    payload: CachePayload,
    #[serde(default)]
    signature: String,
}

fn sha256_hex(data: &[u8]) -> String {
    let mut hasher = Sha256::new();
    hasher.update(data);
    hex::encode(hasher.finalize())
}

fn cache_secret(hwid: &str) -> Vec<u8> {
    Sha256::digest(format!("{}|cache|{}", APP_SALT, hwid).as_bytes()).to_vec()
}

fn sign_payload(payload: &CachePayload, hwid: &str) -> String {
    // Canonical JSON with sorted keys mirrors Python json.dumps(sort_keys=True,
    // separators=(",", ":")), so a legacy key.dat stays readable if fields match.
    let canonical = format!(
        "{{\"expires_at\":{},\"hwid\":{},\"issued_at\":{},\"key\":{},\"last_seen\":{},\"plan\":{},\"source\":{}}}",
        json_str(&payload.expires_at),
        json_str(&payload.hwid),
        json_str(&payload.issued_at),
        json_str(&payload.key),
        json_str(&payload.last_seen),
        json_str(&payload.plan),
        json_str(&payload.source),
    );
    let mut mac = HmacSha256::new_from_slice(&cache_secret(hwid)).expect("hmac key");
    mac.update(canonical.as_bytes());
    hex::encode(mac.finalize().into_bytes())
}

fn json_str(value: &str) -> String {
    serde_json::to_string(value).unwrap_or_else(|_| "\"\"".to_string())
}

// ---------------------------------------------------------------------------
// HWID
// ---------------------------------------------------------------------------
fn wmi_components() -> std::collections::HashMap<String, String> {
    let mut out = std::collections::HashMap::new();
    let script = "$cs=Get-CimInstance Win32_ComputerSystemProduct -ErrorAction SilentlyContinue;\
$bb=Get-CimInstance Win32_BaseBoard -ErrorAction SilentlyContinue;\
$cpu=Get-CimInstance Win32_Processor -ErrorAction SilentlyContinue | Select-Object -First 1;\
[pscustomobject]@{uuid=$cs.UUID;serial=$bb.SerialNumber;board=$bb.Product;cpu=$cpu.ProcessorId;cpuName=$cpu.Name} | ConvertTo-Json -Compress";
    if let Ok(output) = hidden("powershell")
        .args(["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script])
        .output()
    {
        let text = String::from_utf8_lossy(&output.stdout);
        if let Ok(Value::Object(map)) = serde_json::from_str::<Value>(text.trim()) {
            for (k, v) in map {
                let s = match v {
                    Value::String(s) => s,
                    Value::Null => String::new(),
                    other => other.to_string(),
                };
                if !s.is_empty() {
                    out.insert(k, s);
                }
            }
        }
    }
    out
}

fn machine_guid() -> String {
    use winreg::enums::*;
    use winreg::RegKey;
    let hklm = RegKey::predef(HKEY_LOCAL_MACHINE);
    hklm.open_subkey_with_flags(r"SOFTWARE\Microsoft\Cryptography", KEY_READ)
        .and_then(|k| k.get_value::<String, _>("MachineGuid"))
        .unwrap_or_default()
}

#[cfg(windows)]
fn volume_serial() -> String {
    use std::ffi::OsStr;
    use std::os::windows::ffi::OsStrExt;
    use windows::core::PCWSTR;
    use windows::Win32::Storage::FileSystem::GetVolumeInformationW;
    let sysroot = std::env::var("SystemDrive").unwrap_or_else(|_| "C:".to_string());
    let root = format!("{}\\", sysroot);
    let wide: Vec<u16> = OsStr::new(&root).encode_wide().chain(std::iter::once(0)).collect();
    let mut serial: u32 = 0;
    let ok = unsafe {
        GetVolumeInformationW(
            PCWSTR(wide.as_ptr()),
            None,
            None,
            Some(&mut serial),
            None,
            None,
        )
    };
    if ok.is_ok() {
        format!("{:08X}", serial)
    } else {
        String::new()
    }
}

#[cfg(not(windows))]
fn volume_serial() -> String {
    String::new()
}

fn compute_hwid() -> String {
    let parts = wmi_components();
    let get = |k: &str| parts.get(k).cloned().unwrap_or_default();
    let hostname = std::env::var("COMPUTERNAME").unwrap_or_default();
    let blob = format!(
        "{}|{}|{}|{}|{}|{}|{}",
        get("uuid"),
        get("serial"),
        get("board"),
        get("cpu"),
        machine_guid(),
        volume_serial(),
        hostname
    );
    let digest = sha256_hex(format!("{}{}", APP_SALT, blob).as_bytes()).to_uppercase();
    let groups: Vec<String> = digest
        .chars()
        .collect::<Vec<_>>()
        .chunks(4)
        .take(3)
        .map(|c| c.iter().collect::<String>())
        .collect();
    format!("BLEED-{}", groups.join("-"))
}

pub fn get_hwid(refresh: bool) -> String {
    let cache = data_dir().join("hwid.txt");
    if !refresh {
        if let Ok(value) = std::fs::read_to_string(&cache) {
            let v = value.trim().to_string();
            let valid = (v.starts_with("BLEED-") || v.starts_with("NOVA-"))
                && v.len() == 18
                && v.chars().skip(6).all(|c| c == '-' || c.is_ascii_hexdigit());
            if valid {
                return v;
            }
        }
    }
    let value = compute_hwid();
    ensure_data_dir();
    let _ = std::fs::write(&cache, &value);
    value
}

pub fn mask_key(key: &str) -> String {
    let k = key.trim();
    if k.len() <= 8 {
        return k.to_string();
    }
    format!("{}{}{}", &k[..4], "*".repeat(k.len().saturating_sub(8)), &k[k.len() - 4..])
}

// ---------------------------------------------------------------------------
// Local signed key cache
// ---------------------------------------------------------------------------
fn parse_time(value: &Value) -> Option<DateTime<Utc>> {
    match value {
        Value::Number(n) => {
            let mut ts = n.as_f64()?;
            if ts > 10_000_000_000.0 {
                ts /= 1000.0;
            }
            DateTime::from_timestamp(ts as i64, 0)
        }
        Value::String(s) => parse_time_str(s),
        _ => None,
    }
}

pub fn parse_time_str(text: &str) -> Option<DateTime<Utc>> {
    let trimmed = text.trim();
    if trimmed.is_empty() {
        return None;
    }
    if let Ok(ts) = trimmed.parse::<f64>() {
        let ts = if ts > 10_000_000_000.0 { ts / 1000.0 } else { ts };
        return DateTime::from_timestamp(ts as i64, 0);
    }
    if let Ok(dt) = DateTime::parse_from_rfc3339(trimmed) {
        return Some(dt.with_timezone(&Utc));
    }
    if let Ok(dt) = DateTime::parse_from_rfc3339(&trimmed.replace('Z', "+00:00")) {
        return Some(dt.with_timezone(&Utc));
    }
    if let Ok(naive) = chrono::NaiveDateTime::parse_from_str(trimmed, "%Y-%m-%dT%H:%M:%S%.f") {
        return Some(naive.and_utc());
    }
    if let Ok(naive) = chrono::NaiveDateTime::parse_from_str(trimmed, "%Y-%m-%d %H:%M:%S") {
        return Some(naive.and_utc());
    }
    None
}

fn load_cache(hwid: &str) -> Option<CachePayload> {
    let path = key_path();
    let file: CacheFile = crate::store::read_json(&path)?;
    if file.signature.is_empty() {
        return None;
    }
    let expected = sign_payload(&file.payload, hwid);
    if !constant_time_eq(&expected, &file.signature) {
        return None;
    }
    if file.payload.hwid != hwid {
        return None;
    }
    let expires = parse_time_str(&file.payload.expires_at)?;
    let now = Utc::now();
    if expires <= now {
        return None;
    }
    if let Some(last_seen) = parse_time_str(&file.payload.last_seen) {
        if now < last_seen - Duration::minutes(10) {
            return None;
        }
    }
    Some(file.payload)
}

fn constant_time_eq(a: &str, b: &str) -> bool {
    let ab = a.as_bytes();
    let bb = b.as_bytes();
    if ab.len() != bb.len() {
        return false;
    }
    let mut diff = 0u8;
    for i in 0..ab.len() {
        diff |= ab[i] ^ bb[i];
    }
    diff == 0
}

fn save_cache(hwid: &str, key: &str, expires_at: DateTime<Utc>, plan: &str, source: &str) -> Result<CachePayload, String> {
    let now = Utc::now();
    let payload = CachePayload {
        key: key.to_string(),
        hwid: hwid.to_string(),
        plan: plan.to_string(),
        source: source.to_string(),
        issued_at: now.to_rfc3339(),
        expires_at: expires_at.to_rfc3339(),
        last_seen: now.to_rfc3339(),
    };
    let signature = sign_payload(&payload, hwid);
    let file = CacheFile { v: 1, payload: payload.clone(), signature };
    write_json_atomic(&key_path(), &file)?;
    Ok(payload)
}

fn clear_cache() {
    let _ = std::fs::remove_file(key_path());
}

fn touch_cache(hwid: &str) {
    let path = key_path();
    if let Some(mut file) = crate::store::read_json::<CacheFile>(&path) {
        file.payload.last_seen = Utc::now().to_rfc3339();
        file.signature = sign_payload(&file.payload, hwid);
        let _ = write_json_atomic(&path, &file);
    }
}

pub fn load_cached_license() -> Option<LicenseInfo> {
    let hwid = get_hwid(false);
    let payload = load_cache(&hwid)?;
    touch_cache(&hwid);
    Some(LicenseInfo {
        active: true,
        key_masked: mask_key(&payload.key),
        plan: if payload.plan.is_empty() { "Pro".to_string() } else { payload.plan.clone() },
        expires_at: Some(payload.expires_at),
        hwid,
        message: "Activated from local signed cache".to_string(),
        source: "cache".to_string(),
    })
}

pub fn deactivate() -> LicenseInfo {
    clear_cache();
    let hwid = get_hwid(false);
    LicenseInfo {
        active: false,
        hwid,
        message: "Key deactivated on this PC".to_string(),
        ..Default::default()
    }
}

pub fn free_license(hwid: String, message: &str) -> LicenseInfo {
    LicenseInfo {
        active: false,
        key_masked: String::new(),
        plan: "Free".to_string(),
        expires_at: None,
        hwid,
        message: message.to_string(),
        source: "none".to_string(),
    }
}

fn extract_expiry(body: &Value) -> Option<DateTime<Utc>> {
    let candidates = [
        body.get("expires_at"),
        body.get("expiry"),
        body.get("expires"),
        body.get("expiration"),
        body.get("expiresAt"),
        body.get("data").and_then(|d| d.get("expires_at")),
        body.get("data").and_then(|d| d.get("expires")),
        body.get("license").and_then(|d| d.get("expires_at")),
    ];
    for c in candidates.into_iter().flatten() {
        if let Some(dt) = parse_time(c) {
            return Some(dt);
        }
    }
    None
}

fn extract_plan(body: &Value) -> String {
    let candidates = [
        body.get("plan"),
        body.get("tier"),
        body.get("type"),
        body.get("data").and_then(|d| d.get("plan")),
        body.get("data").and_then(|d| d.get("tier")),
    ];
    for c in candidates.into_iter().flatten() {
        if let Some(s) = c.as_str() {
            if !s.trim().is_empty() {
                return s.trim().to_string();
            }
        }
    }
    "Pro".to_string()
}

pub async fn verify_key_remote(key: &str) -> Result<LicenseInfo, String> {
    let key = key.trim().to_string();
    let hwid = get_hwid(false);
    if key.is_empty() {
        return Err("Enter a licence key first.".to_string());
    }
    let client = reqwest::Client::builder()
        .timeout(std::time::Duration::from_secs(15))
        .user_agent(USER_AGENT)
        .build()
        .map_err(|e| format!("HTTP client error: {}", e))?;
    let body = json!({"key": key, "hwid": hwid});
    let response = client
        .post(VERIFY_URL)
        .header("Accept", "application/json")
        .json(&body)
        .send()
        .await
        .map_err(|e| {
            if e.is_timeout() {
                "Verification timed out. Check your connection and try again.".to_string()
            } else {
                format!("Could not reach the verification server: {}", e)
            }
        })?;
    let status = response.status();
    let text = response.text().await.unwrap_or_default();
    let parsed: Value = serde_json::from_str(&text).unwrap_or(Value::Null);

    if !status.is_success() {
        let msg = parsed
            .get("error")
            .or_else(|| parsed.get("message"))
            .and_then(|v| v.as_str())
            .unwrap_or("Invalid or expired key");
        return Err(format!("{} (HTTP {})", msg, status.as_u16()));
    }

    // Unlock only when the server explicitly returns "valid": true.
    let valid = parsed.get("valid").and_then(|v| v.as_bool()).unwrap_or(false);
    if !valid {
        let msg = parsed
            .get("error")
            .or_else(|| parsed.get("message"))
            .and_then(|v| v.as_str())
            .unwrap_or("Key rejected by the verification server");
        return Err(msg.to_string());
    }

    let expires = extract_expiry(&parsed).unwrap_or_else(|| Utc::now() + Duration::hours(KEY_TTL_HOURS));
    let plan = extract_plan(&parsed);
    save_cache(&hwid, &key, expires, &plan, "api")?;
    Ok(LicenseInfo {
        active: true,
        key_masked: mask_key(&key),
        plan,
        expires_at: Some(expires.to_rfc3339()),
        hwid,
        message: "Licence activated".to_string(),
        source: "api".to_string(),
    })
}

// Keep base64 + now_iso available for profile/export helpers shared by modules.
#[allow(dead_code)]
pub fn b64(data: &[u8]) -> String {
    base64::engine::general_purpose::STANDARD.encode(data)
}

#[allow(dead_code)]
pub fn stamp() -> String {
    now_iso()
}
