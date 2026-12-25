"""MPC. Yours to write.

Delete these notes as you go. They are questions to answer, not answers.
"""

import numpy as np

from dpc.controllers.base import Controller


class MPC(Controller):
    """TODO: one sentence on the cost and constraints this law optimises."""

    # Optional live tuning: list weights here to get dashboard sliders
    # (see Tunable in controllers/base.py). Override set_tunable() if a
    # change must rebuild anything precomputed.
    # tunables = (Tunable("q_th1", default=..., lo=..., hi=..., log=True), ...)

    def __init__(self, dt: float):
        super().__init__(dt)
        # TODO: horizon length, Q, R, terminal cost.
        # TODO: prediction model. Linear (from your own linearisation) or
        #       nonlinear? At what step size does it predict?
        # TODO: constraints worth writing down: rail travel (Params.x_lim),
        #       acceleration ceiling (Drive.a_max), speed ceiling (Drive.v_max).
        # TODO: solver. A QP solver (OSQP, cvxpy) or your own? None is a
        #       dependency yet.
        # TODO: can it solve inside one control period (self.dt)? On the
        #       STM32?

    def reset(self) -> None:
        # TODO: warm start state?
        raise NotImplementedError("MPC.reset")

    def update(self, t: float, x: np.ndarray, ref: np.ndarray) -> float:
        # TODO: solve, apply the first input, shift the horizon.
        raise NotImplementedError("MPC.update")
