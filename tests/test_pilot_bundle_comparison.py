# SPDX-License-Identifier: Apache-2.0
"""Exercise completed pilot comparison using only synthetic retained evidence."""

from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))
from compare_pilots import comparison, verified_attempt
from run_pilot import CONFIG, PNG, RECEIPT, WORLD, output_digests, pilot_inputs, verify_bundle, verify_capture
from run_smoke import world_settings
from home_bot.config import RobotConfig
from home_bot.control import Command
from home_bot.pilot_trace import PilotEvaluation


def write_json(path, value):
    path.write_text(json.dumps(value, sort_keys=True) + "\n", encoding="utf-8")


def receipt_pin(directory, receipt):
    path = directory / RECEIPT
    write_json(path, receipt)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def synthetic_bundle(directory, attempt, platform):
    pilot, evaluator = directory / "pilot", directory / "evaluator"
    pilot.mkdir(parents=True)
    evaluator.mkdir()
    config = RobotConfig.load(CONFIG)
    world = world_settings(WORLD)
    step = world["basicTimeStep"]
    t = step / 1000
    state = {"sim_time_s": t, "applied_command": asdict(Command(ttl_ms=config.command_ttl_ms)),
             "watchdog_expired": True, "applied_wheel_rad_s": [0, 0], "wheels_rad": [0, 0],
             "odometry": {"x_m": 0, "y_m": 0, "yaw_rad": 0}, "gimbal_rad": [0, 0]}
    tick = {"step": 1, "wall_time_s": 1.0, "accepted_command": None, "observation": state}
    write_json(evaluator / "pilot-motion.jsonl", tick)
    sample = {"sim_time_s": t, "sensor_state": state, "truth_position_m": [0, 0, 0],
              "truth_yaw_rad": 0, "truth_velocity": [0] * 6, "truth_up_axis": 1,
              "above_floor_contact_events": []}
    sample.update(PilotEvaluation(step).observe(sample))
    write_json(evaluator / "evaluation.jsonl", sample)
    write_json(evaluator / "evaluation.json", sample)
    (evaluator / "final-scene.png").write_bytes(PNG)
    runtime = {"python": "synthetic-python", "physics_step_ms": step}
    write_json(evaluator / "evaluation-runtime.json", runtime)
    image = PNG + b"\0\0\0\rIHDR" + config.camera_width.to_bytes(4, "big") + config.camera_height.to_bytes(4, "big")
    (pilot / "observation-1.png").write_bytes(image)
    write_json(pilot / "observation-1.json", state)
    write_json(pilot / "pilot.jsonl", {"event": "observation", "image": "observation-1.png",
                                      "state_file": "observation-1.json", "state": state})
    receipt = {"schema_version": 1, "kind": "webots_pilot", "status": "completed", "exit_code": 0,
               "attempt_id": attempt, "source_commit": "a" * 40, "source_dirty": False,
               "inputs_sha256": pilot_inputs(), "world": world,
               "runtime": {"webots_version": "synthetic", "webots_launcher_sha256": "b" * 64,
                           "runner_python": "synthetic", "platform": platform, "evaluator": runtime},
               "replay": verify_capture(directory, world), "outputs_sha256": output_digests(directory)}
    return receipt, receipt_pin(directory, receipt)


class PilotBundleComparisonTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.left, self.right = root / "left", root / "right"
        self.reference, self.left_pin = synthetic_bundle(
            self.left, "32fb03a7-bb25-431e-9894-5b563307d3a5", "one")
        self.candidate, self.right_pin = synthetic_bundle(
            self.right, "ef5c713b-0710-45f8-af9d-b8103cdb635d", "two")

    def test_real_replay_and_comparison_of_aligned_synthetic_bundles(self):
        result = comparison(verified_attempt(self.left, self.left_pin), verified_attempt(self.right, self.right_pin))
        self.assertTrue(all(result["alignment"].values()))
        self.assertEqual(result["pose_discrepancy"]["max_position_delta_m"], 0)
        self.assertEqual(result["runtime_differences"], ["platform"])
        self.assertEqual(result["scope"], "simulation_only")
        self.assertEqual(result["physical_qualification"], "pending")

    def test_repinning_false_evaluator_runtime_is_rejected(self):
        self.candidate["runtime"]["evaluator"]["python"] = "different"
        with self.assertRaises(ValueError):
            verified_attempt(self.right, receipt_pin(self.right, self.candidate))

    def test_evaluator_step_must_match_world_even_if_output_is_repinned(self):
        runtime = self.candidate["runtime"]["evaluator"]
        runtime["physics_step_ms"] += 1
        write_json(self.right / "evaluator/evaluation-runtime.json", runtime)
        self.candidate["outputs_sha256"] = output_digests(self.right)
        with self.assertRaises(ValueError):
            verified_attempt(self.right, receipt_pin(self.right, self.candidate))

    def test_completed_receipt_cannot_have_nonzero_exit(self):
        for code in (1, False, 0.0, None):
            self.candidate["exit_code"] = code
            with self.subTest(code=code), self.assertRaises(ValueError):
                verified_attempt(self.right, receipt_pin(self.right, self.candidate))

    def test_missing_or_unidentified_runtime_is_rejected(self):
        for field in tuple(self.candidate["runtime"]):
            value = self.candidate["runtime"].pop(field)
            with self.subTest(field=field), self.assertRaises(ValueError):
                verified_attempt(self.right, receipt_pin(self.right, self.candidate))
            self.candidate["runtime"][field] = value

    def test_duplicate_evaluator_identity_in_receipt_is_rejected(self):
        original = json.dumps(self.candidate, sort_keys=True)
        ambiguous = original.replace('"python":', '"python": "other", "python":', 1).encode()
        (self.right / RECEIPT).write_bytes(ambiguous)
        with self.assertRaises(ValueError):
            verified_attempt(self.right, hashlib.sha256(ambiguous).hexdigest())

    def test_comparison_does_not_use_evaluator_bytes_changed_after_replay(self):
        def change_after_verification(directory):
            verified = verify_bundle(directory)
            samples = directory / "evaluator/evaluation.jsonl"
            sample = json.loads(samples.read_bytes())
            sample["truth_position_m"][0] += 1
            write_json(samples, sample)
            return verified

        with patch("compare_pilots.verify_bundle", side_effect=change_after_verification):
            with self.assertRaisesRegex(ValueError, "changed"):
                verified_attempt(self.right, self.right_pin)


if __name__ == "__main__":
    unittest.main()
