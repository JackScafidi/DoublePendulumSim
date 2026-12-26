import numpy as np
import pytest

from dpc.ui.sample import Command, Sample, SampleBuffer


def _s(t, th1=0.0, a_del=0.0, truth=True):
    return Sample(
        t=t,
        th1=th1,
        th2=0.0,
        x_count=0.0,
        a_cmd=0.0,
        a_del=a_del,
        F_req=0.0,
        tau=0.0,
        mode="idle",
        slipped=False,
        pinned=False,
        truth=np.zeros(6) if truth else None,
    )


def _at(b: SampleBuffer, t: float) -> Sample:
    """The sample in force at t, asserted to exist.

    at() returns None before the first sample, which has its own test; this
    keeps the tests about content from having to restate that.
    """
    s = b.at(t)
    assert s is not None
    return s


def test_empty_buffer():
    b = SampleBuffer()
    assert len(b) == 0
    assert b.at(0.0) is None
    assert b.t_head == 0.0


def test_append_and_head():
    b = SampleBuffer()
    for i in range(5):
        b.append(_s(i * 0.1))
    assert len(b) == 5
    assert b.t_head == pytest.approx(0.4)


def test_it_grows_past_its_initial_capacity():
    """A live hardware session runs for as long as you leave it running."""
    b = SampleBuffer(capacity=4)
    for i in range(1000):
        b.append(_s(i * 1e-3, th1=float(i)))
    assert len(b) == 1000
    assert b.window(0.0, 1.0)["th1"][-1] == pytest.approx(999.0)


def test_window_slices_by_time():
    b = SampleBuffer()
    for i in range(100):
        b.append(_s(i * 0.01, th1=float(i)))
    w = b.window(0.20, 0.30)
    assert w["th1"][0] == pytest.approx(20.0)
    assert w["th1"][-1] == pytest.approx(30.0)


def test_window_returns_every_channel():
    b = SampleBuffer()
    b.append(_s(0.0))
    w = b.window(0.0, 1.0)
    for key in (
        "t",
        "th1",
        "th2",
        "x_count",
        "a_cmd",
        "a_del",
        "F_req",
        "tau",
        "slipped",
        "truth",
    ):
        assert key in w
    assert w["truth"].shape == (1, 6)


def test_at_returns_the_sample_in_force():
    """The animation draws one sample: the most recent at or before the cursor,
    never an interpolation the simulator did not produce."""
    b = SampleBuffer()
    for i in range(10):
        b.append(_s(i * 0.1, th1=float(i)))
    assert _at(b, 0.55).th1 == pytest.approx(5.0)
    assert _at(b, 0.0).th1 == pytest.approx(0.0)
    assert _at(b, 99.0).th1 == pytest.approx(9.0)
    assert b.at(-1.0) is None


def test_absent_truth_survives_the_round_trip():
    """What hardware will deliver: measured signals, no true state."""
    b = SampleBuffer()
    b.append(_s(0.0, truth=False))
    assert _at(b, 0.0).truth is None


def test_clear_resets():
    b = SampleBuffer()
    for i in range(10):
        b.append(_s(i * 0.1))
    b.clear()
    assert len(b) == 0
    assert b.at(0.05) is None


def test_command_defaults():
    c = Command(kind="start")
    assert c.name == "" and c.value == 0.0


def _mixed(i: int) -> Sample:
    """Every field different, with truth, estimate and reference coming and
    going -- the shapes extend() has to sort into the right columns."""
    state = np.arange(6.0) + i
    return Sample(
        t=i * 1e-3,
        th1=i + 0.1,
        th2=i + 0.2,
        x_count=i + 0.3,
        a_cmd=i + 0.4,
        a_del=i + 0.5,
        F_req=i + 0.6,
        tau=i + 0.7,
        mode=f"m{i % 3}",
        slipped=i % 2 == 0,
        pinned=i % 5 == 0,
        truth=None if i % 4 == 0 else state,
        x_hat=None if i % 7 == 0 else state + 100.0,
        ref=None if i % 3 == 0 else state + 200.0,
    )


def test_extend_stores_exactly_what_append_does():
    samples = [_mixed(i) for i in range(100)]
    one, many = SampleBuffer(capacity=4), SampleBuffer(capacity=4)
    for s in samples:
        one.append(s)
    many.extend([])
    many.extend(samples[:1])
    many.extend(samples[1:90])  # several doublings in one go
    many.extend(tuple(samples[90:]))

    assert len(many) == 100
    a, b = one.window(0.0, 1.0), many.window(0.0, 1.0)
    for key in a:
        np.testing.assert_array_equal(a[key], b[key], err_msg=key)
    for i in (0, 1, 33, 99):
        p, q = _at(one, i * 1e-3), _at(many, i * 1e-3)
        assert (p.mode, p.slipped, p.pinned) == (q.mode, q.slipped, q.pinned)
        assert (p.truth is None) == (q.truth is None)


def test_a_new_run_shows_nothing_of_the_last_one():
    """clear() leaves the old numbers in memory; none may be reachable."""
    b = SampleBuffer()
    b.extend([_mixed(i) for i in range(1, 50)])
    b.clear()
    assert len(b.window(0.0, 1.0)["t"]) == 0
    b.append(_s(0.0, truth=False))
    s = _at(b, 1.0)
    assert (s.truth, s.x_hat, s.ref, s.mode) == (None, None, None, "idle")


def test_a_window_is_a_view_not_a_copy():
    """It is asked for every frame over a run of any length."""
    b = SampleBuffer()
    b.extend([_mixed(i) for i in range(50)])
    w = b.window(0.01, 0.02)
    assert all(np.shares_memory(w[k], b.window(0.0, 1.0)[k]) for k in w)
