"""Door and gate hinge motion, in Skyrim space, then as an Unreal mesh-component delta.

The streamed reference transform is where the nif root sits. Skyrim opens a door by rotating (or sliding) a child
node; the exported mesh is that nif in its closed rest pose. Given the closed hinge (R0, h0) and the current hinge
(R1, h1), both in world space:

    D = R1 * R0^-1
    R_local = Rref^-1 * D * Rref
    t_local = Rref^-1 * (D * (pref - h0) + h1 - pref)

R_local / t_local move a vertex that lives in reference space. The Unreal component sits under an actor that already
applies A = C * Rref * F (F = diag(1, -1, 1), the Blender mirror), so the component's own delta is F * R_local * F
and F * t_local, times 1.4287 cm per Skyrim unit.

A closed sample (state 3) replaces the baseline. Until one arrives, the baseline rotation is the reference rotation
and the hinge is not allowed to translate, which is the right guess when the nif rest pose is the closed door.
"""
import math

from bridge_layout import STATE_CLOSED, STATE_NONE

U = 1.4287
F = (1.0, -1.0, 1.0)
IDENT = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]


def mat_mul(a, b):
    return [sum(a[r * 3 + k] * b[k * 3 + c] for k in range(3)) for r in range(3) for c in range(3)]


def mat_T(a):
    return [a[0], a[3], a[6], a[1], a[4], a[7], a[2], a[5], a[8]]


def mat_vec(a, v):
    return (a[0] * v[0] + a[1] * v[1] + a[2] * v[2],
            a[3] * v[0] + a[4] * v[1] + a[5] * v[2],
            a[6] * v[0] + a[7] * v[1] + a[8] * v[2])


def mat_to_quat(m):
    tr = m[0] + m[4] + m[8]
    if tr > 0:
        s = math.sqrt(tr + 1.0) * 2
        w = 0.25 * s
        x = (m[7] - m[5]) / s
        y = (m[2] - m[6]) / s
        z = (m[3] - m[1]) / s
    elif m[0] > m[4] and m[0] > m[8]:
        s = math.sqrt(1.0 + m[0] - m[4] - m[8]) * 2
        w = (m[7] - m[5]) / s
        x = 0.25 * s
        y = (m[1] + m[3]) / s
        z = (m[2] + m[6]) / s
    elif m[4] > m[8]:
        s = math.sqrt(1.0 + m[4] - m[0] - m[8]) * 2
        w = (m[2] - m[6]) / s
        x = (m[1] + m[3]) / s
        y = 0.25 * s
        z = (m[5] + m[7]) / s
    else:
        s = math.sqrt(1.0 + m[8] - m[0] - m[4]) * 2
        w = (m[3] - m[1]) / s
        x = (m[2] + m[6]) / s
        y = (m[5] + m[7]) / s
        z = 0.25 * s
    n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    return (x / n, y / n, z / n, w / n)


def quat_to_mat(x, y, z, w):
    return [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
            2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
            2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]


def qnlerp(a, b, t):
    if a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3] < 0:
        b = (-b[0], -b[1], -b[2], -b[3])
    q = [a[i] + (b[i] - a[i]) * t for i in range(4)]
    n = math.sqrt(sum(c * c for c in q)) or 1.0
    return tuple(c / n for c in q)


def local_delta(Rref, R0, h0, R1, h1, pref):
    """(R_local, t_local) in Skyrim reference space. Rotations are row-major 3x3."""
    D = mat_mul(R1, mat_T(R0))
    Rt = mat_T(Rref)
    R_local = mat_mul(Rt, mat_mul(D, Rref))
    swung = mat_vec(D, (pref[0] - h0[0], pref[1] - h0[1], pref[2] - h0[2]))
    t_world = (swung[0] + h1[0] - pref[0], swung[1] + h1[1] - pref[1], swung[2] + h1[2] - pref[2])
    return R_local, mat_vec(Rt, t_world)


def apply_local(R_local, t_local, v):
    r = mat_vec(R_local, v)
    return (r[0] + t_local[0], r[1] + t_local[1], r[2] + t_local[2])


def ue_delta(R_local, t_local, unit=U):
    """Component translation in centimetres and quaternion (x, y, z, w)."""
    RF = [R_local[r * 3 + c] * F[r] * F[c] for r in range(3) for c in range(3)]
    t = (F[0] * t_local[0] * unit, F[1] * t_local[1] * unit, F[2] * t_local[2] * unit)
    return t, mat_to_quat(RF)


def nearly_identity(trans, quat, pos_eps=0.05, ang_deg=0.25):
    if trans[0] * trans[0] + trans[1] * trans[1] + trans[2] * trans[2] > pos_eps * pos_eps:
        return False
    w = min(1.0, abs(quat[3]))
    return math.degrees(2.0 * math.acos(w)) < ang_deg


class DoorTrack:
    """One reference. push() takes stream samples; component() is the mesh delta at time `now`."""

    def __init__(self):
        self.have_closed = False
        self.R0 = None
        self.h0 = None
        self.Rref = IDENT[:]
        self.pref = (0.0, 0.0, 0.0)
        self.prev = None
        self.cur = None

    def push(self, now, state, R, h, Rref, pref):
        self.Rref = list(Rref)
        self.pref = tuple(pref)
        if state == STATE_CLOSED:
            self.R0 = list(R)
            self.h0 = tuple(h)
            self.have_closed = True
        elif self.R0 is None:
            # No closed sample yet: treat the reference rotation as the nif rest, and do not invent a slide.
            self.R0 = list(Rref)
            self.h0 = tuple(h)
        self.prev = self.cur
        self.cur = (now, list(R), tuple(h), state)

    def _pose(self, now):
        t1, R1, h1, state = self.cur
        if self.prev is None or self.prev[0] >= t1:
            return R1, h1
        t0, R0, h0, _st = self.prev
        span = t1 - t0
        f = 0.0 if span <= 1e-6 or now <= t0 else (1.0 if now >= t1 else (now - t0) / span)
        q = qnlerp(mat_to_quat(R0), mat_to_quat(R1), f)
        h = tuple(h0[k] + (h1[k] - h0[k]) * f for k in range(3))
        return quat_to_mat(*q), h

    def component(self, now, unit=U):
        if self.cur is None or self.R0 is None:
            return None
        R, h = self._pose(now)
        Rl, tl = local_delta(self.Rref, self.R0, self.h0, R, h, self.pref)
        return ue_delta(Rl, tl, unit)
