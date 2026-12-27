# SPDX-License-Identifier: Apache-2.0
"""Independent cases for the robot control specification (spec/features/robot-control).

Cases are named ``test_rc_<nnn>_...`` after the cases in ``build/robot-control/tests.md``. Everything is synthetic: the
default hardware profile, invented commands and wheel angles. Expected values are written here from the documented
formulas, never by calling the module.
"""
import copy
import dataclasses
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from home_bot.config import RobotConfig  # noqa: E402
from home_bot.control import EXPRESSIONS, Command, CommandLatch, Odometry, wheel_speeds  # noqa: E402

CONFIG = RobotConfig()


def parse(**fields):
    return Command.parse({"version": 1, **fields}, CONFIG)


class ControlCase(unittest.TestCase):
    def refuses(self, message, data):
        with self.assertRaisesRegex(ValueError, message):
            Command.parse(data, CONFIG)


class EnvelopeTests(ControlCase):
    def test_rc_001_a_command_is_a_known_version_1_object(self):
        self.assertEqual(parse(), Command())
        for data in ([], "text", None, 5, [{"version": 1}]):
            with self.subTest(data=str(data)):
                self.refuses("^Command must be a JSON object$", data)
        for data in ({}, {"version": 2}, {"version": 0}, {"version": True}, {"version": 1.0}, {"version": "1"}, {"version": None}):
            with self.subTest(data=str(data)):
                self.refuses("^version must be 1$", data)
        for extra in ("speed", "Version", "notes", "ttl", "linear"):
            with self.subTest(extra=extra):
                self.refuses("^Unknown command fields$", {"version": 1, extra: 1})
        original = {"version": 1, "linear_mps": 0.1, "text": "HI"}
        before = copy.deepcopy(original)
        Command.parse(original, CONFIG)
        self.assertEqual(original, before)
        command = parse(linear_mps=0.1)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            command.linear_mps = 0.2

    def test_rc_002_motion_and_gimbal_values_are_finite_numbers_inside_the_profile_limits(self):
        limits = {"linear_mps": (-CONFIG.max_linear_mps, CONFIG.max_linear_mps), "angular_rps": (-CONFIG.max_angular_rps, CONFIG.max_angular_rps),
                  "pan_rad": (CONFIG.pan_min_rad, CONFIG.pan_max_rad), "tilt_rad": (CONFIG.tilt_min_rad, CONFIG.tilt_max_rad)}
        for key, (low, high) in limits.items():
            for value in (low, high, (low + high) / 2):
                with self.subTest(key=key, value=value):
                    self.assertEqual(getattr(parse(**{key: value}), key), float(value))
            for value in (math.nextafter(low, -math.inf), math.nextafter(high, math.inf), low - 1, high + 1):
                with self.subTest(key=key, outside=value):
                    self.refuses(f"^{key} must be in \\[", {"version": 1, key: value})
            for value in (float("nan"), float("inf"), float("-inf"), True, False, "0", None, [0], {"v": 0}):
                with self.subTest(key=key, bad=str(value)):
                    self.refuses(f"^{key} must be finite$", {"version": 1, key: value})
        command = parse(linear_mps=0, angular_rps=1, pan_rad=1, tilt_rad=0)
        self.assertEqual((command.linear_mps, command.angular_rps, command.pan_rad, command.tilt_rad), (0.0, 1.0, 1.0, 0.0))
        self.assertTrue(all(type(getattr(command, key)) is float for key in limits))
        omitted = parse(expression="happy")
        self.assertEqual((omitted.linear_mps, omitted.angular_rps, omitted.pan_rad, omitted.tilt_rad), (0.0, 0.0, 0.0, 0.0))

    def test_rc_003_the_expression_is_one_of_four_names(self):
        self.assertEqual(EXPRESSIONS, ("neutral", "happy", "curious", "sleepy"))
        self.assertEqual(parse().expression, "neutral")
        for name in EXPRESSIONS:
            self.assertEqual(parse(expression=name).expression, name)
        for value in ("Happy", "angry", "", None, 1, [], ["happy"], " happy"):
            with self.subTest(value=str(value)):
                self.refuses("^expression must be one of \\('neutral', 'happy', 'curious', 'sleepy'\\)$", {"version": 1, "expression": value})

    def test_rc_004_the_screen_text_is_short_printable_ascii(self):
        self.assertEqual(parse().text, "HELLO")
        for text in ("", " ", "~", "A" * 48, "".join(chr(code) for code in range(32, 127))[:48], "Hello, World! 123"):
            with self.subTest(text=text[:10]):
                self.assertEqual(parse(text=text).text, text)
        for text in ("A" * 49, "\n", "tab\t", "\x1f", "\x7f", "é", "日本", " ", "😀", None, 5, ["A"]):
            with self.subTest(text=str(text)[:10]):
                self.refuses("^text must contain at most 48 printable ASCII characters$", {"version": 1, "text": text})

    def test_rc_005_the_time_to_live_is_an_integer_from_50_to_1000_ms(self):
        self.assertEqual(parse().ttl_ms, CONFIG.command_ttl_ms)
        custom = dataclasses.replace(CONFIG, command_ttl_ms=250)
        self.assertEqual(Command.parse({"version": 1}, custom).ttl_ms, 250)
        for value in (50, 51, 400, 999, 1000):
            self.assertEqual(parse(ttl_ms=value).ttl_ms, value)
        for value in (49, 1001, 0, -1, 400.0, 400.5, True, False, "400", None, [400], float("nan")):
            with self.subTest(value=str(value)):
                self.refuses("^ttl_ms must be an integer from 50 to 1000$", {"version": 1, "ttl_ms": value})


