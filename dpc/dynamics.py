"""What is done with the equations of motion, as distinct from what they are.

`model.py` produces the terms -- M, C*qdot, G, friction. This file decides what
to solve for. That split matters here because there are two drive modes, and
they differ only in which rows are treated as known.

Written plainly -- fixed-size arrays, explicit indexing, one linear solve per
call -- because the required-force path is meant to be transcribed to C++.
"""

import numpy as np

from dpc.model import NumericModel
from dpc.params import Params


def _terms(model: NumericModel, s: np.ndarray, p: Params):
    """M and the collected right-hand-side terms h = C*qdot + G + Ffric.

    Fusing C, G and friction into one vector is safe here because nothing
    downstream needs them apart; they remain separately accessible on the model
    itself for anything that does.
    """
    qv, vv = s[0:3], s[3:6]
    M = model.M(qv, p)
    h = model.Cqd(qv, vv, p) + model.G(qv, p) + model.Ffric(vv, p)
    return M, h


# --------------------------------------------------------------------------
# Force-driven: the ideal plant. What a force actuator would give you.
# --------------------------------------------------------------------------


def accel(model: NumericModel, s: np.ndarray, F: float, p: Params) -> np.ndarray:
    """Solve M qddot = B F - C qdot - G - Ffric for all three accelerations."""
    M, h = _terms(model, s, p)
    rhs = np.array([F, 0.0, 0.0]) - h
    return np.linalg.solve(M, rhs)


def deriv(model: NumericModel, s: np.ndarray, F: float, p: Params) -> np.ndarray:
    """State derivative, in the fixed ordering: velocities then accelerations."""
    out = np.empty(6)
    out[0:3] = s[3:6]
    out[3:6] = accel(model, s, F, p)
    return out


# --------------------------------------------------------------------------
# Acceleration-driven: the stepper plant. Cart acceleration is prescribed.
# --------------------------------------------------------------------------


def link_accel_terms(t: list[float], a_cart: float) -> tuple[float, float]:
    """link_accel on the output of NumericModel.terms: the 2x2 solve written
    out by Cramer's rule. Mll is a link mass matrix, positive definite and
    well conditioned, so the closed form is as accurate as a general solver
    and several times cheaper than np.linalg.solve on plain floats."""
    _, M01, M02, M11, M12, M22, _, h1, h2 = t
    r1 = -(M01 * a_cart + h1)
    r2 = -(M02 * a_cart + h2)
    det = M11 * M22 - M12 * M12
    return (r1 * M22 - M12 * r2) / det, (M11 * r2 - M12 * r1) / det


def _scalar_terms(model: NumericModel, s: np.ndarray, p: Params) -> list[float]:
    q = (float(s[0]), float(s[1]), float(s[2]))
    v = (float(s[3]), float(s[4]), float(s[5]))
    return model.terms(q, v, p.vector())


def link_accel(
    model: NumericModel, s: np.ndarray, a_cart: float, p: Params
) -> np.ndarray:
    """Rows 2-3 of the manipulator equation, solved for the link accelerations
    with the cart acceleration taken as given:

        Mll qddot_l = -( Ml0 xddot + Cl + Gl + fl )

    Note what is absent from the right-hand side: m_cart, m_rotor, b_cart and
    c_cart appear only in row 1, so none of them reach this result. That is the
    reason for commanding acceleration rather than force -- the parameters that
    are hardest to measure stop mattering to the part of the plant the
    controller has to model.
    """
    return np.array(link_accel_terms(_scalar_terms(model, s, p), a_cart))


def required_force(
    model: NumericModel, s: np.ndarray, a_cart: float, qdd_l: np.ndarray, p: Params
) -> float:
    """Row 1, read backwards: the cart force the motor must supply to produce
    `a_cart` while the links accelerate at `qdd_l`.

        F = M00 xddot + M0l qddot_l + C0 + G0 + f0

    Never an input on this hardware -- a step/dir stepper has no force
    command -- but it is the diagnostic that step-loss detection needs.
    """
    M00, M01, M02, _, _, _, h0, _, _ = _scalar_terms(model, s, p)
    return float(M00 * a_cart + (M01 * qdd_l[0] + M02 * qdd_l[1]) + h0)


def motor_torque(F: float, p: Params) -> float:
    """Belt force converted to motor shaft torque."""
    return F * p.drive.r_pulley


def deriv_accel(
    model: NumericModel, s: np.ndarray, a_cart: float, p: Params
) -> np.ndarray:
    """State derivative with the cart acceleration prescribed.

    Same six states as the force-driven path, so the same integrator runs both.
    """
    out = np.empty(6)
    out[0:3] = s[3:6]
    out[3] = a_cart
    out[4:6] = link_accel(model, s, a_cart, p)
    return out
