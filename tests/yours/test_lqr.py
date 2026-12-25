"""LQR tests. Yours to write. Delete the skip once a test is real."""

import pytest

pytestmark = pytest.mark.skip(reason="TODO: write once LQR exists")


def test_linearisation_matches_finite_differences_of_the_plant():
    # TODO: compare your A, B to central differences of dpc.dynamics.deriv_accel
    pass


def test_closed_loop_eigenvalues_are_stable():
    # TODO
    pass


def test_balances_from_nudged_in_the_hardware_sim():
    # TODO
    pass
