//! Latency & Frame Pacing Lab: async TCP/ICMP ping matrix, DNS resolver
//! benchmark, one-click adapter DNS setter, DHCP restore and stack reset.

use serde::{Deserialize, Serialize};
use std::net::IpAddr;
use std::time::{Duration, Instant};
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::{TcpStream, UdpSocket};

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct RegionTarget {
    pub region: String,
    pub host: String,
    pub port: u16,
    pub fallback_ip: String,
}

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct PingRow {
    pub region: String,
    pub host: String,
    pub target: String,
    pub ok: bool,
    pub tcp_min: Option<f64>,
    pub tcp_avg: Option<f64>,
    pub tcp_jitter: Option<f64>,
    pub icmp_min: Option<f64>,
    pub icmp_avg: Option<f64>,
    pub samples: Vec<f64>,
    pub rating: String,
    pub note: String,
}

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct DnsRow {
    pub name: String,
    pub server: String,
    pub ok: bool,
    pub min_ms: Option<f64>,
    pub avg_ms: Option<f64>,
    pub rating: String,
}

pub fn region_targets() -> Vec<RegionTarget> {
    vec![
        RegionTarget {
            region: "EU Frankfurt".to_string(),
            host: "fra.speedtest.clouvider.net".to_string(),
            port: 80,
            fallback_ip: "91.199.118.184".to_string(),
        },
        RegionTarget {
            region: "EU Paris".to_string(),
            host: "ping.online.net".to_string(),
            port: 80,
            fallback_ip: "51.158.1.21".to_string(),
        },
        RegionTarget {
            region: "NA East".to_string(),
            host: "nyc.speedtest.clouvider.net".to_string(),
            port: 80,
            fallback_ip: "194.33.45.192".to_string(),
        },
        RegionTarget {
            region: "Middle East Bahrain".to_string(),
            host: "speedtest.batelco.com.bh".to_string(),
            port: 80,
            fallback_ip: "217.17.233.8".to_string(),
        },
        RegionTarget {
            region: "Asia Tokyo".to_string(),
            host: "speedtest.bbtec.net".to_string(),
            port: 80,
            fallback_ip: "219.188.200.8".to_string(),
        },
    ]
}

pub fn dns_resolvers() -> Vec<(&'static str, &'static str)> {
    vec![
        ("Cloudflare", "1.1.1.1"),
        ("Google", "8.8.8.8"),
        ("Quad9", "9.9.9.9"),
        ("NextDNS", "45.90.28.0"),
    ]
}

fn rating_for(ms: Option<f64>, ok: bool) -> String {
    match (ms, ok) {
        (_, false) => "unreachable".to_string(),
        (Some(v), true) if v < 35.0 => "excellent".to_string(),
        (Some(v), true) if v <= 80.0 => "good".to_string(),
        (Some(v), true) if v <= 160.0 => "fair".to_string(),
        _ => "high".to_string(),
    }
}

async fn resolve_target(target: &RegionTarget) -> Option<IpAddr> {
    if let Ok(Ok(mut addrs)) = tokio::time::timeout(
        Duration::from_secs(2),
        tokio::net::lookup_host((target.host.as_str(), target.port)),
    )
    .await
    {
        while let Some(addr) = addrs.next() {
            if addr.is_ipv4() {
                return Some(addr.ip());
            }
            let _ = addr;
        }
    }
    target.fallback_ip.parse::<IpAddr>().ok()
}

async fn tcp_sample(ip: IpAddr, port: u16, timeout_ms: u64) -> Option<f64> {
    let started = Instant::now();
    match tokio::time::timeout(
        Duration::from_millis(timeout_ms),
        TcpStream::connect((ip, port)),
    )
    .await
    {
        Ok(Ok(_stream)) => Some(started.elapsed().as_secs_f64() * 1000.0),
        _ => None,
    }
}

async fn icmp_samples(host: &str, count: u32) -> Vec<f64> {
    let mut cmd = tokio::process::Command::new("ping.exe");
    cmd.args(["-n", &count.to_string(), "-w", "1000", host]);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000);
    }
    let Ok(Ok(output)) = tokio::time::timeout(Duration::from_secs(6), cmd.output()).await else {
        return Vec::new();
    };
    let text = String::from_utf8_lossy(&output.stdout);
    let mut times = Vec::new();
    for line in text.lines() {
        let lower = line.to_lowercase();
        if !lower.contains("ttl=") {
            continue;
        }
        if let Some(idx) = lower.find("time<1ms") {
            let _ = idx;
            times.push(0.5);
        } else if let Some(pos) = lower.find("time=") {
            let rest = &lower[pos + 5..];
            let num: String = rest.chars().take_while(|c| c.is_ascii_digit() || *c == '.').collect();
            if let Ok(v) = num.parse::<f64>() {
                times.push(v);
            }
        }
    }
    times
}

