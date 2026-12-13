"""The optimisation catalogue.

Every entry is data only — the UI and executor interpret the action lists.
Actions are reversible and, where possible, the executor snapshots the exact
previous state (registry values, service start types, DNS servers, power
settings) before applying anything.

Action types
------------
reg        set/delete a registry value (snapshotted + restored exactly)
svc        change a service start type / running state (snapshotted)
power      change a power-plan setting via powercfg (snapshotted)
power_plan activate the Ultimate Performance plan (previous plan snapshotted)
dns        set DNS on active adapters (previous servers snapshotted)
dns_restore restore snapshotted DNS servers
ps         run PowerShell (hidden)
cmd        run a command via cmd.exe (hidden)
py         built-in Python operation (temp cleanup, standby purge, timer res)
timer      hold a 0.5 ms timer resolution while Bleed is running
"""
from __future__ import annotations

from typing import Any

# ---------------------------------------------------------------------------
# Categories / domains
# ---------------------------------------------------------------------------
CATEGORIES: list[dict[str, Any]] = [
    {
        "id": "cpu",
        "name": "CPU & Power",
        "domain": "FPS & Performance",
        "icon": "cpu",
        "color": "#E5484D",
        "blurb": "Power plans, scheduler priorities and latency-friendly CPU states.",
    },
    {
        "id": "gpu",
        "name": "GPU & Graphics",
        "domain": "Graphics & Visuals",
        "icon": "gpu",
        "color": "#E0902F",
        "blurb": "Scheduling, fullscreen path, overlays and compositor overhead.",
    },
    {
        "id": "memory",
        "name": "Memory & Storage",
        "domain": "Memory & Storage",
        "icon": "memory",
        "color": "#4FA870",
        "blurb": "RAM pressure, SysMain, NTFS metadata and disk housekeeping.",
    },
    {
        "id": "input",
        "name": "Input Latency",
        "domain": "Input Latency",
        "icon": "input",
        "color": "#B57BC9",
        "blurb": "Timer resolution, raw mouse input, USB and interrupt handling.",
    },
    {
        "id": "network",
        "name": "Network & Ping",
        "domain": "Network & Ping",
        "icon": "network",
        "color": "#3F8FD6",
        "blurb": "TCP pacing, DNS, QoS and bandwidth hogs.",
    },
    {
        "id": "debloat",
        "name": "Debloat & Privacy",
        "domain": "Privacy & Debloat",
        "icon": "debloat",
        "color": "#D9694F",
        "blurb": "Telemetry, background apps, ads and leftover junk files.",
    },
]

CATEGORY_BY_ID = {c["id"]: c for c in CATEGORIES}
IMPACT_ORDER = {"high": 0, "medium": 1, "low": 2}

# ---------------------------------------------------------------------------
# Action helpers
# ---------------------------------------------------------------------------
HKLM = r"HKLM"
HKCU = r"HKCU"


def reg_set(path: str, name: str, value: Any, typ: str = "dword") -> dict:
    return {"type": "reg", "op": "set", "path": path, "name": name, "value": value, "value_type": typ}


def reg_del(path: str, name: str) -> dict:
    return {"type": "reg", "op": "del", "path": path, "name": name}


def ps(script: str) -> dict:
    return {"type": "ps", "script": script}


def cmd(line: str) -> dict:
    return {"type": "cmd", "line": line}


def svc(name: str, start: str | None = None, stop: bool = False, start_now: bool = False) -> dict:
    return {"type": "svc", "name": name, "start": start, "stop": stop, "start_now": start_now}


def pwr(subgroup: str, setting: str, value: int) -> dict:
    return {"type": "power", "subgroup": subgroup, "setting": setting, "value": value}


def py(op: str) -> dict:
    return {"type": "py", "op": op}


def tweak(
    tid: str,
    name: str,
    category: str,
    impact: str,
    tags: list[str],
    summary: str,
    benefit: str,
    apply: list[dict],
    revert: list[dict],
    detect: dict | None = None,
    admin: bool = True,
    reboot: bool = False,
    risk: str = "low",
    note: str = "",
    one_shot: bool = False,
) -> dict:
    return {
        "id": tid,
        "name": name,
        "category": category,
        "impact": impact,
        "tags": tags,
        "summary": summary,
        "benefit": benefit,
        "apply": apply,
        "revert": revert,
        "detect": detect,
        "admin": admin,
        "reboot": reboot,
        "risk": risk,
        "note": note,
        "one_shot": one_shot,
    }


# Power setting GUIDs
USB_SUBGROUP = "2a737441-1930-4402-8d77-b2bebba308a3"
USB_SETTING = "48e6b7a6-50f5-4782-a5d4-53bb8f07e226"
IDLE_SETTING = "5d76a2ca-e8c0-402f-a133-2158492d58ad"

# Common registry roots
GAME_CONFIG = r"HKCU\System\GameConfigStore"
GAME_BAR = r"HKCU\Software\Microsoft\GameBar"
GAME_DVR = r"HKCU\Software\Microsoft\Windows\CurrentVersion\GameDVR"
GRAPHICS = r"HKLM\SYSTEM\CurrentControlSet\Control\GraphicsDrivers"
DWM = r"HKLM\SOFTWARE\Microsoft\Windows\Dwm"
EXPLORER_ADV = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
CONTENT_DELIVERY = r"HKCU\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager"
SEARCH = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Search"
SYSTEM_CONFIG = r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemConfig"

