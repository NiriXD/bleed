# Bleed
<p align="left">
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-8B7CFF?style=flat&labelColor=18181B&logo=windows&logoColor=white" alt="Windows 10/11" />
  <img src="https://img.shields.io/badge/Python-3.10%2B-8B7CFF?style=flat&labelColor=18181B&logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/PyQt6-GUI-8B7CFF?style=flat&labelColor=18181B&logo=qt&logoColor=white" alt="PyQt6" />
  <img src="https://img.shields.io/badge/Tweaks-50%20Reversible-8B7CFF?style=flat&labelColor=18181B" alt="50 Reversible Tweaks" />
  <a href="https://getbleed.surge.sh"><img src="https://img.shields.io/badge/Website-Live-8B7CFF?style=flat&labelColor=18181B&logo=googlechrome&logoColor=white" alt="Website" /></a>
  <a href="https://github.com/blob/main/LICENSE"><img src="https://img.shields.io/github/license/NiriXD/bleed?style=flat&labelColor=18181B&color=8B7CFF" alt="MIT License" /></a>
  <a href="https://github.com/stargazers"><img src="https://img.shields.io/github/stars/NiriXD/bleed?style=flat&labelColor=18181B&color=8B7CFF" alt="GitHub Stars" /></a>
</p>

A dark, glassmorphic Windows PC & gaming optimizer built with **Python + PyQt6**.
Bleed ships **50 real, reversible tweaks** across CPU/power, GPU/graphics,
memory/storage, input latency, networking and debloat — every change is
snapshotted first, with one-click reverts and System Restore integration.


### Community Star Roadmap

| Stars | Status | Milestone |
|---:|:---:|---|
| **50** | `[ In Progress ]` | **Custom Crosshair & Anti-Cheat-Safe FPS Overlay** (`WS_EX_TRANSPARENT`) |
| **100** | `[ Locked ]` | **Community Config Gallery** (1-click browse & import user `.bleed` presets) |
| **250** | `[ Locked ]` | **Real-Time DPC Latency & Driver Stutter Monitor** |
| **500** | `[ Locked ]` | **Automated Per-Game Profile Cloud Sync & Benchmarking** |

*Enjoying bleed? Hit **Star** in the top-right corner to help unlock the next milestone!*
![Bleed](docs/preview.png)

*Dashboard preview — the tweak library is shown in `docs/preview-library.png`.*

> **No snake oil.** Every optimization in this app maps to a documented Windows
> registry value, service, power setting, DNS entry or PowerShell operation.
> Nothing is hidden behind "magic". If Windows exposes it, Bleed can restore it.

---

## Highlights

- **50 tweaks, 6 domains** — FPS & Performance, Graphics & Visuals, Input
  Latency, Network & Ping, Memory & Storage, Privacy & Debloat.
- **Reversible by design** — registry values, service start types, DNS servers,
  power settings and the active power plan are snapshotted *exactly* before
  applying. Revert restores the original state, not "Windows defaults".
- **System Restore safety net** — optionally creates a restore point before the
  first change (cooldown to avoid spam), plus a **Revert All** button.
- **Presets** — *Safe Balanced* (29 tweaks) and *Competitive Max FPS* (47).
- **Real-time hardware HUD** — CPU, RAM, GPU and disk usage in the top bar.
- **HWID-locked licensing** — keys bind to the machine, cached in a signed
  `key.dat`, with 24h free keys via a LootLabs checkpoint link.
- **Free tier** — browse every tweak, run temp cleaning and low-risk actions
  without a key; high-impact tweaks and presets stay locked.
- **Native feel** — frameless rounded window, Windows acrylic, animated aurora
  background, responsive card grid, live search, collapsible sidebar.
- **Single-file executable** — one `build.ps1` invocation produces
  `dist\Bleed.exe`.

---

## Requirements

| Component | Version |
|---|---|
| Windows | 10 (1903+) or 11, 64-bit |
| Python | 3.10+ (developed on 3.15) |
| PyQt6 | 6.5+ |
| psutil | 5.9+ |

Administrator rights are required for most tweaks (services, registry HKLM,
power plans, DNS). Bleed prompts via UAC per action; it does **not** force the
whole UI to run elevated. A handful of tweaks work without elevation:
shader-cache clean, timer resolution, mouse acceleration, temp clean.

---

## Quick start (from source)

```powershell
cd C:\Users\Niri\Desktop\coider\nova_optimizer

# 1. (optional) virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. dependencies
python -m pip install -r requirements.txt

# 3. run
python main.py
```

