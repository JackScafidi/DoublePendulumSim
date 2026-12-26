"""Fixed-seed runs must reproduce a stored trajectory.

Guards the speed work on the plant integrator: any change to how the sim
computes, as opposed to what it models, has to land on the same numbers. The
golden file was recorded before the fused scalar integrator went in.

If you change the plant, the motor model, Params or a fidelity preset on
purpose, the numbers move with it. Regenerate the file with

    python tests/test_regression.py --regen

and say why in the commit.
"""

import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

from dpc.commands import Hold, Sequential, Wait
from dpc.fidelity import HARDWARE, IDEAL
from dpc.loop import run
from dpc.model import build
from dpc.params import Params

GOLDEN = Path(__file__).parent / "data" / "golden_runs.npz"
HANGING = np.array([0.0, np.pi, np.pi, 0.0, 0.0, 0.0])
BOARD = replace(HARDWARE, control_every=1, delay_ticks=1)
"""Hardware with the law on the board, the timing the file was recorded at."""
EVERY = 10
"""Keep every 10th tick: enough to catch drift, small enough to commit."""
CHANNELS = ("s", "x_hat", "meas", "u_cmd", "a_del", "F_req")


def _swing():
    return Sequential(
        Hold(-2.0, duration=0.3),
        Hold(+2.0, duration=0.3),
        Wait(1.5),
        Hold(+2.0, duration=0.3),
        Hold(-2.0, duration=0.3),
        Wait(3.0),
    )


def _wall():
    """Drive into the end stop and back: exercises impact and pinning."""
    return Sequential(Hold(+3.0, duration=1.5), Hold(-3.0, duration=0.5), Wait(1.0))


def _runs() -> dict[str, np.ndarray]:
    model, p = build(), Params()
    cases = {
        "swing_ideal": (_swing, IDEAL, 6.0),
        "swing_hardware": (_swing, BOARD, 6.0),
        "wall_hardware": (_wall, BOARD, 3.0),
    }
    out = {}
    for name, (cmd, fid, t_end) in cases.items():
        log = run(model, HANGING, cmd(), p, t_end, fidelity=fid)
        for ch in CHANNELS:
            out[f"{name}.{ch}"] = getattr(log, ch)[::EVERY]
    return out


def test_runs_match_the_golden_trajectories():
    gold = np.load(GOLDEN)
    new = _runs()
    assert sorted(gold.files) == sorted(new)
    for key, arr in new.items():
        # Float reordering in the integrator costs ~1e-13; a modelling change
        # costs orders of magnitude more.
        np.testing.assert_allclose(arr, gold[key], rtol=0, atol=1e-9, err_msg=key)


def test_the_wall_case_reaches_the_stop():
    gold = np.load(GOLDEN)
    assert np.max(gold["wall_hardware.s"][:, 0]) >= Params().x_lim - 1e-9


if __name__ == "__main__" and "--regen" in sys.argv:
    GOLDEN.parent.mkdir(exist_ok=True)
    np.savez_compressed(GOLDEN, **_runs())
    print(f"wrote {GOLDEN}")
