# Home Bot · Follow one simulator command and one camera frame

You can check the controller on a laptop with Python alone. With Webots you
can also see what the simulated phone sees. Neither exercise needs a phone,
a microcontroller or a connected robot.

## Start with a clock test

Use Python 3.11 or later. Run both commands from the repository root.
The [Python package](../pyproject.toml) has no runtime dependencies.

```sh
python scripts/build_worlds.py --check
python -m unittest discover -s tests -v
```

Look for `Worlds and screen texture are current`, then an `OK` test summary.
The first command compares three generated worlds with the
[generator](../scripts/build_worlds.py) and checks for the screen texture.
If it names a stale world, compare your [configuration](../config/robot.json)
and generated files before regenerating anything. The tests use local
fixtures, including a temporary loopback server.

Find `test_watchdog_stops_in_fast_simulation` in the
[control tests](../tests/test_control.py). It submits a command at simulation
time zero. Only 20 milliseconds of wall time pass across this example.

| Simulation time | Forward target | Pan target | Expired |
| --- | --- | --- | --- |
| 0.200 s | 0.1 m/s | 1 rad | No |
| 0.401 s | 0 m/s | 1 rad | Yes |

The default command lifetime is 400 ms. Either the simulation clock or the
monotonic wall clock can expire motion. The second row shows why a fast
simulation can stop even while a human is holding a control. Expiry keeps
the head and display settings. Wheel velocity can take time to reach zero.

## Inside the interactive world

```mermaid
flowchart TD
    Input["Panel or pilot CLI"] -->|Command| Server["Loopback HTTP server"]
    Server -->|Latest valid request| Queue["Mailbox"]
    Queue --> Latch["CommandLatch and wheel targets"]
    Keys["Webots keyboard"] --> Latch
    Latch --> Model["Simulated wheels, head and screen"]
    Model --> Sensors["Wheel and head feedback, IMU and camera"]
    Sensors --> State["Controller state and wheel odometry"]
    State -->|Latest state or paired frame| Server
    Server -->|Observation| Input
```

1. The [server](../src/home_bot/server.py) validates a complete command and
   stores the latest pending one with its receipt time. HTTP 202 means the
   command entered the mailbox. Check feedback to see what actually happened.
2. On each Webots step the [simulation loop](../src/home_bot/simulation.py)
   consumes the pending command, handles keyboard input and samples the
   [control logic](../src/home_bot/control.py). Only the simulation thread
   talks to Webots devices.
3. The server caches the latest state on each step. When a camera frame
   arrives it also keeps that frame and its matching state together.
   The [pilot CLI](../scripts/robot.py) asks for that pair, so a newer wheel
   reading cannot silently replace the one captured with the image.

## Save a first observation

With Webots R2025a installed, open the
[inspection room](../sim/webots/worlds/inspection_room.wbt) and play in
real-time mode. Wait for the panel at <http://127.0.0.1:8765/> to show a
camera image. From the repository root, use a fresh run directory.

```sh
python scripts/robot.py --run-dir artifacts/first-look observe
```

The command reads without requesting motion. It prints the paths of a
160 × 240 PNG and matching JSON file, then leaves a record in `pilot.jsonl`.
Open both files. Compare the scene with `gimbal_rad` and `sim_time_s`.
`odometry` estimates travel from wheel rotation relative to the initial pose.
The [coordinate frame guide](architecture.md#coordinate-frames) explains how
the moving phone's axes differ from the chassis axes.

If the connection fails, check the Webots controller console, Python
selection and default port 8765. The smoke world runs without the operator
server. A “camera not ready” response means the first paired frame is
missing. Resume simulation and wait for the camera before retrying.

## What this exercise establishes

The Python tests check command handling, observation pairing and replay
logic. The [Webots smoke test](validation.md#replayable-smoke-evidence)
exercises simulated motion and rendering. The [pilot protocol](experiment-protocol.md)
keeps evaluator world coordinates out of pilot observations. For hands-on
simulation continue with the [operator manual](pilot-manual.md).

The [target system](architecture.md#target-system) assigns perception to
the Pixel and actuator timing to the Mega. The desktop path above uses
neither. Physical calibration, the phone-to-controller link and autonomous
navigation need separate evidence.
