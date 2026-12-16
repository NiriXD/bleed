# bleed
<p align="center">
  <a href="https://github.com/releases/latest">
    <img src="https://img.shields.io/github/v/release/NiriXD/bleed?style=flat-square&label=RELEASE&color=E11D48&labelColor=111117" alt="Release" />
  </a>
  <a href="https://github.com/releases">
    <img src="https://img.shields.io/github/downloads/NiriXD/bleed/total?style=flat-square&label=DOWNLOADS&color=10B981&labelColor=111117" alt="Downloads" />
  </a>
  <a href="https://github.com/stargazers">
    <img src="https://img.shields.io/github/stars/NiriXD/bleed?style=flat-square&label=STARS&color=E11D48&labelColor=111117" alt="Stars" />
  </a>
  <img src="https://img.shields.io/badge/PLATFORM-WINDOWS_10_%2F_11-111117?style=flat-square&labelColor=09090D" alt="Platform" />
  <a href="https://getbleed.surge.sh/">
    <img src="https://img.shields.io/badge/WEBSITE-GETBLEED.SURGE.SH-E11D48?style=flat-square&labelColor=111117" alt="Website" />
  </a>
  <a href="https://github.com/blob/main/LICENSE">
    <img src="https://img.shields.io/github/license/NiriXD/bleed?style=flat-square&label=LICENSE&color=111117&labelColor=09090D" alt="License" />
  </a>
</p>

<p align="center">
  <a href="https://github.com/releases/latest">
    <img src="https://img.shields.io/badge/DOWNLOAD_BLEED-LATEST_RELEASE-E11D48?style=for-the-badge&logo=github&logoColor=white" height="32" alt="Download bleed" />
  </a>
  &nbsp;
  <a href="https://getbleed.surge.sh/">
    <img src="https://img.shields.io/badge/LAUNCH_WEBSITE-GETBLEED.SURGE.SH-111117?style=for-the-badge&logo=googlechrome&logoColor=E11D48" height="32" alt="Website" />
  </a>
  &nbsp;
  <a href="https://github.com/issues/new">
    <img src="https://img.shields.io/badge/SUBMIT_CONFIG-COMMUNITY_PRESET-111117?style=for-the-badge&logo=git&logoColor=10B981" height="32" alt="Submit Config" />
  </a>
</p>

A dark, glassmorphic Windows PC and gaming optimizer built with **Python + PyQt6**.
bleed ships **50 real, reversible tweaks** across CPU/power, GPU/graphics,
memory/storage, input latency, networking and debloat. Every change is snapshotted
first, with one-click reverts and Windows System Restore integration.

### Community Star Roadmap

| Stars | Status | Milestone |
|---:|:---:|---|
| **50** | `[ In Progress ]` | **Custom Crosshair and Anti-Cheat-Safe FPS Overlay** (`WS_EX_TRANSPARENT`) |
| **100** | `[ Locked ]` | **Community Config Gallery** (1-click browse and import user `.bleed` presets) |
| **250** | `[ Locked ]` | **Real-Time DPC Latency and Driver Stutter Monitor** |
| **500** | `[ Locked ]` | **Automated Per-Game Profile Cloud Sync and Benchmarking** |

*Enjoying bleed? Hit **Star** in the top-right corner of the website or repository to help unlock the next milestone.*

![bleed](docs/preview.png)

*Dashboard preview - the tweak library is shown in `docs/preview-library.png`.*

> **No snake oil.** Every optimization in this app maps to a documented Windows
> registry value, service, power setting, DNS entry or PowerShell operation.
> Nothing is hidden behind "magic". If Windows exposes it, bleed can restore it.

