"""What the 3D view draws, and where each part sits for a given state.

Nothing here knows about Qt. RigGeometry is a drawing description, not a
physical model: the plant never reads it. When the params' link 1 length
matches the CAD in dpc/assets/rig, the view draws those STLs; otherwise it
draws placeholder boxes at the nominal lengths (the legacy preset, say).

To drop in new CAD, replace the STLs and dimensions.json in dpc/assets/rig
(same frames, see its README.md) and update params.py; test_params checks the
two agree.

World frame: x along the rail, y across it (toward the viewer is -y), z up.
The pendulum swings in the x-z plane, so a link at angle th points along
(sin th, 0, cos th) -- the model's (rail, vertical) convention with y added.

Mesh frames, for placeholders and STL alike:
    rail   world frame (placeholders: centred on the origin, length along x)
    base   world frame, fixed parts; STL only
    cart   its origin sits at (x, 0, cart_z); the joint is at `pivot` from it
    link   origin at its own pivot, extending along +z
"""

import json
import math
import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from dpc.params import Params

RIG_DIR = Path(__file__).parent / "assets" / "rig"
"""CAD of the proposed build: one STL per moving group plus dimensions.json."""


@dataclass(frozen=True)
class RigGeometry:
    """Dimensions in metres, plus optional STL meshes that replace the boxes."""

    rail_len: float
    l1: float
    l2: float
    cart_size: tuple[float, float, float] = (0.09, 0.06, 0.04)
    """(length along x, width along y, height along z)."""

    rail_section: float = 0.02
    """Square rail profile edge, e.g. 2020 extrusion."""

    link_section: tuple[float, float] = (0.012, 0.006)
    """(width in the swing plane, thickness along y)."""

    pivot: tuple[float, float] = (-0.045, 0.0)
    """(y, z) of the cart joint relative to the cart origin. Negative y puts
    the links in front of the cart, between it and the default camera."""

    elbow_dy: float = -0.01
    """y offset of link 2 from link 1, so the two do not intersect."""

    cart_z: float = 0.0
    """m. Height of the cart's origin above the world origin."""

    cart_stl: str | None = None
    link1_stl: str | None = None
    link2_stl: str | None = None
    rail_stl: str | None = None
    base_stl: str | None = None
    stl_scale: float = 1e-3
    """Metres per STL unit. CAD exports are usually millimetres."""

    @classmethod
    def from_params(cls, p: Params) -> "RigGeometry":
        """The CAD if it fits the params' link 1, else placeholder boxes."""
        n = p.nominal
        cad = rig_frames()
        if cad is not None and abs(cad["l1"] - n.l1) < 1e-3:
            return cls.cad(p, cad)
        return cls(
            rail_len=n.rail_len, l1=n.l1, l2=n.l2, cart_size=(n.cart_len, 0.06, 0.04)
        )

    @classmethod
    def cad(cls, p: Params, frames: dict | None = None) -> "RigGeometry":
        """The STLs in RIG_DIR, posed by the frames in its dimensions.json."""
        f = frames or rig_frames()
        if f is None:
            raise FileNotFoundError(RIG_DIR / "dimensions.json")
        n = p.nominal
        return cls(
            rail_len=n.rail_len,
            l1=f["l1"],
            l2=n.l2,
            cart_size=(n.cart_len, 0.06, 0.04),
            pivot=(0.0, 0.0),
            elbow_dy=0.0,
            cart_z=f["cart_z"],
            **{
                f"{k}_stl": str(RIG_DIR / f"{_STL_FILE.get(k, k)}.stl")
                for k in STL_PARTS
            },
        )


STL_PARTS = ("rail", "base", "cart", "link1", "link2")
_STL_FILE = {"base": "base_static"}


def rig_frames(path: Path = RIG_DIR / "dimensions.json") -> dict | None:
    """Cart height and link 1 length (m) from the CAD's frame origins.

    dimensions.json gives each group's frame origin in the world at home, in
    mm: the cart's sits on the shoulder axis and link 2's on the elbow, so
    their heights give cart_z and l1 directly.
    """
    if not path.exists():
        return None
    d = json.loads(path.read_text())
    z = {k: d[k]["frame_origin_in_world_mm"][2] * 1e-3 for k in ("cart", "link2")}
    return {"cart_z": z["cart"], "l1": z["link2"] - z["cart"]}


# -- poses -------------------------------------------------------------------


def _rot_y(th: float) -> np.ndarray:
    """Rotation taking +z to (sin th, 0, cos th)."""
    c, s = math.cos(th), math.sin(th)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])


