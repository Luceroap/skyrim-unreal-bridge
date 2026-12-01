"""Folded NPC pose math against the original per-bone matrix formula.

area2/test_npc_math.py did this inside the editor tree by exec-ing npc_live.py.
The old reference (_pose in area2/npc_live_before_cursor.py) is repeated here so
Linux CI can run it. At actor scale 1 the two must agree. The newer code divides
bone offsets by the actor scale; that is checked on its own.
"""
import math
import random
import sys
import types

import bridge_fake
import bridge_logic as BL


class V:
    def __init__(self, x=0.0, y=0.0, z=0.0):
        self.x, self.y, self.z = float(x), float(y), float(z)


class Q:
    def __init__(self, x=0.0, y=0.0, z=0.0, w=1.0):
        self.x, self.y, self.z, self.w = float(x), float(y), float(z), float(w)


class T:
    def __init__(self):
        self.translation = V()
        self.rotation = Q()
        self.scale3d = V(1.0, 1.0, 1.0)


class Comp:
    def __init__(self):
        self.out = {}

    def set_bone_transform_by_name(self, name, tf, space):
        t, r = tf.translation, tf.rotation
        self.out[name] = ((t.x, t.y, t.z), (r.x, r.y, r.z, r.w))


def _install_unreal():
    stub = types.SimpleNamespace(
        Transform=T, Vector=V, Quat=Q,
        BoneSpaces=types.SimpleNamespace(COMPONENT_SPACE=0),
        SkyBridgeViewLibrary=types.SimpleNamespace(),
        log=lambda *a, **k: None,
    )
    sys.modules["unreal"] = stub
    return stub


_install_unreal()
import npc_live  # noqa: E402  (the stub has to be in place first)


def _unit_quat():
    q = [random.gauss(0, 1) for _ in range(4)]
    n = math.sqrt(sum(c * c for c in q)) or 1.0
    return tuple(c / n for c in q)


def _legacy(bones, rq, rp, rest, cache):
    """The per-bone matrix pose from area2/npc_live_before_cursor.py (_pose), scale 1."""
    nl = npc_live
    rr_t = nl.tr(nl.quat_to_mat(*rq))
    out = {}
    for name, (pos, quat) in bones.items():
        if name not in rest or nl.ue_bone(name) not in cache:
            continue
        uname = nl.ue_bone(name)
        rb0, tb0 = cache[uname]
        r0, p0 = rest[name]
        ri = nl.quat_to_mat(*quat)
        pl = nl.mv(rr_t, (pos[0] - rp[0], pos[1] - rp[1], pos[2] - rp[2]))
        rd = nl.mul(nl.mul(rr_t, ri), nl.tr(r0))
        td = [pl[i] - v for i, v in enumerate(nl.mv(rd, p0))]
        rdf = nl.conj_flip(rd)
        rot = nl.mul(rdf, rb0)
        loc = nl.mv(rdf, tb0)
        loc = (loc[0] + nl.U * nl.FLIP[0] * td[0], loc[1] + nl.U * nl.FLIP[1] * td[1],
               loc[2] + nl.U * nl.FLIP[2] * td[2])
        out[uname] = (loc, nl.mat_to_quat(rot))
    return out


def _entry(rest0q):
    return {"comp": Comp(), "rest0q": rest0q, "scale": 1.0}


def test_ue_bone_and_skeleton_key():
    assert npc_live.ue_bone("NPC Root [Root]") == "NPC-Root-_Root_"
    assert npc_live.skel_key({"flags": 4, "skel": "actors/character/skeletonfemale.nif"}) == "female"
    assert npc_live.skel_key({"flags": 0, "skel": ""}) == "male"
    assert npc_live.skel_key({"flags": 0, "skel": "actors/dragon/skeleton.nif"}) == "actors_dragon_skeleton_nif"
    assert npc_live.U == BL.U
    assert npc_live.APOSE == BL.APOSE and npc_live.POSES_OFF == BL.ACTOR_POSES_OFF


def test_quat_roundtrip_and_folded_pose_matches_the_matrix_version():
    random.seed(3)
    names = ["NPC", "NPC Pelvis [Pelv]", "NPC L Thigh [LThg]", "NPC R Hand [RHnd]", "NPC Head [Head]"]
    worst_quat = 0.0
    for _ in range(30):
        m = npc_live.quat_to_mat(*_unit_quat())
        q = npc_live.mat_to_quat(m)
        back = npc_live.quat_to_mat(*q)
        worst_quat = max(worst_quat, max(abs(a - b) for a, b in zip(m, back)))
    assert worst_quat < 1e-6

    worst_pos, worst_ang = 0.0, 0.0
    for _trial in range(20):
        rest = {n: (npc_live.quat_to_mat(*_unit_quat()), [random.uniform(-50, 50) for _ in range(3)]) for n in names}
        cache = {}
        rest0q = {}
        for n in names:
            un = npc_live.ue_bone(n)
            rb = npc_live.quat_to_mat(*_unit_quat())
            tb = tuple(random.uniform(-80, 80) for _ in range(3))
            cache[un] = (rb, tb)
            rest0q[un] = (npc_live.mat_to_quat(rb), tb)
        bones = {n: (tuple(random.uniform(-1000, 1000) for _ in range(3)), _unit_quat()) for n in names}
        root_pos, root_quat = bones["NPC"]
        npc_live._state["rest"]["male"] = rest
        npc_live._state["restq"] = {}
        entry = _entry(rest0q)
        npc_live._apply_pose(entry, (bones, root_quat, root_pos), "male", False)
        old = _legacy(bones, root_quat, root_pos, rest, cache)
        assert set(entry["comp"].out) == set(old)
        for name, (pos, quat) in entry["comp"].out.items():
            opos, oquat = old[name]
            worst_pos = max(worst_pos, max(abs(a - b) for a, b in zip(pos, opos)))
            worst_ang = max(worst_ang, abs(abs(sum(a * b for a, b in zip(quat, oquat))) - 1.0))
    assert worst_pos < 1e-4
    assert worst_ang < 1e-5


