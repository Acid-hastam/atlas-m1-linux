"""Choreographed animations and smooth entry transitions for GAMDIAS ATLAS M1.

Verified on physical 1b80:b538 hardware:
- Firmware only renders decimal digits 0-9 (0x0A..0xFF show '---' or are ignored).
- Keep dot=1 and show_unit=True (b[13]=0) with >=0.5s frame interval for rock-solid,
  zero-glitch playback.
- Avoid all-zero (000) frames which appear dim/blank.
- Mode byte 1 (CPU) / 2 (GPU) and unit byte 1 (°C) / 0 (°F) can also be choreographed
  alongside the digits for richer light shows.
"""

import random
from typing import List, Tuple

from .device import encode_value

DigitFrame = Tuple[int, int, int, int]  # (d0, d1, d2, dot)
RichFrame = Tuple[int, int, int, int, int, bool]  # (d0, d1, d2, dot, mode_byte, fahrenheit)

_SHOW_STYLES = ("kitt", "marquee", "radar", "heartbeat", "party", "segments", "wave", "slot")


def dance_frame(style: str, step: int) -> DigitFrame:
    """Return a single (d0, d1, d2, dot) frame for the chosen dance style."""
    d0, d1, d2, dot, _, _ = dance_frame_full(style, step)
    return (d0, d1, d2, dot)


