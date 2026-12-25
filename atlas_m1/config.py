"""Configuration and cache management for atlas-m1-linux."""

import json
import time
from pathlib import Path
from typing import Dict, List, Optional

CONFIG_PATH = Path.home() / ".config" / "atlas-m1" / "config.json"
CACHE_PATH = Path.home() / ".cache" / "atlas-m1" / "weather.json"
VALUE_FILE = Path.home() / ".config" / "atlas-m1" / "value.txt"

VALID_MODES = (
    "auto",
    "cycle",
    "cpu",
    "gpu",
    "cpu_load",
    "gpu_load",
    "ram",
    "power",
    "gpu_watts",
    "gpu_fan",
    "ping",
    "lan_ping",
    "net",
    "volume",
    "weather",
    "amb",
    "clock",
    "timer",
    "stopwatch",
    "pomodoro",
    "pacman",
    "dance",
    "set",
    "file",
    "off",
    "follow",
)

CYCLE_ALLOWED = (
    "cpu",
    "gpu",
    "cpu_load",
    "gpu_load",
    "ram",
    "power",
    "gpu_watts",
    "gpu_fan",
    "ping",
    "lan_ping",
    "net",
    "weather",
    "amb",
    "clock",
)

DANCE_STYLES = (
    "kitt",
    "marquee",
    "radar",
    "odometer",
    "heartbeat",
    "party",
    "snake",
    "segments",
    "wave",
    "bounce",
    "pulse",
    "cascade",
    "slot",
    "matrix",
    "countdown",
    "show",
)
ANIM_STYLES = ("snake", "roll", "sweep", "off")

DEFAULT_CONFIG: Dict = {
    "mode": "cycle",
    "cycle_items": ["cpu", "gpu"],
    "cycle_seconds": 5.0,
    "unit": "c",
    "city": "",
    "city_label": "",
    "lat": None,
    "lon": None,
    "weather_refresh_minutes": 15,
    "weather_slot": "gpu",
    "weather_icon": "gpu",
    "interval": 0.5,
    "cpu_label": "",
    "gpu_label": "edge",
    "volume_hud": True,
    "volume_hud_seconds": 3.0,
    "heat_alert_c": 85.0,
    "pacman_auto": True,
    "base_watts": 35.0,
    "cpu_tdp_watts": 65.0,
    "ping_host": "1.1.1.1",
    "lan_ping_host": "",
    "dance_style": "snake",
    "dance_interval": 0.5,
    "dance_hold": 2,
    "transition_anim": "snake",
    "custom_value": 42.0,
    "timer_end": 0.0,
    "stopwatch_start": 0.0,
    "pomodoro_start": 0.0,
    "pomodoro_focus_min": 25,
    "pomodoro_break_min": 5,
    "auto_net_threshold_mbs": 1.0,
}


def load_config() -> Dict:
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            cfg.update(data)
    except FileNotFoundError:
        pass
    except (OSError, json.JSONDecodeError):
        pass

    unit = str(cfg.get("unit", "c")).lower()
    cfg["unit"] = "f" if unit in ("f", "fahrenheit", "°f") else "c"

    mode = str(cfg.get("mode", "cycle")).lower()
    cfg["mode"] = mode if mode in VALID_MODES else "cycle"

    items = cfg.get("cycle_items")
    if not isinstance(items, list) or not items:
        cfg["cycle_items"] = ["cpu", "gpu"]
    else:
        valid = [str(x).lower() for x in items if str(x).lower() in CYCLE_ALLOWED]
        cfg["cycle_items"] = valid or ["cpu", "gpu"]

    for key, lo, default in (
        ("cycle_seconds", 1.0, 5.0),
        ("interval", 0.2, 0.5),
        ("dance_interval", 0.5, 0.55),
        ("volume_hud_seconds", 1.0, 3.0),
        ("heat_alert_c", 40.0, 85.0),
        ("base_watts", 0.0, 35.0),
        ("cpu_tdp_watts", 5.0, 65.0),
        ("auto_net_threshold_mbs", 0.1, 1.0),
    ):
        try:
            cfg[key] = max(lo, float(cfg.get(key, default)))
        except (TypeError, ValueError):
            cfg[key] = default

    try:
        cfg["weather_refresh_minutes"] = max(5, int(cfg.get("weather_refresh_minutes", 15)))
    except (TypeError, ValueError):
        cfg["weather_refresh_minutes"] = 15
    try:
        cfg["dance_hold"] = max(1, int(cfg.get("dance_hold", 2)))
    except (TypeError, ValueError):
        cfg["dance_hold"] = 2

    if cfg.get("weather_slot") not in ("cpu", "gpu"):
        cfg["weather_slot"] = "gpu"
    if cfg.get("weather_icon") not in ("none", "cpu", "gpu"):
        cfg["weather_icon"] = "gpu"
    if cfg.get("dance_style") not in DANCE_STYLES:
        cfg["dance_style"] = "snake"
    if cfg.get("transition_anim") not in ANIM_STYLES:
        cfg["transition_anim"] = "snake"

    return cfg


def save_config(cfg: Dict) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_PATH.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
        f.write("\n")
    tmp.replace(CONFIG_PATH)


def config_mtime() -> float:
    try:
        return CONFIG_PATH.stat().st_mtime
    except OSError:
        return 0.0


def load_weather_cache() -> Optional[Dict]:
    try:
        with open(CACHE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and "temp_c" in data:
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return None


def save_weather_cache(data: Dict) -> None:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE_PATH.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    tmp.replace(CACHE_PATH)


def cache_mtime() -> float:
    try:
        return CACHE_PATH.stat().st_mtime
    except OSError:
        return 0.0


def read_value_file() -> Optional[float]:
    try:
        raw = VALUE_FILE.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        return float(raw)
    except (OSError, ValueError):
        return None


def start_timer(cfg: Dict, seconds: float) -> None:
    cfg["mode"] = "timer"
    cfg["timer_end"] = time.time() + max(1.0, seconds)
    save_config(cfg)


def start_stopwatch(cfg: Dict) -> None:
    cfg["mode"] = "stopwatch"
    cfg["stopwatch_start"] = time.time()
    save_config(cfg)


def start_pomodoro(cfg: Dict, focus_min: int = 25, break_min: int = 5) -> None:
    cfg["mode"] = "pomodoro"
    cfg["pomodoro_focus_min"] = max(1, int(focus_min))
    cfg["pomodoro_break_min"] = max(1, int(break_min))
    cfg["pomodoro_start"] = time.time()
    save_config(cfg)
