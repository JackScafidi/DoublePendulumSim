"""PID tests. Yours to write. Delete the skip once a test is real."""

import pytest

pytestmark = pytest.mark.skip(reason="TODO: write once PID exists")


def test_reset_clears_internal_state():
    # TODO
    pass


def test_proportional_term_sign():
    # TODO: which way should u push for a positive th1 error? (see base.py)
    pass


def test_integrator_does_not_wind_up_while_saturated():
    # TODO
    pass


def test_balances_from_nudged_in_the_ideal_sim():
    # TODO: run an experiment with dpc.loop.run and check the score
    pass
