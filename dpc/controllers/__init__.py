"""Control laws: one class per file, all with the same shape.

    base.py  the contract (read this first)
    pid.py   yours to write
    lqr.py   yours to write
    mpc.py   yours to write

Controllers are not picked in the dashboard any more. Experiments are, and an
experiment decides which controller runs when (see dpc/experiments.py).

This package is destined for the MCU, so keep it free of dpc.ui imports and
of Python tricks that will not survive being rewritten in C++.
"""

from dpc.controllers.base import Controller

__all__ = ["Controller"]
