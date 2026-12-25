"""USB HID framing and transport for the GAMDIAS ATLAS M1 display (1b80:b538).

Hardware protocol verified live on physical Atlas M1 hardware:
- 64-byte raw HID output report written directly to /dev/hidrawX (no leading report ID).
- Header: [0x38, 0xB5, 0x01].
- Slot 1 (bytes 3..7) and Slot 2 (bytes 8..12) mirror the 3 digits + decimal flag.
- Byte 13: 0 = show degree unit icon, 1 = hide unit icon.
- Byte 14: 1 = Celsius (°C), 0 = Fahrenheit (°F).
- Byte 15: 0 = OFF, 1 = CPU, 2 = GPU, 3 = AMB (internal thermistor), 0xFF = keep.
- Byte 16: low byte of sum(bytes[0:16]).
- Replies carry the active mode in byte 5 and internal ambient sensor in bytes 7..9.
"""

import glob
import os
import select
import time
from typing import Optional, Tuple

VID_PID_TAG = "0003:00001B80:0000B538"
FRAME_LEN = 64


def find_hidraw() -> Optional[str]:
    """Return the /dev/hidrawX path matching the Atlas M1 display, or None."""
    for uevent_path in sorted(glob.glob("/sys/class/hidraw/hidraw*/device/uevent")):
        try:
            with open(uevent_path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read().upper()
            if f"HID_ID={VID_PID_TAG}" in content:
                dev_name = uevent_path.split("/")[4]
                return f"/dev/{dev_name}"
        except OSError:
            continue
    return None


def encode_value(value: Optional[float], decimal: bool = True) -> Tuple[int, int, int, int]:
    """Encode a numeric value into (d0, d1, d2, dot_flag). Display has no minus sign."""
    if value is None:
        return (0, 0, 0, 0)
    clamped = max(0.0, min(999.49, float(value)))
    if decimal and clamped < 99.95:
        s = f"{clamped:04.1f}".replace(".", "")
        return (int(s[0]), int(s[1]), int(s[2]), 1)
    s = f"{int(round(clamped)):03d}"
    return (int(s[0]), int(s[1]), int(s[2]), 0)


def build_frame(
    value: Optional[float],
    mode_byte: int = 1,
    decimal: bool = True,
    fahrenheit: bool = False,
    show_unit: bool = True,
) -> bytes:
    """Build a 64-byte HID output packet for numeric display."""
    d0, d1, d2, dot = encode_value(value, decimal=decimal)
    return build_digits_frame(
        d0, d1, d2, dot, mode_byte=mode_byte, fahrenheit=fahrenheit, show_unit=show_unit
    )


def build_digits_frame(
    d0: int,
    d1: int,
    d2: int,
    dot: int = 0,
    mode_byte: int = 1,
    fahrenheit: bool = False,
    show_unit: bool = True,
) -> bytes:
    """Build a 64-byte HID output packet from raw decimal digits (0..9)."""
    d0 = max(0, min(9, int(d0)))
    d1 = max(0, min(9, int(d1)))
    d2 = max(0, min(9, int(d2)))
    dot = 1 if dot else 0
    buf = bytearray(FRAME_LEN)
    buf[0] = 0x38
    buf[1] = 0xB5
    buf[2] = 0x01
    buf[3] = 0x01
    buf[4], buf[5], buf[6], buf[7] = d0, d1, d2, dot
    buf[8] = 0x02
    buf[9], buf[10], buf[11], buf[12] = d0, d1, d2, dot
    buf[13] = 0x00 if show_unit else 0x01
    buf[14] = 0x00 if fahrenheit else 0x01
    buf[15] = mode_byte & 0xFF
    buf[16] = sum(buf[:16]) & 0xFF
    return bytes(buf)


def parse_reply(reply: Optional[bytes]) -> Optional[dict]:
    """Parse a 64-byte reply into mode and ambient reading."""
    if not reply or len(reply) < 11 or reply[0] != 0x38 or reply[1] != 0xB5:
        return None
    amb_raw = reply[7] * 100 + reply[8] * 10 + reply[9]
    return {
        "mode": reply[5],
        "unit_c": reply[6] == 1,
        "ambient": amb_raw / 10.0,
    }


def describe_reply(reply: Optional[bytes]) -> str:
    if not reply:
        return "no reply"
    info = parse_reply(reply)
    if info is not None:
        name = {0: "OFF", 1: "CPU", 2: "GPU", 3: "AMB"}.get(info["mode"], f"other({info['mode']})")
        u = "C" if info["unit_c"] else "F"
        return f"ok mode={name} unit={u} amb={info['ambient']:.1f}"
    return f"unexpected len={len(reply)} raw={reply[:12].hex(' ')}"


class AtlasDevice:
    """Thin non-blocking /dev/hidrawX wrapper with clean reconnect support."""

    def __init__(self, explicit_path: Optional[str] = None):
        self.explicit_path = explicit_path
        self.fd: Optional[int] = None
        self.path: Optional[str] = None
        self.last_tx_mode: Optional[int] = None
        self.last_reply: Optional[bytes] = None

    def open(self) -> bool:
        path = self.explicit_path or find_hidraw()
        if not path:
            return False
        self.fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
        self.path = path
        self.last_tx_mode = None
        self.drain()
        return True

    def close(self) -> None:
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None
        self.path = None
        self.last_tx_mode = None

    def drain(self) -> Optional[bytes]:
        if self.fd is None:
            return None
        last = None
        while True:
            ready, _, _ = select.select([self.fd], [], [], 0.01)
            if not ready:
                break
            try:
                last = os.read(self.fd, FRAME_LEN)
            except BlockingIOError:
                break
        if last is not None:
            self.last_reply = last
        return last

    def send(self, frame: bytes, off_transition: bool = False) -> Optional[bytes]:
        if self.fd is None:
            raise OSError("Device not open")
        tx_mode = frame[15]
        # On this Atlas M1 firmware, CPU/GPU -> OFF leaves digits lit,
        # whereas AMB (3) -> OFF (0) blanks the entire panel completely.
        if off_transition and tx_mode == 0 and self.last_tx_mode not in (0, 3):
            os.write(self.fd, build_frame(0.0, mode_byte=3, decimal=False))
            time.sleep(0.15)
            self.drain()
        os.write(self.fd, frame)
        self.last_tx_mode = tx_mode
        time.sleep(0.05)
        return self.drain()
