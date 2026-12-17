# bleed

A fast, native Windows PC and gaming optimizer built with **Rust + Tauri v2**.
bleed ships **50 real, reversible tweaks** across CPU/power, GPU/graphics,
memory/storage, input latency, networking and debloat. Every change is journaled
with its original registry value, service start type, power plan and DNS entry,
with one-click reverts and Windows System Restore integration.

The previous Python/PyQt6 v1.1 source is archived in `legacy-python/` for
reference. The shipped desktop app is now the Rust binary in `src-tauri/`.

### Community Star Roadmap

| Stars | Status | Milestone |
|---:|:---:|---|
| **50** | `[ In Progress ]` | **Custom Crosshair and Anti-Cheat-Safe FPS Overlay** (`WS_EX_TRANSPARENT`) |
| **100** | `[ Locked ]` | **Community Config Gallery** (1-click browse and import user `.bleed` presets) |
| **250** | `[ Locked ]` | **Real-Time DPC Latency and Driver Stutter Monitor** |
| **500** | `[ Locked ]` | **Automated Per-Game Profile Cloud Sync and Benchmarking** |

*Enjoying bleed? Hit **Star** in the top-right corner of the website or repository to help unlock the next milestone.*

Live site: [getbleed.surge.sh](https://getbleed.surge.sh/)  
Source and releases: [github.com/NiriXD/bleed](https://github.com/NiriXD/bleed)

> **No snake oil.** Every optimization in this app maps to a documented Windows
> registry value, service, power setting, DNS entry or PowerShell operation.
> Nothing is hidden behind "magic". If Windows exposes it, bleed can restore it.

---

## Highlights in v2.0.0

- **Native Rust + Tauri v2 core** - the backend is memory-safe Rust; the UI is
  plain HTML/CSS/JS bundled into the executable with no runtime dependencies.
  WebView2 (preinstalled on Windows 10/11) renders the frontend.
- **50 tweaks, 6 domains** - CPU and Power, GPU and Graphics, Memory and Storage,
  Input Latency, Network and Ping, Debloat and Privacy.
- **Reversible by design** - a pre-flight transaction journal records every
  original registry value and type plus service `Start` types, power settings,
  the active power plan and adapter DNS in `%APPDATA%\bleed\transaction_log.json`.
  `Revert All` and single-tweak reset replay the journal in reverse.
- **System Restore safety net** - System Restore protection is enabled on `C:\`
  and a restore point named `bleed_v2_snapshot` is requested before the first
  change of a session (with a cooldown), plus a **Revert All** button.
- **Presets** - Safe Quick Boost (38 low-risk tweaks), Safe Balanced (19) and
  Competitive (19). Pro tweaks require an activated key.
- **Dashboard** - Safe Quick Boost banner, crimson boost hero card, telemetry
  strip (CPU, RAM, Services, Timer Res), This PC card with Copy Specs, and the
  Latency & Frame Pacing Lab with Copy Discord Result.
- **All Tweaks** - instant search (`Ctrl+K` / `Ctrl+F`), filter pills (All,
  Safe / Beginner, High Impact, Modified Only, Free, Pro), registry diff
  details, and `.bleed` profile export/import.
- **Network Lab** - TCP + ICMP ping matrix for EU Frankfurt, EU Paris, NA East,
  Middle East Bahrain and Asia Tokyo with min/avg/jitter; DNS benchmark for
  Cloudflare, Google, Quad9 and Control D; one-click adapter DNS switch,
  DHCP restore and Flush DNS & Reset Winsock.
- **Game Tools** - background watcher for `cs2.exe`, `valorant.exe`,
  `FortniteClient-Win64-Shipping.exe`, `GTA5.exe`, `r5apex.exe` and custom
  `.exe` paths. While a watched game runs bleed sets `HIGH_PRIORITY_CLASS`,
  locks a 0.5 ms timer resolution and switches to Ultimate Performance, then
  restores everything when the game exits. Includes a hardware-scaled launch
  option generator for CS2, Valorant, Fortnite, Apex Legends and GTA V.
- **Startup & Shader Cleaner** - GPU shader cache scanner and cleaner (NVIDIA
  DXCache/GLCache, AMD DxCache/VkCache, Intel ShaderCache, DirectX Shader Cache),
  Windows Temp cleaner, working-set RAM purge (`EmptyWorkingSet`), standby list
  purge, startup impact auditor (`HKCU`/`HKLM` Run) and Explorer restart.
- **HWID-locked licensing** - keys bind to the machine and are verified live
  against the Cloudflare Worker. The licence cache is protected with an HMAC
  derived from the local HWID; 24h keys show a live countdown.
- **Discord Rich Presence** - native Discord IPC, `bleed_logo` large image,
  "Idle / Boosting" state with active tweak count, and buttons for
  "Download bleed" and "GitHub Source". Toggle it in Settings.
- **Native feel** - frameless custom titlebar, minimize to tray, collapsible
  sidebar, crisp Inter / Segoe UI Variable typography, non-blocking GitHub
  release update banner, `Ctrl+1`..`Ctrl+6` navigation, zero white flash.
- **Standalone `bleed.exe`** - one release binary with an embedded
  `requireAdministrator` manifest and icon. No installer required.

---

## Requirements

| Component | Version |
|---|---|
| Windows | 10 (1903+) or 11, 64-bit |
| WebView2 Runtime | Preinstalled on Windows 11 and current Windows 10 |
| Rust (to build from source) | stable 1.77+ (1.100 tested) |
| Node.js (to build from source) | 18+ for the Tauri CLI wrapper |

bleed requests Administrator elevation through its application manifest, so
UAC prompts once at launch. All tweaks, service changes, power plans, DNS
changes, restore points and the RAM purge then run with full privileges.

---

## Quick start (from source)

```powershell
git clone https://github.com/NiriXD/bleed.git
cd bleed

# 1. install the Tauri CLI wrapper
npm install

# 2. build the release executable (and NSIS installer)
npx tauri build
```

The compiled executable is written to
`src-tauri\target\release\bleed.exe` (or
`src-tauri\target\x86_64-pc-windows-gnu\release\bleed.exe` when cross-compiling
with the GNU toolchain). The NSIS bundle, when built, is placed under
`src-tauri\target\release\bundle\nsis\`.

### Toolchain note (Windows GNU builds)

This repository pins the GNU Rust toolchain in `rust-toolchain.toml`. That
toolchain needs `gcc`/`dlltool`/`windres` from a MinGW-w64 distribution (for
example WinLibs) on `PATH`. With MSVC Build Tools and the Windows SDK installed,
you can instead build with `stable-x86_64-pc-windows-msvc`.

### Runtime data

Runtime data lives in `%APPDATA%\bleed`:

```
state.json              applied tweaks, snapshots, settings, last restore point
transaction_log.json    ordered v2 mutation journal for reverse replay
history.json            ISO-timestamped activity history
bleed.log               operation log
key.dat                 HWID-bound licence cache
hwid.cache              generated hardware ID
```

The install directory is never written to, so bleed works from any folder.

---

## Using the app

| Area | What it does |
|---|---|
| **Dashboard** | Safe Quick Boost banner, crimson hero boost card, telemetry strip (CPU, RAM, Services, Timer Res), This PC card with Copy Specs, Latency & Frame Pacing Lab with Copy Discord Result, and preset shortcuts. |
| **All Tweaks** | Instant search, wrapped filter pills, per-category grids, toggles, run buttons for one-shot actions, Details registry diff modal, Export / Import `.bleed` profile. |
| **Network Lab** | Region latency matrix, DNS benchmark, adapter DNS list, one-click DNS presets, DHCP restore, Flush DNS & Reset Winsock. |
| **Game Tools** | Watcher toggle and live boost status, custom `.exe` watch paths, hardware-scaled launch option generator with flag explanations. |
| **Startup & Shader Cleaner** | Shader cache scan/clean, Temp clean, RAM purge, standby purge, startup impact auditor, Explorer restart, one-shot actions. |
| **Activity Log & Settings** | Licence activation/deactivation with countdown, Discord RPC and snapshot toggles, live log, action history, journal count, Revert All, external links. |

### Keyboard shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl+1` .. `Ctrl+6` | Switch between Dashboard, All Tweaks, Network Lab, Game Tools, Startup & Shader Cleaner, Activity Log & Settings |
| `Ctrl+K` / `Ctrl+F` | Jump to All Tweaks and focus search |
| `Esc` | Close the open modal |

### One-shot actions

Some catalog entries are actions rather than toggles: Shader Cache Clean,
Standby Purge, SSD TRIM, Network Reset and Temp Clean show **Run** instead of a
switch. Reboot-required tweaks (for example HAGS and GPU MSI mode) are flagged
on the card and in the result toast.

### Safety model

1. Before the first change of a session bleed enables System Restore on `C:\`
   and requests a restore point named `bleed_v2_snapshot`.
2. Before each action the executor records the exact prior state (registry
   value and type, service start type, power setting, power plan, DNS servers)
   in `state.json` and `transaction_log.json`.
3. **Revert** restores that snapshot; **Revert All** replays the journal in
   reverse order.
4. Game boost changes (priority class, 0.5 ms timer resolution, Ultimate
   Performance plan) are released automatically when the game exits or the
   watcher is disabled.
5. The 0.5 ms timer-resolution lock is released when a boost ends.

If a revert ever fails (for example a Windows update removed a service), the
log contains the error and the System Restore point remains available.

---

## Project layout

```
bleed/
  app-ui/                    # static frontend bundled into the Tauri app
    index.html
    styles.css
    app.js
    assets/                  # icons and logos
  src-tauri/
    Cargo.toml
    build.rs                 # requireAdministrator manifest + DPI awareness
    tauri.conf.json          # window, bundle and NSIS configuration
    capabilities/default.json
    icons/                   # bleed.ico / icon.png / icon.ico
    src/
      main.rs                # Windows subsystem entry point
      lib.rs                 # Tauri commands, tray, updater, RPC sync
      catalog.rs             # embedded catalog + presets
      tweaks_data.json       # 50 tweaks, 6 categories, presets, registry diffs
      tweaks.rs              # apply/revert engine, journal replay, profiles
      hardware.rs            # CPU/GPU/RAM/OS/disk telemetry + timer resolution
      network.rs             # ping matrix, DNS benchmark, adapter DNS
      maintenance.rs         # shader/Temp cleaner, RAM purge, startup audit
      gametools.rs           # game watcher, boost, launch option generator
      discord.rs             # Discord Rich Presence worker
      auth.rs                # HWID, Cloudflare Worker verification, key cache
      store.rs               # atomic state, journal and settings persistence
  legacy-python/             # archived v1.1 Python/PyQt6 source
  website/                   # live site at getbleed.surge.sh
  docs/                      # preview images
  .github/workflows/build.yml
  package.json
  rust-toolchain.toml
```

---

## Licensing and activation

### How a key is validated

1. bleed computes a stable HWID from BIOS UUID, baseboard serial, CPU identity,
   Windows MachineGuid, system-volume serial and hostname (SHA-256, formatted
   `BLEED-XXXX-XXXX-XXXX`).
2. The key is normalised (whitespace removed, uppercased) and POSTed to the live
   verification endpoint together with the HWID.
3. The app unlocks Pro **only** when the server responds with a valid licence.
4. On success the expiry is cached in `key.dat`, protected with an HMAC derived
   from the local HWID. Copying `key.dat` to another PC invalidates it.
5. At launch the cache is checked locally: integrity, expiry, clock rollback and
   HWID binding. 24h keys show a countdown in the titlebar tier pill.

### Request contract

```http
POST https://bleed-auth.koki-kn17.workers.dev/v1/verify
Content-Type: application/json
Accept: application/json
User-Agent: bleed/2.0

{"key":"BLEED-XXXX-XXXX-XXXX","hwid":"BLEED-0344-497D-3528"}
```

---

## Discord Rich Presence

Rich Presence uses `discord-rich-presence` over Discord's local IPC socket.
The activity shows `Idle / X/50 tweaks active` or `Boosting <game>` with the
`bleed_logo` large image and two buttons: **Download bleed**
(`https://getbleed.surge.sh/`) and **GitHub Source**
(`https://github.com/NiriXD/bleed`). The `bleed_logo` asset must exist in the
Discord Developer Portal application `1582415427181486112` for the image to
render. Toggle Rich Presence in Activity Log & Settings; failures are silent.

---

## Verification and compliance

- No emojis are used anywhere in the source, UI, logs, dialogs or documentation.
- The only external endpoints are the GitHub releases API for the update banner,
  the Cloudflare Worker for key verification and Discord's local IPC socket.
- External links opened from the app are limited to
  `https://getbleed.surge.sh` and `https://github.com/NiriXD/bleed`.

---

## Legacy v1.1

The previous PyQt6 release (`bleed v1.1`) remains available in the GitHub
releases history. Its source is kept in `legacy-python/` for reference only and
is no longer built or shipped.
