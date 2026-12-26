# Double pendulum on a cart

Simulator and controls playground for a double inverted pendulum on a
stepper-driven cart. The plant, motor, sensors and dashboard are built; the
control laws and the experiments that sequence them are yours to write.

## Run it

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,ui]"
dpc-dash            # the dashboard (or: python -m dpc.ui.app)
dpc-dash --perf     # how fast it runs here, as a short report
pytest -q           # tests
ruff check dpc tests && ruff format --check dpc tests
```

The first start derives the equations of motion with SymPy and caches them in
`dpc/.derivation_cache/`, so it is slow once and fast after that. CI runs the
same ruff and pytest commands on every push and pull request.

## The dashboard

The top strip holds what you choose:

- **Experiment.** A picker listing every `@experiment` in
  `dpc/experiments.py`. Hover an entry to see its docstring. Picking one shows
  its start state and note; nothing runs until you press Run.
- **Ideal | Hardware.** Ideal gives the controller the true state and delivers
  every command exactly. Hardware gives it quantised, noisy encoder readings of
  both angles and the cart position through a finite-difference estimator, and
  applies the stepper's jerk, acceleration and speed limits. It also runs the
  controller at the laptop's pace: 250 Hz, with each command landing 2 ms late.
  The plant physics is the same in both. Switching restarts the loaded run.
  Presets live in `dpc/fidelity.py`; the Hardware numbers follow the proposed
  parts, and its noise and timing are estimates until measured on the bench.
- **Run / Stop / Restart.** Run starts the selected experiment from t = 0.
  Stop ends it and tells the running commands they were interrupted. Restart
  rebuilds the loaded experiment (fresh controllers) and runs it again.
- **Save run / Compare.** Once a run ends, Save run writes it to `runs/`
  (states, estimates, commands, scores, experiment, Ideal or Hardware, and
  when). Compare opens a window that overlays any saved runs on shared axes
  with their scores side by side, whole run or per controller segment, so a
  PID, LQR and MPC run can be judged on the same plots. `dpc/runs.py` saves
  and loads the same files from a script.

Below that, side by side: the rig in **2D | 3D**, four live plots on one
shared time axis (link angles, cart position, commanded vs delivered
acceleration, motor torque), and an inspector with three tabs: **Score** (the
experiment's note, then the whole run and one block per controller segment),
**Live** (a readout of the active command and state) and **Parameters**
(editable drive limits and the plant constants). In Hardware mode a dashed
trace in the same colour is the state estimate. The timeline along the bottom
pauses, scrubs and changes playback speed.

## What's yours to fill in

| File | What you write |
|---|---|
| `dpc/controllers/pid.py`, `lqr.py`, `mpc.py` | Your control laws, as skeletons with TODO questions. Each subclasses `Controller` from `controllers/base.py`: `reset()` and `update(t, x, ref) -> u`, where u is cart acceleration in m/s². |
| `dpc/experiments.py` | Your experiments. Each is a function decorated with `@experiment(label, start=..., t_max=...)` that returns a command tree, and it shows up in the dashboard's picker. One open-loop example works now; commented-out PID/LQR/MPC examples are there to uncomment once your controllers exist. |
| `tests/yours/` | Your tests for the controllers and experiments. Skipped skeletons now; delete the skip once a test is real. |
| `dpc/estimation.py` | Optional: a Kalman filter or observer, added beside the existing estimators and named in `dpc/fidelity.py`. |

The equations of motion in `dpc/model.py` and `dpc/dynamics.py` are the
simulated plant, not a model for your controllers. Derive your own.

Live tuning: give a controller a `tunables = (Tunable(...), ...)` list (see
`controllers/base.py`) and the dashboard's Tuning card gets a slider per entry
that retunes it mid-run. The "Tuning demo" experiment (`dpc/demo.py`) shows it.

## How the framework fits together

- `dpc/commands.py`: the command framework, shaped like FTCLib's. Leaves are
  `Instant`, `Run`, `Wait`, `WaitUntil`, `Hold` (open-loop acceleration) and
  `RunController`; groups are `Sequential`, `Parallel`, `Race` and `Deadline`;
  any command takes `.with_timeout()` and `.until()`.
- `dpc/loop.py`: the one closed loop, used by the dashboard and the tests:
  measure, estimate, decide, delay, actuate, integrate.
- `dpc/scenarios.py`: named start states (`hanging`, `upright`, `nudged`,
  `folded`, `flat`) for `@experiment(start=...)`.
- `dpc/scoring.py`: settle time, angle error, cart travel, control effort and
  rail contact.
- `dpc/params.py`: every physical constant in one place.
- `dpc/viz.py`: static matplotlib plots of a finished run.

`docs/REVIEW.md` explains the layout and how it came about,
`docs/DECISIONS.md` lists the choices behind it with pros and cons, and
`docs/dashboard-visual-design.md` records the dashboard's style values.
