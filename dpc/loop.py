"""The closed loop, one control tick at a time.

The single place the whole chain is wired together, used by both the batch
runner (tests, scripts, scoring) and the dashboard, so the two can never drift
apart. Per tick:

    1. measure      sensors.measure     angles (+noise, +quantisation), step count
    2. estimate     estimation.*        measurement -> x_hat
    3. decide       commands.Scheduler  your experiment sets rig.u from x_hat,
                                        every fidelity.control_every-th tick
    4. delay        a FIFO              hardware toggle: the command lands late
    5. actuate      motor.step          hardware toggle: jerk/accel/speed limits
    6. integrate    rk4 x substeps      the plant, with the end stops

Three clocks. The board (sensors, estimator, motor) ticks at ts; the plant
integrates at ts/substeps; the controller runs at ts * control_every, which is
slower than the board when it lives on the laptop. Its command is held between
updates.
The motor's delivered acceleration is held across the substeps, which is what
the hardware does: the step-rate timer is reloaded once per tick.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

import numpy as np

from dpc.commands import Command, Rig, Scheduler, Segment
from dpc.estimation import make_estimator
from dpc.fidelity import IDEAL, Fidelity
from dpc.model import NumericModel
from dpc.motor import MotorState
from dpc.motor import step as motor_step
from dpc.params import Params
from dpc.sensors import Measurement, measure
from dpc.simulate import integrate_accel


@dataclass(frozen=True)
class Tick:
    """Everything one control tick produced. Logged, plotted, scored."""

    t: float
    """s. Time at the START of the tick, when the measurement was taken."""
    s: np.ndarray
    """(6,) true state at t."""
    meas: Measurement
    x_hat: np.ndarray
    """(6,) what the controller was told."""
    ref: np.ndarray
    u_cmd: float
    """m/s^2 the experiment asked for this tick."""
    u_applied: float
    """m/s^2 handed to the motor this tick (u_cmd from delay_ticks ago)."""
    a_del: float
    """m/s^2 the motor actually delivered."""
    F_req: float
    tau: float
    x_count: float
    mode: str
    slipped: bool
    pinned: bool


class ClosedLoop:
    """A steppable run. start(), then step() until done, or stop()."""

    def __init__(
        self,
        model: NumericModel,
        params: Params,
        fidelity: Fidelity = IDEAL,
        substeps: int | None = None,
    ):
        self.model = model
        self.base_params = params
        self.fidelity = fidelity
        self.substeps_override = substeps
        self.done = True
        self.i = 0
        self.t_end = 0.0
        self._sched: Scheduler | None = None
        self.rig: Rig | None = None
        self.s = np.zeros(6)
        self.motor = MotorState()

    # -- configuration ---------------------------------------------------

    @property
    def params(self) -> Params:
        """What the motor and sensors see: base params under this fidelity."""
        return self.fidelity.params_for(self.base_params)

    @property
    def ts(self) -> float:
        return self.params.ctrl.ts

    @property
    def substeps(self) -> int:
        return (
            self.base_params.ctrl.substeps
            if self.substeps_override is None
            else self.substeps_override
        )

    # -- lifecycle -------------------------------------------------------

    def start(self, root: Command, s0: np.ndarray, t_end: float) -> None:
        """Begin a run from s0. Calling it again is a restart."""
        p = self.params
        self.s = np.array(s0, dtype=float)
        # Seeded from s0: a run that starts off centre must not open with a
        # counting error it never earned.
        self.motor = MotorState(x_count=float(self.s[0]))
        self.est = make_estimator(self.fidelity.estimator, p.ctrl.tau_rate)
        self.est.reset()
        self.rng = np.random.default_rng(self.fidelity.seed)
        self.fifo: deque[float] = deque([0.0] * self.fidelity.delay_ticks)
        cp = self.fidelity.control_params(p)
        self.rig = Rig(cp, cp.ctrl.ts)
        self._sched = Scheduler(root)
        self.i = 0
        self.t_end = t_end
        self.done = False

    def stop(self) -> None:
        """Cancel the experiment. Its commands get end(interrupted=True)."""
        if self._sched is not None and self.rig is not None:
            self._sched.cancel(self.rig)
        self.done = True

    @property
    def experiment_finished(self) -> bool:
        return self._sched is not None and self._sched.finished

    @property
    def segments(self) -> list[Segment]:
        return [] if self.rig is None else self.rig.segments

    # -- one tick --------------------------------------------------------

    def step(self) -> Tick:
        assert self.rig is not None and self._sched is not None, "start first"
        p = self.params
        ts, sub = p.ctrl.ts, self.substeps
        t = self.i * ts

        m = measure(t, self.s, self.motor, ts, p, self.fidelity, self.rng)
        x_hat = self.est.update(m, self.s)

        rig = self.rig
        if self.i % self.fidelity.control_every == 0:
            rig._begin_tick(t, x_hat, m)
            self._sched.tick(rig)
        u_cmd = rig.u

        self.fifo.append(u_cmd)
        u_applied = self.fifo.popleft()

        mo = motor_step(self.model, u_applied, self.s, self.motor, ts, p)

        tick = Tick(
            t=t,
            s=self.s.copy(),
            meas=m,
            x_hat=np.array(x_hat, copy=True),
            ref=np.array(rig.ref, copy=True),
            u_cmd=u_cmd,
            u_applied=u_applied,
            a_del=mo.a_del,
            F_req=mo.F_req,
            tau=mo.tau,
            x_count=m.x_count,
            mode=rig.mode,
            slipped=mo.slipped,
            pinned=mo.pinned,
        )

        self.s = integrate_accel(self.model, self.s, mo.a_del, p, ts / sub, sub)
        self.motor = mo.state
        self.i += 1

        if self._sched.finished or (self.i * ts > self.t_end + 1e-12):
            self.done = True
        return tick


# --------------------------------------------------------------------------
# Batch
# --------------------------------------------------------------------------


@dataclass
class Log:
    """A whole run as arrays, one row per control tick."""

    t: np.ndarray
    s: np.ndarray
    x_hat: np.ndarray
    ref: np.ndarray
    meas: np.ndarray
    """(n, 3) [th1, th2, x_count] as the controller saw them."""
    u_cmd: np.ndarray
    u_applied: np.ndarray
    a_del: np.ndarray
    F_req: np.ndarray
    tau: np.ndarray
    x_count: np.ndarray
    slipped: np.ndarray
    pinned: np.ndarray
    mode: list[str]
    segments: list[Segment] = field(default_factory=list)

    @property
    def a_cmd(self) -> np.ndarray:
        """Alias kept from the old Run record."""
        return self.u_cmd

    @classmethod
    def from_ticks(
        cls, ticks: list[Tick], segments: list[Segment] | None = None
    ) -> Log:
        def col(name):
            return np.array([getattr(k, name) for k in ticks])

        return cls(
            t=col("t"),
            s=np.array([k.s for k in ticks]).reshape(-1, 6),
            x_hat=np.array([k.x_hat for k in ticks]).reshape(-1, 6),
            ref=np.array([k.ref for k in ticks]).reshape(-1, 6),
            meas=np.array(
                [(k.meas.th1, k.meas.th2, k.meas.x_count) for k in ticks]
            ).reshape(-1, 3),
            u_cmd=col("u_cmd"),
            u_applied=col("u_applied"),
            a_del=col("a_del"),
            F_req=col("F_req"),
            tau=col("tau"),
            x_count=col("x_count"),
            slipped=col("slipped").astype(bool),
            pinned=col("pinned").astype(bool),
            mode=[k.mode for k in ticks],
            segments=list(segments or []),
        )


def run(
    model: NumericModel,
    s0: np.ndarray,
    command: Command,
    p: Params,
    t_end: float,
    ts: float | None = None,
    substeps: int | None = None,
    fidelity: Fidelity = IDEAL,
    until_done: bool = False,
) -> Log:
    """Run a command tree from s0 and return the whole log.

    Logs one tick per control period from t = 0 to t = t_end inclusive. With
    until_done the run instead stops on the tick after the command tree
    finishes.
    """
    if ts is not None:
        fidelity = Fidelity(**{**fidelity.__dict__, "ts": ts})
    loop = ClosedLoop(model, p, fidelity, substeps)
    loop.start(command, s0, t_end)
    n = int(round(t_end / loop.ts))
    ticks: list[Tick] = []
    for _ in range(n + 1):
        ticks.append(loop.step())
        if until_done and loop.experiment_finished:
            break
    return Log.from_ticks(ticks, loop.segments)
