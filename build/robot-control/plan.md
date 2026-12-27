---
artifact: implementation-plan
revision: 1
acceptance: candidate-review
---

# Robot control implementation plan

This plan owns the technical choices for the robot control core. Behavior and acceptance live in the feature specification; requirements are referenced by ID. `README.md`, `AGENTS.md`, `docs/` and `config/` stay the authority for the architecture, the hardware profile and the evaluation protocol.

## Implementation targets and direct path

**Component and consumers.** `src/home_bot/control.py` implements RC-FR-001 through RC-FR-008 as one dependency-free Python module. Its consumers are the HTTP server (`src/home_bot/server.py`), which parses operator and pilot commands, the Webots controller and the simulation helpers, which sample the latch, compute wheel speeds and update odometry, and the control tests. It uses `RobotConfig` from `src/home_bot/config.py` for every limit.

**Current and target implementation.** The implementation is Python 3.11 or newer using `dataclasses`, `math` and `typing`; the CI matrix runs 3.11, 3.12 and 3.13. This is the accepted implementation decision; no port is planned.

**Reuse.** The profile loader owns the limits, and the module adds no state beyond the latch and the odometry record.

**Direct path and state.** `Command.parse` validates each field in a fixed order and returns an immutable command; `wheel_speeds` is a pure function of a command and the profile; `CommandLatch` keeps one command and two deadlines; `Odometry` keeps the pose and the previous wheel angles. Nothing is written and no clock is read: the callers pass the simulation and wall times in.

**Layer dispositions.**

| Layer | Disposition | Duty |
| --- | --- | --- |
| Command validation | Retain | RC-FR-001 to RC-FR-005. |
| Wheel kinematics | Retain | RC-FR-006. |
| Dead-man latch | Retain | RC-FR-007. |
| Odometry | Retain | RC-FR-008. |
| Profile loading, server, simulator, pilot tools, Android and firmware | Preserve as an external boundary | Owned by their own modules and documentation. |

**Objective and preserved acceptance.** Preserve every requirement. An invalid or out-of-range command must never reach an actuator, an expired command must never move the robot, and odometry must never use simulator truth; any doubt fails closed.

**Unresolved decisions and local discretion.** Local discretion covers helper names and the order of independent field checks, which only changes which of several simultaneous defects is reported. Four observations are left to the owner and are recorded rather than changed. First, after an expiry the latch keeps the command stopped but its expired flag follows the clocks alone, so a caller that watches the flag can see it return to false when a clock moves backwards even though the motion stays stopped. Second, the initial deadlines of the latch are both negative infinity, so each is redundant with the other and neither alone is observable. Third, a boolean time to live is refused by the range check rather than by a type check. Fourth, the default time to live appears twice, in the command and in the latch constructor, besides the profile value that the parser uses, so changing one does not change the others.

## Public interface

Other code relies on these names and formats.

- **Names.** `Command`, `Command.parse(data, config)`, `EXPRESSIONS`, `wheel_speeds(command, config)`, `CommandLatch` with `accept` and `sample`, and `Odometry` with `update`. Other names are private.
- **Command format.** The version 1 JSON object of RC-FR-001 to RC-FR-005, carried by the HTTP API.
- **Units.** Meters, seconds and radians throughout.
- **Error text.** The messages quoted in the feature specification, which the server returns to clients and tests match by substring.
- **Change gate.** The `Core checks` workflow runs `tests/`, which includes the specification cases, and a step in the same job checks the specification layout and onboarding record on Python 3.12.

## Prior-art decisions

Validating a whole command before it takes effect, bounding it with a lease and deriving wheel speeds from differential-drive kinematics are the standard way to keep a remote-controlled robot safe, and the exact constant-curvature arc is the standard odometry update for a differential drive. No code is copied. The dual-clock expiry is this project's own rule.