class DriveTests(ControlCase):
    def test_rc_006_wheel_speeds_follow_differential_drive_and_saturate_together(self):
        r, w = CONFIG.wheel_radius_m, CONFIG.track_width_m
        for linear, angular in ((0.0, 0.0), (0.2, 0.0), (-0.2, 0.0), (0.0, 1.0), (0.1, -0.5), (0.2, 1.0)):
            left, right = wheel_speeds(Command(linear_mps=linear, angular_rps=angular), CONFIG)
            self.assertAlmostEqual(left, (linear - angular * w / 2) / r)
            self.assertAlmostEqual(right, (linear + angular * w / 2) / r)
        top = CONFIG.max_wheel_rad_s
        self.assertAlmostEqual(top, CONFIG.max_linear_mps / r)
        left, right = wheel_speeds(Command(linear_mps=CONFIG.max_linear_mps), CONFIG)
        self.assertAlmostEqual(left, top)
        self.assertAlmostEqual(right, top)
        command = Command(linear_mps=CONFIG.max_linear_mps, angular_rps=CONFIG.max_angular_rps)
        raw_left = (command.linear_mps - command.angular_rps * w / 2) / r
        raw_right = (command.linear_mps + command.angular_rps * w / 2) / r
        left, right = wheel_speeds(command, CONFIG)
        self.assertAlmostEqual(max(abs(left), abs(right)), top)
        self.assertAlmostEqual(left / right, raw_left / raw_right)
        left, right = wheel_speeds(Command(linear_mps=-CONFIG.max_linear_mps, angular_rps=-CONFIG.max_angular_rps), CONFIG)
        self.assertAlmostEqual(max(abs(left), abs(right)), top)
        command = Command(linear_mps=CONFIG.max_linear_mps, angular_rps=-CONFIG.max_angular_rps)
        raw_left = (command.linear_mps - command.angular_rps * w / 2) / r
        raw_right = (command.linear_mps + command.angular_rps * w / 2) / r
        self.assertGreater(abs(raw_left), abs(raw_right))
        left, right = wheel_speeds(command, CONFIG)
        self.assertAlmostEqual(abs(left), top)
        self.assertAlmostEqual(right / left, raw_right / raw_left)
        left, right = wheel_speeds(Command(linear_mps=0.0, angular_rps=CONFIG.max_angular_rps), CONFIG)
        self.assertAlmostEqual(abs(right), CONFIG.max_angular_rps * w / 2 / r)
        self.assertLess(abs(right), top)
        self.assertAlmostEqual(left, -right)
        wide = dataclasses.replace(CONFIG, track_width_m=0.2, wheel_radius_m=0.05)
        left, right = wheel_speeds(Command(linear_mps=0.1, angular_rps=1.0), wide)
        self.assertAlmostEqual(left, (0.1 - 0.1) / 0.05)
        self.assertAlmostEqual(right, (0.1 + 0.1) / 0.05)


class LatchTests(ControlCase):
    def test_rc_007_the_latch_stops_when_either_clock_expires_and_never_revives_the_motion(self):
        fresh = CommandLatch()
        command, expired = fresh.sample(0.0, 0.0)
        self.assertEqual((command, expired), (Command(), True))
        self.assertEqual(CommandLatch(ttl_ms=250).command.ttl_ms, 250)
        moving = Command(linear_mps=0.1, angular_rps=0.5, pan_rad=1.0, tilt_rad=0.2, expression="happy", text="GO", ttl_ms=300)
        for sim, wall, stopped in ((0.299, 100.299, False), (0.3, 100.1, True), (0.1, 100.3, True), (0.3, 100.3, True), (5.0, 105.0, True)):
            with self.subTest(sim=sim, wall=wall):
                latch = CommandLatch()
                latch.accept(moving, 0.0, 100.0)
                sampled, expired = latch.sample(sim, wall)
                self.assertEqual(expired, stopped)
                if stopped:
                    self.assertEqual((sampled.linear_mps, sampled.angular_rps), (0.0, 0.0))
                    self.assertEqual((sampled.pan_rad, sampled.tilt_rad, sampled.expression, sampled.text, sampled.ttl_ms),
                                     (1.0, 0.2, "happy", "GO", 300))
                else:
                    self.assertEqual(sampled, moving)
        latch = CommandLatch()
        latch.accept(moving, 10.0, 200.0)
        self.assertEqual(latch.sample(10.1, 200.1), (moving, False))
        self.assertTrue(latch.sample(10.31, 200.1)[1])
        revived, expired = latch.sample(10.1, 200.1)
        self.assertEqual((revived.linear_mps, revived.angular_rps, expired), (0.0, 0.0, False))
        latch.accept(moving, 11.0, 300.0)
        self.assertEqual(latch.sample(11.1, 300.1), (moving, False))
        self.assertEqual(latch.sample(11.1, 299.0)[1], False)
        queued = CommandLatch()
        queued.accept(moving, 50.0, 400.0)
        self.assertEqual(queued.sample(50.0, 450.0)[0].linear_mps, 0.0)
        shorter = CommandLatch()
        shorter.accept(dataclasses.replace(moving, ttl_ms=50), 0.0, 0.0)
        self.assertEqual((shorter.sample(0.049, 0.049)[1], shorter.sample(0.05, 0.0)[1]), (False, True))


