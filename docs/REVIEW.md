# Review and refactor plan (Dec 2026)

## What was here

A well-built base sim: SymPy-derived equations of motion (`model.py`), a
stepper-driven plant that takes cart acceleration (`dynamics.py`), a motor
model with jerk/accel/speed limits, lag and slip (`motor.py`), inelastic end
stops (`rail.py`), fixed-step RK4 (`simulate.py`) and a PySide6 + pyqtgraph
dashboard with a neumorphic theme. 246 tests, all green.

On top of that sat the parts Jack wants to write himself: PID, cascade PID and
LQR controllers, a finite-difference linearisation and an LQR design module.

Problems found:

- The closed loop was written twice (`simulate.run` and `ui/source.py`), so a
  change to one could silently diverge from the other.
- Controllers were the thing you picked in the UI; there was no way to sequence
  them, so "PID for 5 s then LQR" was impossible.
- The controller contract took a raw `Measurement` and did estimation inside
  each law, so every controller re-implemented rate estimation.
- Sensors were exact even though the docstring promised noise and
  quantisation; there was no single switch between "ideal" and "like the
  hardware".
- `.gitignore` still listed Simulink artefacts from an earlier build.

## How the FTC 22581 Into the Deep autos are structured

`FiveSpecVelocity`, `FourSpecAuto` and friends use FTCLib's command-based
pattern: `schedule(...)` a few background `RunCommand`s (odometry update, lift
PID update) next to one `FixedSequentialCommandGroup` of steps. Each step is a
`FollowPathCommand`, an action group from `commandHolder` (`InstantCommand`s,
short `WaitCommand`s), or a `WaitUntilCommand` gate on robot state
(`follower.getVelocity().getMagnitude() < 0.8 && x > 25`). An older,
commented-out version used a `switch (pathState)` with a path timer. The
command style is the one in use and is what this refactor copies.

## What changed

| Area | Now |
|---|---|
| Controllers | `controllers/base.py` defines `reset()` / `update(t, x, ref) -> u`. `pid.py`, `lqr.py`, `mpc.py` are skeletons with TODO questions. Old laws, linearisation and LQR design deleted. |
| Experiments | `commands.py` is an FTCLib-shaped framework (Sequential, Parallel, Race, Deadline, Instant, Run, Wait, WaitUntil, Hold, RunController, `.with_timeout()`, `.until()`). `experiments.py` is Jack's file: `@experiment` functions that return a command tree. One working open-loop example. |
| Loop | `loop.py` is the one closed loop: measure, estimate, decide, delay, actuate, integrate. Batch runs and the dashboard both use it. |
| Fidelity | `fidelity.py`: Ideal (true state, perfect actuator) vs Hardware (encoder quantisation and noise, finite-difference estimator, motor limits, one-tick delay). |
| Estimation | `estimation.py`: `TruthEstimator` and `FiniteDifferenceEstimator` behind one interface, ready for a Kalman filter. |
| Scoring | `scoring.py`: settle time, max/RMS/final angle error, max cart travel, control effort, rail contact; whole run plus one block per controller segment. |
| Dashboard | Experiment picker, Run / Stop / Restart, Ideal / Hardware toggle, live score, estimate traces, 2D / 3D views, flat style replacing neumorphic. |
| 3D | `ui/panels/view3d.py` + `geometry.py`: pyqtgraph GL view with placeholder shapes; drop in STL meshes via `RigGeometry`. |
| Tooling | Ruff lint + format, GitHub Actions CI (lint, tests). |

## Physical parameters the sim hard-codes

All in `dpc/params.py`. These were the pre-hardware values; they are now the
`LEGACY` preset, and the defaults follow the hardware proposal (see
DECISIONS.md 21 to 29 and `dpc/assets/rig/README.md`).

- Masses: cart 0.30 kg, rotor equivalent J/r² 1.33 kg, link 1 0.075 kg, link 2 0.045 kg
- Links: l1 = l2 = 0.20 m, COM 0.12 m and 0.10 m, I1 3.0e-4, I2 1.5e-4 kg m²
- Rail 1.00 m travel, cart 0.09 m long
- Drive: 20T GT2 pulley (r = 6.4 mm), NEMA-17 200 steps, TMC2209 x16 microstepping, 0.40 N m holding torque derated to 50 %, a_max 10 m/s², v_max 0.5 m/s, jerk 200 m/s³, 3 ms lag
- Control period 1 ms (`Control.ts`)
- Hardware preset (`dpc/fidelity.py`): 4096-count encoders (AS5600 class), 2e-4 rad noise, one tick of delay
