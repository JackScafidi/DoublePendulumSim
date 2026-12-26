"""Where samples come from.

The dashboard consumes samples and never asks what produced them. Today that is
the closed loop in dpc/loop.py; later it is a serial port carrying frames from
the STM32. Same Sample struct, so no plot or panel changes when hardware
arrives.

SimSource is a pull model: it computes exactly the ticks the playback clock has
reached and no more. Pausing computes nothing, and a command sent mid-run lands
on the next tick.
"""

import math
import time
from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

import numpy as np

from dpc.commands import Command as Cmd
from dpc.commands import controllers_in
from dpc.controllers.base import Controller, Tunable
from dpc.fidelity import IDEAL, Fidelity
from dpc.loop import ClosedLoop
from dpc.model import NumericModel
from dpc.params import Params
from dpc.ui.sample import Command, Sample


class Source(Protocol):
    """Anything that can produce samples and accept commands."""

    def start(self, build: Callable[[], Cmd], s0: np.ndarray, t_end: float) -> None: ...
    def poll(
        self, t_playback: float, budget_s: float | None = None
    ) -> list[Sample]: ...
    def send(self, cmd: Command) -> None: ...
    def stop(self) -> None: ...


class SimSource:
    """Runs the closed loop on demand against a playback clock.

    substeps defaults to 2 rather than the library's 10: RK4 at 1 ms is already
    converged for this plant, and 2 keeps the sim at about twice real time.
    """

    def __init__(
        self,
        model: NumericModel,
        params: Params,
        substeps: int = 2,
        fidelity: Fidelity = IDEAL,
    ):
        self.loop = ClosedLoop(model, params, fidelity, substeps)
        self.cut_short = False
        """Whether the last poll ran out of budget before t_playback, so
        playback fell behind, which the UI reports."""
        self._build: Callable[[], Cmd] | None = None
        self._s0 = np.zeros(6)
        self._t_end = 0.0
        self.tuned: dict[str, float] = {}
        """"label.name" -> value set from the dashboard. Re-applied to the fresh
        controllers on every restart, so a tuned gain survives Restart."""
        self._targets: list[tuple[str, Controller]] = []

    # Pass-throughs the dashboard reads.
    params = property(lambda self: self.loop.base_params)
    substeps = property(lambda self: self.loop.substeps)
    ts = property(lambda self: self.loop.ts)
    done = property(lambda self: self.loop.done)
    n_slip = property(lambda self: self.loop.motor.n_slip)
    n_pin = property(lambda self: self.loop.motor.n_pin)
    segments = property(lambda self: list(self.loop.segments))

    @property
    def fidelity(self) -> Fidelity:
        return self.loop.fidelity

    @fidelity.setter
    def fidelity(self, f: Fidelity) -> None:
        """Takes effect at the next start or restart."""
        self.loop.fidelity = f

    @params.setter
    def params(self, p: Params) -> None:
        self.loop.base_params = p

    def start(self, build: Callable[[], Cmd], s0: np.ndarray, t_end: float) -> None:
        """`build` makes a fresh command tree; it is called again on restart
        so controllers and timers start clean."""
        self._build, self._s0, self._t_end = build, np.array(s0, float), t_end
        self.restart()

    def restart(self) -> None:
        assert self._build is not None, "start first"
        tree = self._build()
        self._targets = controllers_in(tree)
        for key in list(self.tuned):
            try:
                self._apply(key, self.tuned[key])
            except ValueError:  # the new tree has no such tunable
                del self.tuned[key]
        self.loop.start(tree, self._s0, self._t_end)

    def tunables(self) -> list[tuple[str, Tunable, float]]:
        """(label, tunable, current value) for every tunable in the loaded
        tree, one row per label and name."""
        out, seen = [], set()
        for label, ctrl in self._targets:
            for p in ctrl.tunables:
                if (label, p.name) not in seen:
                    seen.add((label, p.name))
                    out.append((label, p, float(getattr(ctrl, p.name))))
        return out

    def _apply(self, key: str, value: float) -> float:
        """Clamp to the declared range and write into every controller under
        that label. Returns the value applied."""
        label, _, name = key.rpartition(".")
        hits = [
            (c, p)
            for lab, c in self._targets
            if lab == label
            for p in c.tunables
            if p.name == name
        ]
        if not hits:
            raise ValueError(f"no tunable {key!r} in the loaded experiment")
        for c, p in hits:
            value = min(max(value, p.lo), p.hi)
            c.set_tunable(name, value)
        return value

    def stop(self) -> None:
        self.loop.stop()

    def send(self, cmd: Command) -> None:
        """Applied now, so it takes effect on the next tick computed."""
        if cmd.kind == "reset":
            self.restart()
        elif cmd.kind == "stop":
            self.stop()
        elif cmd.kind == "set_param" and cmd.name.startswith("controller."):
            key = cmd.name.removeprefix("controller.")
            self.tuned[key] = self._apply(key, cmd.value)
        elif cmd.kind == "set_param":
            target, _, name = cmd.name.partition(".")
            if target != "drive":
                raise ValueError(f"unknown command target {cmd.name!r}")
            p = self.loop.base_params
            self.loop.base_params = replace(
                p, drive=replace(p.drive, **{name: cmd.value})
            )
        else:
            raise ValueError(f"unknown command kind {cmd.kind!r}")

    def poll(self, t_playback: float, budget_s: float | None = None) -> list[Sample]:
        """Every tick from the current head up to t_playback, or as many as fit
        in `budget_s` of real time (at least one). Where a run is cut into
        polls never changes its results, only when they arrive."""
        out: list[Sample] = []
        lp = self.loop
        stop = math.inf if budget_s is None else time.perf_counter() + budget_s
        self.cut_short = False
        while not lp.done and lp.i * lp.ts <= t_playback + 1e-12:
            if out and time.perf_counter() > stop:
                self.cut_short = True
                break
            k = lp.step()
            out.append(
                Sample(
                    t=k.t,
                    th1=k.meas.th1,
                    th2=k.meas.th2,
                    x_count=k.x_count,
                    a_cmd=k.u_cmd,
                    a_del=k.a_del,
                    F_req=k.F_req,
                    tau=k.tau,
                    mode=k.mode,
                    slipped=k.slipped,
                    pinned=k.pinned,
                    truth=k.s,
                    x_hat=k.x_hat,
                    ref=k.ref,
                )
            )
        return out
