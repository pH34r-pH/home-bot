# SPDX-License-Identifier: Apache-2.0
"""Compare two independently pinned and replayed Webots pilot attempts."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sys
from uuid import UUID

from run_pilot import RECEIPT, verify_bundle


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def fingerprint(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate fields in pilot evidence")
    return fields


def checked_rows(directory, name, outputs):
    """Hash the exact records consumed by the comparison, after independent replay."""
    digest = hashlib.sha256()
    with (directory / name).open("rb") as stream:
        for raw in stream:
            digest.update(raw)
            yield json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields)
    if digest.hexdigest() != outputs.get(name):
        raise ValueError("pilot evidence changed between replay and comparison")


def verify_runtime(directory, receipt):
    if type(receipt.get("exit_code")) is not int or receipt["exit_code"] != 0:
        raise ValueError("a completed pilot must have a successful simulator exit")
    runtime = receipt.get("runtime")
    if not isinstance(runtime, dict):
        raise ValueError("missing pilot runtime")
    launcher = runtime.get("webots_launcher_sha256")
    if not isinstance(launcher, str) or not re.fullmatch(r"[0-9a-f]{64}", launcher):
        raise ValueError("missing simulator launcher identity")
    for key in ("webots_version", "platform", "runner_python"):
        if not isinstance(runtime.get(key), str) or not runtime[key].strip():
            raise ValueError("missing simulator environment identity")
    verify_evaluator(directory, receipt, runtime.get("evaluator"))


def verify_evaluator(directory, receipt, declared):
    name = "evaluator/evaluation-runtime.json"
    raw = (directory / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != receipt["outputs_sha256"].get(name):
        raise ValueError("evaluator runtime changed during comparison")
    evaluator = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields)
    if (not isinstance(evaluator, dict) or canonical(evaluator) != canonical(declared)
            or not isinstance(evaluator.get("python"), str) or not evaluator["python"].strip()
            or type(evaluator.get("physics_step_ms")) is not int
            or evaluator["physics_step_ms"] != receipt["world"]["basicTimeStep"]):
        raise ValueError("evaluator runtime differs from the pilot receipt or world")


def control_fingerprint(records):
    digest = hashlib.sha256()
    for row in records:
        state = row["observation"]
        digest.update(canonical([row["step"], state["applied_command"], state["watchdog_expired"]]) + b"\n")
    return digest.hexdigest()


def verified_attempt(directory, expected_sha256):
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ValueError("expected an independently retained receipt SHA-256")
    path = directory / RECEIPT
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("pilot receipt differs from its expected SHA-256")
    receipt = json.loads(raw, object_pairs_hook=unique_fields)
    if not isinstance(receipt, dict) or type(receipt.get("schema_version")) is not int:
        raise ValueError("expected a pilot receipt object")
    attempt_id = receipt["attempt_id"]
    if (not isinstance(attempt_id, str) or str(UUID(attempt_id)) != attempt_id
            or receipt["source_dirty"] is not False
            or not re.fullmatch(r"[0-9a-f]{40}", receipt["source_commit"])):
        raise ValueError("comparison requires a clean, identified source attempt")

    replay = verify_bundle(directory)
    verify_runtime(directory, receipt)
    outputs = receipt["outputs_sha256"]
    actions = [
        [row["action"], row["duration_wall_s"], row["command"]]
        for row in checked_rows(directory, "pilot/pilot.jsonl", outputs) if row["event"] == "action_start"
    ]
    groups = {
        group: fingerprint({name: digest for name, digest in outputs.items() if name.startswith(group + "/")})
        for group in ("pilot", "evaluator")
    }
    summary = {
        "attempt_id": attempt_id,
        "receipt_sha256": expected_sha256,
        "source_commit": receipt["source_commit"],
        "input_inventory_sha256": fingerprint(receipt["inputs_sha256"]),
        "world": receipt["world"],
        "runtime": receipt["runtime"],
        "pilot_outputs_sha256": groups["pilot"],
        "evaluator_outputs_sha256": groups["evaluator"],
        "requested_actions_sha256": fingerprint(actions),
        "applied_controls_sha256": control_fingerprint(
            checked_rows(directory, "evaluator/pilot-motion.jsonl", outputs)
        ),
        "replay": replay,
    }
    samples = list(checked_rows(directory, "evaluator/evaluation.jsonl", outputs))
    if path.read_bytes() != raw:
        raise ValueError("pilot receipt changed during replay or comparison")
    return summary, samples


def pose_discrepancy(reference, candidate):
    """Compute observed deltas on the same evaluator sampling grid."""
    return {
        "samples": len(reference),
        "max_position_delta_m": max(
            math.dist(left["truth_position_m"], right["truth_position_m"])
            for left, right in zip(reference, candidate, strict=True)
        ),
        "max_heading_delta_rad": max(
            abs(math.remainder(right["truth_yaw_rad"] - left["truth_yaw_rad"], math.tau))
            for left, right in zip(reference, candidate, strict=True)
        ),
    }


def comparison(reference, candidate):
    left, left_samples = reference
    right, right_samples = candidate
    if left["attempt_id"] == right["attempt_id"]:
        raise ValueError("comparison requires two distinct attempts")
    left_grid = [row["sim_time_s"] for row in left_samples]
    right_grid = [row["sim_time_s"] for row in right_samples]
    paired = {
        "requested_actions_match": left["requested_actions_sha256"] == right["requested_actions_sha256"],
        "applied_controls_match": left["applied_controls_sha256"] == right["applied_controls_sha256"],
        "evaluator_steps_match": left_grid == right_grid,
    }
    return {
        "schema_version": 1,
        "kind": "webots_pilot_comparison",
        "scope": "simulation_only",
        "reference": left,
        "candidate": right,
        "runtime_differences": sorted(
            key for key in left["runtime"].keys() | right["runtime"].keys()
            if left["runtime"].get(key) != right["runtime"].get(key)
        ),
        "alignment": paired,
        "pose_discrepancy": pose_discrepancy(left_samples, right_samples) if all(paired.values()) else None,
        "physical_qualification": "pending",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--reference-receipt-sha256", required=True)
    parser.add_argument("--candidate-receipt-sha256", required=True)
    args = parser.parse_args()
    try:
        reference = verified_attempt(args.reference, args.reference_receipt_sha256)
        candidate = verified_attempt(args.candidate, args.candidate_receipt_sha256)
        sys.stdout.buffer.write(canonical(comparison(reference, candidate)) + b"\n")
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        parser.exit(1, f"pilot comparison failed ({exc})\n")


if __name__ == "__main__":
    main()
