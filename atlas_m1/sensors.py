"""Lightweight Linux sensor collectors for atlas-m1-linux (zero external deps)."""

import glob
import json
import os
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, Optional, Tuple

from .config import cache_mtime, load_weather_cache, save_weather_cache


def c_to_f(temp_c: float) -> float:
    return temp_c * 9.0 / 5.0 + 32.0


def _read_int(path: str) -> Optional[int]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None


def _read_str(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def _find_hwmon_dir(*drivers: str) -> Optional[str]:
    for driver in drivers:
        for hwmon_dir in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
            if _read_str(os.path.join(hwmon_dir, "name")) == driver:
                return hwmon_dir
    return None


def _find_temp_by_label(hwmon_dir: str, preferred_labels: Tuple[str, ...]) -> Optional[float]:
    temps = {}
    for input_path in sorted(glob.glob(os.path.join(hwmon_dir, "temp*_input"))):
        base = input_path[:-6]
        val = _read_int(input_path)
        if val is None or val <= -40000 or val >= 150000:
            continue
        label = _read_str(f"{base}_label")
        temps[label.lower()] = val / 1000.0
    for want in preferred_labels:
        if want.lower() in temps:
            return temps[want.lower()]
    return next(iter(temps.values())) if temps else None


def find_cpu_temp(preferred_label: str = "") -> Optional[float]:
    labels = tuple(filter(None, [preferred_label, "Tctl", "Tdie", "Package id 0", "CPU"]))
    d = _find_hwmon_dir("k10temp", "coretemp", "zenpower")
    return _find_temp_by_label(d, labels) if d else None


def find_gpu_temp(preferred_label: str = "edge") -> Optional[float]:
    labels = tuple(filter(None, [preferred_label, "edge", "junction", "temp1"]))
    d = _find_hwmon_dir("amdgpu", "nouveau")
    return _find_temp_by_label(d, labels) if d else None


def find_gpu_watts() -> Optional[float]:
    d = _find_hwmon_dir("amdgpu")
    if not d:
        return None
    for name in ("power1_average", "power1_input"):
        raw = _read_int(os.path.join(d, name))
        if raw is not None and raw >= 0:
            return raw / 1_000_000.0
    return None


def find_gpu_fan_pct() -> Optional[float]:
    d = _find_hwmon_dir("amdgpu")
    if not d:
        return None
    pwm = _read_int(os.path.join(d, "pwm1"))
    if pwm is not None and 0 <= pwm <= 255:
        return (pwm / 255.0) * 100.0
    return None


def find_gpu_load() -> Optional[float]:
    for path in sorted(glob.glob("/sys/class/drm/card*/device/gpu_busy_percent")):
        val = _read_int(path)
        if val is not None and 0 <= val <= 100:
            return float(val)
    return None


def find_ram_pct() -> Optional[float]:
    total = avail = None
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    total = int(line.split()[1])
                elif line.startswith("MemAvailable:"):
                    avail = int(line.split()[1])
                if total and avail is not None:
                    break
    except (OSError, ValueError):
        return None
    if not total or avail is None:
        return None
    return ((total - avail) / total) * 100.0


class CpuUsageTracker:
    """Computes CPU utilization % from /proc/stat deltas."""

    def __init__(self):
        self._prev: Optional[Tuple[int, int]] = None

    def read(self) -> Optional[float]:
        try:
            with open("/proc/stat", "r", encoding="utf-8") as f:
                parts = f.readline().split()[1:]
            vals = [int(x) for x in parts[:8]]
        except (OSError, ValueError):
            return None
        idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
        total = sum(vals)
        if self._prev is None:
            self._prev = (total, idle)
            return 0.0
        dt = total - self._prev[0]
        di = idle - self._prev[1]
        self._prev = (total, idle)
        if dt <= 0:
            return 0.0
        return max(0.0, min(100.0, ((dt - di) / dt) * 100.0))


class PowerEstimator:
    """Reads real CPU RAPL (if readable) + GPU PPT + motherboard base overhead."""

    def __init__(self, cpu_tracker: CpuUsageTracker):
        self._cpu_tracker = cpu_tracker
        self._rapl_prev: Optional[Tuple[int, float]] = None

    def _read_rapl_watts(self) -> Optional[float]:
        path = "/sys/class/powercap/intel-rapl:0/energy_uj"
        raw = _read_int(path)
        if raw is None:
            return None
        now = time.monotonic()
        if self._rapl_prev is None:
            self._rapl_prev = (raw, now)
            return None
        dt = now - self._rapl_prev[1]
        duj = raw - self._rapl_prev[0]
        self._rapl_prev = (raw, now)
        if dt <= 0 or duj < 0:
            return None
        return (duj / 1_000_000.0) / dt

    def read_total_watts(
        self,
        cpu_pct: Optional[float] = None,
        base_watts: float = 35.0,
        cpu_tdp_watts: float = 65.0,
    ) -> Tuple[float, bool]:
        """Return (total_watts, is_estimated)."""
        gpu_w = find_gpu_watts() or 0.0
        rapl_w = self._read_rapl_watts()
        if rapl_w is not None:
            return (base_watts + rapl_w + gpu_w, False)
        if cpu_pct is None:
            cpu_pct = self._cpu_tracker.read() or 0.0
        # Realistic idle (~12W) to TDP curve when RAPL is root-only
        cpu_idle = min(14.0, cpu_tdp_watts * 0.22)
        cpu_est = cpu_idle + (max(0.0, cpu_tdp_watts - cpu_idle) * (cpu_pct / 100.0))
        return (base_watts + cpu_est + gpu_w, True)


class NetSpeedTracker:
    """Computes total receive rate in decimal MB/s across non-virtual interfaces."""

    SKIP_PREFIXES = ("lo", "docker", "br-", "veth", "virbr", "wg", "tun", "tap")

    def __init__(self):
        self._prev: Optional[Tuple[int, float]] = None

    def _total_rx_bytes(self) -> int:
        total = 0
        try:
            with open("/proc/net/dev", "r", encoding="utf-8") as f:
                lines = f.readlines()[2:]
        except OSError:
            return 0
        for line in lines:
            if ":" not in line:
                continue
            iface, rest = line.split(":", 1)
            iface = iface.strip()
            if iface.startswith(self.SKIP_PREFIXES):
                continue
            cols = rest.split()
            if cols:
                try:
                    total += int(cols[0])
                except ValueError:
                    pass
        return total

    def read_mbs(self) -> float:
        now = time.monotonic()
        rx = self._total_rx_bytes()
        if self._prev is None:
            self._prev = (rx, now)
            return 0.0
        dt = now - self._prev[1]
        db = rx - self._prev[0]
        self._prev = (rx, now)
        if dt <= 0 or db < 0:
            return 0.0
        return (db / dt) / 1_000_000.0


def detect_lan_gateway() -> Optional[str]:
    """Find a local LAN gateway/router IP, skipping VPN interfaces."""
    try:
        res = subprocess.run(["ip", "route", "show"], capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        return None
    for line in res.stdout.splitlines():
        if "via " in line and not any(k in line for k in ("wg", "tun", "tap", "docker")):
            m = re.search(r"\bvia\s+([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+)", line)
            if m:
                return m.group(1)
    # Fallback: pick common subnet .1 from non-VPN IPv4 address
    try:
        res = subprocess.run(["ip", "-4", "addr", "show"], capture_output=True, text=True, timeout=2)
        cur_if = ""
        for line in res.stdout.splitlines():
            if line and not line[0].isspace():
                cur_if = line.split(":")[1].strip()
            elif "inet " in line and not cur_if.startswith(NetSpeedTracker.SKIP_PREFIXES):
                ip = line.split()[1].split("/")[0]
                octets = ip.split(".")
                if len(octets) == 4:
                    return f"{octets[0]}.{octets[1]}.{octets[2]}.1"
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


class PingMonitor:
    """Runs non-blocking background ICMP pings without stalling the display loop."""

    def __init__(self, refresh_seconds: float = 4.0):
        self.refresh_seconds = refresh_seconds
        self._lock = threading.Lock()
        self._results: Dict[str, Tuple[Optional[float], float]] = {}
        self._inflight: set = set()

    def get_ms(self, host: str) -> Optional[float]:
        if not host:
            return None
        now = time.monotonic()
        with self._lock:
            val, ts = self._results.get(host, (None, 0.0))
            if host not in self._inflight and (now - ts) >= self.refresh_seconds:
                self._inflight.add(host)
                threading.Thread(target=self._ping_worker, args=(host,), daemon=True).start()
            return val

    def _ping_worker(self, host: str) -> None:
        ms: Optional[float] = None
        try:
            res = subprocess.run(
                ["ping", "-c", "1", "-W", "2", host],
                capture_output=True,
                text=True,
                timeout=3,
            )
            if res.returncode == 0:
                m = re.search(r"time[=<]([0-9.]+)\s*ms", res.stdout)
                if m:
                    ms = float(m.group(1))
        except (OSError, subprocess.TimeoutExpired, ValueError):
            pass
        with self._lock:
            self._results[host] = (ms, time.monotonic())
            self._inflight.discard(host)


def read_system_volume() -> Optional[int]:
    """Read default output sink volume percentage (0..150, 0 when muted)."""
    try:
        res = subprocess.run(
            ["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"],
            capture_output=True,
            text=True,
            timeout=1.5,
        )
        if res.returncode == 0 and res.stdout.strip():
            out = res.stdout.strip()
            if "MUTED" in out.upper():
                return 0
            m = re.search(r"([0-9]+\.[0-9]+)", out)
            if m:
                return int(round(float(m.group(1)) * 100))
    except (OSError, subprocess.TimeoutExpired, ValueError):
        pass
    try:
        res = subprocess.run(
            ["pactl", "get-sink-volume", "@DEFAULT_SINK@"],
            capture_output=True,
            text=True,
            timeout=1.5,
        )
        if res.returncode == 0:
            m = re.search(r"(\d+)%", res.stdout)
            if m:
                return int(m.group(1))
    except (OSError, subprocess.TimeoutExpired, ValueError):
        pass
    return None


def read_spotify_volume() -> Optional[int]:
    """Read Spotify sink-input volume % if Spotify is currently active in PipeWire/PulseAudio."""
    try:
        res = subprocess.run(
            ["pactl", "list", "sink-inputs"],
            capture_output=True,
            text=True,
            timeout=1.5,
        )
        if res.returncode != 0:
            return None
        blocks = res.stdout.split("Sink Input #")
        for blk in blocks[1:]:
            if "spotify" in blk.lower():
                m = re.search(r"(\d+)%", blk)
                if m:
                    return int(m.group(1))
    except (OSError, subprocess.TimeoutExpired, ValueError):
        pass
    return None


class VolumeHudMonitor:
    """Detects system or Spotify volume changes and triggers a temporary HUD override."""

    def __init__(self, check_interval: float = 0.4):
        self.check_interval = check_interval
        self._last_check = 0.0
        self._sys_vol: Optional[int] = None
        self._spot_vol: Optional[int] = None
        self._hud_val: Optional[int] = None
        self._hud_source: str = "sys"
        self._hud_until = 0.0

    def poll(self, hud_seconds: float = 3.0) -> Optional[Tuple[int, str]]:
        now = time.monotonic()
        if (now - self._last_check) >= self.check_interval:
            self._last_check = now
            sv = read_system_volume()
            spv = read_spotify_volume()
            if sv is not None:
                if self._sys_vol is not None and sv != self._sys_vol:
                    self._hud_val = sv
                    self._hud_source = "sys"
                    self._hud_until = now + hud_seconds
                self._sys_vol = sv
            if spv is not None:
                if self._spot_vol is not None and spv != self._spot_vol:
                    self._hud_val = spv
                    self._hud_source = "spotify"
                    self._hud_until = now + hud_seconds
                self._spot_vol = spv
            else:
                self._spot_vol = None
        if now < self._hud_until and self._hud_val is not None:
            return (self._hud_val, self._hud_source)
        return None


class PacmanMonitor:
    """Detects active pacman/yay/paru downloads and estimates progress % or MB/s."""

    PKG_DIR = Path("/var/cache/pacman/pkg")

    def __init__(self):
        self._prev_bytes: int = 0
        self._prev_ts: float = 0.0
        self._last_pct: Optional[float] = None
        self._last_check: float = 0.0
        self._active: bool = False
        self._parts: int = 0
        self._speed_mbs: float = 0.0

    @staticmethod
    def _is_pkg_mgr_running() -> bool:
        try:
            res = subprocess.run(
                ["pgrep", "-x", "pacman"], capture_output=True, text=True, timeout=1.0
            )
            return res.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def poll(self) -> Optional[Dict]:
        now = time.monotonic()
        if (now - self._last_check) < 1.0:
            if not self._active:
                return None
            return {
                "parts": self._parts,
                "speed_mbs": self._speed_mbs,
                "pct": self._last_pct,
            }
        self._last_check = now

        running = self._is_pkg_mgr_running()
        if not running:
            self._active = False
            self._prev_bytes = 0
            self._parts = 0
            self._speed_mbs = 0.0
            self._last_pct = None
            return None

        parts = list(self.PKG_DIR.glob("*.part"))
        total_part_bytes = 0
        for p in parts:
            try:
                total_part_bytes += p.stat().st_size
            except OSError:
                pass

        if self._prev_ts > 0 and now > self._prev_ts and total_part_bytes >= self._prev_bytes:
            self._speed_mbs = ((total_part_bytes - self._prev_bytes) / (now - self._prev_ts)) / 1_000_000.0
        self._prev_bytes = total_part_bytes
        self._prev_ts = now
        self._parts = len(parts)
        self._active = bool(parts)
        # Without root/PTY access to pacman's stdout, exact total package size isn't exposed.
        # We report live download MB/s (or pseudo-progress indicator if size is unavailable).
        if not self._active:
            return None
        return {
            "parts": self._parts,
            "speed_mbs": self._speed_mbs,
            "pct": self._last_pct,
        }


def geocode_city(name: str, timeout: float = 8.0) -> Dict:
    q = urllib.parse.urlencode({"name": name, "count": 1, "format": "json"})
    url = f"https://geocoding-api.open-meteo.com/v1/search?{q}"
    req = urllib.request.Request(url, headers={"User-Agent": "atlas-m1-linux/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read(65536).decode("utf-8"))
    results = data.get("results") or []
    if not results:
        raise ValueError(f"City not found: {name}")
    r = results[0]
    parts = [r.get("name", name)]
    if r.get("admin1") and r.get("admin1") != r.get("name"):
        parts.append(r["admin1"])
    if r.get("country"):
        parts.append(r["country"])
    return {
        "name": r.get("name", name),
        "label": ", ".join(parts),
        "lat": float(r["latitude"]),
        "lon": float(r["longitude"]),
    }


def fetch_weather_c(lat: float, lon: float, label: str = "", timeout: float = 8.0) -> Dict:
    q = urllib.parse.urlencode(
        {
            "latitude": f"{lat:.4f}",
            "longitude": f"{lon:.4f}",
            "current": "temperature_2m",
            "temperature_unit": "celsius",
        }
    )
    url = f"https://api.open-meteo.com/v1/forecast?{q}"
    req = urllib.request.Request(url, headers={"User-Agent": "atlas-m1-linux/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read(65536).decode("utf-8"))
    cur = data.get("current") or {}
    temp_c = float(cur["temperature_2m"])
    payload = {
        "label": label,
        "lat": lat,
        "lon": lon,
        "temp_c": temp_c,
        "fetched_at": time.time(),
    }
    save_weather_cache(payload)
    return payload


class WeatherUpdater:
    """Fetches Open-Meteo weather asynchronously with local disk caching."""

    def __init__(self):
        self._lock = threading.Lock()
        self._cache: Optional[Dict] = load_weather_cache()
        self._cache_mtime: float = cache_mtime()
        self._fetching = False
        self._last_attempt: float = 0.0

    def get_temp_c(self, cfg: Dict) -> Optional[float]:
        lat, lon = cfg.get("lat"), cfg.get("lon")
        if lat is None or lon is None:
            return None

        mt = cache_mtime()
        if mt != self._cache_mtime:
            fresh = load_weather_cache()
            if fresh is not None:
                with self._lock:
                    self._cache = fresh
                self._cache_mtime = mt

        with self._lock:
            cache = self._cache
            fetching = self._fetching

        matches = (
            cache is not None
            and abs(float(cache.get("lat", 999)) - float(lat)) < 0.01
            and abs(float(cache.get("lon", 999)) - float(lon)) < 0.01
        )
        age = (time.time() - float(cache.get("fetched_at", 0))) if matches else 1e9
        max_age = float(cfg.get("weather_refresh_minutes", 15)) * 60.0

        now = time.monotonic()
        if (not matches or age > max_age) and not fetching and (now - self._last_attempt > 60.0):
            self._last_attempt = now
            self._start_fetch(float(lat), float(lon), cfg.get("city_label") or cfg.get("city", ""))

        return float(cache["temp_c"]) if matches else None

    def _start_fetch(self, lat: float, lon: float, label: str) -> None:
        with self._lock:
            self._fetching = True

        def _worker():
            try:
                data = fetch_weather_c(lat, lon, label=label)
                with self._lock:
                    self._cache = data
                self._cache_mtime = cache_mtime()
                print(f"Weather updated: {label} = {data['temp_c']:.1f} C", flush=True)
            except Exception as exc:
                print(f"Weather fetch failed: {exc}", flush=True)
            finally:
                with self._lock:
                    self._fetching = False

        threading.Thread(target=_worker, daemon=True).start()
