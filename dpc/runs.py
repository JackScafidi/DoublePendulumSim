"""Saved runs: one finished experiment in one file, loaded back to compare.

A run file is a compressed NumPy archive (.npz). The per-tick arrays are stored
as arrays and everything else (experiment, fidelity, when, segments, scores) as
one JSON string under "meta", so a file opens with nothing but NumPy:

    >>> import numpy as np, json
    >>> f = np.load("runs/20261225-031500_pid_then_lqr_hardware.npz")
    >>> f["t"], f["s"], json.loads(str(f["meta"]))["scores"]

Save from the dashboard (Save run) or from a script:

    tree = exp.build(HARDWARE.control_params(p))
    log = run(model, s0, tree, p, exp.t_max, fidelity=HARDWARE)
    save(Run.from_log(log, exp.key, "hardware", exp.score(log)))
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from dpc.commands import Segment

if TYPE_CHECKING:
    from dpc.scoring import Score

RUNS_DIR = Path(__file__).resolve().parent.parent / "runs"
"""Where runs are saved unless a path is given. Git-ignored."""

FORMAT = 1
"""Bumped if the file layout changes, so an old file fails loudly."""

ARRAYS = ("t", "s", "x_hat", "ref", "u_cmd", "a_del", "x_count")
"""Per-tick channels kept in a file. s is the true state, x_hat what the
controller saw, u_cmd what it asked for and a_del what the motor gave."""


@dataclass
class Run:
    """One run, as saved. Arrays are one row per control tick."""

    experiment: str
    fidelity: str
    created: str
    """ISO 8601 local time the run was saved."""
    t: np.ndarray
    s: np.ndarray
    x_hat: np.ndarray
    ref: np.ndarray
    u_cmd: np.ndarray
    a_del: np.ndarray
    x_count: np.ndarray
    segments: list[Segment] = field(default_factory=list)
    scores: list[dict] = field(default_factory=list)
    """Score blocks as plain dicts (whole run first, then one per segment)."""

    @property
    def label(self) -> str:
        return f"{self.experiment} · {self.fidelity} · {self.created[11:19]}"

    @property
    def filename(self) -> str:
        stamp = self.created[:19].replace("-", "").replace(":", "").replace("T", "-")
        return f"{stamp}_{self.experiment}_{self.fidelity}.npz"

    @classmethod
    def from_log(
        cls,
        log,
        experiment: str,
        fidelity: str,
        scores: list[Score] | None = None,
        created: str | None = None,
    ) -> Run:
        """From a loop.Log, or anything with the same array attributes."""
        if is_dataclass(scores):  # a score function that returned one block
            scores = [scores]
        return cls(
            experiment=experiment,
            fidelity=fidelity,
            created=created or datetime.now().isoformat(timespec="seconds"),
            **{k: np.asarray(getattr(log, k), float) for k in ARRAYS},
            segments=list(getattr(log, "segments", [])),
            scores=[
                sc if isinstance(sc, dict) else asdict(sc)
                for sc in scores or []
                if isinstance(sc, dict) or is_dataclass(sc)
            ],
        )


def _finite(x):
    """JSON has no NaN; settle time is NaN when a run never settles."""
    if isinstance(x, float) and not math.isfinite(x):
        return None
    if isinstance(x, dict):
        return {k: _finite(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_finite(v) for v in x]
    if isinstance(x, np.generic):
        return _finite(x.item())
    return x


def _nan(x):
    return math.nan if x is None else x


def save(run: Run, path: str | Path | None = None) -> Path:
    """Write the run and return where it went (RUNS_DIR/<run.filename> by
    default)."""
    path = Path(path) if path is not None else RUNS_DIR / run.filename
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = {
        "format": FORMAT,
        "experiment": run.experiment,
        "fidelity": run.fidelity,
        "created": run.created,
        "segments": [
            {"label": g.label, "t0": g.t0, "t1": g.t1, "ref": list(map(float, g.ref))}
            for g in run.segments
        ],
        "scores": run.scores,
    }
    np.savez_compressed(
        path,
        meta=np.array(json.dumps(_finite(meta))),
        **{k: getattr(run, k) for k in ARRAYS},
    )
    return path


def load(path: str | Path) -> Run:
    with np.load(Path(path), allow_pickle=False) as f:
        meta = json.loads(str(f["meta"]))
        if meta.get("format") != FORMAT:
            raise ValueError(f"{path}: run format {meta.get('format')}, need {FORMAT}")
        arrays = {k: f[k] for k in ARRAYS}
    return Run(
        experiment=meta["experiment"],
        fidelity=meta["fidelity"],
        created=meta["created"],
        **arrays,
        segments=[
            Segment(g["label"], g["t0"], _nan(g["t1"]), np.array(g["ref"]))
            for g in meta["segments"]
        ],
        scores=[{k: _nan(v) for k, v in sc.items()} for sc in meta["scores"]],
    )


def saved(folder: str | Path = RUNS_DIR) -> list[Path]:
    """Run files in a folder, newest first."""
    return sorted(Path(folder).glob("*.npz"), reverse=True)
