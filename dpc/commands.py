"""The command framework experiments are written in.

Modelled on FTCLib's command-based structure, the same one your 22581 Into the
Deep autos use (FiveSpecVelocity, commandHolder, FixedSequentialCommandGroup):

    FTC (Java)                             here (Python)
    ------------------------------------   --------------------------------
    new SequentialCommandGroup(a, b, c)    Sequential(a, b, c)
    new ParallelCommandGroup(a, b)         Parallel(a, b)
    new ParallelRaceGroup(a, b)            Race(a, b)
    new ParallelDeadlineGroup(d, a, b)     Deadline(d, a, b)
    new InstantCommand(mechs::clawOpen)    Instant(lambda rig: ...)
    new RunCommand(follower::update)       Run(lambda rig: ...)
    new WaitCommand(500)                   Wait(0.5)          # seconds, not ms
    new WaitUntilCommand(() -> ...)        WaitUntil(lambda rig: ...)
    new FollowPathCommand(follower, path)  RunController(ctrl, ref, ...)
    cmd.withTimeout(2000)                  cmd.with_timeout(2.0)

Every command has the FTCLib lifecycle, driven once per control tick:

    initialize(rig)          once, the tick it starts
    execute(rig)             every tick it is running, including the first
    is_finished(rig) -> bool checked after each execute
    end(rig, interrupted)    once, when it finishes or is cancelled

`rig` is the Rig below: the clock, the state estimate, the latest measurement,
and the one output, rig.u, the cart acceleration sent to the motor this tick.
If nothing sets rig.u on a tick, the motor is sent 0.

Like the FTC version, a group runs its children in order and a child that is
finished never runs again, so there is no need for the
FixedSequentialCommandGroup workaround.
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from dpc.controllers.base import Controller
from dpc.params import Params
from dpc.sensors import Measurement

# --------------------------------------------------------------------------
# The rig: what a command can see and the one thing it can set
# --------------------------------------------------------------------------


@dataclass
class Segment:
    """One stretch of an experiment run by one command, for per-segment
    scoring: so "PID 5 s, then LQR 5 s" gets a score for each."""

    label: str
    t0: float
    t1: float = math.nan
    ref: np.ndarray = field(default_factory=lambda: np.zeros(6))


class Rig:
    """The robot, as an experiment sees it. One per run.

    Commands read t, x, meas and params, and write u. They never see the true
    state: under the hardware toggle that would be cheating, and the habit
    carries straight to the bench.
    """

    def __init__(self, params: Params, dt: float):
        self.params = params
        self.dt = dt
        """s. The control period."""

        self.t = 0.0
        """s since the experiment started."""

        self.x = np.zeros(6)
        """(6,) state estimate [x, th1, th2, xdot, w1, w2]."""

        self.meas: Measurement | None = None
        """The raw measurement the estimate was built from."""

        self.ref = np.zeros(6)
        """(6,) the reference the active controller is tracking. Logged and
        used by scoring; set by RunController, or by you."""

        self.mode = "idle"
        """Label of whatever set u last, shown in the dashboard and the log."""

        self.segments: list[Segment] = []
        self.data: dict = {}
        """Scratch space shared between your commands, like a blackboard."""

        self._u: float = 0.0
        self._u_owner: str | None = None

    @property
    def u(self) -> float:
        return self._u

    def set_u(self, value: float, owner: str = "command") -> None:
        """Command the cart acceleration for this tick, in m/s^2.

        Two commands driving u on the same tick is almost always a bug (two
        controllers in a Parallel, say), so it warns. The later one wins.
        """
        if self._u_owner is not None and self._u_owner != owner:
            warnings.warn(
                f"u set by both {self._u_owner!r} and {owner!r} "
                f"at t={self.t:.3f}s; {owner!r} wins",
                stacklevel=2,
            )
        self._u = float(value)
        self._u_owner = owner
        self.mode = owner

    def _begin_tick(self, t: float, x: np.ndarray, meas: Measurement | None) -> None:
        self.t = t
        self.x = x
        self.meas = meas
        self._u = 0.0
        self._u_owner = None
        self.mode = "idle"


def _elapsed(rig: Rig, t0: float, duration: float) -> bool:
    """True on the last tick of a `duration`-second command.

    A command started at t0 executes on ticks t0, t0+dt, ... and finishes after
    executing on t0 + duration - dt, so the next command in a Sequential starts
    exactly at t0 + duration. Half a tick of slack absorbs float rounding.
    """
    return rig.t - t0 + rig.dt >= duration - 0.5 * rig.dt


# --------------------------------------------------------------------------
# The base class
# --------------------------------------------------------------------------


class Command:
    """Override any of the four lifecycle methods. All default to nothing,
    and the default command never finishes."""

    name: str = ""

    def initialize(self, rig: Rig) -> None:
        pass

    def execute(self, rig: Rig) -> None:
        pass

    def is_finished(self, rig: Rig) -> bool:
        return False

    def end(self, rig: Rig, interrupted: bool) -> None:
        pass

    @property
    def label(self) -> str:
        return self.name or type(self).__name__

    # FTCLib-style decorators ------------------------------------------------

    def with_timeout(self, seconds: float) -> Command:
        """Stop this command after `seconds` if it has not finished."""
        return Race(self, Wait(seconds))

    def until(self, condition: Callable[[Rig], bool]) -> Command:
        """Stop this command as soon as `condition(rig)` is true."""
        return Race(self, WaitUntil(condition))

    def and_then(self, *nxt: Command) -> Command:
        return Sequential(self, *nxt)

    def along_with(self, *others: Command) -> Command:
        return Parallel(self, *others)


# --------------------------------------------------------------------------
# Leaves
# --------------------------------------------------------------------------


class Instant(Command):
    """Run a function once and finish the same tick."""

    def __init__(self, fn: Callable[[Rig], None] = lambda rig: None, name: str = ""):
        self.fn = fn
        self.name = name

    def initialize(self, rig: Rig) -> None:
        self.fn(rig)

    def is_finished(self, rig: Rig) -> bool:
        return True


class Run(Command):
    """Run a function every tick, forever. Put it in a Parallel or Race next to
    something that ends, the way FiveSpecVelocity runs follower::update."""

    def __init__(self, fn: Callable[[Rig], None], name: str = ""):
        self.fn = fn
        self.name = name

    def execute(self, rig: Rig) -> None:
        self.fn(rig)


class Wait(Command):
    """Do nothing for `seconds`. Note FTCLib's WaitCommand takes ms."""

    def __init__(self, seconds: float):
        self.seconds = seconds
        self._t0 = 0.0
        self.name = f"wait {seconds:g}s"

    def initialize(self, rig: Rig) -> None:
        self._t0 = rig.t

    def is_finished(self, rig: Rig) -> bool:
        return _elapsed(rig, self._t0, self.seconds)


