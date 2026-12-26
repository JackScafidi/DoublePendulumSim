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

## Matching the sim to the hardware proposal

21. **Defaults are now the proposed build; the old values are the `LEGACY` preset** (`dpc/params.py`, `PRESETS`).
    Pro: the sim answers questions about the rig you will build. Con: anything
    tuned on the old numbers behaves differently until you switch to `LEGACY`.

22. **Masses, COMs and inertias come straight from the CAD** (`dpc/assets/rig/dimensions.json`, printed PETG links).
    Pro: one source, and `test_params_match_the_cad` fails if the two drift.
    Con: CAD counts printed parts solid, so the cart and hubs read high until
    weighed.

23. **m_rotor 1.33 → 0.229 kg**: 17HS19 rotor 82 g cm² over r = 6.366 mm (0.202) plus the 27 g belt loop.
    Pro: the old value implied a rotor about 7x a real NEMA-17. Con: the belt
    term assumes it moves rigidly with the cart (no stretch).

24. **r_pulley 6.4 → 6.366 mm** (20 teeth x 2 mm / 2π); **tau_hold 0.40 → 0.41 N m** (0.59 N m at 2.0 A, driver at 1.4 A); **v_max 0.5 → 0.7 m/s**.
    Pro: datasheet and proposal values. Con: a_max stays at 10 m/s², a
    conservative guess; the torque budget would allow more.

25. **End stops are the bumpers (±484 mm, rail_len 0.968); the ±440 mm firmware limit is `Nominal.x_soft`, not enforced.**
    Pro: the plant stops where the hardware physically stops, and your code
    owns the soft limit like the firmware will. Con: nothing stops a
    controller that ignores `x_soft` before it hits the bumper.

26. **Hardware preset: per-joint encoders and a cart encoder** (`Sensors` in params.py: 8192 shoulder, 16384 elbow, 16384 on the motor shaft). `Fidelity.encoder_cpr` became `th1_cpr` / `th2_cpr` / `x_cpr`.
    Pro: matches the AMT102-V and two MT6701s; x now follows the real cart
    when steps are lost. Con: renamed a Fidelity field; `LEGACY_HARDWARE`
    keeps the old sensors but isn't on the dashboard toggle.

27. **The elbow reading is relative**: measured th2 = measured th1 + quantised (th2 - th1).
    Pro: that's how a sensor riding on link 1 works, so shoulder error carries
    into th2 as it will on the bench. Con: noise is one figure (2e-4 rad) for
    all sensors, not per-part.

28. **3D view draws the CAD STLs when params' l1 matches the CAD, else placeholder boxes.** Joint frames come from dimensions.json (shoulder 120 mm up, elbow at l1); base_static (motor, feet, box) is drawn too. STLs kept as exported, 1.5 MB, not decimated.
    Pro: dropping in new CAD is copy files + update params. Con: the repo
    carries 1.5 MB of meshes; legacy params still show boxes.

29. **Re-recorded `tests/data/golden_runs.npz` for the new hardware parameters and sensors.**
    Before re-recording, the `LEGACY` params under Ideal reproduced the old
    `swing_ideal` run to 6e-13, so the plant code is unchanged. Pro: the
    regression guard now protects the build you'll use. Con: the old golden
    trajectories are only in git history.

## Saved runs and Compare (Dec 2026)

- **A run file is one compressed NumPy archive (`.npz`): arrays as arrays, everything else as one JSON string.**
  Pro: no new dependency, exact floats, opens with `np.load` alone. Con: not
  readable in Excel or MATLAB without a line of Python to convert.
- **Files store the true state, estimate, reference, commanded and delivered acceleration, step count and the score blocks, not every Log column.**
  Pro: what comparing laws needs, files stay small. Con: torque, F_req, slip
  and per-tick mode are left out; add them to `ARRAYS` in `dpc/runs.py` if
  you want them.
- **Scores are saved with the run, computed when it is saved.**
  Pro: Compare shows them instantly and they record what the score function
  said at the time. Con: change a score function and old files keep the old
  numbers.
- **Save writes straight to `runs/` (git-ignored) with a timestamped name, no file dialog.**
  Pro: one click per run while tuning. Con: no naming at save time; the file
  name is the time, experiment and fidelity.
- **Save is offered only once a run has ended (done or stopped).**
  Pro: a saved file is a whole run, never a half-written one. Con: you can't
  snapshot a long run mid-way without stopping it.
- **Compare is its own window, not a dashboard panel.**
  Pro: no change to the live layout, so the dashboard revamp can place or
  restyle it freely. Con: a second window to manage.
- **Compare overlays true-state signals (both link angles, cart position, commanded acceleration).**
  Pro: the same signals the scores judge, so the plot and the table agree.
  Con: the estimate isn't overlaid; open a run in the dashboard for that.

30. **Dashboard revamp: dark, docked layout after Foxglove and Rerun.**
    Top bar (experiment, Ideal/Hardware, Run/Stop/Restart), rig view and a
    single plot column on one shared time axis, an inspector with Score, Live,
    Gains and Parameters tabs, and one timeline bar across the bottom. Pro:
    one place for each kind of thing, no duplicated readouts, plots line up in
    time. Con: the inspector shows one tab at a time, so score and live values
    are no longer visible together.