Runtime data lives in `%LOCALAPPDATA%\Bleed`:

```
config.json      user settings (created on first save)
state.json       applied tweaks + snapshots used for revert
key.dat          signed HWID-bound licence cache
hwid.cache       generated hardware ID
logs/bleed.log    rotating operation log
```

The install directory is never written to, so Bleed works from Program Files or
a read-only folder.

### Trying activation without a server

Demo mode accepts any local key beginning with `BLEED-` (12+ characters):

```powershell
python main.py --demo
```

Or enable **Demo Mode** under *Settings → Licence & API*. Demo mode is meant
for UI testing only — turn it off for production.

---

## Using the app

| Area | What it does |
|---|---|
| **Dashboard** | Hero stats, one-click presets, system snapshot, quick maintenance (temp clean), category shortcuts. |
| **Tweaks** | Full library with search, impact pills (High/Medium/Low), multi-select domain filters, category scope, per-card Apply/Revert and details. |
| **Activity** | Restore-point status + create button, list of applied tweaks with individual revert, Revert All, operation log with copy/open/log-folder. |
| **Settings** | Licence status and HWID copy, activate/deactivate, verification server fields, demo toggle, safety toggles, data paths, reset config. |

Cards show an impact badge, category tag, plain-English explanation and the
expected benefit (FPS / latency / responsiveness). **High-impact** cards and
presets require a licence; free mode still lets you read every card and run
low-risk ones.

### One-shot actions

Some entries are actions, not toggles: shader cache clean, standby list purge,
SSD TRIM, network reset and temp clean show **Run** instead of a switch.

### Safety model

1. On the first change (per cooldown window) Bleed asks Windows to create a
   restore point named `Bleed — <timestamp>`.
2. Before each action the executor records the exact prior state in
   `state.json`.
3. **Revert** restores that snapshot; **Revert All** walks every applied tweak
   in reverse order.
4. Reboot-required tweaks are flagged on the card and in the result toast.
5. The 0.5 ms timer-resolution tweak is only held while Bleed runs and is
   released automatically on exit.

If a revert ever fails (for example a Windows update removed a service), the
log contains the exact command and error, and the System Restore point remains
available.

> **Recommendation:** create a restore point from *Activity* before your first
> large preset, especially on laptops where power/thermal behavior matters.

---

## Project layout

```
nova_optimizer/
├── main.py                  # entry point, DPI, theme, CLI flags
├── app/
│   ├── __init__.py          # app name/version
│   ├── config.py            # defaults, deep-merge JSON config
│   ├── paths.py             # %LOCALAPPDATA% locations, frozen-aware
│   ├── theme.py             # palette + global QSS
│   ├── tweaks_database.py   # 50 tweaks, categories, presets, helpers
│   ├── system_executor.py   # apply/revert engine, snapshots, QThread jobs
│   ├── detector.py          # reads current system state per tweak
│   ├── monitor.py           # CPU/RAM/disk/GPU samplers
│   ├── key_auth.py          # HWID, REST verification, signed key.dat
│   └── ui/
│       ├── main_window.py   # frameless shell, navigation, job orchestration
│       ├── dashboard.py     # hero, presets, snapshot, categories
│       ├── tweaks_page.py   # library, filters, responsive grid
│       ├── tweak_card.py    # card rendering + animations
│       ├── activity_page.py # restore points, applied list, log
│       ├── settings_page.py # licence/server/safety settings
│       ├── key_dialog.py    # activation overlay (async verify)
│       ├── dialogs.py       # glass dialogs, progress panel
│       ├── common.py        # shared scroll page, tiles, rows
│       ├── effects.py       # acrylic, rounded window, elevation, URLs
│       ├── icons.py         # inline-SVG vector icon set + logo
│       └── ...              # sidebar, titlebar, statusbar, widgets
├── tools/
│   ├── mock_auth_server.py  # local licence server for testing
│   ├── make_icon.py         # renders assets/bleed.ico + PNG
│   ├── smoke_test.py        # offscreen UI smoke test
│   └── screenshot_real.py   # native-platform screenshots
├── assets/version_info.txt  # Windows exe metadata
├── config.example.json      # reference configuration
├── requirements.txt
├── requirements-dev.txt
└── build.ps1                # PyInstaller one-file/one-dir build
```

---

## Licensing & activation

### How a key is validated

1. Bleed computes a stable HWID from BIOS UUID, baseboard serial, CPU identity,
   Windows MachineGuid, system-volume serial and hostname (SHA-256, formatted
   `BLEED-XXXX-XXXX-XXXX`).
