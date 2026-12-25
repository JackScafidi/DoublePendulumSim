"""The command framework: ordering, timing and cancellation."""

import numpy as np
import pytest

from dpc.commands import (
    Command,
    Deadline,
    Hold,
    Instant,
    Parallel,
    Race,
    Rig,
    Run,
    RunController,
    Scheduler,
    Sequential,
    Wait,
    WaitUntil,
)
from dpc.controllers.base import Controller
from dpc.params import Params

DT = 1e-3


class Recorder(Command):
    def __init__(self, log, name, ticks=1):
        self.log, self.name, self.ticks, self.n = log, name, ticks, 0

    def initialize(self, rig):
        self.n = 0
        self.log.append(("init", self.name))

    def execute(self, rig):
        self.n += 1

    def is_finished(self, rig):
        return self.n >= self.ticks

    def end(self, rig, interrupted):
        self.log.append(("end", self.name, interrupted))


def drive(root, ticks):
    rig, sched = Rig(Params(), DT), Scheduler(root)
    for i in range(ticks):
        rig._begin_tick(i * DT, np.zeros(6), None)
        sched.tick(rig)
    return rig, sched


def test_sequential_runs_children_in_order_one_after_another():
    log = []
    _, sched = drive(Sequential(Recorder(log, "a", 2), Recorder(log, "b", 1)), 10)
    assert log == [
        ("init", "a"),
        ("end", "a", False),
        ("init", "b"),
        ("end", "b", False),
    ]
    assert sched.finished


def test_wait_lasts_its_duration_in_ticks():
    _, sched = drive(Wait(0.5), 500)
    assert sched.finished
    _, sched = drive(Wait(0.5), 499)
    assert not sched.finished


def test_race_ends_with_the_first_and_interrupts_the_rest():
    log = []
    drive(Race(Recorder(log, "fast", 1), Recorder(log, "slow", 99)), 5)
    assert ("end", "fast", False) in log and ("end", "slow", True) in log


def test_deadline_is_set_by_its_first_child():
    log = []
    _, sched = drive(Deadline(Recorder(log, "d", 3), Run(lambda rig: None)), 5)
    assert sched.finished


def test_parallel_waits_for_every_child():
    log = []
    _, sched = drive(Parallel(Recorder(log, "a", 1), Recorder(log, "b", 4)), 3)
    assert not sched.finished


def test_cancel_interrupts_whatever_is_running():
    log = []
    rig, sched = drive(Sequential(Recorder(log, "a", 99)), 3)
    sched.cancel(rig)
    assert log[-1] == ("end", "a", True)


def test_hold_sets_u_and_nothing_means_zero():
    rig, _ = drive(Sequential(Hold(1.5, duration=0.002), Wait(1.0)), 2)
    assert rig.u == 1.5
    rig, _ = drive(Sequential(Hold(1.5, duration=0.002), Wait(1.0)), 4)
    assert rig.u == 0.0


def test_instant_and_wait_until():
    seen = []
    flag = {"go": False}
    root = Sequential(
        Instant(lambda rig: seen.append(rig.t)),
        WaitUntil(lambda rig: flag["go"]),
    )
    rig, sched = drive(root, 5)
    assert seen == [0.0] and not sched.finished


def test_with_timeout_and_until():
    _, sched = drive(Run(lambda rig: None).with_timeout(0.01), 11)
    assert sched.finished
    _, sched = drive(Run(lambda rig: None).until(lambda rig: rig.t >= 0.002), 3)
    assert sched.finished


class Echo(Controller):
    def reset(self):
        self.resets = getattr(self, "resets", 0) + 1

    def update(self, t, x, ref):
        self.t = t
        return 2.0


def test_run_controller_resets_drives_u_and_records_a_segment():
    c = Echo(DT)
    ref = np.ones(6)
    rig, sched = drive(
        Sequential(Wait(0.01), RunController(c, ref, duration=0.005)), 30
    )
    assert c.resets == 1
    assert c.t == pytest.approx(0.004)  # controller clock starts at zero
    assert sched.finished
    (seg,) = rig.segments
    assert seg.label == "Echo"
    assert seg.t1 - seg.t0 == pytest.approx(0.004)  # last tick inclusive
    assert np.array_equal(seg.ref, ref)


def test_two_commands_driving_u_on_one_tick_warns():
    with pytest.warns(UserWarning, match="u set by both"):
        drive(Parallel(Hold(1.0, name="a"), Hold(2.0, name="b")), 1)
