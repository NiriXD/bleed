"""Launch options generator: hardware-aware flags for popular games.

Pure logic (no Qt) so the desktop app and the website share the same rules.
"""
from __future__ import annotations

import os

# (game_id, display name)
GAMES = [
    ("cs2", "CS2"),
    ("valorant", "Valorant"),
    ("fortnite", "Fortnite"),
    ("apex", "Apex Legends"),
    ("gtav", "GTA V"),
]

_HIGH_IMPACT = {
    "discord", "edge", "onedrive", "adobe", "icue", "rgb", "razer", "gigabyte",
    "nvidia overlay", "steam webhelper", "epic", "dropbox", "spotify", "overwolf",
}

# {game_id: [(flag, explanation, only_heapsize?)]}
_RULES: dict[str, list[tuple[str, str]]] = {
    "cs2": [
        ("-threads {threads}", "Uses {threads} CPU threads so the game spreads its work across your cores."),
        ("-high", "Sets high process priority — less background contention for frame time."),
        ("+cl_forcepreload 1", "Preloads game assets at map start to cut mid-game stutter."),
        ("+fps_max 400", "Raises the FPS cap so the game never artificially limits your monitor."),
    ],
    "valorant": [
        ("-threads {threads}", "Optional: binds the game to {threads} CPU threads (Valorant manages its own threads)."),
        ("-high", "Requests high priority for the process (game may ignore; harmless)."),
        ("-fullscreen", "Forces exclusive fullscreen for the lowest input latency path."),
        ("-novid", "Skips the intro splash so you reach the menu faster."),
    ],
    "fortnite": [
        ("-USEALLAVAILABLECORES", "Tells the engine every CPU core is available, preventing a thread count cap."),
        ("-threads {threads}", "Uses {threads} CPU threads for physics and rendering tasks."),
        ("-high", "Raises process priority above background apps."),
        ("-window-mode=borderless", "Borderless mode for instant alt-tabbing with low latency."),
    ],
    "apex": [
        ("+fps_max 0", "Removes the FPS cap so the engine runs uncapped."),
        ("-high", "High process priority for smoother frame delivery."),
        ("-threads {threads}", "Uses {threads} CPU threads for simulation and rendering."),
        ("-dev", "Dev mode: disables intro videos for a faster launch."),
    ],
    "gtav": [
        ("-high", "High process priority for the game process."),
        ("-cpuLoadRebalance", "Balances work across CPU cores to reduce per-core bottlenecks."),
        ("-threads {threads}", "Uses {threads} CPU threads for game logic."),
        ("-ignoreDifferentVideoCard", "Prevents 'different video card' warnings after driver updates."),
    ],
}

# Heapsize flag used by older/32-bit engines; shown when RAM is 8GB.
_HEAPSIZE = ("-heapsize {mb}", "Reserves {mb} MB of memory for the engine, reducing allocation hitches.")


def detect_specs() -> tuple[int, int]:
    """(thread count, RAM in GB) from the live system."""
    try:
        import psutil

        threads = max(2, os.cpu_count() or 4)
        ram = int(psutil.virtual_memory().total / (1024**3))
    except Exception:
        threads = max(2, os.cpu_count() or 4)
        ram = 8
    return threads, ram


def launch_options(game_id: str, threads: int, ram_gb: int) -> dict:
    """Generate flags + explanations for a game and hardware set."""
    rules = list(_RULES.get(game_id, _RULES["cs2"]))
    flags: list[str] = []
    explains: list[dict] = []
    threads = max(2, int(threads))

    for flag, explanation in rules:
        text = flag.format(threads=threads)
        flags.append(text)
        explains.append(
            {"flag": text, "text": explanation.format(threads=threads)}
        )

    if game_id in ("cs2", "gtav", "apex"):
        mb = min(8192, max(2048, int(ram_gb) * 1024 // 2))
        heapsize = _HEAPSIZE[0].format(mb=mb)
        flags.append(heapsize)
        explains.append({"flag": heapsize, "text": _HEAPSIZE[1].format(mb=mb)})

    return {
        "game": game_id,
        "threads": threads,
        "ram_gb": int(ram_gb),
        "flags": " ".join(flags),
        "explanations": explains,
    }
