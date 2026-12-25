import math

import numpy as np
import pytest

from dpc import runs
from dpc.commands import Segment
from dpc.experiments import EXPERIMENTS
from dpc.fidelity import PRESETS
from dpc.loop import run
from dpc.model import ModelConfig
from dpc.model import build as build_model
from dpc.params import Params

M = build_model(ModelConfig())


@pytest.fixture(scope="module")
def log():
    exp = EXPERIMENTS["push_left_right"]
    p = Params()
    out = run(M, exp.start, exp.build(p), p, 1.0, fidelity=PRESETS["hardware"])
    # One closed segment and one still open, as a stopped run leaves it.
    out.segments = [Segment("pid", 0.0, 0.5), Segment("lqr", 0.5)]
    return out


def test_a_run_round_trips_through_a_file(log, tmp_path):
    exp = EXPERIMENTS["push_left_right"]
    r = runs.Run.from_log(log, exp.key, "hardware", exp.score(log))
    back = runs.load(runs.save(r, tmp_path / "a.npz"))
    assert (back.experiment, back.fidelity, back.created) == (
        "push_left_right",
        "hardware",
        r.created,
    )
    for k in runs.ARRAYS:
        np.testing.assert_array_equal(getattr(back, k), getattr(r, k))
    assert [g.label for g in back.segments] == ["pid", "lqr"]
    assert math.isnan(back.segments[1].t1)
    assert back.scores[0]["label"] == "whole run"
    assert back.scores[0]["max_cart_travel"] == r.scores[0]["max_cart_travel"]


def test_a_run_that_never_settles_keeps_nan(log, tmp_path):
    exp = EXPERIMENTS["push_left_right"]
    r = runs.Run.from_log(log, exp.key, "ideal", exp.score(log))
    r.scores[0]["settle_time"] = math.nan
    back = runs.load(runs.save(r, tmp_path / "b.npz"))
    assert math.isnan(back.scores[0]["settle_time"])


def test_default_path_and_newest_first(log, tmp_path, monkeypatch):
    monkeypatch.setattr(runs, "RUNS_DIR", tmp_path)
    a = runs.save(runs.Run.from_log(log, "e", "ideal", created="2026-12-25T01:00:00"))
    b = runs.save(runs.Run.from_log(log, "e", "ideal", created="2026-12-25T02:00:00"))
    assert a.name == "20261225-010000_e_ideal.npz"
    assert runs.saved(tmp_path) == [b, a]


def test_a_file_from_another_format_is_refused(log, tmp_path):
    path = runs.save(runs.Run.from_log(log, "e", "ideal"), tmp_path / "c.npz")
    with np.load(path) as f:
        data = dict(f)
    data["meta"] = np.array(str(data["meta"]).replace('"format": 1', '"format": 99'))
    np.savez(path, **data)
    with pytest.raises(ValueError, match="format"):
        runs.load(path)