pub async fn ping_region(target: RegionTarget) -> PingRow {
    let mut row = PingRow {
        region: target.region.clone(),
        host: target.host.clone(),
        target: target.fallback_ip.clone(),
        ..Default::default()
    };
    let Some(ip) = resolve_target(&target).await else {
        row.note = "Could not resolve target host".to_string();
        row.rating = "unreachable".to_string();
        return row;
    };
    row.target = ip.to_string();
    let mut samples = Vec::new();
    for _ in 0..4 {
        if let Some(ms) = tcp_sample(ip, target.port, 2500).await {
            samples.push(ms);
        }
    }
    if !samples.is_empty() {
        row.ok = true;
        let min = samples.iter().cloned().fold(f64::INFINITY, f64::min);
        let max = samples.iter().cloned().fold(0.0f64, f64::max);
        let avg = samples.iter().sum::<f64>() / samples.len() as f64;
        row.tcp_min = Some(min);
        row.tcp_avg = Some(avg);
        row.tcp_jitter = Some((max - min).max(0.0));
    }
    let icmp = icmp_samples(&target.host, 4).await;
    if !icmp.is_empty() {
        row.icmp_min = Some(icmp.iter().cloned().fold(f64::INFINITY, f64::min));
        row.icmp_avg = Some(icmp.iter().sum::<f64>() / icmp.len() as f64);
    }
    row.samples = samples;
    row.rating = rating_for(row.tcp_avg, row.ok);
    if !row.ok {
        row.note = "TCP probe blocked or timed out (common behind firewalls)".to_string();
    }
    row
}

pub async fn ping_matrix() -> Vec<PingRow> {
    let targets = region_targets();
    let mut handles = Vec::new();
    for target in targets {
        handles.push(tokio::spawn(ping_region(target)));
    }
    let mut rows = Vec::new();
    for handle in handles {
        if let Ok(row) = handle.await {
            rows.push(row);
        }
    }
    rows
}

fn build_dns_query(host: &str) -> (Vec<u8>, u16) {
    let seed = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.subsec_nanos() as u16)
        .unwrap_or(0x1234);
    let qid = seed ^ 0x5A3C;
    let mut query = Vec::new();
    query.extend_from_slice(&qid.to_be_bytes());
    query.extend_from_slice(&0x0100u16.to_be_bytes()); // standard query, recursion desired
    query.extend_from_slice(&1u16.to_be_bytes()); // QDCOUNT
    query.extend_from_slice(&0u16.to_be_bytes());
    query.extend_from_slice(&0u16.to_be_bytes());
    query.extend_from_slice(&0u16.to_be_bytes());
    for label in host.split('.') {
        query.push(label.len() as u8);
        query.extend_from_slice(label.as_bytes());
    }
    query.push(0);
    query.extend_from_slice(&1u16.to_be_bytes()); // QTYPE A
    query.extend_from_slice(&1u16.to_be_bytes()); // QCLASS IN
    (query, qid)
}

async fn dns_sample(server: &str, timeout_ms: u64) -> Option<f64> {
    let (query, qid) = build_dns_query("steamcommunity.com");
    let bind = if server.contains(':') { "[::]:0" } else { "0.0.0.0:0" };
    let socket = UdpSocket::bind(bind).await.ok()?;
    let addr = format!("{}:53", server);
    let started = Instant::now();
    socket.send_to(&query, &addr).await.ok()?;
    let mut buf = [0u8; 512];
    let recv = tokio::time::timeout(Duration::from_millis(timeout_ms), socket.recv_from(&mut buf)).await;
    match recv {
        Ok(Ok((len, _))) if len >= 2 => {
            let resp_id = u16::from_be_bytes([buf[0], buf[1]]);
            if resp_id == qid {
                Some(started.elapsed().as_secs_f64() * 1000.0)
            } else {
                None
            }
        }
        _ => None,
    }
}

async fn bench_dns(name: &'static str, server: &'static str) -> DnsRow {
    let mut samples = Vec::new();
    for _ in 0..4 {
        if let Some(ms) = dns_sample(server, 1800).await {
            samples.push(ms);
        }
    }
    let ok = !samples.is_empty();
    let min = samples.iter().cloned().fold(f64::INFINITY, f64::min);
    let avg = if ok { samples.iter().sum::<f64>() / samples.len() as f64 } else { 0.0 };
    DnsRow {
        name: name.to_string(),
        server: server.to_string(),
        ok,
        min_ms: if ok { Some(min) } else { None },
        avg_ms: if ok { Some(avg) } else { None },
        rating: rating_for(if ok { Some(avg) } else { None }, ok),
    }
}