# ---------------------------------------------------------------------------
# Catalogue
# ---------------------------------------------------------------------------
TWEAKS: list[dict[str, Any]] = [
    # ======================= CPU & POWER ==================================
    tweak(
        "ultimate_performance",
        "Unlock Ultimate Performance Plan",
        "cpu",
        "high",
        ["Performance", "Power"],
        "Creates and activates Windows' hidden Ultimate Performance power plan, which removes core parking and aggressive power-saving behaviour.",
        "Smoother frame pacing and typically 1–5% higher average FPS. Best on desktops; laptops may run hotter.",
        [{"type": "power_plan", "mode": "ultimate"}],
        [{"type": "power_plan", "mode": "restore"}],
        detect={"type": "active_plan", "contains": "Ultimate"},
        reboot=False,
        risk="medium",
        note="Your previous power plan is restored automatically on revert.",
    ),
    tweak(
        "core_parking",
        "Disable CPU Core Parking",
        "cpu",
        "high",
        ["Performance", "Power", "Latency"],
        "Forces every CPU core to stay unparked so game threads never wait for a sleeping core to wake up.",
        "Reduces micro-stutter and 1% low frame drops. Bigger gains on laptops and power-saving plans.",
        [pwr("SUB_PROCESSOR", "CPMINCORES", 100)],
        [pwr("SUB_PROCESSOR", "CPMINCORES", 0)],
        detect={"type": "power_setting", "subgroup": "SUB_PROCESSOR", "setting": "CPMINCORES", "equals": "100"},
        risk="medium",
        note="Slightly higher idle power draw and temperatures.",
    ),
    tweak(
        "priority_separation",
        "Prioritise Foreground Games",
        "cpu",
        "high",
        ["Performance", "Latency"],
        "Sets Win32PrioritySeparation to 26 (0x1A), giving the foreground game longer CPU time slices and shorter background interruptions.",
        "Snappier alt-tabbing and more consistent frame delivery in CPU-bound games.",
        [reg_set(r"HKLM\SYSTEM\CurrentControlSet\Control\PriorityControl", "Win32PrioritySeparation", 26)],
        [reg_set(r"HKLM\SYSTEM\CurrentControlSet\Control\PriorityControl", "Win32PrioritySeparation", 2)],
        detect={"type": "registry", "path": r"HKLM\SYSTEM\CurrentControlSet\Control\PriorityControl", "name": "Win32PrioritySeparation", "equals": 26},
    ),
    tweak(
        "power_throttling_off",
        "Disable Power Throttling",
        "cpu",
        "high",
        ["Performance", "Power"],
        "Stops Windows from silently lowering the clock speed of background and foreground processes to save energy.",
        "Prevents random clock dips that show up as stutter in competitive games.",
        [reg_set(r"HKLM\SYSTEM\CurrentControlSet\Control\Power\PowerThrottling", "PowerThrottlingOff", 1)],
        [reg_set(r"HKLM\SYSTEM\CurrentControlSet\Control\Power\PowerThrottling", "PowerThrottlingOff", 0)],
        detect={"type": "registry", "path": r"HKLM\SYSTEM\CurrentControlSet\Control\Power\PowerThrottling", "name": "PowerThrottlingOff", "equals": 1},
    ),
    tweak(
        "processor_idle_off",
        "Disable CPU Idle States",
        "cpu",
        "medium",
        ["Power", "Latency"],
        "Disables deep processor idle states so the CPU responds immediately instead of waking from a low-power state.",
        "Lower input-to-photon latency in CPU-bound scenes; useful for stable overclocked desktops.",
        [pwr("SUB_PROCESSOR", IDLE_SETTING, 1)],
        [pwr("SUB_PROCESSOR", IDLE_SETTING, 0)],
        detect={"type": "power_setting", "subgroup": "SUB_PROCESSOR", "setting": IDLE_SETTING, "equals": "1"},
        risk="medium",
        note="Idle temperatures and power usage will rise. Not recommended on laptops running on battery.",
    ),
    tweak(
        "game_mode",
        "Enable Windows Game Mode",
        "cpu",
        "medium",
        ["Performance", "Gaming"],
        "Tells Windows to prioritise the game's CPU and GPU resources and suppress background work while you play.",
        "Fewer background-induced frame drops; no effect on a perfectly clean system.",
        [
            reg_set(GAME_BAR, "AutoGameModeEnabled", 1),
            reg_set(GAME_BAR, "AllowAutoGameMode", 1),
        ],
        [
            reg_set(GAME_BAR, "AutoGameModeEnabled", 1),
            reg_set(GAME_BAR, "AllowAutoGameMode", 1),
        ],
        detect={"type": "registry", "path": GAME_BAR, "name": "AutoGameModeEnabled", "equals": 1},
    ),
    tweak(
        "startup_delay",
        "Remove Startup App Delay",
        "cpu",
        "low",
        ["Boot", "Performance"],
        "Removes the artificial 10-second delay Windows adds before launching startup applications.",
        "Faster desktop readiness after login; no in-game FPS change.",
        [reg_set(r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Serialize", "StartupDelayInMSec", 0)],
        [reg_del(r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Serialize", "StartupDelayInMSec")],
        detect={"type": "registry", "path": r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Serialize", "name": "StartupDelayInMSec", "equals": 0},
    ),
    tweak(
        "fast_startup",
        "Disable Fast Startup",
        "cpu",
        "medium",
        ["Boot", "Power"],
        "Makes Windows perform a true full shutdown instead of hibernating the kernel, clearing stale driver and timer state.",
        "Fixes weird post-boot stutter, timer issues and driver glitches. Boot is a few seconds slower.",
        [reg_set(r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Power", "HiberbootEnabled", 0)],
        [reg_set(r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Power", "HiberbootEnabled", 1)],
        detect={"type": "registry", "path": r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Power", "name": "HiberbootEnabled", "equals": 0},
        risk="low",
        note="Also prevents 'Fast Startup' from masking shutdown problems.",
    ),

    # ======================= GPU & GRAPHICS ===============================
    tweak(
        "hags",
        "Enable Hardware GPU Scheduling",
        "gpu",
        "high",
        ["Graphics", "Performance", "Latency"],
        "Hands GPU command scheduling to dedicated hardware instead of the CPU driver, reducing scheduling overhead and latency.",
        "Better frame pacing and lower input latency on supported NVIDIA/AMD/Intel GPUs. Requires a reboot.",
        [reg_set(GRAPHICS, "HwSchMode", 2)],
        [reg_set(GRAPHICS, "HwSchMode", 1)],
        detect={"type": "registry", "path": GRAPHICS, "name": "HwSchMode", "equals": 2},
        reboot=True,
        risk="medium",
        note="On very old drivers HAGS can cause stutter. Revert if you notice issues.",
    ),
    tweak(
        "fso_off",
        "Disable Fullscreen Optimisations",
        "gpu",
        "high",
        ["Graphics", "Latency", "Gaming"],
        "Forces games into true fullscreen exclusive mode instead of the borderless 'fullscreen optimisations' wrapper.",
        "Lower input latency and a more direct flip path in many DX9/DX11 titles.",
        [
            reg_set(GAME_CONFIG, "GameDVR_FSEBehaviorMode", 2),
            reg_set(GAME_CONFIG, "GameDVR_HonorUserFSEBehaviorMode", 1),
            reg_set(GAME_CONFIG, "GameDVR_DXGIHonorFSEWindowsCompatible", 1),
        ],
        [
            reg_set(GAME_CONFIG, "GameDVR_FSEBehaviorMode", 0),
            reg_set(GAME_CONFIG, "GameDVR_HonorUserFSEBehaviorMode", 0),
            reg_set(GAME_CONFIG, "GameDVR_DXGIHonorFSEWindowsCompatible", 0),
        ],
        detect={"type": "registry", "path": GAME_CONFIG, "name": "GameDVR_FSEBehaviorMode", "equals": 2},
        risk="low",
        note="Alt-tabbing can take slightly longer. Restart the game after applying.",
    ),
    tweak(
        "mpo_off",
        "Disable MPO (Stutter Fix)",
        "gpu",
        "medium",
        ["Graphics", "Stability"],
        "Disables Multi-Plane Overlay, a compositor path that causes flickering or stutter on some GPU/driver/monitor combinations.",
        "Can eliminate desktop and browser flicker plus certain in-game micro-stutter.",
        [reg_set(DWM, "OverlayTestMode", 5)],
        [reg_del(DWM, "OverlayTestMode")],
        detect={"type": "registry", "path": DWM, "name": "OverlayTestMode", "equals": 5},
        risk="medium",
        note="May reduce HDR behaviour on some setups. Revert if you use HDR.",
    ),
    tweak(
        "game_dvr_off",
        "Disable Game DVR Recording",
        "gpu",
        "high",
        ["Graphics", "Performance", "Debloat"],
        "Turns off the background gameplay recorder that constantly captures the last 30 seconds of video.",
        "Removes a persistent GPU/CPU/disk overhead and the 'game bar' micro-stutter some systems see.",
        [
            reg_set(GAME_CONFIG, "GameDVR_Enabled", 0),
            reg_set(GAME_DVR, "AppCaptureEnabled", 0),
            reg_set(r"HKLM\SOFTWARE\Policies\Microsoft\Windows\GameDVR", "AllowGameDVR", 0),
        ],
        [
            reg_set(GAME_CONFIG, "GameDVR_Enabled", 1),
            reg_set(GAME_DVR, "AppCaptureEnabled", 1),
            reg_del(r"HKLM\SOFTWARE\Policies\Microsoft\Windows\GameDVR", "AllowGameDVR"),
        ],
        detect={"type": "registry", "path": GAME_CONFIG, "name": "GameDVR_Enabled", "equals": 0},
    ),
    tweak(
        "visual_fx_performance",
        "Visual Effects: Best Performance",
        "gpu",
        "medium",
        ["Performance", "Visuals"],
        "Switches Windows visual effects to 'Adjust for best performance', disabling shadows, peek and other compositor extras.",
        "Frees GPU/CPU compositor time and makes the desktop feel immediate.",
        [reg_set(r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects", "VisualFXSetting", 2)],
        [reg_set(r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects", "VisualFXSetting", 0)],
        detect={"type": "registry", "path": r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects", "name": "VisualFXSetting", "equals": 2},
        risk="low",
        note="Some Windows animations and shadows will disappear.",
    ),
    tweak(
        "transparency_off",
        "Disable Transparency Effects",
        "gpu",
        "low",
        ["Visuals", "Performance"],
        "Turns off acrylic/blur transparency across Start, taskbar and app windows.",
        "Saves a little GPU compositing work and avoids blur-related stutter on weak iGPUs.",
        [reg_set(r"HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "EnableTransparency", 0)],
        [reg_set(r"HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "EnableTransparency", 1)],
        detect={"type": "registry", "path": r"HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "name": "EnableTransparency", "equals": 0},
    ),
    tweak(
        "window_animations_off",
        "Disable Window Animations",
        "gpu",
        "low",
        ["Visuals", "Responsiveness"],
        "Removes minimise/maximise and taskbar animations so windows snap instantly.",
        "Makes the whole OS feel faster and reduces frame pacing interruptions while alt-tabbing.",
        [
            reg_set(r"HKCU\Control Panel\Desktop\WindowMetrics", "MinAnimate", "0", "sz"),
            reg_set(EXPLORER_ADV, "TaskbarAnimations", 0),
        ],
        [
            reg_set(r"HKCU\Control Panel\Desktop\WindowMetrics", "MinAnimate", "1", "sz"),
            reg_set(EXPLORER_ADV, "TaskbarAnimations", 1),
        ],
        detect={"type": "registry", "path": r"HKCU\Control Panel\Desktop\WindowMetrics", "name": "MinAnimate", "equals": "0"},
    ),
    tweak(
        "windowed_game_opt",
        "Windowed Game Optimisations",
        "gpu",
        "medium",
        ["Graphics", "Latency"],
        "Enables Windows 11's optimised windowed swap-chain path (independent flip, VRR support for borderless games).",
        "Lower latency and smoother borderless/windowed play on Windows 11 22H2+.",
        [reg_set(r"HKCU\Software\Microsoft\DirectX\UserGpuPreferences", "DirectXUserGlobalSettings", "SwapEffectUpgradeEnable=1;", "sz")],
        [reg_del(r"HKCU\Software\Microsoft\DirectX\UserGpuPreferences", "DirectXUserGlobalSettings")],
        detect={"type": "registry", "path": r"HKCU\Software\Microsoft\DirectX\UserGpuPreferences", "name": "DirectXUserGlobalSettings", "equals": "SwapEffectUpgradeEnable=1;"},
        risk="low",
        note="Only has an effect on Windows 11; ignored on Windows 10.",
    ),
    tweak(
        "shader_cache_clean",
        "Clear GPU Shader Caches",
        "gpu",
        "low",
        ["Graphics", "Storage", "Maintenance"],
        "Deletes stale DirectX, NVIDIA and AMD shader caches that can grow to several GB and occasionally cause hitches.",
        "Frees disk space and removes corrupted cache entries. The first launch of each game recompiles shaders.",
        [py("clean_shader_cache")],
        [],
        one_shot=True,
        admin=False,
        risk="low",
        note="One-shot maintenance. Games may load slightly slower the first time.",
    ),

    # ======================= MEMORY & STORAGE =============================
    tweak(
        "standby_purge",
        "Purge Standby Memory List",
        "memory",
        "medium",
        ["Memory", "Performance"],
        "Asks Windows to release the standby (cached) memory list immediately instead of waiting for memory pressure.",
        "Can reduce stutter in memory-hungry games. One-shot — Windows refills the cache over time.",
        [py("purge_standby")],
        [],
        one_shot=True,
        risk="low",
        note="One-shot. Some cached data must be re-read from disk afterwards.",
    ),
    tweak(
        "sysmain_off",
        "Disable SysMain / Superfetch",
        "memory",
        "high",
        ["Memory", "Storage", "Performance"],
        "Stops the SysMain service, which preloads frequently used programs into RAM and can cause constant background disk activity.",
        "Removes background disk/CPU spikes on SSDs; helps stutter on systems with fast NVMe drives.",
        [svc("SysMain", start="disabled", stop=True)],
        [svc("SysMain", start="auto", start_now=True)],
        detect={"type": "service", "name": "SysMain", "start": "disabled"},
        risk="medium",
        note="Do NOT disable this on a mechanical hard drive — it actually helps there.",
    ),
    tweak(
        "last_access_off",
        "Disable NTFS Last-Access Updates",
        "memory",
        "low",
        ["Storage", "Performance"],
        "Stops NTFS writing a timestamp every time a file is read.",
        "Fewer background metadata writes and a small I/O latency reduction on busy drives.",
        [cmd("fsutil behavior set disablelastaccess 1")],
        [cmd("fsutil behavior set disablelastaccess 0")],
        detect={"type": "fsutil", "setting": "disablelastaccess", "equals": "1"},
    ),
    tweak(
        "hibernation_off",
        "Disable Hibernation File",
        "memory",
        "medium",
        ["Storage", "Power"],
        "Deletes hiberfil.sys and disables hibernation/fast startup.",
        "Frees disk space roughly equal to your RAM size and avoids stale hibernation state.",
        [ps("powercfg /h off")],
        [ps("powercfg /h on")],
        detect={"type": "file_missing", "path": r"C:\hiberfil.sys"},
        risk="low",
        note="You will no longer be able to hibernate the PC.",
    ),
    tweak(
        "prefetch_off",
        "Disable Prefetcher (SSD)",
        "memory",
        "medium",
        ["Storage", "Performance"],
        "Disables Windows prefetching, which is largely redundant on fast SSDs and causes background reads.",
        "Reduces background disk activity and login I/O on NVMe systems.",
        [reg_set(r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management\PrefetchParameters", "EnablePrefetcher", 0)],
        [reg_set(r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management\PrefetchParameters", "EnablePrefetcher", 3)],
        detect={"type": "registry", "path": r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management\PrefetchParameters", "name": "EnablePrefetcher", "equals": 0},
        risk="medium",
        note="Recommended only on SSDs. Keep prefetch enabled on mechanical drives.",
    ),
    tweak(
        "disable_8dot3",
        "Disable 8.3 Filenames",
        "memory",
        "low",
        ["Storage", "Performance"],
        "Stops NTFS generating legacy 8.3 short filenames for every new file.",
        "Slightly faster file creation and a cleaner MFT on large drives.",
        [cmd("fsutil behavior set disable8dot3 1")],
        [cmd("fsutil behavior set disable8dot3 0")],
        detect={"type": "fsutil", "setting": "disable8dot3", "equals": "1"},
        risk="low",
        note="Very old 16-bit installers may fail to find files with long names.",
    ),
    tweak(
        "ssd_trim",
        "Run SSD TRIM Pass",
        "memory",
        "low",
        ["Storage", "Maintenance"],
        "Sends TRIM commands for all free blocks on the system SSD, helping the controller keep write performance high.",
        "Maintains sustained write speed and drive health. One-shot; run monthly.",
        [ps("Optimize-Volume -DriveLetter C -ReTrim -Verbose | Out-Null; Write-Output 'TRIM pass complete'")],
        [],
        one_shot=True,
        risk="low",
        note="Requires an SSD. Harmless on other drives but there is no benefit.",
    ),
    tweak(
        "reserved_storage_off",
        "Disable Reserved Storage",
        "memory",
        "medium",
        ["Storage"],
        "Stops Windows reserving several GB of your drive for update staging and temporary files.",
        "Frees roughly 7 GB of disk space immediately.",
        [cmd("DISM /Online /Set-ReservedStorageState /State:Disabled")],
        [cmd("DISM /Online /Set-ReservedStorageState /State:Enabled")],
        risk="medium",
        note="Windows Update may need more free space when installing feature updates.",
    ),

    # ======================= INPUT LATENCY ================================
    tweak(
        "timer_resolution",
        "0.5 ms Timer Resolution",
        "input",
        "high",
        ["Latency", "Input"],
        "Holds a 0.5 ms Windows timer resolution while Bleed is running, so games can request finer scheduling without rounding up to 1–15.6 ms.",
        "Lower input and frame-time quantisation in competitive shooters. Must stay running to remain active.",
        [{"type": "timer", "enable": True}],
        [{"type": "timer", "enable": False}],
        detect={"type": "custom", "key": "timer"},
        admin=False,
        risk="low",
        note="Raises power use slightly. Automatically released when Bleed closes.",
    ),
    tweak(
        "mouse_accel_off",
        "Disable Mouse Acceleration",
        "input",
        "medium",
        ["Input", "Latency"],
        "Sets the classic MarkC mouse fix: zero acceleration thresholds and disables 'Enhance pointer precision'.",
        "Gives consistent 1:1 aim and muscle memory. A must for FPS players.",
        [
            reg_set(r"HKCU\Control Panel\Mouse", "MouseSpeed", "0", "sz"),
            reg_set(r"HKCU\Control Panel\Mouse", "MouseThreshold1", "0", "sz"),
            reg_set(r"HKCU\Control Panel\Mouse", "MouseThreshold2", "0", "sz"),
            ps(
                "Add-Type -Namespace Bleed -Name Native -MemberDefinition "
                "'[DllImport(\"user32.dll\")] public static extern bool SystemParametersInfo(int a,int b,System.IntPtr c,int d);'; "
                "[Bleed.Native]::SystemParametersInfo(0x0004,0,[IntPtr]::Zero,0) | Out-Null"
            ),
        ],
        [
            reg_set(r"HKCU\Control Panel\Mouse", "MouseSpeed", "1", "sz"),
            reg_set(r"HKCU\Control Panel\Mouse", "MouseThreshold1", "6", "sz"),
            reg_set(r"HKCU\Control Panel\Mouse", "MouseThreshold2", "10", "sz"),
            ps(
                "Add-Type -Namespace Bleed -Name Native -MemberDefinition "
                "'[DllImport(\"user32.dll\")] public static extern bool SystemParametersInfo(int a,int b,System.IntPtr c,int d);'; "
                "[Bleed.Native]::SystemParametersInfo(0x0004,0,[IntPtr]::Zero,0) | Out-Null"
            ),
        ],
        detect={"type": "registry", "path": r"HKCU\Control Panel\Mouse", "name": "MouseSpeed", "equals": "0"},
        admin=False,
        note="Log out and back in if the setting does not apply immediately.",
    ),
    tweak(
        "usb_suspend_off",
        "Disable USB Selective Suspend",
        "input",
        "low",
        ["Input", "Power", "Latency"],
        "Prevents Windows from powering down USB ports that idle for a moment.",
        "Stops rare mouse/keyboard wake-up lag and controller disconnects.",
        [pwr(USB_SUBGROUP, USB_SETTING, 0)],
        [pwr(USB_SUBGROUP, USB_SETTING, 1)],
        detect={"type": "power_setting", "subgroup": USB_SUBGROUP, "setting": USB_SETTING, "equals": "0"},
    ),
    tweak(
        "mmcss_games",
        "Raise Game Thread Priority",
        "input",
        "high",
        ["Latency", "Performance"],
        "Tunes the MMCSS 'Games' task profile: high scheduling category, high SFIO priority and game priority 6.",
        "Better frame-time consistency and lower latency when CPU threads compete.",
        [
            reg_set(r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemConfig\Tasks\Games", "GPU Priority", 8),
            reg_set(r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemConfig\Tasks\Games", "Priority", 6),
            reg_set(r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemConfig\Tasks\Games", "Scheduling Category", "High", "sz"),
            reg_set(r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemConfig\Tasks\Games", "SFIO Priority", "High", "sz"),
        ],
        [
            reg_set(r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemConfig\Tasks\Games", "GPU Priority", 8),
            reg_set(r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemConfig\Tasks\Games", "Priority", 2),
            reg_set(r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemConfig\Tasks\Games", "Scheduling Category", "Medium", "sz"),
            reg_set(r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemConfig\Tasks\Games", "SFIO Priority", "Normal", "sz"),
        ],
        detect={"type": "registry", "path": r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemConfig\Tasks\Games", "name": "Priority", "equals": 6},
    ),
    tweak(
        "scroll_inactive_off",
        "Don't Route Scroll to Hovered Apps",
        "input",
        "low",
        ["Input", "Responsiveness"],
        "Stops Windows sending scroll-wheel input to inactive windows under the cursor.",
        "Removes a tiny input-routing overhead and accidental background scrolling.",
        [reg_set(r"HKCU\Control Panel\Desktop", "MouseWheelRouting", 0)],
        [reg_set(r"HKCU\Control Panel\Desktop", "MouseWheelRouting", 1)],
        detect={"type": "registry", "path": r"HKCU\Control Panel\Desktop", "name": "MouseWheelRouting", "equals": 0},
    ),
    tweak(
        "gpu_msi_mode",
        "Enable GPU MSI Interrupts",
        "input",
        "medium",
        ["Latency", "Graphics", "Advanced"],
        "Switches the GPU from legacy line-based interrupts to Message Signaled Interrupts, lowering CPU interrupt overhead.",
        "Can reduce DPC latency and micro-stutter on some motherboards. Requires a reboot.",
        [
            ps(
                "$gpus = Get-PnpDevice -Class Display -Status OK -ErrorAction SilentlyContinue;"
                "foreach ($g in $gpus) {"
                "  $p = \"HKLM:\\SYSTEM\\CurrentControlSet\\Enum\\$($g.InstanceId)\\Device Parameters\\Interrupt Management\\MessageSignaledInterruptProperties\";"
                "  if (Test-Path $p) { Set-ItemProperty -Path $p -Name MSISupported -Type DWord -Value 1 -Force }"
                "}"
            )
        ],
        [
            ps(
                "$gpus = Get-PnpDevice -Class Display -Status OK -ErrorAction SilentlyContinue;"
                "foreach ($g in $gpus) {"
                "  $p = \"HKLM:\\SYSTEM\\CurrentControlSet\\Enum\\$($g.InstanceId)\\Device Parameters\\Interrupt Management\\MessageSignaledInterruptProperties\";"
                "  if (Test-Path $p) { Set-ItemProperty -Path $p -Name MSISupported -Type DWord -Value 0 -Force }"
                "}"
            )
        ],
        reboot=True,
        risk="medium",
        note="Advanced: some older GPUs dislike MSI mode. Revert and reboot if boot is unstable.",
    ),
    tweak(
        "cursor_shadow_off",
        "Remove Cursor Shadow",
        "input",
        "low",
        ["Visuals", "Input"],
        "Turns off the drop shadow Windows draws under the mouse cursor.",
        "A tiny reduction in cursor compositing overhead.",
        [reg_set(r"HKCU\Control Panel\Cursors", "CursorShadow", 0)],
        [reg_set(r"HKCU\Control Panel\Cursors", "CursorShadow", 1)],
        detect={"type": "registry", "path": r"HKCU\Control Panel\Cursors", "name": "CursorShadow", "equals": 0},
    ),

    # ======================= NETWORK & PING ===============================
    tweak(
        "nagle_off",
        "Disable Nagle's Algorithm",
        "network",
        "high",
        ["Network", "Ping", "Latency"],
        "Sets TcpAckFrequency=1 and TCPNoDelay=1 on every network interface so small game packets are sent immediately.",
        "Lowers and stabilises ping in online shooters. Restart the adapter or reboot to apply.",
        [
            ps(
                "$base='HKLM:\\SYSTEM\\CurrentControlSet\\Services\\Tcpip\\Parameters\\Interfaces';"
                "Get-ChildItem $base -ErrorAction SilentlyContinue | ForEach-Object {"
                "  New-ItemProperty -Path $_.PSPath -Name TcpAckFrequency -Value 1 -PropertyType DWord -Force | Out-Null;"
                "  New-ItemProperty -Path $_.PSPath -Name TCPNoDelay -Value 1 -PropertyType DWord -Force | Out-Null;"
                "  New-ItemProperty -Path $_.PSPath -Name TcpDelAckTicks -Value 0 -PropertyType DWord -Force | Out-Null"
                "}"
            )
        ],
        [
            ps(
                "$base='HKLM:\\SYSTEM\\CurrentControlSet\\Services\\Tcpip\\Parameters\\Interfaces';"
                "Get-ChildItem $base -ErrorAction SilentlyContinue | ForEach-Object {"
                "  foreach ($n in 'TcpAckFrequency','TCPNoDelay','TcpDelAckTicks') {"
                "    Remove-ItemProperty -Path $_.PSPath -Name $n -ErrorAction SilentlyContinue"
                "  }"
                "}"
            )
        ],
        reboot=False,
        risk="low",
        note="Reboot or disable/enable your network adapter for the change to take effect.",
    ),
    tweak(
        "dns_cloudflare",
        "Use Cloudflare 1.1.1.1 DNS",
        "network",
        "medium",
        ["Network", "Ping", "Privacy"],
        "Points active network adapters at Cloudflare's 1.1.1.1 / 1.0.0.1 resolvers.",
        "Faster DNS lookups mean quicker server lists, matchmaking and web loads. Revert restores your old DNS.",
        [{"type": "dns", "servers": ["1.1.1.1", "1.0.0.1"]}],
        [{"type": "dns_restore"}],
        risk="low",
        note="Your previous DNS configuration is snapshotted and restored on revert.",
    ),
    tweak(
        "network_reset",
        "Flush DNS & Reset Network Stack",
        "network",
        "low",
        ["Network", "Maintenance", "Stability"],
        "Flushes the DNS cache and resets Winsock plus the TCP/IP stack to clear corrupted network state.",
        "Fixes weird ping spikes, failed connections and broken adapters. Reboot afterwards.",
        [
            ps(
                "ipconfig /flushdns | Out-Null;"
                "netsh winsock reset | Out-Null;"
                "netsh int ip reset | Out-Null;"
                "Write-Output 'Network stack reset. Reboot to finish.'"
            )
        ],
        [],
        one_shot=True,
        risk="low",
        note="Requires a reboot. VPN or custom firewall rules may need reinstalling.",
    ),
    tweak(
        "delivery_optimization",
        "Disable Delivery Optimization P2P",
        "network",
        "medium",
        ["Network", "Debloat", "Responsiveness"],
        "Stops Windows Update from downloading pieces from other PCs and uploading your bandwidth to them.",
        "Prevents background upload/download spikes that cause ping jitter while gaming.",
        [
            reg_set(r"HKLM\SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization", "DODownloadMode", 0),
            svc("DoSvc", start="manual", stop=True),
        ],
        [reg_del(r"HKLM\SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization", "DODownloadMode"), svc("DoSvc", start="auto")],
        detect={"type": "registry", "path": r"HKLM\SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization", "name": "DODownloadMode", "equals": 0},
        risk="low",
        note="Windows Update falls back to direct Microsoft downloads.",
    ),
    tweak(
        "network_throttling",
        "Remove Multimedia Network Throttle",
        "network",
        "high",
        ["Network", "Ping", "Performance"],
        "Disables Windows' 10 ms multimedia network throttle and removes the CPU percentage reserved for background tasks.",
        "Reduces latency spikes and gives games the full CPU while streaming or on voice chat.",
        [
            reg_set(SYSTEM_CONFIG, "NetworkThrottlingIndex", 0xFFFFFFFF),
            reg_set(SYSTEM_CONFIG, "SystemResponsiveness", 0),
        ],
        [
            reg_set(SYSTEM_CONFIG, "NetworkThrottlingIndex", 10),
            reg_set(SYSTEM_CONFIG, "SystemResponsiveness", 20),
        ],
        detect={"type": "registry", "path": SYSTEM_CONFIG, "name": "NetworkThrottlingIndex", "equals": 0xFFFFFFFF},
        risk="low",
        note="Background apps may compete slightly more for CPU.",
    ),
    tweak(
        "netbios_off",
        "Disable NetBIOS over TCP/IP",
        "network",
        "low",
        ["Network", "Privacy", "Ping"],
        "Disables legacy NetBIOS name broadcasts on network adapters.",
        "Less broadcast chatter and a smaller attack surface; can shave a little LAN latency.",
        [
            ps(
                "Get-ChildItem 'HKLM:\\SYSTEM\\CurrentControlSet\\Services\\NetBT\\Parameters\\Interfaces' -ErrorAction SilentlyContinue |"
                " ForEach-Object { Set-ItemProperty -Path $_.PSPath -Name NetbiosOptions -Type DWord -Value 2 -Force }"
            )
        ],
        [
            ps(
                "Get-ChildItem 'HKLM:\\SYSTEM\\CurrentControlSet\\Services\\NetBT\\Parameters\\Interfaces' -ErrorAction SilentlyContinue |"
                " ForEach-Object { Set-ItemProperty -Path $_.PSPath -Name NetbiosOptions -Type DWord -Value 0 -Force }"
            )
        ],
        risk="low",
        note="Very old LAN file-sharing or legacy apps that rely on NetBIOS may stop working.",
    ),
    tweak(
        "qos_reserve_off",
        "Release QoS Reserved Bandwidth",
        "network",
        "low",
        ["Network", "Ping"],
        "Sets the QoS 'reserved bandwidth' policy to 0% instead of the default 20%.",
        "Removes an artificial bandwidth reservation. Gains are small on modern networks but real.",
        [reg_set(r"HKLM\SOFTWARE\Policies\Microsoft\Windows\Psched", "NonBestEffortLimit", 0)],
        [reg_del(r"HKLM\SOFTWARE\Policies\Microsoft\Windows\Psched", "NonBestEffortLimit")],
        detect={"type": "registry", "path": r"HKLM\SOFTWARE\Policies\Microsoft\Windows\Psched", "name": "NonBestEffortLimit", "equals": 0},
    ),
    tweak(
        "adapter_power_off",
        "Disable Network Adapter Sleep",
        "network",
        "low",
        ["Network", "Ping", "Power"],
        "Prevents Windows from turning off the network adapter to save power.",
        "Avoids connection hiccups and latency spikes after idle periods.",
        [
            ps(
                "Get-NetAdapter -Physical -ErrorAction SilentlyContinue |"
                " Set-NetAdapterPowerManagement -AllowComputerToTurnOffDevice Disabled -ErrorAction SilentlyContinue"
            )
        ],
        [
            ps(
                "Get-NetAdapter -Physical -ErrorAction SilentlyContinue |"
                " Set-NetAdapterPowerManagement -AllowComputerToTurnOffDevice Enabled -ErrorAction SilentlyContinue"
            )
        ],
        risk="low",
        note="Slightly higher idle power, especially on laptops.",
    ),

    # ======================= DEBLOAT & PRIVACY ============================
    tweak(
        "telemetry_off",
        "Disable Telemetry Services",
        "debloat",
        "medium",
        ["Privacy", "Debloat", "Performance"],
        "Stops DiagTrack and the WAP push service, and sets the diagnostic data policy to the lowest level.",
        "Cuts background telemetry uploads, disk writes and a surprising amount of idle CPU.",
        [
            svc("DiagTrack", start="disabled", stop=True),
            svc("dmwappushservice", start="disabled", stop=True),
            reg_set(r"HKLM\SOFTWARE\Policies\Microsoft\Windows\DataCollection", "AllowTelemetry", 0),
        ],
        [
            svc("DiagTrack", start="auto", start_now=True),
            svc("dmwappushservice", start="manual", start_now=True),
            reg_del(r"HKLM\SOFTWARE\Policies\Microsoft\Windows\DataCollection", "AllowTelemetry"),
        ],
        detect={"type": "service", "name": "DiagTrack", "start": "disabled"},
        risk="low",
        note="May affect Windows Insider feedback and some enterprise diagnostics.",
    ),
    tweak(
        "search_index_off",
        "Disable Windows Search Indexing",
        "debloat",
        "medium",
        ["Debloat", "Performance", "Storage"],
        "Stops the WSearch service that constantly crawls your drives to build the Start-menu index.",
        "Removes persistent background disk and CPU activity. Start-menu file search becomes much slower.",
        [svc("WSearch", start="disabled", stop=True)],
        [svc("WSearch", start="auto", start_now=True)],
        detect={"type": "service", "name": "WSearch", "start": "disabled"},
        risk="medium",
        note="Outlook search and Start-menu file search may stop working. Not recommended for work PCs.",
    ),
    tweak(
        "background_uwp_off",
        "Stop Background UWP Apps",
        "debloat",
        "medium",
        ["Debloat", "Privacy", "Performance"],
        "Prevents Store apps from running in the background and using CPU, RAM and network.",
        "Frees memory and stops surprise background work while gaming.",
        [
            reg_set(r"HKCU\Software\Microsoft\Windows\CurrentVersion\BackgroundAccessApplications", "GlobalUserDisabled", 1),
            reg_set(r"HKLM\SOFTWARE\Policies\Microsoft\Windows\AppPrivacy", "LetAppsRunInBackground", 2),
        ],
        [
            reg_set(r"HKCU\Software\Microsoft\Windows\CurrentVersion\BackgroundAccessApplications", "GlobalUserDisabled", 0),
            reg_del(r"HKLM\SOFTWARE\Policies\Microsoft\Windows\AppPrivacy", "LetAppsRunInBackground"),
        ],
        detect={"type": "registry", "path": r"HKCU\Software\Microsoft\Windows\CurrentVersion\BackgroundAccessApplications", "name": "GlobalUserDisabled", "equals": 1},
        risk="low",
        note="Store app notifications and background sync stop until you open the app.",
    ),
    tweak(
        "suggestions_off",
        "Disable Tips & Suggested Content",
        "debloat",
        "low",
        ["Debloat", "Privacy"],
        "Turns off Windows tips, 'suggested' apps and promotional content in the Start menu and Settings.",
        "Removes ad-like background content and its network/CPU cost.",
        [
            reg_set(CONTENT_DELIVERY, "SoftLandingEnabled", 0),
            reg_set(CONTENT_DELIVERY, "SubscribedContent-338388Enabled", 0),
            reg_set(CONTENT_DELIVERY, "SubscribedContent-338389Enabled", 0),
            reg_set(CONTENT_DELIVERY, "SystemPaneSuggestionsEnabled", 0),
        ],
        [
            reg_set(CONTENT_DELIVERY, "SoftLandingEnabled", 1),
            reg_set(CONTENT_DELIVERY, "SubscribedContent-338388Enabled", 1),
            reg_set(CONTENT_DELIVERY, "SubscribedContent-338389Enabled", 1),
            reg_set(CONTENT_DELIVERY, "SystemPaneSuggestionsEnabled", 1),
        ],
        detect={"type": "registry", "path": CONTENT_DELIVERY, "name": "SoftLandingEnabled", "equals": 0},
    ),
    tweak(
        "temp_clean",
        "Clean Temp & Cache Files",
        "debloat",
        "low",
        ["Storage", "Debloat", "Maintenance"],
        "Safely deletes contents of user temp, Windows temp, thumbnail and shader cache folders, skipping files in use.",
        "Frees disk space and removes junk left by installers and crashed apps.",
        [py("clean_temp")],
        [],
        one_shot=True,
        admin=False,
        risk="low",
        note="Files currently locked by running programs are skipped automatically.",
    ),
    tweak(
        "cortana_off",
        "Disable Cortana",
        "debloat",
        "low",
        ["Debloat", "Privacy"],
        "Disables the Cortana assistant policy.",
        "Stops Cortana background processes and its data collection.",
        [reg_set(r"HKLM\SOFTWARE\Policies\Microsoft\Windows\Windows Search", "AllowCortana", 0)],
        [reg_del(r"HKLM\SOFTWARE\Policies\Microsoft\Windows\Windows Search", "AllowCortana")],
        detect={"type": "registry", "path": r"HKLM\SOFTWARE\Policies\Microsoft\Windows\Windows Search", "name": "AllowCortana", "equals": 0},
    ),
    tweak(
        "legacy_services_off",
        "Disable Legacy Background Services",
        "debloat",
        "low",
        ["Debloat", "Performance"],
        "Disables rarely used services: Fax, Remote Registry, Maps Broker and Retail Demo.",
        "Less memory use and fewer network listeners running for no reason.",
        [
            svc("Fax", start="disabled", stop=True),
            svc("RemoteRegistry", start="disabled", stop=True),
            svc("MapsBroker", start="disabled", stop=True),
            svc("RetailDemo", start="disabled", stop=True),
        ],
        [],
        risk="low",
        note="Remote Registry and Fax are legacy features; almost nobody needs them.",
    ),
    tweak(
        "widgets_off",
        "Remove Widgets / News Feed",
        "debloat",
        "low",
        ["Debloat", "Performance", "Privacy"],
        "Hides the taskbar Widgets button and disables the news/interests feed.",
        "Saves a little RAM, network chatter and CPU used by the feed.",
        [
            reg_set(EXPLORER_ADV, "TaskbarDa", 0),
            reg_set(r"HKLM\SOFTWARE\Policies\Microsoft\Dsh", "AllowNewsAndInterests", 0),
        ],
        [
            reg_set(EXPLORER_ADV, "TaskbarDa", 1),
            reg_del(r"HKLM\SOFTWARE\Policies\Microsoft\Dsh", "AllowNewsAndInterests"),
        ],
        detect={"type": "registry", "path": EXPLORER_ADV, "name": "TaskbarDa", "equals": 0},
    ),
    tweak(
        "bing_search_off",
        "Local-Only Start Search",
        "debloat",
        "low",
        ["Debloat", "Privacy", "Latency"],
        "Stops Start-menu searches from hitting Bing and disables Cortana web suggestions.",
        "Faster local results with no network round-trip and better privacy.",
        [
            reg_set(SEARCH, "BingSearchEnabled", 0),
            reg_set(SEARCH, "CortanaConsent", 0),
        ],
        [
            reg_set(SEARCH, "BingSearchEnabled", 1),
            reg_set(SEARCH, "CortanaConsent", 1),
        ],
        detect={"type": "registry", "path": SEARCH, "name": "BingSearchEnabled", "equals": 0},
    ),
    tweak(
        "gamebar_overlay_off",
        "Disable Xbox Game Bar Overlay",
        "debloat",
        "low",
        ["Debloat", "Gaming", "Performance"],
        "Disables the Game Bar overlay button, startup panel and Nexus integration.",
        "One less overlay hooking your game's render path and no accidental pop-ups.",
        [
            reg_set(GAME_BAR, "UseNexusForGameBarEnabled", 0),
            reg_set(GAME_BAR, "ShowStartupPanel", 0),
        ],
        [
            reg_set(GAME_BAR, "UseNexusForGameBarEnabled", 1),
            reg_set(GAME_BAR, "ShowStartupPanel", 1),
        ],
        detect={"type": "registry", "path": GAME_BAR, "name": "UseNexusForGameBarEnabled", "equals": 0},
    ),
]

TWEAK_BY_ID = {t["id"]: t for t in TWEAKS}


# ---------------------------------------------------------------------------
# One-click presets
# ---------------------------------------------------------------------------
SAFE_IDS = [
    "priority_separation", "game_mode", "startup_delay",
    "fso_off", "game_dvr_off", "visual_fx_performance", "transparency_off",
    "window_animations_off", "shader_cache_clean",
    "last_access_off", "ssd_trim",
    "timer_resolution", "mouse_accel_off", "usb_suspend_off",
    "mmcss_games", "scroll_inactive_off", "cursor_shadow_off",
    "dns_cloudflare", "network_throttling", "delivery_optimization",
    "qos_reserve_off",
    "telemetry_off", "background_uwp_off", "suggestions_off", "temp_clean",
    "cortana_off", "widgets_off", "bing_search_off", "gamebar_overlay_off",
]

# Beginner-safe set for the "Safe Quick Boost" banner: low/medium impact,
# low risk, no reboots, all reversible (plus a couple of harmless one-shots).
BEGINNER_IDS = [
    "game_mode", "startup_delay", "fast_startup",
    "visual_fx_performance", "transparency_off", "window_animations_off",
    "shader_cache_clean",
    "last_access_off", "disable_8dot3", "ssd_trim", "temp_clean",
    "mouse_accel_off", "usb_suspend_off", "scroll_inactive_off", "cursor_shadow_off",
    "suggestions_off", "cortana_off", "widgets_off", "bing_search_off", "gamebar_overlay_off",
    "delivery_optimization", "qos_reserve_off", "adapter_power_off", "netbios_off",
    "background_uwp_off", "hibernation_off",
]

COMPETITIVE_IDS = SAFE_IDS + [
    "ultimate_performance", "core_parking", "power_throttling_off",
    "processor_idle_off", "fast_startup",
    "hags", "windowed_game_opt",
    "standby_purge", "sysmain_off", "hibernation_off", "prefetch_off",
    "disable_8dot3",
    "gpu_msi_mode",
    "nagle_off", "netbios_off", "adapter_power_off",
    "search_index_off", "legacy_services_off",
]

PRESETS = {
    "safe": {
        "id": "safe",
        "name": "Safe Balanced",
        "subtitle": "Stability first · ~29 tweaks",
        "description": "A conservative set of well-tested tweaks that improves responsiveness without touching risky settings.",
        "ids": SAFE_IDS,
        "accent": "safe",
    },
    "competitive": {
        "id": "competitive",
        "name": "Competitive Max FPS",
        "subtitle": "Lowest latency · ~47 tweaks",
        "description": "Everything in Safe Balanced plus power-plan, CPU scheduling, GPU and network latency extras. Some tweaks require a reboot.",
        "ids": COMPETITIVE_IDS,
        "accent": "competitive",
    },
    "beginner": {
        "id": "beginner",
        "name": "Safe Quick Boost",
        "subtitle": "Beginner-safe · ~26 tweaks",
        "description": "A curated set of low-risk, reversible tweaks that make Windows feel faster without any technical knowledge.",
        "ids": BEGINNER_IDS,
        "accent": "beginner",
    },
}


def get_tweak(tid: str) -> dict | None:
    return TWEAK_BY_ID.get(tid)


def tweaks_for_category(category: str | None) -> list[dict]:
    if not category:
        return list(TWEAKS)
    return [t for t in TWEAKS if t["category"] == category]


def impact_counts() -> dict[str, int]:
    counts = {"high": 0, "medium": 0, "low": 0}
    for t in TWEAKS:
        counts[t["impact"]] += 1
    return counts


def total_benefit_estimate(ids: list[str]) -> str:
    high = sum(1 for i in ids if TWEAK_BY_ID.get(i, {}).get("impact") == "high")
    med = sum(1 for i in ids if TWEAK_BY_ID.get(i, {}).get("impact") == "medium")
    return f"{high} high + {med} medium impact changes"
