---
schema_version: 1
document_id: home-bot/robot-control
role: feature
feature_id: robot-control
revision: 1
target_status: mature-complete-product
approval_status: proposed
artifact_acceptance: candidate-review
delivery_status: designed-only
delivery_evidence: []
qualifiers: [living-spec-paradigm, brownfield-characterized]
---

# Robot control: validated commands, wheel speeds, the dead-man latch and odometry

This feature characterizes the control core shared by the simulator, the operator panel and the pilot tools. It describes `src/home_bot/control.py` as it behaves today, including its error messages, which the HTTP server and tests match by text. All quantities are in meters, seconds and radians. The hardware profile (`RobotConfig`) supplies the limits and is itself unspecified here; the cases use its default values.

## Product description

Home Bot is a simulated home inspection robot driven by a versioned JSON command: a forward speed, a turn rate, a pan and a tilt angle, a screen expression, a short text and a time to live. Nothing may reach the actuators without passing the validation, so a malformed, out-of-range or non-finite value is refused as a whole rather than clamped. A command that omits a motion field stops that motion instead of reusing an old value.

A command is also a lease. A dead-man latch keeps the last accepted command only until its time to live runs out on either the simulation clock or the real clock, so a paused simulator, an accelerated run or a stalled client all end in a stop, and a stop is never revived by a clock that moves backwards. Wheel speeds are derived from the command by differential-drive kinematics and scaled together when a wheel would exceed its limit, which keeps the curvature of a turn. Odometry integrates wheel feedback only, never simulator truth.

## Actors and acceptance scenarios

| Story | Actor and outcome | Independent acceptance scenarios |
| --- | --- | --- |
| RC-US1 | An operator or model sends a command safely | AS1: an invalid or out-of-range command is refused with a reason. AS2: an omitted motion field means stop. AS3: the screen text and expression are bounded. |
| RC-US2 | The robot stops when control is lost | AS1: the motion stops when the time to live elapses on either clock. AS2: an expired command stays stopped. AS3: the gimbal and screen state are kept when the motion stops. |
| RC-US3 | The simulator drives and tracks the robot | AS1: a command maps to left and right wheel speeds. AS2: a saturated turn keeps its curvature. AS3: wheel feedback gives a position and heading estimate. |

## Functional requirements

| ID | Required observable behavior |
| --- | --- |
| RC-FR-001 | A command is a JSON object whose `version` is the integer 1 (not a boolean, a float or text), otherwise `Command must be a JSON object` or `version must be 1`, and which has only the fields `version`, `linear_mps`, `angular_rps`, `pan_rad`, `tilt_rad`, `expression`, `text` and `ttl_ms`, otherwise `Unknown command fields`. Parsing returns an immutable command, does not change its input and every refusal is a `ValueError`. |
| RC-FR-002 | `linear_mps`, `angular_rps`, `pan_rad` and `tilt_rad` default to 0.0 when omitted. A given value is an integer or a float that is finite and not a boolean, otherwise `<field> must be finite`, and lies, inclusive, within the hardware profile's range, otherwise `<field> must be in [<low>, <high>]`: plus or minus the maximum linear speed, plus or minus the maximum angular rate, the pan range and the tilt range. Values are stored as floats. |
| RC-FR-003 | `expression` defaults to `neutral` and is one of `neutral`, `happy`, `curious` and `sleepy`, otherwise `expression must be one of ('neutral', 'happy', 'curious', 'sleepy')`. |
| RC-FR-004 | `text` defaults to `HELLO` and is a string of at most 48 characters, each a printable ASCII character from space to tilde, otherwise `text must contain at most 48 printable ASCII characters`. The empty string is allowed. |
| RC-FR-005 | `ttl_ms` defaults to the profile's command time to live and is an integer (not a boolean) from 50 to 1000 inclusive, otherwise `ttl_ms must be an integer from 50 to 1000`. |
| RC-FR-006 | The left and right wheel speeds are `(v − ω·t/2)/r` and `(v + ω·t/2)/r` for linear speed `v`, turn rate `ω`, track width `t` and wheel radius `r`. When either magnitude exceeds the maximum wheel speed (the maximum linear speed over `r`), both are divided by the same factor so the larger equals the maximum, which preserves their ratio and so the curvature; speeds below the maximum are never scaled. |
| RC-FR-007 | A new latch holds a stopped default command (with the time to live it was given) and reports it as expired. Accepting a command stores it and sets its deadline to its time to live on both the simulation clock and the wall clock. Sampling returns the held command and whether it has expired, which is when the simulation time is at or past its deadline or the wall time is at or past its deadline. Once an expiry has been sampled, the held command has zero linear speed and zero turn rate and keeps its pan, tilt, expression, text and time to live; it stays stopped when a later sample has earlier clock values, although the expired flag then reflects the clocks alone. Accepting another command starts a new lease. |
| RC-FR-008 | Odometry starts at the origin with no previous reading, and its first update only records the wheel angles. Each later update takes the change of each wheel angle times the wheel radius, the distance as their mean and the turn as the right minus the left change over the track width, and moves the position along the exact constant-curvature arc, with the chord shortened by `sin(turn/2)/(turn/2)` and directed along the heading plus half the turn; a turn below `1e-10` counts as a straight line. The heading is normalized to the interval from minus π (exclusive) to π after every update, and the latest wheel angles are kept. |

## Success criteria

| ID | Observable measure |
| --- | --- |
| RC-SC-001 | Every independent case in the robot-control test contract passes. |

## Boundaries

The feature does not load or validate the hardware profile, run the simulator or the web server, move real actuators, estimate pose from the camera or the phone's sensors, or decide how the pilot or operator chooses a command. The HTTP API that carries commands, the Webots controller, the Android and firmware parts and the pilot tools are specified by their own documentation and tests.