pub async fn dns_benchmark() -> Vec<DnsRow> {
    let mut handles = Vec::new();
    for (name, server) in dns_resolvers() {
        handles.push(tokio::spawn(bench_dns(name, server)));
    }
    let mut rows = Vec::new();
    for handle in handles {
        if let Ok(row) = handle.await {
            rows.push(row);
        }
    }
    rows.sort_by(|a, b| match (a.ok, b.ok) {
        (true, true) => a.avg_ms.partial_cmp(&b.avg_ms).unwrap_or(std::cmp::Ordering::Equal),
        (true, false) => std::cmp::Ordering::Less,
        (false, true) => std::cmp::Ordering::Greater,
        _ => std::cmp::Ordering::Equal,
    });
    rows
}

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct AdapterDns {
    pub name: String,
    pub description: String,
    pub status: String,
    pub interface_index: u32,
    pub servers: Vec<String>,
    pub is_dhcp: bool,
}

pub async fn adapter_dns_list() -> Vec<AdapterDns> {
    let script = "$out = @(Get-NetAdapter -Physical -ErrorAction SilentlyContinue | ForEach-Object { $a = $_; $dns = Get-DnsClientServerAddress -InterfaceIndex $a.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue; [pscustomobject]@{ Name = $a.Name; Description = $a.InterfaceDescription; Status = [string]$a.Status; Index = $a.ifIndex; Servers = @($dns.ServerAddresses) } }); $out | ConvertTo-Json -Compress -Depth 4";
    let result = tokio::task::spawn_blocking(move || crate::tweaks::run_powershell(script, 25)).await;
    let Ok((code, output)) = result else {
        return Vec::new();
    };
    if code != 0 || output.trim().is_empty() {
        return Vec::new();
    }
    let Ok(value) = serde_json::from_str::<serde_json::Value>(output.trim()) else {
        return Vec::new();
    };
    let items: Vec<&serde_json::Value> = match &value {
        serde_json::Value::Array(a) => a.iter().collect(),
        serde_json::Value::Object(_) => vec![&value],
        _ => Vec::new(),
    };
    let mut out = Vec::new();
    for item in items {
        let servers: Vec<String> = match item.get("Servers") {
            Some(serde_json::Value::Array(a)) => a
                .iter()
                .filter_map(|v| v.as_str().map(|s| s.to_string()))
                .collect(),
            Some(serde_json::Value::String(s)) if !s.is_empty() => vec![s.clone()],
            _ => Vec::new(),
        };
        out.push(AdapterDns {
            name: item.get("Name").and_then(|v| v.as_str()).unwrap_or("").to_string(),
            description: item.get("Description").and_then(|v| v.as_str()).unwrap_or("").to_string(),
            status: item.get("Status").and_then(|v| v.as_str()).unwrap_or("").to_string(),
            interface_index: item.get("Index").and_then(|v| v.as_u64()).unwrap_or(0) as u32,
            is_dhcp: servers.is_empty() || (servers.len() == 1 && servers[0].eq_ignore_ascii_case("none")),
            servers: servers.into_iter().filter(|s| !s.eq_ignore_ascii_case("none")).collect(),
        });
    }
    out
}

pub fn set_dns(servers: &[String]) -> Result<String, String> {
    let cleaned: Vec<String> = servers
        .iter()
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty())
        .collect();
    for s in &cleaned {
        if s.parse::<std::net::Ipv4Addr>().is_err() && s.parse::<std::net::Ipv6Addr>().is_err() {
            return Err(format!("'{}' is not a valid IP address.", s));
        }
    }
    crate::tweaks::set_adapter_dns(&cleaned)
}

pub fn restore_dhcp_dns() -> Result<String, String> {
    crate::tweaks::reset_adapter_dns_dhcp()
}

pub fn flush_dns_and_reset() -> Result<String, String> {
    let mut out: Vec<String> = Vec::new();
    let (c1, o1) = crate::tweaks::run_program("ipconfig.exe", &["/flushdns"], 30);
    out.push(format!("ipconfig /flushdns exited with code {}", c1));
    if !o1.is_empty() {
        out.extend(o1.lines().map(|l| l.trim().to_string()).filter(|l| !l.is_empty()));
    }
    let (c2, o2) = crate::tweaks::run_program("netsh.exe", &["winsock", "reset"], 45);
    out.push(format!("netsh winsock reset exited with code {}", c2));
    if !o2.trim().is_empty() {
        out.extend(o2.lines().map(|l| l.trim().to_string()).filter(|l| !l.is_empty()));
    }
    let (c3, o3) = crate::tweaks::run_program("netsh.exe", &["int", "ip", "reset"], 45);
    out.push(format!("netsh int ip reset exited with code {}", c3));
    if !o3.trim().is_empty() {
        out.extend(o3.lines().map(|l| l.trim().to_string()).filter(|l| !l.is_empty()));
    }
    Ok(format!(
        "Flushed DNS and reset Winsock + TCP/IP.\n{}",
        out.join("\n")
    ))
}

// Keeps the unused import warning away when async read/write helpers are not needed.
#[allow(dead_code)]
async fn _drain(mut stream: TcpStream) {
    let mut buf = [0u8; 1];
    let _ = stream.read(&mut buf).await;
    let _ = stream.write_all(&[]).await;
}