Live site: [getbleed.surge.sh](https://getbleed.surge.sh/)  
Source and releases: [github.com/NiriXD/bleed](https://github.com/NiriXD/bleed)

---

## Highlights

- **50 tweaks, 6 domains** - CPU and Power, GPU and Graphics, Memory and Storage,
  Input Latency, Network and Ping, Debloat and Privacy.
- **Reversible by design** - registry values, service start types, DNS servers,
  power settings and the active power plan are snapshotted exactly before
  applying. Revert restores the original state, not "Windows defaults".
- **Transaction journal** - every mutation is recorded in
  `%APPDATA%\bleed\transaction_log.json` and replayed in reverse order for
  Revert All and factory reset recovery.
- **System Restore safety net** - creates a restore point named
  `bleed_v1.1_snapshot` before the first change (with a cooldown), plus a
  **Revert All** button.
- **Presets** - Safe Balanced (29 tweaks), Competitive Max FPS (47) and
  Safe Quick Boost (26 beginner-safe tweaks).
- **Live system HUD** - CPU, RAM, GPU, storage and timer resolution in the top bar.
- **HWID-locked licensing** - keys bind to the machine and are verified live
  against the Bleed verification service. A licence cache is stored in `key.dat`
  with HMAC integrity protection, and 24h keys are available through the
  **Get Free 24h Key** checkpoint link.
- **Free tier** - browse every tweak, run temp cleaning and low-risk actions
  without a key; high-impact tweaks and presets unlock with a key.
- **40+ built-in tools** - server ping matrix, DNS benchmark/switch/restore,
  network stack flush, launch-option generator, shader and temp size inspector,
  startup and task auditor, `.bleed` export/import diff, RAM purge, power plan
  switching, mouse polling tester, timer verifier, audit log export, telemetry
  service inspector, PCIe MSI inspector, USB suspend checker, preset library,
  Explorer restart and more.
- **Discord Rich Presence** - native Windows named-pipe IPC with silent failure
  and automatic retry. Toggle it in Settings (on by default).
- **Native feel** - frameless rounded window, Windows acrylic, animated
  background, responsive card grid, live search highlighting, tray mode,
  keyboard shortcuts and crisp bundled Inter typography.
- **Single-file executable** - one `build.ps1` invocation produces
  `dist\bleed.exe`.

---

## Requirements

| Component | Version |
|---|---|
| Windows | 10 (1903+) or 11, 64-bit |
| Python | 3.10+ (developed on 3.15) |
| PyQt6 | 6.5+ |
| psutil | 5.9+ |

Administrator rights are recommended for most tweaks (services, HKLM registry,
power plans, DNS, restore points). The app starts in limited mode without them
and shows an amber **Limited Mode** badge that can relaunch it with a UAC prompt.
Shader-cache clean, timer resolution, mouse acceleration and temp clean work
without elevation.

---

## Quick start (from source)

```powershell
git clone https://github.com/NiriXD/bleed.git
cd bleed

# 1. (optional) virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. dependencies
python -m pip install -r requirements.txt

# 3. run
python main.py
```

Runtime data lives in `%APPDATA%\bleed` (older builds stored data under
`%LOCALAPPDATA%\Bleed`; it is migrated automatically on first run):

```
config.json            user settings (created on first save)
state.json             applied tweaks and snapshots used for revert
transaction_log.json   ordered mutation journal for reverse replay
history.json           ISO-timestamped activity history
key.dat                HWID-bound licence cache
hwid.cache             generated hardware ID
presets\               local .bleed preset library
specs.txt              latest exported This PC summary (--export-specs)
logs\bleed.log         rotating operation log
```

The install directory is never written to, so bleed works from Program Files or
a read-only folder.

---

## Using the app

| Area | What it does |
|---|---|
| **Dashboard** | Hero stats, one-click presets, Safe Quick Boost banner, This PC snapshot with Copy Specs, quick maintenance, category shortcuts and update notifier. |
| **Tweaks** | Full library with search highlighting, impact filter pills, counter, category scope, per-card Apply/Revert, risk and reversibility badges, and category Apply/Reset. |
| **Network** | Live game-server ping matrix, DNS benchmark, DNS switch and DHCP restore, network stack flush and TCP offload/Nagle status. |
| **Toolkit** | Per-game `.exe` watchlist, launch-option generator, shader and temp size inspector, startup/task auditor, `.bleed` export/import, overlay settings, mouse polling tester and local presets. |
| **Activity** | Restore-point status and create button, applied tweaks with individual revert, Revert All, relative timestamps, system diagnostics, registry diff inspector, audit log export, RAM purge and timer verifier. |
| **Settings** | Licence status, HWID copy and countdown, activate/deactivate, verification and checkpoint fields, Discord Rich Presence toggle, game boost watchlist, update blocker, overlay, data folder copy, reset config and factory reset. |

Cards show an impact badge, category tag, plain-English explanation, expected
benefit, risk level and reversibility. High-impact cards and presets require a
key; free mode still lets you read every card and run low-risk ones.

### Keyboard shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl+1` .. `Ctrl+6` | Switch between Dashboard, Tweaks, Network, Toolkit, Activity and Settings |
| `Ctrl+K` / `Ctrl+F` | Focus the search field |
| `Ctrl+B` | Toggle the sidebar |
| `F5` | Refresh system state |
| `Esc` | Clear search or close overlays |

### One-shot actions

Some entries are actions, not toggles: shader cache clean, standby list purge,
SSD TRIM, network reset, network stack flush and temp clean show **Run** instead
of a switch.

### Safety model

1. Before the first change (per cooldown window) bleed creates a Windows restore
   point named `bleed_v1.1_snapshot`.
2. Before each action the executor records the exact prior state in `state.json`
   and the mutation journal.
3. **Revert** restores that snapshot; **Revert All** and factory reset replay the
   journal in reverse order.
4. Reboot-required tweaks are flagged on the card and in the result toast.
5. The 0.5 ms timer-resolution tweak is only held while bleed runs and is
   released automatically on exit.

If a revert ever fails (for example a Windows update removed a service), the
log contains the exact command and error, and the System Restore point remains
available.

> **Recommendation:** create a restore point from *Activity* before your first
> large preset, especially on laptops where power and thermal behavior matter.

---

## Project layout

```
bleed/
├── main.py                    # entry point: DPI, mutex, elevation, CLI flags
├── core/
│   ├── constants.py           # versions, URLs, palette, thread names
│   ├── win32.py               # DPI, mutex, UAC, registry, timer, restore helpers
│   ├── workers.py             # WorkerRegistry + safe slot invocation
│   ├── hardware.py            # CPU/GPU/RAM/OS/storage snapshot probe
│   ├── tweaks_engine.py       # transaction journal and restore-point helpers
│   ├── features.py            # ping/DNS/power/service/startup/mouse probes
│   └── discord_rpc.py         # core facade for Discord Rich Presence
├── app/
│   ├── __init__.py            # app name and version
│   ├── config.py              # defaults, deep-merge JSON config
│   ├── paths.py               # %APPDATA%\bleed locations, frozen-aware
│   ├── theme.py               # palette, font stack, global QSS
│   ├── history.py             # ISO activity history + relative time labels
│   ├── tweaks_database.py     # 50 tweaks, categories, presets
│   ├── system_executor.py     # apply/revert engine, snapshots, worker jobs
│   ├── detector.py            # current system state per tweak
│   ├── monitor.py             # CPU/RAM/disk/GPU/timer samplers
│   ├── key_auth.py            # HWID, live REST verification, licence cache
│   ├── discord_rpc.py         # named-pipe Discord IPC client
│   ├── updater.py             # GitHub release notifier
│   ├── network.py             # ping matrix and DNS benchmark data
│   ├── shaders.py             # shader cache inspector
│   ├── startup.py             # startup/task auditor
│   ├── launchopts.py          # launch-option generator
│   ├── profiles.py            # .bleed export/import
│   ├── overlay.py             # click-through crosshair/FPS overlay
│   ├── gameboost.py           # per-game watchlist boost
│   ├── benchmark.py           # in-process latency/frame benchmark
│   └── ui/                    # frameless shell, pages, cards, dialogs
├── website/
│   ├── index.html             # live site at getbleed.surge.sh
│   └── run.ps1                # one-line quick launcher
├── tools/
│   ├── make_icon.py           # renders assets/bleed.ico + bleed_logo_1024.png
│   ├── verify_ui.py           # offscreen structural UI checks
│   ├── smoke_test.py          # offscreen page screenshots
│   └── screenshot_real.py     # native-platform screenshots
├── assets/
│   ├── version_info.txt       # Windows exe metadata
│   ├── bleed.ico
│   ├── bleed.png
│   └── bleed_logo_1024.png
├── .github/workflows/build.yml  # tag-triggered Windows build and release upload
├── Bleed.spec                 # PyInstaller spec (bleed.exe)
├── config.example.json
├── requirements.txt
├── requirements-dev.txt
└── build.ps1                  # PyInstaller one-file/one-dir build
```

---

## Licensing and activation

### How a key is validated

1. bleed computes a stable HWID from BIOS UUID, baseboard serial, CPU identity,
   Windows MachineGuid, system-volume serial and hostname (SHA-256, formatted
   `BLEED-XXXX-XXXX-XXXX`).
2. The key is normalised (whitespace removed, uppercased) and POSTed to the live
   verification endpoint together with the HWID.
3. The app unlocks **only** when the server responds with `"valid": true`.
4. On success the expiry is stored in `key.dat`, protected with an HMAC derived
   from the local HWID. Copying `key.dat` to another PC invalidates it.
5. At launch the cache is checked locally: integrity, expiry, clock rollback and
   HWID binding. A server re-check happens in the background.
6. Invalid, expired, already-used, HWID-mismatch, rate-limit, server and network
   failures each surface a distinct message.

### Request contract

```http
POST https://bleed-auth.koki-kn17.workers.dev/v1/verify
Content-Type: application/json
Accept: application/json
User-Agent: Bleed/1.1

{"key":"BLEED-XXXX-XXXX-XXXX","hwid":"BLEED-0344-497D-3528"}
```

Successful response:

```json
{ "valid": true, "plan": "24h", "expires_at": "2026-12-17T10:00:00Z" }
```

Rejected response (for example `401`):

```json
{ "valid": false, "error": "Invalid or expired key" }
```

Optional response fields:

- Expiry: `expires_at`, `expiresAt`, `expiry`, `expires` or `expiration`
  (ISO-8601 or Unix timestamp), or `expires_in` / `expiresIn` / `duration` in
  seconds. If only `"valid": true` is returned, bleed grants a 24-hour window.
- Plan label: `plan`, `tier` or `type` (defaults to `24h`).
- Error text: inspected for `hwid`/`device`/`machine`, `expire`/`duration`,
  `used`/`already`/`redeem` and `invalid`/`not found` to produce friendly
  messages. `429` means rate-limited; `5xx` means temporarily unavailable.

### Free 24h keys (checkpoint)

The activation screen's **Get Free 24h Key** button opens
`config.checkpoint_url` in the default browser. Set it to your LootLabs V2
checkpoint URL, using the **RED-SQUARE** checkpoint type so the user must pass
the ad gate before the key is revealed:

```json
{ "checkpoint_url": "https://lootlabs.gg/your-checkpoint?src=bleed" }
```

After the checkpoint, the user copies the key and uses **Paste and Verify Key**.
Keys generated by the panel should be short-lived (24h) and bound on first
verification.

---

## Configuration

`%APPDATA%\bleed\config.json` (see `config.example.json`):

| Key | Default | Meaning |
|---|---|---|
| `api.url` | `https://bleed-auth.koki-kn17.workers.dev/v1/verify` | Live verification endpoint |
| `api.method` | `POST` | HTTP method |
| `api.product_id` | `bleed` | Product identifier |
| `api.api_key` | `""` | Optional `X-API-Key` header |
| `api.hmac_secret` | `""` | Optional `X-Signature` body HMAC |
| `api.timeout` | `12` | Request timeout (seconds) |
| `checkpoint_url` | placeholder | LootLabs checkpoint link |
| `free_tier` | `true` | Allow free-mode exploration |
| `auto_restore_point` | `true` | Create a restore point before changes |
| `restore_point_cooldown_minutes` | `30` | Minimum gap between automatic restore points |
| `acrylic` | `false` | Native acrylic when available |
| `accent` | `#E5484D` | Accent colour (palette uses crimson `#E11D48`) |
| `discord_rpc` | `true` | Discord Rich Presence toggle |
| `updater.repo` | `NiriXD/bleed` | GitHub repository for release checks |
| `game_profiles` | watchlist | Per-game `.exe` auto-boost settings |
| `overlay` | `false` | Click-through crosshair/FPS overlay |

The Settings page edits these fields with immediate effect. **Reset config**
restores defaults (it does not delete `key.dat`, tweak state or logs).
**Factory reset** clears configuration, snapshots, history, transaction journal
and licence cache.

---

## Command-line options

```
python main.py [--no-detect] [--no-monitor] [--no-gate] [--minimized]
               [--reset-config] [--make-icon PATH] [--tray] [--elevate]
               [--silent-boost] [--revert-all] [--export-specs]
```

| Flag | Effect |
|---|---|
| `--no-detect` | Skip the startup system scan |
| `--no-monitor` | Do not start live CPU/RAM/GPU meters |
| `--no-gate` | Do not show the activation overlay at launch |
| `--minimized` | Start minimized to the taskbar |
| `--tray` | Start minimized to the system tray |
| `--reset-config` | Rewrite config with defaults before launch |
| `--make-icon PATH` | Render a PNG logo and exit |
| `--elevate` | Relaunch the app elevated and exit |
| `--silent-boost` | Apply the beginner preset without launching the GUI |
| `--revert-all` | Revert all applied tweaks without launching the GUI |
| `--export-specs` | Print This PC specs and write `specs.txt`, then exit |

Example for QA:

```powershell
python main.py --no-detect --no-monitor --no-gate
```

---

## Discord Rich Presence

The app connects to the local Discord client over the native Windows named-pipe
IPC protocol (`\\.\pipe\discord-ipc-*`) with no extra dependencies.

- App ID: `1582415427181486112`
- Large image key: `bleed_logo`
- Details: `strip the bloat. bleed every frame.`
- Idle state: `Idle · 12/50 tweaks active`
- Benchmark state: `Testing Latency & Frame Pacing`
- Boost state: `Boosting <GameName>`
- Hover text: `bleed v1.1 · Windows Optimizer`
- Buttons: `Download bleed` (live site) and `GitHub Source` (github.com)

If Discord is closed or the pipe is unavailable the client fails silently and
retries about every 30 seconds. The Settings toggle is on by default. The
`bleed_logo` image key must exist as an uploaded art asset in the Discord
application for the large image to render.

---

## Building a standalone executable

```powershell
.\build.ps1
```

The script installs `requirements-dev.txt` if needed, renders
`assets/bleed.ico` and `assets/bleed_logo_1024.png`, cleans old output and runs
PyInstaller:

```
dist\bleed.exe      # one-file GUI build
```

Options:

```powershell
.\build.ps1 -OneDir                  # folder build (faster startup)
.\build.ps1 -NoIcon                  # skip icon generation
.\build.ps1 -SkipInstall             # do not touch pip
.\build.ps1 -Python C:\Python315\python.exe
.\build.ps1 -Console                 # keep a console for debugging
```

Notes:

- Bundled PyQt6 adds roughly 35-55 MB; one-file builds extract to `%TEMP%` at
  first launch.
- The executable still requests Administrator approval for elevated tweaks.
- Tags matching `v*` trigger `.github/workflows/build.yml`, which builds
  `bleed.exe` on `windows-latest` and attaches it to the GitHub release.
- The website download button and quick launcher resolve the latest release
  asset named `bleed.exe`.

---

## Verifying the UI without launching

```powershell
# offscreen structural checks
$env:QT_QPA_PLATFORM = "offscreen"
python tools/verify_ui.py

# offscreen smoke test (saves screenshots at 1366x768 and 125% DPI logical size)
python tools/smoke_test.py

# native-platform screenshots (uses real fonts and metrics)
python tools/screenshot_real.py
```

The scripts isolate runtime data in temporary `LOCALAPPDATA` / `APPDATA`
folders, so they never touch your real configuration or key cache.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| "This key is locked to a different PC" | HWID changed (motherboard/BIOS/volume). Ask your panel for a HWID reset. |
| "No verification server is configured" | Set `api.url` in Settings to the live verification endpoint. |
| High-impact cards show a lock | Activate a key; free mode intentionally gates high-impact tweaks and presets. |
| Restore point creation fails | System Protection may be disabled. Enable it in *System Properties -> System Protection*, then retry. Tweak application still proceeds with per-tweak snapshots. |
| A tweak says "Requires Administrator" | Accept the UAC prompt, or use the Limited Mode badge to relaunch bleed as admin. |
| Acrylic looks flat | GPU/driver or transparency settings disabled it; bleed falls back to the painted gradient. Toggle `acrylic` in Settings. |
| Blank window on a VM | Ensure 3D acceleration is enabled; try `--no-monitor`. |
| Antivirus flags the exe | PyInstaller one-file stubs are commonly heuristically flagged. Whitelist the file or use `--onedir`. |
| Logs | `%APPDATA%\bleed\logs\bleed.log` |

---

## Adding or editing tweaks

Tweaks live in `app/tweaks_database.py`. Each entry is pure data:

```python
{
    "id": "my_tweak",
    "name": "Descriptive name",
    "category": "cpu",                 # cpu|gpu|memory|input|network|debloat
    "impact": "high",                  # high|medium|low
    "summary": "One-sentence explanation.",
    "benefit": "What the user should expect.",
    "tags": ["gaming", "latency"],
    "admin": True,
    "reboot": False,
    "one_shot": False,
    "apply":  [{"type": "reg", "path": r"HKLM\...", "name": "X", "value": 1}],
    "revert": [{"type": "reg", "path": r"HKLM\...", "name": "X", "value": 0}],
    "detect": {"type": "reg", "path": r"HKLM\...", "name": "X", "equals": 1},
}
```

Supported action types: `reg`, `svc`, `power`, `power_plan`, `dns`,
`dns_restore`, `ps`, `cmd`, `py`, `timer`. The executor snapshots prior state
for reversible types and logs every command. Avoid adding tweaks without a
tested revert path - the UI advertises reversibility.

To add a preset, extend `PRESETS` with `name`, `description`, `ids` and ensure
every ID exists (the smoke test validates this).

---

## Disclaimer

bleed modifies Windows services, the registry, power plans and network settings.
It is built to be reversible and to snapshot prior state, but you use it at your
own risk. Some gaming optimizations produce workload-dependent gains; benchmark
claims vary by hardware and game. Creating a System Restore point before large
changes is strongly recommended. Not affiliated with Microsoft, NVIDIA, AMD or
Intel.

Licensed under the MIT License - see [LICENSE](LICENSE).