class WaitUntil(Command):
    """Do nothing until `condition(rig)` is true."""

    def __init__(self, condition: Callable[[Rig], bool], name: str = ""):
        self.condition = condition
        self.name = name

    def is_finished(self, rig: Rig) -> bool:
        return bool(self.condition(rig))


class Hold(Command):
    """Command a fixed cart acceleration, open loop.

    With no duration it holds forever, so pair it with a timeout, a Race or a
    WaitUntil. Useful for "push left, push right" experiments that need no
    controller at all.
    """

    def __init__(self, a: float, duration: float | None = None, name: str = ""):
        self.a = a
        self.duration = duration
        self.name = name or f"hold {a:+g} m/s²"
        self._t0 = 0.0

    def initialize(self, rig: Rig) -> None:
        self._t0 = rig.t

    def execute(self, rig: Rig) -> None:
        rig.set_u(self.a, self.label)

    def is_finished(self, rig: Rig) -> bool:
        if self.duration is None:
            return False
        return _elapsed(rig, self._t0, self.duration)


class RunController(Command):
    """Hand the cart to a controller.

    Resets the controller when it starts, calls update(t, x, ref) every tick,
    and sends the result to the motor. The controller's own clock starts at
    zero when this command starts, so a law that uses t sees time since it took
    over, not since the experiment began.

    Ends after `duration` seconds, when `until(rig)` is true, or never if
    neither is given. Records a Segment so the score can be split per
    controller.
    """

    def __init__(
        self,
        controller: Controller,
        ref: np.ndarray | Callable[[Rig], np.ndarray] | None = None,
        duration: float | None = None,
        until: Callable[[Rig], bool] | None = None,
        name: str = "",
    ):
        self.controller = controller
        self.ref = np.zeros(6) if ref is None else ref
        self.duration = duration
        self.until_fn = until
        self.name = name or type(controller).__name__
        self._t0 = 0.0
        self._seg: Segment | None = None

    def _ref(self, rig: Rig) -> np.ndarray:
        r = self.ref(rig) if callable(self.ref) else self.ref
        return np.asarray(r, dtype=float)

    def initialize(self, rig: Rig) -> None:
        if not math.isclose(self.controller.dt, rig.dt):
            raise ValueError(
                f"{self.label} was built for dt={self.controller.dt:g} s but runs "
                f"every {rig.dt:g} s; build it with dt=p.ctrl.ts from the params "
                "your experiment is given"
            )
        self._t0 = rig.t
        self.controller.reset()
        self._seg = Segment(self.label, rig.t, ref=self._ref(rig).copy())
        rig.segments.append(self._seg)

    def execute(self, rig: Rig) -> None:
        r = self._ref(rig)
        rig.ref = r
        u = self.controller.update(rig.t - self._t0, rig.x, r)
        rig.set_u(u, self.label)

    def is_finished(self, rig: Rig) -> bool:
        if self.duration is not None and _elapsed(rig, self._t0, self.duration):
            return True
        return self.until_fn is not None and bool(self.until_fn(rig))

    def end(self, rig: Rig, interrupted: bool) -> None:
        if self._seg is not None:
            self._seg.t1 = rig.t


