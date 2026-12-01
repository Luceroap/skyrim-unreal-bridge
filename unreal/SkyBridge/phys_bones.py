"""Cloth and hair bones that the body pose (320 slots) does not carry.

The plugin writes them in the actor-stream tail when Data/SKSE/Plugins/SkyrimUnrealBridge.physicsbones exists.
npc_live merges them into the bone dict, and the existing ApplyPose path poses any of them that the mesh and the
rest-pose json both have. Names here match the plugin's IsClothHairBone (helpers such as CME / MOV / Weapon stay out).
"""
import struct

from bridge_layout import ACTOR_PHYS_OFF, MAX_PHYS_BONES, PHYS_ACTOR, PHYS_BONE, PHYS_HDR, PHYS_MAGIC

U = 1.4287
APPLY = True          # npc_live turns this off when area2/debug_flags.txt contains "nophys"
FLIP = (1.0, -1.0, 1.0)
_HELPERS = ("cme ", "cme_", "mov ", "mov_", "weapon", "quiver", "shield", "default ")
_KEYS = ("hair", "skirt", "cape", "cloak", "braid", "ponytail", "tail")
_MINOR = ("Finger", "Toe", "Breast", "Butt", "Belly", "Anus", "Pussy", "Genitals",
          "HDT", "SMP", "Hair", "Skirt", "Cape", "Cloak", "Braid", "Ponytail", "Tail")


def is_physics_bone(name):
    if not name:
        return False
    n = name.lower()
    if any(n.startswith(p) for p in _HELPERS):
        return False
    if n.startswith("hdt") or n.startswith("smp"):
        return True
    return any(k in n for k in _KEYS)


def is_minor_bone(name):
    """Far NPCs skip fingers, body jiggle and cloth/hair. The same list npc_live and the C++ runtime use."""
    return any(k in name for k in _MINOR)


def keep_skeleton_bone(name):
    """npc_blender keeps NPC body bones plus cloth/hair physics bones (and then their ancestors)."""
    if not name:
        return False
    if name.startswith("NPC"):
        return not any(name.lower().startswith(p) for p in _HELPERS)
    return is_physics_bone(name)


def merge_phys(bones, phys):
    """Add tail bones the body dict does not already have. Returns how many were added."""
    added = 0
    for name, pos, quat in phys:
        if not name or name in bones:
            continue
        bones[name] = (tuple(pos), tuple(quat))
        added += 1
    return added


def decode_phys_block(block, n_actors):
    """`block` starts at PhysHeader. One list of (name, pos, quat) per actor. Empty when the magic is absent."""
    if len(block) < PHYS_HDR.size:
        return []
    magic, ver, _seq, n = PHYS_HDR.unpack_from(block, 0)
    if magic != PHYS_MAGIC or ver < 1:
        return []
    n = min(n, n_actors, 96)
    out = []
    for i in range(n):
        base = PHYS_HDR.size + i * PHYS_ACTOR
        if base + 8 > len(block):
            break
        _id, nb = struct.unpack_from("<2I", block, base)
        nb = min(nb, MAX_PHYS_BONES)
        bones = []
        for k in range(nb):
            off = base + 8 + k * PHYS_BONE.size
            raw, _parent, _flags, x, y, z, qx, qy, qz, qw = PHYS_BONE.unpack_from(block, off)
            name = raw.split(b"\0", 1)[0].decode("latin1")
            if name:
                bones.append((name, (x, y, z), (qx, qy, qz, qw)))
        out.append(bones)
    return out


def decode_phys(buf, n_actors):
    """buf is the whole actor mapping. Version 1 mappings are shorter than ACTOR_PHYS_OFF; pass version >= 2 only."""
    if len(buf) < ACTOR_PHYS_OFF + PHYS_HDR.size:
        return []
    return decode_phys_block(buf[ACTOR_PHYS_OFF:], n_actors)