## Hardware-mode drift after the push demo (Dec 2026)

In Hardware mode "Push left, then right" left the cart creeping at 0.07 m/s
after the first brake, while Ideal came to rest. Cause: the motor's jerk limit
ramped from the bandwidth lag's output instead of from its own previous value,
so the 200 m/s^3 limit and the 3 ms lag compounded into a 57 m/s^3 ramp. That
was a bug. The fix gives the step generator its own ramp state (`a_gen`), so
the ramp runs at `jerk_max` and the lag only adds delay. The leftover drift,
A^2 / J = 0.02 m/s for a 2 m/s^2 pulse, is expected: a jerk-limited ramp loses
a little velocity on every edge of an open-loop command, and a closed-loop
controller corrects it. Tests: `test_jerk_limit_ramps_at_jerk_max_with_the_lag_on`
and `test_a_symmetric_pulse_drifts_only_by_the_jerk_ramps`. Golden runs
re-recorded: only the Hardware cases moved, Ideal is unchanged.

- **The jerk limit acts on the generator's own rate, ahead of the lag.**
  Pro: `jerk_max` means what it says, and it matches how a step generator
  ramps its rate before the driver's bandwidth smooths it. Con: one more
  number in `MotorState` to carry over to the firmware.
- **Kept the open-loop demo as is, no drift compensation.**
  Pro: it shows honestly what an unregulated acceleration command does on a
  real drive. Con: the Hardware run ends about 4 cm left of where Ideal does.

## Latest CAD: stress pass and MGN12 rail (Dec 2026)

31. **Cart 0.261 → 0.353 kg and end stops ±484 → ±470 mm (rail_len 0.940)** from the stress-analysis CAD (stronger belt clamp, gusset, thicker end brackets) and the switch to a 1000 mm MGN12 rail with an MGN12H carriage. The cart's COM and inertia don't enter the planar model, so only `m_cart` and `rail_len` change. `x_soft` stays 0.44. Golden runs re-recorded.
    Pro: the sim tracks the parts you'll build. Con: the cart is still counted solid, so it reads high until weighed.

32. **Rail friction stays at zero (`Friction.c_cart`), with the MGN12's "well under 1 N" noted on the field.** Friction is part of the plant, which is the same in Ideal and Hardware mode, and the fitter owns it.
    Pro: keeps "fidelity changes sensing and actuation, never the physics" and doesn't guess a number. Con: Hardware mode still has no rail friction until you measure it with a pull test and set it.

## Hardware mode at the laptop's rate (Dec 2026)

33. **Hardware mode runs the controller at 250 Hz with 2 ms from measurement to motor; the board still ticks at 1 kHz.** `Fidelity.control_every` (4) and `delay_ticks` (2) replace the old 1 kHz, one-tick timing in #8. 250 Hz is the slow end of the 250 to 500 Hz laptop plan. Build experiments with `fidelity.control_params(p)` so `p.ctrl.ts` is the controller's own period (the dashboard does), and RunController refuses a law built for another dt.
    Pro: gains tuned here are tuned for the laptop loop, and moving the law onto the board is two numbers. Con: a steady rate, so the occasional 10 ms Windows stall isn't modelled.

## Dashboard speed and the 3D freeze (Dec 2026)

What went wrong, the numbers and the sources are in
[PERFORMANCE.md](PERFORMANCE.md).

34. **The 3D view is a native child window (`QOpenGLWindow`), not a `QOpenGLWidget`.**
    Pro: plot repaints no longer drag the whole window through OpenGL, and a
    2D-only session never opens it. Con: no widget can be drawn on top of the
    3D view (menus and other windows are fine).

35. **Vsync off for the 3D view, and PyOpenGL's per-call error check off.**
    Pro: the window never waits for the display or the GPU between calls. Con:
    it relies on the desktop to prevent tearing, and a bad GL call after
    startup fails quietly.

36. **Plots thinned to the lowest and highest sample per pixel.** Bins sit on
    absolute time, so traces slide instead of shimmering, and no spike is lost.
    Pro: the same picture from a tenth of the points. Con: the curves hold
    thinned data; read raw samples from the buffer or a saved run.

37. **Each 1.6 px trace is drawn as two 1 px lines.** Pro: Qt has a fast path
    for those, about ten times cheaper. Con: custom paint code, traces very
    slightly heavier, and it needs pyqtgraph 0.14 (what you already have).

38. **The plot panel does its own repaints and axis ranges.** Pro: exactly one
    window repaint a frame. Con: anything new on those four plots has to go
    through `PlotPanel`, or it shows up a frame late.

39. **The sim stays on the GUI thread, with 10 ms a frame to spend.** Pro: no
    locks, the same results to the last bit, and your controllers stay plain
    Python. Con: one `update()` call that takes 100 ms still holds the window
    for 100 ms. A slow MPC plays in slow motion and the timeline says "falling
    behind"; if that gets annoying, a separate process is the next step.

40. **Kept pyqtgraph for 3D rather than moving to VTK, vispy or pygfx.** Pro: no
    new dependency, and drawing the rig was never the slow part. Con: plain
    shading only.

41. **CI runs the dashboard on Windows too, with software OpenGL.** Pro: the
    freeze showed up there and a repeat would as well. Con: a slower CI run,
    and no real GPU, so it can't vouch for a graphics driver.
