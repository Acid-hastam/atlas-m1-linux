"""Background daemon for the GAMDIAS ATLAS M1 case digital display."""

import argparse
import signal
import time
from typing import Dict, Optional, Tuple

from .animations import dance_frame_full, transition_frames
from .config import config_mtime, load_config, read_value_file
from .device import AtlasDevice, build_digits_frame, build_frame, describe_reply, parse_reply
from .sensors import (
    CpuUsageTracker,
    NetSpeedTracker,
    PacmanMonitor,
    PingMonitor,
    PowerEstimator,
    VolumeHudMonitor,
    WeatherUpdater,
    c_to_f,
    detect_lan_gateway,
    find_cpu_temp,
    find_gpu_fan_pct,
    find_gpu_load,
    find_gpu_temp,
    find_gpu_watts,
    find_ram_pct,
)

RUNNING = True
SLOW_ITEMS = {"weather", "set", "file", "clock"}


def _handle_stop(_signum, _frame):
    global RUNNING
    RUNNING = False


def _format_mmss(seconds: float) -> float:
    s = max(0, int(round(seconds)))
    if s >= 600:
        return float((s + 59) // 60)
    return float((s // 60) * 100 + (s % 60))


class AtlasDaemon:
    def __init__(self, device_path: Optional[str] = None, debug: bool = False):
        self.dev = AtlasDevice(explicit_path=device_path)
        self.debug = debug
        self.cpu_tracker = CpuUsageTracker()
        self.power = PowerEstimator(self.cpu_tracker)
        self.net = NetSpeedTracker()
        self.ping = PingMonitor(refresh_seconds=4.0)
        self.volume = VolumeHudMonitor(check_interval=0.35)
        self.pacman = PacmanMonitor()
        self.weather = WeatherUpdater()
        self.lan_gw: Optional[str] = detect_lan_gateway()
        self._lan_gw_ts = time.monotonic()

        self.start_t = time.monotonic()
        self.dance_tick = 0
        self.dance_step = 0
        self.last_detected_mode = 1
        self.last_logged_tag: Optional[str] = None
        self.last_slow_key: Optional[Tuple[str, str]] = None
        self._pending_anim = []
        self._anim_mode_byte = 1
        self._anim_show_unit = False
        self._anim_fahrenheit = False

    def _get_lan_host(self, cfg: Dict) -> str:
        custom = (cfg.get("lan_ping_host") or "").strip()
        if custom:
            return custom
        if time.monotonic() - self._lan_gw_ts > 60.0 or not self.lan_gw:
            self.lan_gw = detect_lan_gateway()
            self._lan_gw_ts = time.monotonic()
        return self.lan_gw or cfg.get("ping_host", "1.1.1.1")

    def _resolve_active_item(self, cfg: Dict, elapsed: float) -> Tuple[str, Optional[float], Optional[str]]:
        """Return (item_name, hud_value_override, tag_extra)."""
        # 1. Volume HUD override (skip during off and dance so animations stay clean)
        if cfg["mode"] not in ("off", "dance") and cfg.get("volume_hud", True):
            vol_ev = self.volume.poll(hud_seconds=cfg.get("volume_hud_seconds", 3.0))
            if vol_ev is not None:
                return "volume", float(vol_ev[0]), vol_ev[1]

        mode = cfg["mode"]
        if mode == "auto":
            cpu_c = find_cpu_temp(cfg.get("cpu_label", "")) or 0.0
            gpu_c = find_gpu_temp(cfg.get("gpu_label", "edge")) or 0.0
            alert_c = cfg.get("heat_alert_c", 85.0)
            if cpu_c >= alert_c or gpu_c >= alert_c:
                # Blink between actual hot temp and 999
                hot = max(cpu_c, gpu_c)
                if int(elapsed * 2) % 2 == 0:
                    return ("cpu" if cpu_c >= gpu_c else "gpu"), None, "HEAT"
                return "heat_alert", 999.0, "HEAT"
            if cfg.get("pacman_auto", True):
                pm = self.pacman.poll()
                if pm is not None:
                    return "pacman", pm["speed_mbs"], f"{pm['parts']}pkg"
            rx_mbs = self.net.read_mbs()
            if rx_mbs >= cfg.get("auto_net_threshold_mbs", 1.0):
                return "net", rx_mbs, "auto"
            items = cfg["cycle_items"]
            idx = int(elapsed // cfg["cycle_seconds"]) % len(items)
            return items[idx], None, "auto"

        if mode == "cycle":
            items = cfg["cycle_items"]
            idx = int(elapsed // cfg["cycle_seconds"]) % len(items)
            return items[idx], None, None

        if mode == "follow":
            return {2: "gpu", 3: "amb", 0: "off"}.get(self.last_detected_mode, "cpu"), None, None

        return mode, None, None

    def _compute_frame_spec(
        self,
        item: str,
        override_val: Optional[float],
        cfg: Dict,
        elapsed: float,
    ) -> Tuple[Optional[float], int, bool, bool, bool, Optional[Tuple[int, int, int, int]]]:
        """Return (value, mode_byte, decimal, fahrenheit, show_unit, raw_digits_or_none)."""
        use_f = cfg["unit"] == "f"
        w_slot = 1 if cfg.get("weather_slot") == "cpu" else 2

        if item == "off":
            return 0.0, 0, False, use_f, False, None

        if item == "amb":
            return 0.0, 3, False, use_f, True, None

        if item == "heat_alert":
            return 999.0, 1, False, False, True, None

        if item == "dance":
            hold = max(1, int(cfg.get("dance_hold", 2)))
            step = self.dance_tick // hold
            self.dance_tick += 1
            self.dance_step = step
            d0, d1, d2, dot, m_byte, use_f_dance = dance_frame_full(
                cfg.get("dance_style", "snake"), step
            )
            return None, m_byte, True, use_f_dance, True, (d0, d1, d2, dot)

        if item == "cpu":
            t = find_cpu_temp(cfg.get("cpu_label", ""))
            v = (c_to_f(t) if use_f else t) if t is not None else None
            return v, 1, True, use_f, True, None

        if item == "gpu":
            t = find_gpu_temp(cfg.get("gpu_label", "edge"))
            v = (c_to_f(t) if use_f else t) if t is not None else None
            return v, 2, True, use_f, True, None

        if item == "cpu_load":
            return self.cpu_tracker.read(), 1, True, False, True, None

        if item == "gpu_load":
            return find_gpu_load(), 2, True, False, True, None

        if item == "ram":
            return find_ram_pct(), 1, True, False, True, None

        if item == "power":
            cpu_pct = self.cpu_tracker.read() or 0.0
            total_w, _ = self.power.read_total_watts(
                cpu_pct=cpu_pct,
                base_watts=cfg.get("base_watts", 35.0),
                cpu_tdp_watts=cfg.get("cpu_tdp_watts", 65.0),
            )
            return total_w, 1, True, False, True, None

        if item == "gpu_watts":
            return find_gpu_watts(), 2, True, False, True, None

        if item == "gpu_fan":
            return find_gpu_fan_pct(), 2, True, False, True, None

        if item == "ping":
            return self.ping.get_ms(cfg.get("ping_host", "1.1.1.1")), 2, True, False, True, None

        if item == "lan_ping":
            return self.ping.get_ms(self._get_lan_host(cfg)), 1, True, False, True, None

        if item == "net":
            v = override_val if override_val is not None else self.net.read_mbs()
            return v, 2, True, False, True, None

        if item == "pacman":
            if override_val is not None:
                return override_val, 2, True, False, True, None
            pm = self.pacman.poll()
            return (pm["speed_mbs"] if pm else 0.0), 2, True, False, True, None

        if item == "volume":
            return override_val, 1, True, False, True, None

        if item == "weather":
            t = self.weather.get_temp_c(cfg)
            v = (c_to_f(t) if use_f else t) if t is not None else None
            return v, w_slot, True, use_f, True, None

        if item == "set":
            return float(cfg.get("custom_value", 42.0)), 1, True, False, True, None

        if item == "file":
            return read_value_file(), 1, True, False, True, None

        if item == "clock":
            now_t = time.localtime()
            # Alternate HH (prefixed 1HH) and MM (prefixed 2MM) every 3s
            if int(elapsed) % 6 < 3:
                return float(100 + now_t.tm_hour), 1, True, False, True, None
            return float(200 + now_t.tm_min), 1, True, False, True, None

        if item == "timer":
            rem = max(0.0, float(cfg.get("timer_end", 0.0)) - time.time())
            return _format_mmss(rem), 1, True, False, True, None

        if item == "stopwatch":
            st = float(cfg.get("stopwatch_start", 0.0))
            secs = max(0.0, time.time() - st) if st > 0 else 0.0
            return float(int(secs) % 1000), 1, True, False, True, None

        if item == "pomodoro":
            st = float(cfg.get("pomodoro_start", 0.0)) or time.time()
            focus_s = cfg.get("pomodoro_focus_min", 25) * 60
            break_s = cfg.get("pomodoro_break_min", 5) * 60
            cyc = max(1, focus_s + break_s)
            pos = (time.time() - st) % cyc
            if pos < focus_s:
                return _format_mmss(focus_s - pos), 1, True, False, True, None
            return _format_mmss(cyc - pos), 2, True, False, True, None

        return 0.0, 1, True, use_f, True, None

    def run(self) -> int:
        reload_pending = True

        def _hup(_s, _f):
            nonlocal reload_pending
            reload_pending = True

        signal.signal(signal.SIGTERM, _handle_stop)
        signal.signal(signal.SIGINT, _handle_stop)
        signal.signal(signal.SIGHUP, _hup)

        cfg = load_config()
        last_mtime = config_mtime()
        missing_logged = False

        while RUNNING:
            try:
                mt = config_mtime()
                if reload_pending or mt != last_mtime:
                    reload_pending = False
                    last_mtime = mt
                    cfg = load_config()
                    self.last_logged_tag = None
                    self._pending_anim.clear()

                if self.dev.fd is None:
                    if not self.dev.open():
                        if not missing_logged:
                            print("Waiting for ATLAS Digital Display (1b80:b538)...", flush=True)
                            missing_logged = True
                        time.sleep(2.0)
                        continue
                    missing_logged = False
                    print(f"Connected to {self.dev.path} (mode={cfg['mode']}, unit={cfg['unit'].upper()})", flush=True)

                # Play queued smooth digit-entry animation frames first
                if self._pending_anim:
                    d0, d1, d2, dot = self._pending_anim.pop(0)
                    pkt = build_digits_frame(
                        d0,
                        d1,
                        d2,
                        dot,
                        mode_byte=self._anim_mode_byte,
                        fahrenheit=self._anim_fahrenheit,
                        show_unit=self._anim_show_unit,
                    )
                    self.dev.send(pkt)
                    time.sleep(0.45)
                    continue

                elapsed = time.monotonic() - self.start_t
                item, ov, extra = self._resolve_active_item(cfg, elapsed)
                val, mode_byte, decimal, use_f, show_unit, raw_digits = self._compute_frame_spec(
                    item, ov, cfg, elapsed
                )
                tx_mode = 0xFF if cfg["mode"] == "follow" else mode_byte

                # Queue smooth entry animation when a slow-changing value changes
                if (
                    raw_digits is None
                    and item in SLOW_ITEMS
                    and val is not None
                    and cfg.get("transition_anim", "snake") != "off"
                ):
                    slow_key = (item, f"{val:.1f}:{'f' if use_f else 'c'}")
                    if slow_key != self.last_slow_key:
                        self.last_slow_key = slow_key
                        frames = transition_frames(
                            val, style=cfg.get("transition_anim", "snake"), decimal=decimal
                        )
                        if len(frames) > 1:
                            self._anim_mode_byte = tx_mode
                            self._anim_fahrenheit = use_f
                            self._anim_show_unit = show_unit
                            self._pending_anim = frames
                            continue

                if raw_digits is not None:
                    d0, d1, d2, dot = raw_digits
                    pkt = build_digits_frame(
                        d0, d1, d2, dot, mode_byte=tx_mode, fahrenheit=use_f, show_unit=show_unit
                    )
                else:
                    pkt = build_frame(
                        val,
                        mode_byte=tx_mode,
                        decimal=decimal,
                        fahrenheit=use_f,
                        show_unit=show_unit,
                    )

                loop_start = time.monotonic()
                reply = self.dev.send(pkt, off_transition=(item == "off"))
                info = parse_reply(reply)
                if info is not None:
                    self.last_detected_mode = info["mode"]

                tag = f"{item}:{cfg['unit']}:{extra or ''}"
                if tag != self.last_logged_tag or self.debug:
                    val_s = f"{val:.1f}" if val is not None else "anim"
                    print(f"Display {item.upper()}={val_s} ({extra or cfg['unit']}) -> {describe_reply(reply)}", flush=True)
                    self.last_logged_tag = tag

                interval = max(0.5, cfg["dance_interval"]) if item == "dance" else cfg["interval"]
                sleep_for = interval - (time.monotonic() - loop_start)
                if sleep_for > 0.02:
                    time.sleep(sleep_for)
            except OSError as exc:
                print(f"I/O error on {self.dev.path}: {exc}; reconnecting...", flush=True)
                self.dev.close()
                time.sleep(2.0)

        self.dev.close()
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="GAMDIAS ATLAS M1 Linux temperature daemon")
    parser.add_argument("--device", help="Explicit /dev/hidrawX path")
    parser.add_argument("--debug", action="store_true", help="Log every sent frame")
    args = parser.parse_args()
    return AtlasDaemon(device_path=args.device, debug=args.debug).run()


if __name__ == "__main__":
    raise SystemExit(main())