def quat_to_mat(x, y, z, w):
    return [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
            2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
            2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]


def mat_to_quat(m):
    tr = m[0] + m[4] + m[8]
    if tr > 0:
        s = math_sqrt(tr + 1.0) * 2
        w = 0.25 * s
        x = (m[7] - m[5]) / s
        y = (m[2] - m[6]) / s
        z = (m[3] - m[1]) / s
    elif m[0] > m[4] and m[0] > m[8]:
        s = math_sqrt(1.0 + m[0] - m[4] - m[8]) * 2
        w = (m[7] - m[5]) / s
        x = 0.25 * s
        y = (m[1] + m[3]) / s
        z = (m[2] + m[6]) / s
    elif m[4] > m[8]:
        s = math_sqrt(1.0 + m[4] - m[0] - m[8]) * 2
        w = (m[2] - m[6]) / s
        x = (m[1] + m[3]) / s
        y = 0.25 * s
        z = (m[5] + m[7]) / s
    else:
        s = math_sqrt(1.0 + m[8] - m[0] - m[4]) * 2
        w = (m[3] - m[1]) / s
        x = (m[2] + m[6]) / s
        y = (m[5] + m[7]) / s
        z = 0.25 * s
    return _norm((x, y, z, w))


def math_sqrt(v):
    import math
    return math.sqrt(v)


def _norm(q):
    import math
    n = math.sqrt(sum(c * c for c in q)) or 1.0
    return tuple(c / n for c in q)


def qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def qconj(a):
    return (-a[0], -a[1], -a[2], a[3])


def qflip(a):
    return (-a[0], a[1], -a[2], a[3])


def qrot(q, v):
    x, y, z, w = q
    tx = 2 * (y * v[2] - z * v[1])
    ty = 2 * (z * v[0] - x * v[2])
    tz = 2 * (x * v[1] - y * v[0])
    return (v[0] + w * tx + y * tz - z * ty, v[1] + w * ty + z * tx - x * tz, v[2] + w * tz + x * ty - y * tx)


def _tr(a):
    return [a[0], a[3], a[6], a[1], a[4], a[7], a[2], a[5], a[8]]


def _mv(a, v):
    return [a[0] * v[0] + a[1] * v[1] + a[2] * v[2],
            a[3] * v[0] + a[4] * v[1] + a[5] * v[2],
            a[6] * v[0] + a[7] * v[1] + a[8] * v[2]]


def component_pose(rq, rp, R0, p0, q_mesh, t_mesh, p, q, scale, unit=U):
    """One bone, component space. Same formula as npc_live._apply_pose (see that module's docstring).

    rq, rp: streamed root rotation (xyzw) and position. R0, p0: rest-pose world rotation (row-major) and position.
    q_mesh, t_mesh: the imported bone's reference rotation and translation. p, q: streamed bone world pose.
    """
    ks = unit / (scale or 1.0)
    qa = qflip(qconj(rq))
    RrT = _tr(quat_to_mat(*rq))
    M = [RrT[i] * FLIP[i // 3] for i in range(9)]
    H = qmul(qflip(qconj(mat_to_quat(R0))), q_mesh)
    c = (FLIP[0] * t_mesh[0] - unit * p0[0], FLIP[1] * t_mesh[1] - unit * p0[1], FLIP[2] * t_mesh[2] - unit * p0[2])
    d = _mv(_tr(R0), c)
    v = qrot(q, d)
    w = (v[0] + ks * (p[0] - rp[0]), v[1] + ks * (p[1] - rp[1]), v[2] + ks * (p[2] - rp[2]))
    rot = qmul(qa, qmul(qflip(q), H))
    loc = (M[0] * w[0] + M[1] * w[1] + M[2] * w[2],
           M[3] * w[0] + M[4] * w[1] + M[5] * w[2],
           M[6] * w[0] + M[7] * w[1] + M[8] * w[2])
    return loc, rot
