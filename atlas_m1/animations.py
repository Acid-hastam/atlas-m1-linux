"""Fun digit dance patterns and smooth entry animations for Atlas M1.

Note: The Atlas M1 HID protocol accepts decimal digits (0-9) and a single decimal
point flag, not raw 7-segment bitmasks. These animations create snake, slide,
roll, bounce, cascade, pulse, matrix, wave, and slot-machine effects using valid
hardware digit frames.
"""

import random
from typing import List, Tuple

from .device import encode_value

DigitFrame = Tuple[int, int, int, int]  # (d0, d1, d2, dot)


def dance_frame(style: str, step: int) -> DigitFrame:
    """Return a single (d0, d1, d2, dot) frame for the chosen dance style."""
    if style == "snake":
        seq = [
            (0, 0, 1, 0),
            (0, 1, 2, 0),
            (1, 2, 3, 0),
            (2, 3, 4, 0),
            (3, 4, 5, 0),
            (4, 5, 6, 0),
            (5, 6, 7, 0),
            (6, 7, 8, 0),
            (7, 8, 9, 0),
            (8, 9, 0, 0),
            (9, 0, 0, 0),
            (0, 0, 0, 0),
        ]
        return seq[step % len(seq)]

    if style == "cascade":
        d = (step % 9) + 1
        return (d, d, d, step % 2)

    if style == "pulse":
        seq = [0, 1, 3, 6, 8, 6, 3, 1]
        d = seq[step % len(seq)]
        return (d, d, d, 1 if d >= 6 else 0)

    if style == "bounce":
        seq = [
            (8, 0, 0, 0),
            (0, 8, 0, 0),
            (0, 0, 8, 0),
            (0, 8, 0, 1),
            (8, 0, 0, 1),
            (0, 8, 0, 0),
        ]
        return seq[step % len(seq)]

    if style == "matrix":
        rng = random.Random(step * 7919)
        return (rng.randint(0, 9), rng.randint(0, 9), rng.randint(0, 9), rng.randint(0, 1))

    if style == "slot":
        # Spins quickly then locks digits left-to-right every 12 steps
        phase = step % 12
        target = ((step // 12) * 3 + 4, (step // 12) * 7 + 2, (step // 12) * 5 + 8)
        t0, t1, t2 = (x % 10 for x in target)
        d0 = t0 if phase >= 4 else (step * 3) % 10
        d1 = t1 if phase >= 7 else (step * 5 + 1) % 10
        d2 = t2 if phase >= 10 else (step * 7 + 2) % 10
        return (d0, d1, d2, 1 if phase >= 10 else 0)

    if style == "countdown":
        seq = [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]
        d = seq[step % len(seq)]
        return (d, d, d, 0)

    if style == "wave":
        seq = [
            (1, 0, 0, 0),
            (1, 4, 0, 1),
            (1, 4, 8, 1),
            (4, 8, 8, 1),
            (8, 8, 4, 1),
            (8, 4, 1, 1),
            (4, 1, 0, 0),
            (0, 0, 0, 0),
        ]
        return seq[step % len(seq)]

    return (0, 0, 0, 0)


def transition_frames(target_value: float, style: str = "snake", decimal: bool = True) -> List[DigitFrame]:
    """Generate a short entry animation ending exactly on target_value."""
    t0, t1, t2, tdot = encode_value(target_value, decimal=decimal)
    final = (t0, t1, t2, tdot)
    if style == "off":
        return [final]

    if style == "snake":
        # Slide digits in from the right corner like a snake: 00t0 -> 0t0t1 -> t0t1t2
        return [
            (0, 0, t0, tdot),
            (0, t0, t1, tdot),
            final,
        ]

    if style == "roll":
        # Fast upward roll settling onto the target number
        return [
            ((t0 + 6) % 10, (t1 + 6) % 10, (t2 + 6) % 10, tdot),
            ((t0 + 3) % 10, (t1 + 3) % 10, (t2 + 3) % 10, tdot),
            ((t0 + 1) % 10, (t1 + 1) % 10, (t2 + 1) % 10, tdot),
            final,
        ]

    if style == "sweep":
        # Lock digits one by one from left to right
        return [
            (t0, 0, 0, tdot),
            (t0, t1, 0, tdot),
            final,
        ]

    return [final]
