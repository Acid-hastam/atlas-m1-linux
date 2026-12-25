"""Colorful CLI controller for the GAMDIAS ATLAS M1 case digital display."""

import os
import subprocess
import sys
import time

from .config import (
    ANIM_STYLES,
    CONFIG_PATH,
    CYCLE_ALLOWED,
    DANCE_STYLES,
    VALID_MODES,
    load_config,
    load_weather_cache,
    save_config,
    start_pomodoro,
    start_stopwatch,
    start_timer,
)
from .device import find_hidraw
from .sensors import (
    CpuUsageTracker,
    NetSpeedTracker,
    PowerEstimator,
    c_to_f,
    detect_lan_gateway,
    fetch_weather_c,
    find_cpu_temp,
    find_gpu_fan_pct,
    find_gpu_load,
    find_gpu_temp,
    find_gpu_watts,
    find_ram_pct,
    geocode_city,
    read_spotify_volume,
    read_system_volume,
)

SERVICE = "atlas-m1-temp.service"
USE_COLOR = sys.stdout.isatty() or bool(os.environ.get("FORCE_COLOR"))


def _c(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if USE_COLOR else text


def bold(t: str) -> str: return _c("1", t)
def dim(t: str) -> str: return _c("2", t)
def cyan(t: str) -> str: return _c("36", t)
def green(t: str) -> str: return _c("32", t)
def yellow(t: str) -> str: return _c("33", t)
def red(t: str) -> str: return _c("31", t)
def magenta(t: str) -> str: return _c("35", t)
def blue(t: str) -> str: return _c("34", t)


def _bar(pct: float, width: int = 12) -> str:
    pct = max(0.0, min(100.0, pct))
    filled = int(round((pct / 100.0) * width))
    color = "32" if pct < 60 else ("33" if pct < 80 else "31")
    return _c(color, "█" * filled) + dim("░" * (width - filled))


def _service_state() -> str:
    res = subprocess.run(["systemctl", "--user", "is-active", SERVICE], capture_output=True, text=True)
    return res.stdout.strip() or "unknown"


def _fmt_temp(temp_c, unit: str) -> str:
    if temp_c is None:
        return dim("n/a")
    color = "32" if temp_c < 55 else ("33" if temp_c < 75 else "31")
    if unit == "f":
        return f"{_c(color, f'{c_to_f(temp_c):.1f}°F')} {dim(f'({temp_c:.1f}°C)')}"
    return f"{_c(color, f'{temp_c:.1f}°C')} {dim(f'({c_to_f(temp_c):.1f}°F)')}"


def _parse_duration(raw: str) -> float:
    raw = raw.strip().lower()
    if raw.endswith("h"):
        return float(raw[:-1]) * 3600
    if raw.endswith("m"):
        return float(raw[:-1]) * 60
    if raw.endswith("s"):
        return float(raw[:-1])
    return float(raw)


def _banner() -> None:
    print(cyan("╭──────────────────────────────────────────────────╮"))
    print(
        cyan("│")
        + "  "
        + bold(magenta("GAMDIAS ATLAS M1"))
        + "  "
        + dim("• Linux Display Controller")
        + "    "
        + cyan("│")
    )
    print(cyan("╰──────────────────────────────────────────────────╯"))


def cmd_status() -> int:
    cfg = load_config()
    u = cfg["unit"]
    state = _service_state()
    state_s = green("● active") if state == "active" else red(f"○ {state}")
    dev = find_hidraw()
    dev_s = green(dev) if dev else red("not connected")

    cpu_tracker = CpuUsageTracker()
    cpu_pct = cpu_tracker.read()
    time.sleep(0.08)
    cpu_pct = cpu_tracker.read() or 0.0
    cpu_c = find_cpu_temp(cfg.get("cpu_label", ""))
    gpu_c = find_gpu_temp(cfg.get("gpu_label", "edge"))
    gpu_pct = find_gpu_load()
    gpu_w = find_gpu_watts()
    gpu_fan = find_gpu_fan_pct()
    ram_pct = find_ram_pct()
    power_est = PowerEstimator(cpu_tracker)
    tot_w, is_est = power_est.read_total_watts(
        cpu_pct=cpu_pct, base_watts=cfg["base_watts"], cpu_tdp_watts=cfg["cpu_tdp_watts"]
    )
    sys_vol = read_system_volume()
    spot_vol = read_spotify_volume()
    lan_gw = cfg.get("lan_ping_host") or detect_lan_gateway() or "n/a"

    mode_s = yellow(bold(cfg["mode"]))
    if cfg["mode"] == "cycle":
        mode_s += dim(f" ({', '.join(cfg['cycle_items'])}) every {cfg['cycle_seconds']:g}s")
    elif cfg["mode"] == "dance":
        mode_s += dim(f" ({cfg['dance_style']})")

    _banner()
    print(f"  {bold('Service'):13s} {state_s}  {dim(f'({SERVICE})')}")
    print(f"  {bold('Device'):13s} {dev_s}")
    print(f"  {bold('Mode'):13s} {mode_s}")
    print(f"  {bold('Unit'):13s} {cyan('Fahrenheit (°F)' if u == 'f' else 'Celsius (°C)')}   {bold('Anim:')} {magenta(cfg['transition_anim'])}")
    print(f"  {bold('Volume HUD'):13s} {green('on') if cfg['volume_hud'] else dim('off')}  {dim(f'(sys={sys_vol}%, spotify={spot_vol}%)')}")
    print()
    print(f"  {bold(blue('THERMALS & LOAD'))}")
    print(f"    CPU temp    {_fmt_temp(cpu_c, u)}   {_bar(cpu_pct)} {cpu_pct:4.0f}%")
    if gpu_c is not None:
        gp_s = f"{_bar(gpu_pct)} {gpu_pct:4.0f}%" if gpu_pct is not None else dim("n/a")
        print(f"    GPU ({cfg['gpu_label']:4s})  {_fmt_temp(gpu_c, u)}   {gp_s}")
    if ram_pct is not None:
        print(f"    RAM usage   {_bar(ram_pct)} {ram_pct:4.1f}%")
    if gpu_fan is not None:
        print(f"    GPU fan     {_bar(gpu_fan)} {gpu_fan:4.0f}%")
    print()
    print(f"  {bold(yellow('POWER & NETWORK'))}")
    w_tag = dim(" (est)") if is_est else ""
    gw_s = f"{gpu_w:.1f} W" if gpu_w is not None else "n/a"
    base_w = cfg["base_watts"]
    print(f"    Total draw  {bold(yellow(f'{tot_w:.0f} W'))}{w_tag}   {dim(f'(GPU: {gw_s}, base: {base_w:g}W)')}")
    print(f"    Ping hosts  WAN: {cyan(cfg['ping_host'])}   LAN: {cyan(lan_gw)}")
    print()
    if cfg.get("city"):
        cache = load_weather_cache()
        label = cfg.get("city_label") or cfg["city"]
        if cache and abs(float(cache.get("lat", 999)) - float(cfg.get("lat") or 0)) < 0.01:
            age_m = int((time.time() - float(cache.get("fetched_at", 0))) / 60)
            w_s = f"{_fmt_temp(cache['temp_c'], u)} {dim(f'({age_m}m ago)')}"
        else:
            w_s = dim("pending fetch")
        print(f"  {bold(green('WEATHER'))}     {label} — {w_s}")
    else:
        print(f"  {bold(green('WEATHER'))}     {dim('not configured  (atlas-m1 city <name> --show)')}")
    print(f"  {dim(f'Config: {CONFIG_PATH}')}")
    return 0


def cmd_mode(args) -> int:
    if not args:
        print(f"{red('Usage:')} atlas-m1 mode <{'|'.join(VALID_MODES)}>")
        return 1
    cfg = load_config()
    mode = args[0].lower()
    if mode not in VALID_MODES:
        print(red(f"Invalid mode '{mode}'.") + f" Available: {', '.join(VALID_MODES)}")
        return 1
    if mode == "weather" and (cfg.get("lat") is None or cfg.get("lon") is None):
        print(red("Set a city first:") + " atlas-m1 city <name> --show")
        return 1
    cfg["mode"] = mode
    if mode == "cycle" and len(args) > 1:
        items = [x.lower() for x in args[1:]]
        bad = [x for x in items if x not in CYCLE_ALLOWED]
        if bad:
            print(red(f"Invalid cycle items: {', '.join(bad)}") + f"\nAllowed: {', '.join(CYCLE_ALLOWED)}")
            return 1
        cfg["cycle_items"] = items
    save_config(cfg)
    extra = f" ({', '.join(cfg['cycle_items'])})" if mode == "cycle" else ""
    print(green("✓") + f" Mode set to {bold(yellow(mode))}{dim(extra)}")
    return 0


def cmd_unit(args) -> int:
    if not args:
        print(f"{red('Usage:')} atlas-m1 unit <c|f>")
        return 1
    raw = args[0].lower()
    if raw in ("c", "celsius", "°c"):
        unit = "c"
    elif raw in ("f", "fahrenheit", "°f"):
        unit = "f"
    else:
        print(red(f"Invalid unit '{args[0]}'. Use 'c' or 'f'."))
        return 1
    cfg = load_config()
    cfg["unit"] = unit
    save_config(cfg)
    print(green("✓") + f" Unit set to {bold(cyan('Fahrenheit (°F)' if unit == 'f' else 'Celsius (°C)'))}")
    return 0


def cmd_city(args) -> int:
    if not args:
        print(f"{red('Usage:')} atlas-m1 city <name> [--show|--cycle]")
        return 1
    show_now = "--show" in args
    add_cycle = "--cycle" in args
    name = " ".join(a for a in args if a not in ("--show", "--cycle")).strip()
    if not name:
        print(red("Please provide a city name."))
        return 1
    print(dim(f"Looking up '{name}'..."))
    geo = geocode_city(name)
    w = fetch_weather_c(geo["lat"], geo["lon"], label=geo["label"])
    cfg = load_config()
    cfg["city"] = geo["name"]
    cfg["city_label"] = geo["label"]
    cfg["lat"] = geo["lat"]
    cfg["lon"] = geo["lon"]
    if show_now:
        cfg["mode"] = "weather"
    elif add_cycle and "weather" not in cfg["cycle_items"]:
        cfg["cycle_items"].append("weather")
        cfg["mode"] = "cycle"
    save_config(cfg)
    lat_s, lon_s = geo["lat"], geo["lon"]
    print(green("✓") + f" City saved: {bold(geo['label'])} {dim(f'({lat_s:.2f}, {lon_s:.2f})')}")
    print(f"  Current weather: {_fmt_temp(w['temp_c'], cfg['unit'])}")
    return 0


def cmd_dance(args) -> int:
    cfg = load_config()
    if args:
        style = args[0].lower()
        if style not in DANCE_STYLES:
            print(red(f"Unknown dance style '{style}'.") + f" Choose: {', '.join(DANCE_STYLES)}")
            return 1
        cfg["dance_style"] = style
    cfg["mode"] = "dance"
    save_config(cfg)
    print(green("✓") + f" Party dance started: {bold(magenta(cfg['dance_style']))}")
    return 0


def cmd_anim(args) -> int:
    if not args or args[0].lower() not in ANIM_STYLES:
        print(f"{red('Usage:')} atlas-m1 anim <{'|'.join(ANIM_STYLES)}>")
        return 1
    cfg = load_config()
    cfg["transition_anim"] = args[0].lower()
    save_config(cfg)
    print(green("✓") + f" Transition animation set to {bold(magenta(cfg['transition_anim']))}")
    return 0


def cmd_set(args) -> int:
    if not args:
        print(f"{red('Usage:')} atlas-m1 set <number>")
        return 1
    try:
        val = float(args[0])
    except ValueError:
        print(red(f"Invalid number '{args[0]}'. Example: atlas-m1 set 42.5"))
        return 1
    cfg = load_config()
    cfg["custom_value"] = val
    cfg["mode"] = "set"
    save_config(cfg)
    print(green("✓") + f" Displaying custom value: {bold(yellow(f'{val:g}'))}")
    return 0


def cmd_volume_hud(args) -> int:
    if not args or args[0].lower() not in ("on", "off"):
        print(f"{red('Usage:')} atlas-m1 volume-hud <on|off> [seconds]")
        return 1
    cfg = load_config()
    cfg["volume_hud"] = args[0].lower() == "on"
    if len(args) > 1:
        try:
            cfg["volume_hud_seconds"] = max(1.0, float(args[1]))
        except ValueError:
            print(red(f"Invalid seconds '{args[1]}'. Example: atlas-m1 volume-hud on 3"))
            return 1
    save_config(cfg)
    print(green("✓") + f" Volume HUD: {bold(green('on') if cfg['volume_hud'] else dim('off'))}")
    return 0


def cmd_power_config(args) -> int:
    cfg = load_config()
    try:
        if len(args) >= 1:
            cfg["base_watts"] = max(0.0, float(args[0]))
        if len(args) >= 2:
            cfg["cpu_tdp_watts"] = max(5.0, float(args[1]))
    except ValueError:
        print(red("Invalid wattage value. Example: atlas-m1 power 35 65"))
        return 1
    cfg["mode"] = "power"
    save_config(cfg)
    print(green("✓") + f" Power mode active (base={cfg['base_watts']:g}W, cpu_tdp={cfg['cpu_tdp_watts']:g}W)")
    return 0


def cmd_ping(args) -> int:
    cfg = load_config()
    if args and args[0].lower() == "lan":
        if len(args) > 1:
            cfg["lan_ping_host"] = args[1]
        cfg["mode"] = "lan_ping"
        save_config(cfg)
        host = cfg.get("lan_ping_host") or detect_lan_gateway() or "auto"
        print(green("✓") + f" LAN ping mode active (target: {cyan(host)})")
        return 0
    if args:
        cfg["ping_host"] = args[0]
    cfg["mode"] = "ping"
    save_config(cfg)
    print(green("✓") + f" Ping mode active (target: {cyan(cfg['ping_host'])})")
    return 0


def cmd_help() -> None:
    _banner()
    sections = [
        ("DISPLAY & MODES", [
            ("atlas-m1 status", "Live dashboard with bars & sensors"),
            ("atlas-m1 auto", "Smart priority (vol HUD, heat, pacman, net, cycle)"),
            ("atlas-m1 mode <name>", f"Pin mode ({', '.join(VALID_MODES[:10])}...)"),
            ("atlas-m1 mode cycle <items...>", "Rotate (e.g. cpu gpu power weather)"),
            ("atlas-m1 cycle <seconds>", "Rotation interval (default 5s)"),
            ("atlas-m1 unit <c|f>", "Switch Celsius (°C) / Fahrenheit (°F)"),
            ("atlas-m1 set <number>", "Display any custom number (0-999)"),
        ]),
        ("WEATHER & SYSTEM", [
            ("atlas-m1 city <name> [--show|--cycle]", "Set outdoor weather city (Open-Meteo)"),
            ("atlas-m1 weather", "Refresh and show current city weather"),
            ("atlas-m1 weather-icon <gpu|cpu|none>", "Show °C/°F icon or hide all labels"),
            ("atlas-m1 power [base_w] [cpu_tdp_w]", "Show estimated total system watts"),
            ("atlas-m1 ping [host | lan [ip]]", "Show live WAN or LAN ping (ms)"),
            ("atlas-m1 volume-hud <on|off> [sec]", "System & Spotify volume popup HUD"),
            ("atlas-m1 gpu-sensor <edge|junction|mem>", "Select GPU thermal sensor"),
        ]),
        ("FUN & TIMERS", [
            ("atlas-m1 dance [style]", f"Styles: {', '.join(DANCE_STYLES)}"),
            ("atlas-m1 anim <style>", f"Entry anim: {', '.join(ANIM_STYLES)}"),
            ("atlas-m1 timer <dur>", "Countdown (e.g. 90s, 10m, 1h)"),
            ("atlas-m1 stopwatch", "Elapsed seconds counter"),
            ("atlas-m1 pomodoro [focus] [break]", "Focus timer (default 25/5 min)"),
            ("atlas-m1 start|stop|restart|logs", "Manage systemd user service"),
        ]),
    ]
    for title, rows in sections:
        print(f"\n  {bold(cyan(title))}")
        for cmd, desc in rows:
            print(f"    {green(f'{cmd:38s}')} {dim(desc)}")
    print()


def main() -> int:
    args = sys.argv[1:]
    if not args or args[0] == "status":
        rc = cmd_status()
        if not args:
            print(f"\n  {dim('Run')} {green('atlas-m1 help')} {dim('for all commands.')}")
        return rc

    cmd, rest = args[0].lower(), args[1:]
    if cmd in ("help", "-h", "--help"):
        cmd_help(); return 0
    if cmd == "auto":
        return cmd_mode(["auto"])
    if cmd == "mode":
        return cmd_mode(rest)
    if cmd == "unit":
        return cmd_unit(rest)
    if cmd == "city":
        return cmd_city(rest)
    if cmd == "weather":
        cfg = load_config()
        if cfg.get("lat") is None:
            print(red("No city configured:") + " atlas-m1 city <name> --show")
            return 1
        w = fetch_weather_c(float(cfg["lat"]), float(cfg["lon"]), cfg.get("city_label") or cfg["city"])
        print(f"{bold(w['label'])}: {_fmt_temp(w['temp_c'], cfg['unit'])}")
        return 0
    if cmd == "weather-icon":
        if not rest or rest[0].lower() not in ("none", "cpu", "gpu"):
            print(f"{red('Usage:')} atlas-m1 weather-icon <none|cpu|gpu>"); return 1
        cfg = load_config(); cfg["weather_icon"] = rest[0].lower()
        if rest[0].lower() in ("cpu", "gpu"): cfg["weather_slot"] = rest[0].lower()
        save_config(cfg)
        print(green("✓") + f" Weather icon set to {bold(rest[0].lower())}"); return 0
    if cmd == "dance":
        return cmd_dance(rest)
    if cmd == "anim":
        return cmd_anim(rest)
    if cmd == "set":
        return cmd_set(rest)
    if cmd == "cycle":
        if not rest:
            print(f"{red('Usage:')} atlas-m1 cycle <seconds>"); return 1
        try:
            cs = max(1.0, float(rest[0]))
        except ValueError:
            print(red(f"Invalid seconds '{rest[0]}'. Example: atlas-m1 cycle 5")); return 1
        cfg = load_config(); cfg["cycle_seconds"] = cs; save_config(cfg)
        print(green("✓") + f" Cycle interval set to {bold(f'{cs:g}s')}"); return 0
    if cmd == "gpu-sensor":
        if not rest or rest[0].lower() not in ("edge", "junction", "mem"):
            print(f"{red('Usage:')} atlas-m1 gpu-sensor <edge|junction|mem>"); return 1
        cfg = load_config(); cfg["gpu_label"] = rest[0].lower(); save_config(cfg)
        print(green("✓") + f" GPU sensor set to {bold(cfg['gpu_label'])}"); return 0
    if cmd == "volume-hud":
        return cmd_volume_hud(rest)
    if cmd == "power":
        return cmd_power_config(rest)
    if cmd == "ping":
        return cmd_ping(rest)
    if cmd == "timer":
        if not rest:
            print(f"{red('Usage:')} atlas-m1 timer <90s|10m|1h>"); return 1
        try:
            secs = _parse_duration(rest[0])
        except ValueError:
            print(red(f"Invalid duration '{rest[0]}'. Example: 90s, 10m, 1h")); return 1
        start_timer(load_config(), secs)
        print(green("✓") + f" Timer started: {bold(f'{secs:g}s')}"); return 0
    if cmd == "stopwatch":
        start_stopwatch(load_config())
        print(green("✓") + " Stopwatch started"); return 0
    if cmd == "pomodoro":
        try:
            f_m = int(rest[0]) if len(rest) >= 1 else 25
            b_m = int(rest[1]) if len(rest) >= 2 else 5
        except ValueError:
            print(red("Invalid minutes. Example: atlas-m1 pomodoro 25 5")); return 1
        start_pomodoro(load_config(), f_m, b_m)
        print(green("✓") + f" Pomodoro started: {bold(f'{f_m}m focus / {b_m}m break')}"); return 0
    if cmd == "clock":
        return cmd_mode(["clock"])
    if cmd == "net":
        return cmd_mode(["net"])
    if cmd in ("start", "stop", "restart"):
        return subprocess.call(["systemctl", "--user", cmd, SERVICE])
    if cmd == "logs":
        return subprocess.call(["journalctl", "--user", "-u", SERVICE, "-n", "30", "--no-pager"])

    print(red(f"Unknown command: {cmd}"))
    cmd_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