def test_scale_divides_the_streamed_offset_and_bind_check_matches_the_matrix_angle():
    names = ["NPC", "NPC L UpperArm [LUar]"]
    rest = {n: (npc_live.quat_to_mat(0, 0, 0, 1), [0.0, 0.0, 0.0]) for n in names}
    rest0q = {npc_live.ue_bone(n): ((0.0, 0.0, 0.0, 1.0), (0.0, 0.0, 0.0)) for n in names}
    npc_live._state["rest"]["male"] = rest
    bones = {
        "NPC": ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0)),
        "NPC L UpperArm [LUar]": ((100.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0)),
    }
    a = _entry(rest0q)
    b = _entry(rest0q)
    b["scale"] = 2.0
    npc_live._apply_pose(a, (bones, bones["NPC"][1], bones["NPC"][0]), "male", False)
    npc_live._apply_pose(b, (bones, bones["NPC"][1], bones["NPC"][0]), "male", False)
    un = npc_live.ue_bone("NPC L UpperArm [LUar]")
    assert abs(b["comp"].out[un][0][0] * 2.0 - a["comp"].out[un][0][0]) < 1e-4

    names_l = list(npc_live.LIMBS)
    rest_l = {n: (npc_live.quat_to_mat(*_unit_quat()), [0.0, 0.0, 0.0]) for n in names_l}
    worst = 0.0
    for _ in range(50):
        root = _unit_quat()
        pose = {n: ((0.0, 0.0, 0.0), _unit_quat()) for n in names_l}
        rr_t = npc_live.tr(npc_live.quat_to_mat(*root))
        for n in names_l:
            rel = npc_live.mul(npc_live.mul(rr_t, npc_live.quat_to_mat(*pose[n][1])), npc_live.tr(rest_l[n][0]))
            old = math.degrees(math.acos(max(-1.0, min(1.0, (rel[0] + rel[4] + rel[8] - 1.0) / 2.0))))
            w = npc_live.qmul(npc_live.qmul(npc_live.qconj(root), pose[n][1]),
                              npc_live.qconj(npc_live.mat_to_quat(rest_l[n][0])))[3]
            new = math.degrees(2 * math.acos(min(1.0, abs(w))))
            worst = max(worst, abs(old - new))
    assert worst < 0.05
    # a skeleton that is only a root rotation is the bind pose
    rest_bind = {n: (npc_live.quat_to_mat(0, 0, 0, 1), [0.0, 0.0, 0.0]) for n in names_l}
    root = _unit_quat()
    bound = {n: ((0.0, 0.0, 0.0), root) for n in names_l}
    npc_live._state["restq"] = {}
    assert npc_live._is_bind(bound, rest_bind, root)
    bound[names_l[0]] = ((0.0, 0.0, 0.0), (0.0, 0.6, 0.0, 0.8))
    npc_live._state["restq"] = {}
    assert not npc_live._is_bind(bound, rest_bind, root)


def test_npc_reader_takes_a_recording():
    sample = BL.__file__.replace("bridge_logic.py", "")  # tools/
    import os
    path = os.path.normpath(os.path.join(os.path.dirname(sample), "..", "recordings", "whiterun_gate_sample.skyrec"))
    bridge_fake.uninstall()
    try:
        bridge_fake.install(path, autoplay=False)
        npc_live._state["map"] = None
        npc_live._state.pop("name_table", None)
        npc_live._gear["map"] = None
        npc_live._gear["last"] = 0.0
        npc_live._gear["data"] = {}
        actors = npc_live.read_actors()
        assert actors and actors[0]["name"] == "Sigurd"
        assert "NPC L UpperArm [LUar]" in actors[0]["bones"]
        assert actors[0]["base"] == 0x51
        gear = npc_live.read_gear()
        assert gear[0xA11]["weapons"] == ["", ""]
        assert gear[0xA11]["wfl"] == 0
    finally:
        bridge_fake.uninstall()
        npc_live._state["map"] = None
        npc_live._gear["map"] = None
