# Decisions log

Choices made while refactoring, each with what was picked and a one-line pro
and con. Revisit any of them.

1. **Kept the plant's equations of motion (`model.py`, `dynamics.py`).**
   Pro: the sim needs a plant to run at all; it stands in for the physical rig.
   Con: you asked for EOM to be deleted; the plant's derivation is visible, so
   don't peek at it when deriving your own controller models. Deleted the
   controller-side linearisation and LQR design instead.

2. **Controller output u is cart acceleration (m/s²), not force.**
   Pro: a step/dir stepper can only be commanded in acceleration, so this is
   what the STM32 will send. Con: most textbook cart-pole derivations use force,
   so your EOM derivation needs the acceleration-input form.

3. **Interface `reset()` / `update(t, x, ref) -> u`, dt fixed in the constructor.**
   Pro: the standard discrete-time shape (Simulink, ros2_control, PX4).
   Con: a controller can't change its own rate mid-run.

4. **Estimation before the controller, saturation after it.**
   Pro: one estimator for all laws; limits live in one place. Con: a law that
   wants its own observer has to be written as an estimator, not inside the law.

5. **FTCLib-style command framework rather than a switch-case state machine.**
   Pro: matches your 22581 autos and composes (Race, Deadline, timeouts).
   Con: more classes than a single `switch (state)`; harder to see all states
   on one screen.

6. **Kept Qt + pyqtgraph instead of moving to matplotlib.** (Your call.)
   Pro: smooth 50 Hz live plots and a real 3D view. Con: heavier install than
   matplotlib.

7. **Flat dashboard style, then a pass with the taste skill.**
   Pro: no neumorphic, no preset purple: dark ink is the only accent, headings
   are sentence case at reading size, labels, values and units sit at 12-13 px,
   Public Sans first when installed. Con: Public Sans isn't bundled, so most
   machines fall back to Inter or the system sans.

8. **Hardware preset values are placeholders** (4096 cpr, 2e-4 rad noise, 1 tick delay).
   Pro: realistic enough to break a naive controller. Con: must be updated once
   encoders and MCU loop timing are chosen.

9. **Scores use the true state, not the estimate.**
   Pro: the judge can't be fooled by a bad estimator. Con: a hardware run can't
   compute the same score.

10. **Default score reference is upright (zeros) unless a RunController or the experiment sets it.**
    Pro: upright is the project's goal. Con: open-loop experiments must set
    `rig.ref` themselves (the example does).

11. **Command durations are tick-exact** (a 0.3 s Hold executes on exactly 300 ticks).
    Pro: the next step starts exactly at t0 + duration. Con: differs by one
    tick from FTCLib's WaitCommand.

12. **Framework tests are real; controller and experiment tests are skeletons** (`tests/yours/`).
    Pro: the infrastructure you build on is verified. Con: you didn't write
    those tests yourself.

13. **3D view uses pyqtgraph.opengl and adds PyOpenGL.**
    Pro: same stack, no new UI framework; falls back to a note without OpenGL.
    Con: one more dependency; doesn't render under Qt's headless platform.

14. **Ruff with E, F, W, I, B, UP rules and ruff format on the whole repo.**
    Pro: one tool for lint and format. Con: the first format pass touched most
    files.

## Docs pruning (Dec 2026)

- **Deleted `docs/superpowers/` (the Sept 2026 plans and specs).**
  Pro: they described modules that no longer exist (`control.py`,
  `estimate.py`, `linearize.py`, the controller registry, neumorphic widgets).
  Con: the reasoning behind early design choices now lives only in git history
  (`git log -- docs/superpowers`).
- **Deleted `docs/design/` (old dark and neumorphic artboards and their
  generator script).** Pro: the flat style in `dashboard-visual-design.md` is
  the only one documented. Con: no mockup files left; the dashboard itself is
  the reference.
- **Dropped `Scenario.t_end` and the dashboard's unused `fidelity_key`.**
  Pro: nothing read them since experiments set `t_max` and the fidelity toggle
  emits its key. Con: a scenario no longer carries a suggested run length.
- **Kept `viz.py`, the `Source` protocol and `View3DPanel.render_image`.**
  Pro: tested or intended seams (static plots, a future serial source, 3D
  screenshots). Con: code with no caller in the app today.
