"""PID. Yours to write.

Delete these notes as you go. They are questions to answer, not answers.
"""

import numpy as np

from dpc.controllers.base import Controller


class PID(Controller):
    """TODO: one sentence on what this law regulates."""

    # Optional live tuning: list gains here to get dashboard sliders for them
    # (see Tunable in controllers/base.py). Each becomes self.<name>.
    # tunables = (Tunable("kp", default=..., lo=..., hi=...), ...)

    def __init__(self, dt: float):
        super().__init__(dt)
        # TODO: gains as constructor arguments.
        # TODO: which error does a single PID act on? th1, th2, x, or a
        #       weighted mix? Is one loop enough for a double pendulum, or do
        #       you need a cascade (an outer loop on x feeding an inner loop
        #       on the angles)?
        # TODO: what state must survive between ticks (integral, previous
        #       error)?

    def reset(self) -> None:
        # TODO
        raise NotImplementedError("PID.reset")

    def update(self, t: float, x: np.ndarray, ref: np.ndarray) -> float:
        # TODO: derivative on the error or on the measurement? What happens
        #       to each when ref steps?
        # TODO: anti-windup. What should the integrator do while the motor is
        #       saturated?
        # TODO: angles near pi vs -pi: do you need to wrap the error?
        raise NotImplementedError("PID.update")
