"""Where samples come from.

The dashboard consumes samples and never asks what produced them. Today that is
the closed loop in dpc/loop.py; later it is a serial port carrying frames from
the STM32. Same Sample struct, so no plot or panel changes when hardware
arrives.

SimSource is a pull model: it computes exactly the ticks the playback clock has
reached and no more. Pausing computes nothing, and a command sent mid-run lands
on the next tick.
"""

from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

import numpy as np

from dpc.commands import Command as Cmd
from dpc.fidelity import IDEAL, Fidelity
from dpc.loop import ClosedLoop
from dpc.model import NumericModel
from dpc.params import Params
from dpc.ui.sample import Command, Sample


class Source(Protocol):
    """Anything that can produce samples and accept commands."""

    def start(self, build: Callable[[], Cmd], s0: np.ndarray, t_end: float) -> None: ...
    def poll(self, t_playback: float) -> list[Sample]: ...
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
        max_ticks_per_poll: int = 20000,
        fidelity: Fidelity = IDEAL,
    ):
        self.loop = ClosedLoop(model, params, fidelity, substeps)
        self.max_ticks_per_poll = max_ticks_per_poll
        """Cap on ticks per poll, so a large clock jump cannot freeze a
        repaint. Hitting it means playback fell behind, which the UI reports."""
        self._build: Callable[[], Cmd] | None = None
        self._s0 = np.zeros(6)
        self._t_end = 0.0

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
        self.loop.start(self._build(), self._s0, self._t_end)

    def stop(self) -> None:
        self.loop.stop()

    def send(self, cmd: Command) -> None:
        """Applied now, so it takes effect on the next tick computed."""
        if cmd.kind == "reset":
            self.restart()
        elif cmd.kind == "stop":
            self.stop()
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

    def poll(self, t_playback: float) -> list[Sample]:
        """Every tick from the current head up to t_playback."""
        out: list[Sample] = []
        lp = self.loop
        while not lp.done and len(out) < self.max_ticks_per_poll:
            if lp.i * lp.ts > t_playback + 1e-12:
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