def dance_frame_full(style: str, step: int) -> RichFrame:
    """Return (d0, d1, d2, dot, mode_byte, fahrenheit) for rich hardware choreography."""
    if style == "show":
        pick = _SHOW_STYLES[(step // 12) % len(_SHOW_STYLES)]
        return dance_frame_full(pick, step % 12)

    if style == "kitt":
        # Knight Rider / Cylon scanner with bright 8 head and 7/4/1 afterglow trail
        seq = [
            (8, 7, 1),
            (7, 8, 7),
            (1, 7, 8),
            (4, 1, 8),
            (1, 7, 8),
            (7, 8, 7),
            (8, 7, 1),
            (8, 1, 4),
        ]
        d0, d1, d2 = seq[step % len(seq)]
        mode = 1 if (step // 4) % 2 == 0 else 2
        return (d0, d1, d2, 1, mode, False)

    if style == "marquee":
        # Smooth scrolling neon ribbon across the 3-digit window
        ribbon = [1, 2, 3, 4, 5, 6, 7, 8, 9, 8, 7, 6, 5, 4, 3, 2]
        n = len(ribbon)
        i = step % n
        return (ribbon[i], ribbon[(i + 1) % n], ribbon[(i + 2) % n], 1, 1, False)

    if style == "radar":
        # Rotational intensity sweep + alternating CPU/GPU sweep beacon
        seq = [
            (8, 4, 1, 1),
            (4, 8, 4, 1),
            (1, 4, 8, 2),
            (1, 7, 8, 2),
            (4, 8, 7, 2),
            (8, 7, 4, 1),
        ]
        d0, d1, d2, mode = seq[step % len(seq)]
        return (d0, d1, d2, 1, mode, False)

    if style == "odometer":
        # Mechanical odometer rollover sequence
        seq = [
            (1, 9, 7),
            (1, 9, 8),
            (1, 9, 9),
            (2, 1, 1),
            (2, 1, 2),
            (2, 9, 8),
            (2, 9, 9),
            (3, 1, 1),
            (4, 9, 8),
            (4, 9, 9),
            (5, 1, 1),
            (8, 9, 9),
        ]
        d0, d1, d2 = seq[step % len(seq)]
        return (d0, d1, d2, 1, 1, False)

    if style == "heartbeat":
        # Calm ECG double-pulse rhythm
        seq = [
            (1, 1, 1, 1, False),
            (1, 1, 1, 1, False),
            (1, 4, 1, 1, False),
            (4, 8, 4, 2, True),
            (1, 4, 1, 1, False),
            (1, 8, 1, 2, True),
            (1, 1, 1, 1, False),
            (1, 1, 1, 1, False),
        ]
        d0, d1, d2, mode, use_f = seq[step % len(seq)]
        return (d0, d1, d2, 1, mode, use_f)

    if style == "party":
        # Full chassis light show: digits + CPU/GPU + °C/°F choreography
        seq = [
            (8, 8, 8, 1, False),
            (1, 4, 1, 2, True),
            (4, 8, 4, 1, True),
            (7, 7, 7, 2, False),
            (8, 1, 8, 1, False),
            (9, 6, 9, 2, True),
            (1, 8, 1, 1, True),
            (4, 4, 4, 2, False),
        ]
        d0, d1, d2, mode, use_f = seq[step % len(seq)]
        return (d0, d1, d2, 1, mode, use_f)

    if style == "snake":
        seq = [
            (1, 2, 3),
            (2, 3, 4),
            (3, 4, 5),
            (4, 5, 6),
            (5, 6, 7),
            (6, 7, 8),
            (7, 8, 9),
            (8, 9, 8),
            (9, 8, 7),
            (8, 7, 6),
            (7, 6, 5),
            (6, 5, 4),
            (5, 4, 3),
            (4, 3, 2),
            (3, 2, 1),
            (2, 1, 2),
        ]
        d0, d1, d2 = seq[step % len(seq)]
        return (d0, d1, d2, 1, 1, False)

    if style == "cascade":
        d = (step % 9) + 1
        return (d, d, d, 1, 1, False)

    if style == "pulse":
        seq = [1, 2, 4, 6, 8, 9, 8, 6, 4, 2]
        d = seq[step % len(seq)]
        return (d, d, d, 1, 1, False)

    if style == "bounce":
        seq = [
            (8, 1, 1),
            (1, 8, 1),
            (1, 1, 8),
            (1, 8, 1),
            (8, 1, 1),
            (8, 8, 1),
            (1, 8, 8),
            (8, 8, 1),
        ]
        d0, d1, d2 = seq[step % len(seq)]
        return (d0, d1, d2, 1, 1, False)

    if style == "matrix":
        rng = random.Random(step * 7919)
        return (rng.randint(1, 9), rng.randint(1, 9), rng.randint(1, 9), 1, 1, False)

    if style == "slot":
        phase = step % 9
        t0 = ((step // 9) * 3 + 4) % 9 + 1
        t1 = ((step // 9) * 7 + 2) % 9 + 1
        t2 = ((step // 9) * 5 + 8) % 9 + 1
        d0 = t0 if phase >= 3 else ((step * 3) % 9) + 1
        d1 = t1 if phase >= 5 else ((step * 5 + 1) % 9) + 1
        d2 = t2 if phase >= 7 else ((step * 7 + 2) % 9) + 1
        return (d0, d1, d2, 1, 1, False)

    if style == "countdown":
        d = 9 - (step % 9)
        return (d, d, d, 1, 1, False)

    if style == "wave":
        seq = [
            (1, 1, 4),
            (1, 4, 8),
            (4, 8, 8),
            (8, 8, 4),
            (8, 4, 1),
            (4, 1, 1),
            (1, 4, 1),
            (4, 8, 4),
        ]
        d0, d1, d2 = seq[step % len(seq)]
        return (d0, d1, d2, 1, 1, False)

    if style == "segments":
        # Progressive fill by lit-segment count: 1(2) -> 7(3) -> 4(4) -> 3(5) -> 9(6) -> 8(7)
        seq = [
            (1, 1, 1),
            (7, 1, 1),
            (7, 7, 1),
            (7, 7, 7),
            (4, 7, 7),
            (4, 4, 7),
            (4, 4, 4),
            (3, 4, 4),
            (3, 3, 4),
            (3, 3, 3),
            (9, 3, 3),
            (9, 9, 3),
            (9, 9, 9),
            (8, 9, 9),
            (8, 8, 9),
            (8, 8, 8),
            (9, 8, 8),
            (9, 9, 8),
            (3, 9, 9),
            (4, 3, 3),
            (7, 4, 4),
            (1, 7, 7),
        ]
        d0, d1, d2 = seq[step % len(seq)]
        return (d0, d1, d2, 1, 1, False)

    return (1, 2, 3, 1, 1, False)


def transition_frames(target_value: float, style: str = "snake", decimal: bool = True) -> List[DigitFrame]:
    """Generate a short entry animation ending exactly on target_value."""
    t0, t1, t2, tdot = encode_value(target_value, decimal=decimal)
    final = (t0, t1, t2, tdot)
    if style == "off":
        return [final]

    if style == "snake":
        return [
            (0, 0, t0, tdot),
            (0, t0, t1, tdot),
            final,
        ]

    if style == "roll":
        return [
            ((t0 + 6) % 10, (t1 + 6) % 10, (t2 + 6) % 10, tdot),
            ((t0 + 3) % 10, (t1 + 3) % 10, (t2 + 3) % 10, tdot),
            ((t0 + 1) % 10, (t1 + 1) % 10, (t2 + 1) % 10, tdot),
            final,
        ]

    if style == "sweep":
        return [
            (t0, 0, 0, tdot),
            (t0, t1, 0, tdot),
            final,
        ]

    return [final]
