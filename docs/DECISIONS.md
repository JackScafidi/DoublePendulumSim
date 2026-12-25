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

## Sim speed

Hardware mode at the dashboard's 2 substeps went from 3.9x to 17.6x real time,
and at the library's 10 substeps from 0.8x to 7.8x (6 s run, same machine).
Almost all of a tick was the plant: 4 numpy term calls and a numpy solve per
RK4 stage. A fixed-seed run matches the old code to 6e-13 and every
measurement, estimate and command is unchanged (`tests/test_regression.py`).

15. **One fused, scalar evaluation of the model terms** (`NumericModel.terms`,
    lambdified with shared subexpressions into plain floats) beside the numpy
    per-term functions. Pro: one call per derivative instead of four. Con: two
    numeric views of the same equations, though both come from one symbolic model.

16. **Link accelerations by a closed-form 2x2 solve** instead of
    `np.linalg.solve`. Pro: several times cheaper on floats. Con: rounds
    differently at about 1e-16; fine because the link mass matrix can't go
    singular.

17. **The closed loop integrates with `simulate.integrate_accel` on Python
    floats**; `rk4_step` stays for the force-driven path and the tests. Pro: no
    six-element arrays allocated per stage. Con: the RK4 formula is written twice.

18. **Regression check at atol 1e-9, not bit-for-bit.** Pro: survives harmless
    float reordering and platform maths libraries. Con: a change smaller than
    1e-9 would slip through.

19. **Golden file is regenerated by hand** (`python tests/test_regression.py
    --regen`) when the plant, Params or a preset changes on purpose. Pro: a
    deliberate step, so drift can't sneak in. Con: one extra step when you change
    the model.

20. **No Numba or C extension.** Pro: no new dependency, code stays plain
    Python. Con: leaves maybe another 2-3x on the table; worth it only if MPC
    rollouts need the plant thousands of times per tick.

## Live tuning (Dec 2026)

- **Live tuning is declared on the controller (`tunables`, a tuple of `Tunable`), not configured in the UI.**
  Pro: the law owns its own ranges, and the same list maps onto what the
  MCU's serial link may write. Con: one more class attribute to learn; a
  value only gets a slider if you list it.
- **Each tunable is a plain attribute (`self.kp`), written between ticks through `set_tunable()`.**
  Pro: no getters, reads the same as hand-written C; override to recompute
  a derived gain. Con: a law that copies the value into something else must
  override `set_tunable()` or the slider looks dead.
- **Sliders are grouped and addressed by the RunController's label** (`controller.PID.kp`).
  Pro: "PID, then LQR" gets two groups, and the key goes down the existing
  `set_param` Command path like the drive constants. Con: two RunControllers
  with the same label share one set of sliders; name them to split them.
- **Tuned values survive Restart and the fidelity toggle, and clear when you run a different experiment.**
  Pro: tune, restart, compare without losing your place. Con: they live
  only in memory; use the card's copy button to paste them into code.
- **The source clamps to the declared range**, not just the slider.
  Pro: the same check the firmware will need, so a bad serial write cannot
  send a wild gain. Con: an out-of-range value from code is silently
  clamped rather than rejected.
- **The demo controller (`Shake`) lives in `dpc/demo.py`, registered from the dashboard, not in `experiments.py` or `controllers/`.**
  Pro: your files stay yours; it is open-loop and clearly not a control law.
  Con: the demo experiment only appears in the dashboard, not in a batch
  run that imports `dpc.experiments` alone.
- **The Tuning card is hidden when nothing in the experiment declares tunables.**
  Pro: no layout change for experiments without them. Con: you only discover
  it once a controller declares something (the demo shows it).