class OdometryTests(ControlCase):
    def test_rc_008_odometry_integrates_wheel_angle_changes_along_exact_arcs(self):
        r, w = CONFIG.wheel_radius_m, CONFIG.track_width_m
        start = Odometry()
        self.assertEqual((start.x_m, start.y_m, start.yaw_rad, start.previous), (0.0, 0.0, 0.0, None))
        start.update(5.0, -3.0, CONFIG)
        self.assertEqual((start.x_m, start.y_m, start.yaw_rad, start.previous), (0.0, 0.0, 0.0, (5.0, -3.0)))
        straight = Odometry()
        straight.update(0.0, 0.0, CONFIG)
        straight.update(2.0, 2.0, CONFIG)
        self.assertAlmostEqual(straight.x_m, 2.0 * r)
        self.assertAlmostEqual(straight.y_m, 0.0)
        self.assertAlmostEqual(straight.yaw_rad, 0.0)
        back = Odometry()
        back.update(0.0, 0.0, CONFIG)
        back.update(-1.0, -1.0, CONFIG)
        self.assertAlmostEqual(back.x_m, -r)
        spin = Odometry()
        spin.update(0.0, 0.0, CONFIG)
        spin.update(-1.0, 1.0, CONFIG)
        self.assertAlmostEqual(spin.x_m, 0.0)
        self.assertAlmostEqual(spin.y_m, 0.0)
        self.assertAlmostEqual(spin.yaw_rad, 2 * r / w)
        arc = Odometry()
        arc.update(0.0, 0.0, CONFIG)
        arc.update(0.0, math.pi * w / r, CONFIG)
        self.assertAlmostEqual(arc.x_m, 0.0, places=9)
        self.assertAlmostEqual(arc.y_m, w, places=9)
        self.assertAlmostEqual(arc.yaw_rad, math.pi, places=9)
        turned = Odometry()
        turned.update(0.0, 0.0, CONFIG)
        turned.update(-math.pi / 2 * w / 2 / r, math.pi / 2 * w / 2 / r, CONFIG)
        self.assertAlmostEqual(turned.yaw_rad, math.pi / 2)
        turned.update(turned.previous[0] + 1.0, turned.previous[1] + 1.0, CONFIG)
        self.assertAlmostEqual(turned.x_m, 0.0, places=9)
        self.assertAlmostEqual(turned.y_m, r, places=9)
        wrapped = Odometry()
        wrapped.update(0.0, 0.0, CONFIG)
        for _ in range(6):
            wrapped.update(wrapped.previous[0] - 1.0, wrapped.previous[1] + 1.0, CONFIG)
        self.assertTrue(-math.pi < wrapped.yaw_rad <= math.pi)
        self.assertGreater(12 * r / w, math.pi)
        self.assertAlmostEqual(wrapped.yaw_rad, math.atan2(math.sin(12 * r / w), math.cos(12 * r / w)))
        self.assertLess(wrapped.yaw_rad, 0.0)
        self.assertEqual(wrapped.previous, (-6.0, 6.0))
        gentle = Odometry()
        gentle.update(0.0, 0.0, CONFIG)
        gentle.update(0.0, 0.5 * w / r, CONFIG)
        chord = (0.25 * w) * math.sin(0.25) / 0.25
        self.assertAlmostEqual(gentle.x_m, chord * math.cos(0.25), places=9)
        self.assertAlmostEqual(gentle.y_m, chord * math.sin(0.25), places=9)
        self.assertAlmostEqual(gentle.yaw_rad, 0.5, places=9)
        wide = dataclasses.replace(CONFIG, track_width_m=0.2, wheel_radius_m=0.05)
        other = Odometry()
        other.update(0.0, 0.0, wide)
        other.update(1.0, 3.0, wide)
        self.assertAlmostEqual(other.yaw_rad, (3.0 * 0.05 - 1.0 * 0.05) / 0.2)


if __name__ == "__main__":
    unittest.main()