def _pose(rot: np.ndarray, pos) -> np.ndarray:
    m = np.eye(4)
    m[:3, :3] = rot
    m[:3, 3] = pos
    return m


def poses(state, geom: RigGeometry) -> dict[str, np.ndarray]:
    """4x4 world transforms of cart, link1 and link2.

    `state` needs only [x, th1, th2] in its first three entries, so the (6,)
    true state works as is. Angles are absolute, so link 2's orientation is
    th2 and only its attachment point depends on link 1.
    """
    x, th1, th2 = (float(v) for v in state[:3])
    py, pz = geom.pivot
    pivot = np.array([x, py, geom.cart_z + pz])
    elbow = pivot + geom.l1 * np.array([math.sin(th1), 0.0, math.cos(th1)])
    elbow[1] += geom.elbow_dy
    return {
        "cart": _pose(np.eye(3), (x, 0.0, geom.cart_z)),
        "link1": _pose(_rot_y(th1), pivot),
        "link2": _pose(_rot_y(th2), elbow),
    }


def tip(state, geom: RigGeometry) -> np.ndarray:
    """World position of the free end of link 2."""
    return poses(state, geom)["link2"] @ np.array([0.0, 0.0, geom.l2, 1.0])


# -- meshes ------------------------------------------------------------------


def box(lo, hi) -> tuple[np.ndarray, np.ndarray]:
    """Axis-aligned box between corners lo and hi, as (vertices, faces)."""
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    v = np.array(
        [[x, y, z] for z in (z0, z1) for y in (y0, y1) for x in (x0, x1)], dtype=float
    )
    f = np.array(
        [
            [0, 2, 1],
            [1, 2, 3],
            [4, 5, 6],
            [5, 7, 6],
            [0, 1, 4],
            [1, 5, 4],
            [2, 6, 3],
            [3, 6, 7],
            [0, 4, 2],
            [2, 4, 6],
            [1, 3, 5],
            [3, 7, 5],
        ]
    )
    return v, f


def merge(*meshes) -> tuple[np.ndarray, np.ndarray]:
    """Concatenate (vertices, faces) pairs into one mesh."""
    vs, fs, n = [], [], 0
    for v, f in meshes:
        vs.append(v)
        fs.append(f + n)
        n += len(v)
    return np.vstack(vs), np.vstack(fs)


def part_meshes(geom: RigGeometry) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """(vertices, faces) for each part in its own frame. `base` only with STL."""
    cl, cw, ch = geom.cart_size
    r = geom.rail_section / 2.0
    half = geom.rail_len / 2.0 + cl / 2.0
    stop = (0.008, 0.05, 0.05)

    def link(length):
        w, t = geom.link_section
        return box((-w / 2, -t / 2, 0.0), (w / 2, t / 2, length))

    placeholder = {
        "rail": merge(
            box((-half, -r, -r), (half, r, r)),
            *(
                box(
                    (s * half - stop[0] / 2, -stop[1] / 2, -stop[2] / 2),
                    (s * half + stop[0] / 2, stop[1] / 2, stop[2] / 2),
                )
                for s in (-1, 1)
            ),
        ),
        "cart": box((-cl / 2, -cw / 2, -ch / 2), (cl / 2, cw / 2, ch / 2)),
        "link1": link(geom.l1),
        "link2": link(geom.l2),
    }
    out = {}
    for k in STL_PARTS:
        path = getattr(geom, f"{k}_stl")
        if path:
            out[k] = load_stl(path, geom.stl_scale)
        elif k in placeholder:
            out[k] = placeholder[k]
    return out


_TRI = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")])


def load_stl(path, scale: float = 1e-3) -> tuple[np.ndarray, np.ndarray]:
    """Read a binary or ASCII STL into (vertices (N,3), faces (M,3)).

    Vertices are not deduplicated: every triangle gets its own three, which
    is what flat shading wants anyway. `scale` converts file units to metres.
    """
    data = Path(path).read_bytes()
    count = struct.unpack_from("<I", data, 80)[0] if len(data) >= 84 else -1
    if len(data) == 84 + 50 * count:
        tris = np.frombuffer(data, _TRI, count, offset=84)["v"].reshape(-1, 3)
    else:
        words = data.decode("ascii", "replace").split()
        tris = np.array(
            [words[i + 1 : i + 4] for i, w in enumerate(words) if w == "vertex"],
            dtype=float,
        )
    v = tris.astype(float) * scale
    return v, np.arange(len(v)).reshape(-1, 3)