# --------------------------------------------------------------------------
# Groups
# --------------------------------------------------------------------------


class Sequential(Command):
    """Run children one after another. A child that finishes on a tick hands
    over on the NEXT tick, like FTCLib, so every command gets at least one
    execute and the order of events in a trace is unambiguous."""

    def __init__(self, *commands: Command, name: str = ""):
        self.commands = list(commands)
        self.name = name
        self._i = 0
        self._started = False

    def initialize(self, rig: Rig) -> None:
        self._i = 0
        self._started = False

    def execute(self, rig: Rig) -> None:
        if self._i >= len(self.commands):
            return
        cur = self.commands[self._i]
        if not self._started:
            cur.initialize(rig)
            self._started = True
        cur.execute(rig)
        if cur.is_finished(rig):
            cur.end(rig, False)
            self._i += 1
            self._started = False

    def is_finished(self, rig: Rig) -> bool:
        return self._i >= len(self.commands)

    def end(self, rig: Rig, interrupted: bool) -> None:
        if interrupted and self._started and self._i < len(self.commands):
            self.commands[self._i].end(rig, True)

    @property
    def current(self) -> Command | None:
        """The child running now, for display."""
        if self._i < len(self.commands):
            return self.commands[self._i]
        return None


class _ParallelBase(Command):
    def __init__(self, *commands: Command, name: str = ""):
        self.commands = list(commands)
        self.name = name
        self._running: list[bool] = []

    def initialize(self, rig: Rig) -> None:
        self._running = [True] * len(self.commands)
        for c in self.commands:
            c.initialize(rig)

    def execute(self, rig: Rig) -> None:
        for i, c in enumerate(self.commands):
            if not self._running[i]:
                continue
            c.execute(rig)
            if c.is_finished(rig):
                c.end(rig, False)
                self._running[i] = False

    def _interrupt_rest(self, rig: Rig) -> None:
        for i, c in enumerate(self.commands):
            if self._running[i]:
                c.end(rig, True)
                self._running[i] = False

    def end(self, rig: Rig, interrupted: bool) -> None:
        self._interrupt_rest(rig)


class Parallel(_ParallelBase):
    """Run children together; finish when all of them have."""

    def is_finished(self, rig: Rig) -> bool:
        return not any(self._running)


class Race(_ParallelBase):
    """Run children together; finish when any one does, interrupting the rest."""

    def is_finished(self, rig: Rig) -> bool:
        return not all(self._running)


class Deadline(_ParallelBase):
    """Run children together; finish when the first one (the deadline) does,
    interrupting the rest."""

    def __init__(self, deadline: Command, *others: Command, name: str = ""):
        super().__init__(deadline, *others, name=name)

    def is_finished(self, rig: Rig) -> bool:
        return not self._running[0]


def controllers_in(root: Command) -> list[tuple[str, Controller]]:
    """Every controller a RunController in the tree drives, with that
    RunController's label, in tree order. Follows groups through their
    `commands`; a controller used twice is listed once."""
    out: list[tuple[str, Controller]] = []
    seen: set[int] = set()

    def walk(c: Command) -> None:
        if isinstance(c, RunController) and id(c.controller) not in seen:
            seen.add(id(c.controller))
            out.append((c.label, c.controller))
        for child in getattr(c, "commands", ()):
            walk(child)

    walk(root)
    return out


# --------------------------------------------------------------------------
# Running a tree
# --------------------------------------------------------------------------


class Scheduler:
    """Owns one command tree for one run: start, tick, cancel."""

    def __init__(self, root: Command):
        self.root = root
        self._started = False
        self.finished = False
        self.cancelled = False

    def tick(self, rig: Rig) -> None:
        if self.finished:
            return
        if not self._started:
            self.root.initialize(rig)
            self._started = True
        self.root.execute(rig)
        if self.root.is_finished(rig):
            self.root.end(rig, False)
            self.finished = True

    def cancel(self, rig: Rig) -> None:
        """Stop now. Every running command gets end(interrupted=True)."""
        if self._started and not self.finished:
            self.root.end(rig, True)
        self.finished = True
        self.cancelled = True
