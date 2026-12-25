"""Fun digit dance patterns and smooth entry animations for Atlas M1.

Verified on physical 1b80:b538 hardware:
- Keep dot=1 and show_unit=True (b[13]=0) with >=0.5s frame interval for zero
  blanks, zero strobing, and silky-smooth digit transitions.
- Avoid all-zero (000) frames which can appear dim or blank.
"""

import random
from typing import List, Tuple

from .device import encode_value

DigitFrame = Tuple[int, int, int, int]  # (d0, d1, d2, dot)


def dance_frame(style: str, step: int) -> DigitFrame:
    """Return a single (d0, d1, d2, dot) frame for the chosen dance style."""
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
        return (d0, d1, d2, 1)

    if style == "cascade":
        d = (step % 9) + 1
        return (d, d, d, 1)

    if style == "pulse":
        seq = [1, 2, 4, 6, 8, 9, 8, 6, 4, 2]
        d = seq[step % len(seq)]
        return (d, d, d, 1)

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
        return (d0, d1, d2, 1)

    if style == "matrix":
        rng = random.Random(step * 7919)
        return (rng.randint(1, 9), rng.randint(1, 9), rng.randint(1, 9), 1)

    if style == "slot":
        # Spins smoothly then locks digits left-to-right every 9 steps
        phase = step % 9
        t0 = ((step // 9) * 3 + 4) % 9 + 1
        t1 = ((step // 9) * 7 + 2) % 9 + 1
        t2 = ((step // 9) * 5 + 8) % 9 + 1
        d0 = t0 if phase >= 3 else ((step * 3) % 9) + 1
        d1 = t1 if phase >= 5 else ((step * 5 + 1) % 9) + 1
        d2 = t2 if phase >= 7 else ((step * 7 + 2) % 9) + 1
        return (d0, d1, d2, 1)

    if style == "countdown":
        d = 9 - (step % 9)
        return (d, d, d, 1)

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
        return (d0, d1, d2, 1)

    if style == "segments":
        # Hardware only accepts 0-9 (no raw segment bitmask), so build up by
        # lit-segment count: 1(2) -> 7(3) -> 4(4) -> 3(5) -> 9(6) -> 8(7) and back.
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
        return (d0, d1, d2, 1)

    return (1, 2, 3, 1)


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
