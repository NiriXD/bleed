//! Discord Rich Presence over the native Discord IPC named pipe.
//! Runs on a dedicated background thread; the rest of the app only sends
//! lightweight commands through a channel held in AppState.

use discord_rich_presence::activity::{Activity, Assets, Button};
use discord_rich_presence::{DiscordIpc, DiscordIpcClient};
use serde::{Deserialize, Serialize};
use std::sync::mpsc::{channel, Receiver, Sender};
use std::time::Duration;

pub const DISCORD_APP_ID: &str = "1582415427181486112";
pub const LARGE_IMAGE_KEY: &str = "bleed_logo";
pub const WEBSITE_URL: &str = "https://getbleed.surge.sh/";
pub const GITHUB_URL: &str = "https://github.com/NiriXD/bleed";

#[derive(Clone, Debug)]
pub enum RpcCommand {
    /// Update the presence. `state` is the status line, e.g. "Idle - 12/50 tweaks active".
    Update { details: String, state: String },
    /// Clear presence and disconnect.
    Disable,
}

#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct RpcStatus {
    pub enabled: bool,
    pub connected: bool,
    pub last_state: String,
    pub last_error: String,
}

fn build_activity<'a>(details: &'a str, state: &'a str) -> Activity<'a> {
    let assets = Assets::new()
        .large_image(LARGE_IMAGE_KEY)
        .large_text("bleed v2.0.0");
    Activity::new()
        .details(details)
        .state(state)
        .assets(assets)
        .buttons(vec![
            Button::new("Download bleed", WEBSITE_URL),
            Button::new("GitHub Source", GITHUB_URL),
        ])
}

fn connect_client() -> Result<DiscordIpcClient, String> {
    let mut client = DiscordIpcClient::new(DISCORD_APP_ID).map_err(|e| e.to_string())?;
    client.connect().map_err(|e| e.to_string())?;
    Ok(client)
}

/// Spawn the Rich Presence worker thread and return the command sender.
pub fn spawn_worker() -> Sender<RpcCommand> {
    let (tx, rx): (Sender<RpcCommand>, Receiver<RpcCommand>) = channel();
    std::thread::Builder::new()
        .name("bleed-discord-rpc".to_string())
        .spawn(move || worker_loop(rx))
        .ok();
    tx
}

fn worker_loop(rx: Receiver<RpcCommand>) {
    let mut client: Option<DiscordIpcClient> = None;
    let mut last: Option<(String, String)> = None;
    loop {
        // Wait for a command, but wake up periodically to retry a dropped pipe.
        let cmd = match rx.recv_timeout(Duration::from_secs(12)) {
            Ok(cmd) => Some(cmd),
            Err(std::sync::mpsc::RecvTimeoutError::Timeout) => None,
            Err(std::sync::mpsc::RecvTimeoutError::Disconnected) => break,
        };
        match cmd {
            Some(RpcCommand::Disable) => {
                if let Some(mut c) = client.take() {
                    let _ = c.clear_activity();
                    let _ = c.close();
                }
                last = None;
            }
            Some(RpcCommand::Update { details, state }) => {
                if client.is_none() {
                    client = connect_client().ok();
                }
                let mut sent = false;
                if let Some(c) = client.as_mut() {
                    let activity = build_activity(&details, &state);
                    if c.set_activity(activity).is_ok() {
                        sent = true;
                    } else {
                        // Pipe dropped (Discord restarted); reconnect once.
                        let _ = c.close();
                        client = connect_client().ok();
                        if let Some(c2) = client.as_mut() {
                            let activity = build_activity(&details, &state);
                            sent = c2.set_activity(activity).is_ok();
                        }
                    }
                }
                if sent {
                    last = Some((details, state));
                }
            }
            None => {
                // Periodic keep-alive: re-send if connected, or retry connecting.
                if let Some((details, state)) = &last {
                    if client.is_none() {
                        client = connect_client().ok();
                    }
                    let ok = match client.as_mut() {
                        Some(c) => c.set_activity(build_activity(details, state)).is_ok(),
                        None => false,
                    };
                    if !ok {
                        client = None;
                    }
                }
            }
        }
    }
    if let Some(mut c) = client.take() {
        let _ = c.clear_activity();
        let _ = c.close();
    }
}

/// Status text for the current tweak count. Uses the ASCII middle dot separator
/// required by the design: "Idle - X/50 tweaks active" with the exact separator.
pub fn idle_state(active: usize, total: usize) -> String {
    format!("Idle \u{00B7} {}/{} tweaks active", active, total)
}

pub fn boosting_state(game: &str, active: usize, total: usize) -> String {
    format!("Boosting {} \u{00B7} {}/{} tweaks active", game, active, total)
}
