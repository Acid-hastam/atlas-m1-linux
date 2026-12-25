"""Unit tests for atlas-m1-linux core protocol and animation logic."""

import unittest

from atlas_m1.animations import dance_frame, transition_frames
from atlas_m1.config import DANCE_STYLES
from atlas_m1.device import build_digits_frame, build_frame, encode_value, parse_reply
from atlas_m1.sensors import c_to_f


class CoreTests(unittest.TestCase):
    def test_encode_decimal_and_integer(self):
        self.assertEqual(encode_value(42.5, decimal=True), (4, 2, 5, 1))
        self.assertEqual(encode_value(7.8, decimal=True), (0, 7, 8, 1))
        self.assertEqual(encode_value(110.3, decimal=True), (1, 1, 0, 0))
        self.assertEqual(encode_value(-3.0, decimal=True), (0, 0, 0, 1))
        self.assertEqual(encode_value(None), (0, 0, 0, 0))

    def test_build_frame_checksum_and_units(self):
        fc = build_frame(42.5, mode_byte=1, decimal=True, fahrenheit=False)
        self.assertEqual(len(fc), 64)
        self.assertEqual(fc[:3], bytes([0x38, 0xB5, 0x01]))
        self.assertEqual(fc[4:8], bytes([4, 2, 5, 1]))
        self.assertEqual(fc[9:13], bytes([4, 2, 5, 1]))
        self.assertEqual(fc[13], 0)
        self.assertEqual(fc[14], 1)
        self.assertEqual(fc[15], 1)
        self.assertEqual(fc[16], sum(fc[:16]) & 0xFF)

        ff = build_frame(c_to_f(34.0), mode_byte=2, decimal=True, fahrenheit=True)
        self.assertEqual(ff[4:8], bytes([9, 3, 2, 1]))
        self.assertEqual(ff[14], 0)
        self.assertEqual(ff[15], 2)
        self.assertEqual(ff[16], sum(ff[:16]) & 0xFF)

    def test_parse_reply(self):
        raw = bytes.fromhex("38b501010201010206080104") + bytes(52)
        info = parse_reply(raw)
        self.assertEqual(info["mode"], 1)
        self.assertTrue(info["unit_c"])
        self.assertAlmostEqual(info["ambient"], 26.8, places=1)
        self.assertIsNone(parse_reply(None))

    def test_dance_styles_produce_valid_digits(self):
        for style in DANCE_STYLES:
            for step in range(20):
                d0, d1, d2, dot = dance_frame(style, step)
                for d in (d0, d1, d2):
                    self.assertTrue(0 <= d <= 9, f"{style} step {step} invalid digit {d}")
                self.assertIn(dot, (0, 1))
                pkt = build_digits_frame(d0, d1, d2, dot, mode_byte=1)
                self.assertEqual(len(pkt), 64)

    def test_transition_frames_end_on_target(self):
        for style in ("snake", "roll", "sweep", "off"):
            frames = transition_frames(42.5, style=style, decimal=True)
            self.assertEqual(frames[-1], (4, 2, 5, 1))


if __name__ == "__main__":
    unittest.main()