2. The key is normalised (whitespace removed, uppercased) and POSTed to your
   verification endpoint together with the HWID.
3. On success the expiry is stored in `key.dat`, signed with a key derived from
   the local HWID. Copying `key.dat` to another PC invalidates it.
4. At launch the cache is checked offline: signature, expiry, clock rollback,
   and HWID binding. A server re-check happens in the background.
5. Invalid / expired / already-used / HWID-mismatch / rate-limit / offline
   failures each surface a distinct message.

### Request contract

```http
POST https://your-server.example/v1/verify
Content-Type: application/json
Accept: application/json
X-Product: bleed
X-HWID: BLEED-0344-497D-3528
X-API-Key: <optional>
Authorization: Bearer <optional>
X-Signature: <optional hex HMAC-SHA256 of the raw body>

{
  "key": "BLEED-TEST-24H",
  "hwid": "BLEED-0344-497D-3528",
  "product_id": "bleed",
  "product": "bleed",
  "nonce": "9f3c…",
  "timestamp": "2026-12-12T10:00:00+00:00"
}
```

Bleed accepts several response dialects, so most panels work unchanged
(**Panda Auth**, **Keyrblx**, custom REST):

```json
{ "valid": true, "plan": "24h", "expires_at": "2026-12-13T10:00:00Z" }
{ "success": true, "expires_in": 86400 }
{ "status": "active", "data": { "expiry": 1799999999 } }
```

- Valid flags: `valid`, `success`, `ok`, or `status` in
  `success|active|valid|ok`.
- Expiry keys: `expires_at`, `expiresAt`, `expiry`, `expires`, `expiration`
  (ISO-8601 or Unix timestamp), or `expires_in`/`duration` in seconds.
- If the server only returns "valid", Bleed grants the standard 24-hour window.
- Error text is inspected for `hwid|device|machine`, `expire|duration`,
  `used|already|redeem`, `invalid|not found` to produce friendly messages.
- `401`/`403`/`404` and `valid:false` are treated as rejection; `429` means
  rate-limited; `5xx` means temporarily unavailable.

### Local mock server

```powershell
python tools/mock_auth_server.py
# endpoint : http://127.0.0.1:8765/v1/verify
# keys     : BLEED-TEST-24H (24h), BLEED-WEEK-7D (7d)
```

Then set *Settings → Licence & API → Verification URL* to that endpoint and
activate with `BLEED-TEST-24H`. Options:

```powershell
python tools/mock_auth_server.py --api-key dev-secret --hmac-secret dev-hmac
python tools/mock_auth_server.py --accept-any
```

The mock binds the first HWID that redeems each key and returns
`hwid_mismatch` afterwards, so you can test the locked-key error path.

### Free 24h keys (LootLabs)

The activation screen's **Get Free 24h Key** button opens
`config.checkpoint_url` in the default browser. Set it to your LootLabs V2
checkpoint URL, using the **RED-SQUARE** checkpoint type so the user must pass
the ad gate before the key is revealed:

```json
{ "checkpoint_url": "https://lootlabs.gg/your-checkpoint?src=bleed" }
```

After the checkpoint, the user copies the key and uses **Paste & Verify Key**.
Keys generated by your panel should be short-lived (24h) and bound on first
verification.

> The checkpoint must be configured by you; the shipped placeholder is
> rejected with a clear message instead of opening a broken link.

---

## Configuration

`%LOCALAPPDATA%\Bleed\config.json` (see `config.example.json`):

| Key | Default | Meaning |
|---|---|---|
| `api.url` | `https://api.example.com/v1/verify` | Verification endpoint |
| `api.method` | `POST` | HTTP method |
| `api.product_id` | `bleed` | Product identifier sent to server |
| `api.api_key` | `""` | Sent as `X-API-Key` + Bearer token |
| `api.hmac_secret` | `""` | Enables `X-Signature` body HMAC |
| `api.timeout` | `12` | Request timeout (seconds) |
| `api.demo_mode` | `false` | Accept local `BLEED-…` keys |
| `checkpoint_url` | placeholder | LootLabs checkpoint link |
| `free_tier` | `true` | Allow free-mode exploration |
| `auto_restore_point` | `true` | Create a restore point before changes |
| `restore_point_cooldown_minutes` | `30` | Minimum gap between auto restore points |
| `acrylic` | `true` | Native acrylic when available |
| `accent` | `#8B7CFF` | Accent colour |

The Settings page edits these fields with immediate effect. **Reset config**
restores defaults (it does not delete `key.dat`, tweak state, or logs).

