<p align="center">
  <img src="assets/bleed-banner.svg" alt="bleed" width="100%">
</p>

<p align="center">
  <strong>strip the bloat. bleed every frame.</strong><br>
  A lightweight, zero-bloat Windows 10 & 11 gaming optimizer built for lower input latency, higher 1% lows, and cleaner frame pacing!
</p>

<p align="center">
  <a href="#overview">Overview</a> ·
  <a href="#features">Features</a> ·
  <a href="#whats-inside">What's Inside</a> ·
  <a href="#installation">Installation</a> ·
  <a href="#how-to-use">How to Use</a> ·
  <a href="#activation">Activation</a> ·
  <a href="#safety">Safety</a> ·
  <a href="#build-from-source">Build from Source</a> ·
  <a href="#faq">FAQ</a>
</p>

---

### Overview

**bleed** cuts through Windows background overhead without breaking core system stability. It is a fast, native-feeling Windows 10 & 11 optimizer built with **Python + PyQt6** and packaged as a single portable `Bleed.exe`.

Every tweak maps to a real, documented Windows setting (registry value, service start type, power setting, DNS entry, or PowerShell/system command). Nothing is hidden behind "magic" profiles. Each change is sorted by measurable impact (**High**, **Medium**, **Low**) and by domain so you know exactly what it does before applying it.

> **No snake oil.** If Windows exposes it, bleed can apply it — and restore it.

---

### Features

* **CPU & Power Scheduling:** Unlocks Ultimate/High performance profiles, disables core parking, and tunes `Win32PrioritySeparation` and scheduler behavior for foreground game threads.
* **GPU & Graphics Pipeline:** Configures Hardware-Accelerated GPU Scheduling (HAGS), optimizes the shader cache path, and trims compositor/overlay overhead that can hurt frame pacing.
* **Input Latency & Timers:** Tunes Windows timer resolution (`0.5ms`), strips mouse acceleration curves, and disables USB selective suspend / input-throttling behaviors.
* **Network & Hit-Reg:** Disables Nagle's Algorithm (`TCPNoDelay`), applies low-latency DNS routing, and reduces background Delivery Optimization bandwidth spikes.
* **Memory & Storage:** Clears standby memory pressure, disables SysMain/Superfetch overhead on SSDs, and optimizes NTFS/background storage behavior.
* **Privacy & Debloat:** Turns down telemetry, background app activity, Game DVR noise, and other non-gaming Windows bloat — all reversible.
* **Granular Filtering & Presets:** Filter tweaks by impact tier or category, search the full library, or apply one-click profiles (*Safe Balanced*, *Competitive Max FPS*).
* **Network Lab:** Test ping to common game regions and benchmark/switch DNS resolvers from inside the app.
* **Game Tools:** Generate per-game launch options, manage startup apps, and purge GPU shader caches safely.

---

### What's Inside

| | |
|---|---|
| **Total tweaks** | 50 reversible tweaks |
| **Domains** | CPU & Power · GPU & Graphics · Memory & Storage · Input Latency · Network & Ping · Privacy & Debloat |
| **Presets** | *Safe Balanced* (29 tweaks) · *Competitive Max FPS* (47 tweaks) · beginner-friendly quick-boost flow |
| **Actions** | One-shot maintenance: temp clean, shader cache purge, standby list trim, DNS/network reset, TRIM |
| **Modes** | Free tier (browse + low-risk actions) · Activated (full high-impact tweaks & presets) |

---

### Installation

1. Download the latest `Bleed.exe` build from the [Releases](../../releases) page.
2. Run `Bleed.exe` as **Administrator** so registry, service, and power-plan changes can apply properly.
3. (Optional) Click **Get Free 24h Key** inside the activation prompt to unlock full presets and high-impact tweaks. There is a free plan with no key/ads.

**Requirements**
- Windows 10 (1903+) or Windows 11, 64-bit
- Administrator rights for most tweaks (a few low-risk actions work without elevation)
- No installer required — the app is a single portable executable

---

### How to Use

1. **Start safe:** create/confirm a restore point, then try **Safe Quick Boost** or the *Safe Balanced* preset.
2. **Review before applying:** open a tweak card to read what it changes, its impact tier, and whether it needs admin or a reboot.
3. **Apply selectively:** use category filters/search to pick the tweaks that match your hardware and games.
4. **Measure:** test your game/frame pacing before and after (1% lows matter more than peak FPS).
5. **Revert anytime:** undo a single tweak, or use **Revert All** to restore every applied change.

**Tip:** Apply changes in small batches, reboot when prompted, and keep notes on what helped your specific system.

---

### Activation

**bleed** uses an automated, HWID-bound 24-hour key system:

1. Click **Get Free 24h Key** in the app to open the verification checkpoint.
2. Complete the short verification step to receive your unique `BLEED-XXXX-XXXX-XXXX` key.
3. Paste the key into the activation modal to unlock all modules for 24 hours.

**Notes**
- Keys are **HWID-locked** to the machine that activates them (prevents sharing).
- The free tier still lets you browse every tweak and run low-risk maintenance without a key.
- If a key is invalid, expired, rate-limited, or locked to a different PC, the app shows a clear reason.
- Don't post your key publicly — treat it like a password.

---

### Safety

* **Automatic Restore Points:** Creates a Windows System Restore Point before modifying registry values or services (with cooldown to avoid spam).
* **1-Click Revert:** Restore any individual tweak or reset your entire system configuration back to its original state at any time.
* **Exact snapshots:** bleed records the prior value/state before applying supported tweaks, so **Revert** restores what *your* PC had — not a generic Windows default.
* **Transparent changes:** tweak cards show impact, category, admin/reboot requirements, and what the tweak does.

> **Recommendation:** Create a restore point before your first large preset, especially on laptops where power/thermal behavior matters.

---

### Build from Source

```powershell
git clone https://github.com/NiriXD/bleed.git
cd bleed

# optional venv
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# dependencies
python -m pip install -r requirements.txt

# run
python main.py
```

Build a standalone executable:

```powershell
.\build.ps1
# output: dist\Bleed.exe
```

Runtime data is stored in `%LOCALAPPDATA%\Bleed` (`config.json`, `state.json`, `key.dat`, logs). The install directory is never written to, so bleed works from a read-only folder.

---

### FAQ

**Is this safe?**  
bleed only applies documented Windows settings and snapshots prior state for supported tweaks. Still, system tuning always carries risk — use a restore point and apply in batches.

**Will this boost FPS on every PC?**  
No. Results depend on hardware, drivers, game, thermals, and background load. The biggest wins are usually smoother frame pacing / 1% lows and lower input latency.

**Do I need a key?**  
No. The free tier lets you explore tweaks and run low-risk actions. A 24h key unlocks high-impact tweaks and presets.

**Why does it ask for Administrator?**  
Services, HKLM registry keys, power plans, and DNS/network changes require elevation.

**Where are logs/config stored?**  
`%LOCALAPPDATA%\Bleed` (see `logs/bleed.log` for troubleshooting).

---

### Known Bugs

- **Misplaced icons** (app UI polish in progress)

---

### Disclaimer

bleed modifies Windows services, the registry, power plans, and network settings. It is built to be reversible and to snapshot prior state, but you use it at your own risk. Benchmark/latency gains vary by hardware and workload. Create a System Restore point before large changes.

Not affiliated with Microsoft, NVIDIA, AMD, or Intel.
