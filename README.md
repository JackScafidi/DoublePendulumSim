# Double pendulum on a cart

Simulator and controls playground for a double inverted pendulum on a
stepper-driven cart.

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,ui]"
dpc-dash            # the dashboard
pytest -q           # tests
ruff check dpc tests && ruff format --check dpc tests
```

## Where your code goes

| File | What you write |
|---|---|
| `dpc/controllers/pid.py`, `lqr.py`, `mpc.py` | Your control laws. Contract in `controllers/base.py`. |
| `dpc/experiments.py` | Experiments: command trees that sequence controllers. They appear in the dashboard's experiment picker. |
| `tests/yours/` | Your tests (skeletons now). |
| `dpc/estimation.py` | A Kalman filter or observer, if you want one. |

Framework: `dpc/commands.py` (command classes, FTCLib-style), `dpc/loop.py`
(the closed loop), `dpc/fidelity.py` (Ideal vs Hardware), `dpc/scoring.py`.

See `docs/REVIEW.md` for how the code is laid out and `docs/DECISIONS.md` for
the choices behind it.