---

## Command-line options

```
python main.py [--no-detect] [--no-monitor] [--no-gate] [--demo]
               [--minimized] [--reset-config] [--make-icon PATH]
```

| Flag | Effect |
|---|---|
| `--no-detect` | Skip the startup system scan |
| `--no-monitor` | Don't start live CPU/RAM/GPU meters |
| `--no-gate` | Don't show the activation overlay at launch |
| `--demo` | Force demo key verification |
| `--minimized` | Start minimized |
| `--reset-config` | Rewrite config with defaults before launch |
| `--make-icon PATH` | Render a PNG logo and exit |

Handy for QA: `python main.py --no-detect --no-monitor --demo --no-gate`.

---

## Building a standalone executable

```powershell
cd C:\Users\Niri\Desktop\coider\nova_optimizer
.\build.ps1
```

The script installs `requirements-dev.txt` if needed, renders
`assets/bleed.ico`, cleans old output and runs PyInstaller:

```
dist\Bleed.exe      # one-file GUI build
```

Options:

```powershell
.\build.ps1 -OneDir                  # folder build (faster startup)
.\build.ps1 -NoIcon                  # skip icon generation
.\build.ps1 -SkipInstall             # don't touch pip
.\build.ps1 -Python C:\Python315\python.exe
.\build.ps1 -Console                 # keep a console for debugging
```

Notes:

- Bundled PyQt6 adds roughly 35–55 MB; one-file builds extract to `%TEMP%` at
  first launch.
- The executable still requires Administrator approval for elevated tweaks.
- Unsigned executables may trigger SmartScreen. Sign with your own code-signing
  certificate for distribution.
- To make the app always run elevated, add `--uac-admin` to the PyInstaller
  arguments in `build.ps1` (not recommended; it breaks non-admin temp clean).

---

## Verifying the UI without launching

```powershell
# offscreen structural smoke test (saves screenshots/)
$env:QT_QPA_PLATFORM = "offscreen"
python tools/smoke_test.py

# native-platform screenshots (uses real fonts/metrics)
python tools/screenshot_real.py
```

Both scripts isolate runtime data in a temporary `LOCALAPPDATA`, so they never
touch your real configuration or key cache.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| "This key is locked to a different PC" | HWID changed (motherboard/BIOS/volume). Ask your panel for a HWID reset. |
| "No verification server is configured" | Set `api.url` in Settings or enable Demo Mode. |
| High-impact cards show a lock | Activate a key; free mode intentionally gates high-impact tweaks and presets. |
| Restore point creation fails | System Protection may be disabled. Enable it in *System Properties → System Protection*, then retry. Tweak application still proceeds with per-tweak snapshots. |
| A tweak says "Requires Administrator" | Accept the UAC prompt; Bleed relaunches that operation elevated. |
| Acrylic looks flat | GPU/driver or transparency settings disabled it; Bleed falls back to the painted gradient. Toggle `acrylic` in Settings. |
| Blank window on a VM | Ensure 3D acceleration is enabled; try `--no-monitor`. |
| Antivirus flags the exe | PyInstaller one-file stubs are commonly heuristically flagged. Whitelist or use `--onedir`. |
| Logs | `%LOCALAPPDATA%\Bleed\logs\bleed.log` |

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
    "apply":  [{"type": "reg", "path": r"HKLM\…", "name": "X", "value": 1}],
    "revert": [{"type": "reg", "path": r"HKLM\…", "name": "X", "value": 0}],
    "detect": {"type": "reg", "path": r"HKLM\…", "name": "X", "equals": 1},
}
```

Supported action types: `reg`, `svc`, `power`, `power_plan`, `dns`,
`dns_restore`, `ps`, `cmd`, `py`, `timer`. The executor snapshots prior state
for reversible types and logs every command. Avoid adding tweaks without a
tested revert path — the UI advertises reversibility.

To add a preset, extend `PRESETS` with `name`, `description`, `ids` and ensure
every ID exists (the smoke test validates this).

---

## Disclaimer

```diff
- Bleed modifies Windows services, the registry, power plans and network
- settings. It is built to be reversible and to snapshot prior state, but you use
- it at your own risk. Some "gaming optimizations" produce workload-dependent
- gains; benchmark claims vary by hardware and game. Creating a System Restore
- point before large changes is **strongly recommended**. **Not** affiliated with
- Microsoft, NVIDIA, AMD or Intel.
```

Licensed under the MIT License — see [LICENSE](LICENSE). **Not** affiliated with Microsoft, NVIDIA, AMD or Intel.
