"""How much of the real hardware the simulation pretends to have.

Two presets, chosen by the toggle in the dashboard:

    IDEAL     -- the controller sees the true state, every command is delivered
                 exactly, and nothing is late. Use it to check that a control
                 law is right before asking whether it is robust.
    HARDWARE  -- the controller sees quantised, noisy encoder angles and cart
                 position, its state comes from an estimator, its command
                 passes through the stepper's jerk, acceleration and speed
                 limits, and it runs at the laptop's rate: 250 Hz, with each
                 command landing 2 ms after the measurement it answers.

Every field is a separate switch, so a test or an experiment can turn on one
effect at a time and see exactly what it costs. The plant itself -- the
equations of motion and the end stops -- is identical under both presets:
fidelity changes what the controller sees and what the motor delivers, never
the physics.

The Hardware preset's sensor numbers come from dpc.params.Sensors, which
holds the proposed parts. LEGACY_HARDWARE keeps the pre-proposal sensors.
"""

from dataclasses import dataclass, replace
from typing import Literal

from dpc.params import LEGACY_SENSORS, Params, Sensors


@dataclass(frozen=True)
class Fidelity:
    """One set of hardware effects. The defaults are the ideal sim."""

    name: str = "ideal"

    estimator: Literal["truth", "finite_difference"] = "truth"
    """Where the controller's state vector comes from.

    "truth" hands the controller the simulator's true 6-state. Only possible in
    simulation, which is exactly why it is useful: it separates "is my control
    law right" from "is my estimate good enough".

    "finite_difference" builds the state from the measurement alone -- angles
    from the encoders, x from the step counter, rates by differencing and
    low-passing. Swap in your own estimator (a Kalman filter, say) by adding a
    class in dpc/estimation.py and a name here.
    """

    th1_cpr: int | None = None
    """Counts per revolution of the shoulder encoder. None means exact."""

    th2_cpr: int | None = None
    """Counts per revolution of the elbow encoder. None means exact. The
    elbow encoder rides on link 1, so it reads th2 - th1 and the firmware adds
    the shoulder reading back."""

    x_cpr: int | None = None
    """Counts per motor revolution of an encoder on the motor shaft. None
    means the cart position reported is the step counter."""

    angle_noise_std: float = 0.0
    """rad. Gaussian noise added to each angle before quantisation."""

    motor_limits: bool = False
    """Whether the stepper's jerk limit, acceleration ceiling, speed ceiling,
    bandwidth lag and (if enabled in Drive) slip apply. Off means the cart
    receives exactly the acceleration commanded. The end stops apply either
    way: they are part of the plant, not the motor."""

    delay_ticks: int = 0
    """Board ticks between a measurement and the motor seeing the command that
    answers it. One tick is the usual cost of "read sensors, compute, write at
    the next timer interrupt" firmware; a laptop over USB costs more."""

    control_every: int = 1
    """Board ticks per controller update. The board measures, estimates and
    steps the motor every tick; the controller runs on every control_every-th
    one and its command is held in between. 1 means the law runs on the board."""

    ts: float | None = None
    """s. Control period override. None uses Params.ctrl.ts."""

    seed: int = 0
    """Noise seed, so a restart replays the same noise and two controllers can
    be compared on identical data."""

    def params_for(self, p: Params) -> Params:
        """The parameter set the motor model should see under this fidelity.

        With limits off, the drive's ceilings are wound out to infinity and its
        lag to zero, so motor.step passes the command straight through while
        still keeping its step counter and its copy of the end stops.
        """
        out = p
        if not self.motor_limits:
            inf = float("inf")
            out = replace(
                out,
                drive=replace(
                    out.drive,
                    a_max=inf,
                    v_max=inf,
                    jerk_max=inf,
                    tau_lag=0.0,
                    slip_enable=False,
                ),
            )
        if self.ts is not None:
            out = replace(out, ctrl=replace(out.ctrl, ts=self.ts))
        return out

    def control_params(self, p: Params) -> Params:
        """The parameter set to build an experiment with: p with ctrl.ts set to
        the controller's own period, so PID(dt=p.ctrl.ts) gets the right dt."""
        ts = (p.ctrl.ts if self.ts is None else self.ts) * self.control_every
        return replace(p, ctrl=replace(p.ctrl, ts=ts))


def hardware(
    s: Sensors,
    name: str = "hardware",
    control_every: int = 4,
    delay_ticks: int = 2,
) -> Fidelity:
    """The Hardware preset for a given set of sensors.

    The timing defaults are the laptop over USB: 250 Hz, the slow end of the
    250 to 500 Hz plan, and 2 ms from measurement to motor. For a law running on
    the board, pass control_every=1, delay_ticks=1.
    """
    return Fidelity(
        name=name,
        estimator="finite_difference",
        th1_cpr=s.th1_cpr,
        th2_cpr=s.th2_cpr,
        x_cpr=s.x_cpr,
        angle_noise_std=s.angle_noise_std,
        motor_limits=True,
        delay_ticks=delay_ticks,
        control_every=control_every,
    )


IDEAL = Fidelity()

HARDWARE = hardware(Sensors())

LEGACY_HARDWARE = hardware(
    LEGACY_SENSORS, "hardware_legacy", control_every=1, delay_ticks=1
)
"""Pre-proposal sensors and a law on the board. Not in PRESETS, so the dashboard
toggle stays two-way."""

PRESETS: dict[str, Fidelity] = {f.name: f for f in (IDEAL, HARDWARE)}
