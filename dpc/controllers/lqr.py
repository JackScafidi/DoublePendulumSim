"""LQR. Yours to write.

Delete these notes as you go. They are questions to answer, not answers.
"""

import numpy as np

from dpc.controllers.base import Controller


class LQR(Controller):
    """TODO: one sentence on the operating point this gain is designed for."""

    # Optional live tuning: list Q/R weights here to get dashboard sliders
    # (see Tunable in controllers/base.py; log=True suits weights). If K is
    # precomputed from them, override set_tunable() to recompute it.
    # tunables = (Tunable("r", default=..., lo=..., hi=..., log=True), ...)

    def __init__(self, dt: float):
        super().__init__(dt)
        # TODO: Q and R as constructor arguments.
        # TODO: derive the equations of motion yourself and linearise them
        #       about the operating point to get A, B. Remember u is cart
        #       ACCELERATION, not force (see controllers/base.py).
        # TODO: continuous or discrete design? If discrete, how do you
        #       discretise A, B at self.dt?
        # TODO: solve the Riccati equation for K. scipy.linalg has solvers;
        #       scipy is not a dependency yet, so adding it is your call.

    def reset(self) -> None:
        # TODO: is there any state here at all?
        raise NotImplementedError("LQR.reset")

    def update(self, t: float, x: np.ndarray, ref: np.ndarray) -> float:
        # TODO: u = -K (x - ref). What sign convention does K have?
        # TODO: what should happen when the state is far from the operating
        #       point and the linear model stops being true?
        raise NotImplementedError("LQR.update")
