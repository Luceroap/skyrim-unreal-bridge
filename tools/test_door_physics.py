"""Packet layout and door/cloth math. No Skyrim, no Unreal, no shared memory.

    python tools/test_door_physics.py
"""
import math
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "unreal", "SkyBridge"))
import bridge_layout as BL
import door_motion as DM
import phys_bones as PB

fails = []


def check(name, ok):
    print(("ok  " if ok else "FAIL") + " " + name)
    if not ok:
        fails.append(name)


def near(a, b, eps=1e-4):
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(near(x, y, eps) for x, y in zip(a, b))
    return abs(a - b) <= eps


# ---- header contract (the numbers the C++ static_asserts pin) ----
header = open(os.path.join(ROOT, "shared", "BridgeShared.h"), encoding="utf-8").read()
for line in (
    "static_assert(sizeof(WRef) == 64, \"WRef\")",
    "static_assert(sizeof(WAnim) == 56, \"WAnim\")",
    "static_assert(sizeof(WAnimHeader) == 16, \"WAnimHeader\")",
    "static_assert(sizeof(ABone) == 32, \"ABone\")",
    "static_assert(offsetof(ActorPose, bones) == 180, \"ActorPose.bones\")",
    "static_assert(sizeof(PhysBone) == 72, \"PhysBone\")",
    "static_assert(sizeof(PhysActor) == 3464, \"PhysActor\")",
    "static_assert(kWorldVersion == 2, \"world version\")",
    "static_assert(kActorsVersion == 2, \"actors version\")",
    "static_assert(kVersion == 3, \"camera packet version\")",
    "kWorldV1Size",
    "kActorsV1Size",
):
    check("header has %s" % line.split(",")[0][:48], line in header)

check("WRef stride", BL.WREF.size == 64)
check("WAnim stride", BL.WANIM.size == 56)
check("PhysBone stride", BL.PHYS_BONE.size == 72)
check("PhysActor stride", BL.PHYS_ACTOR == 3464)
check("camera packet version stays 3", BL.PACKET_VERSION == 3)
check("world tail starts where v1 ended", BL.WORLD_ANIM_OFF == BL.WORLD_V1_SIZE)
check("actor tail starts where v1 ended", BL.ACTOR_PHYS_OFF == BL.ACTORS_V1_SIZE)
check("v1 world is smaller than v2", BL.WORLD_V1_SIZE < BL.WORLD_SIZE)
check("v1 actors are smaller than v2", BL.ACTORS_V1_SIZE < BL.ACTORS_SIZE)

# An old reader that copies one WRef (64 bytes) still sees that ref when a WAnim is appended after it.
ident = [1, 0, 0, 0, 1, 0, 0, 0, 1]
ref = BL.WREF.pack(0xC430A, 4, 10, 20, 30, *ident, 1.0, 1)
anim = BL.WANIM.pack(BL.STATE_CLOSED, BL.DOOR_OPENABLE | BL.DOOR_HINGE, 100, 0, 50, *ident)
buf = ref + anim
old = BL.WREF.unpack(buf[:BL.WREF.size])
check("old reader ref id", old[0] == 0xC430A)
check("old reader ref pos", near(old[2:5], (10, 20, 30)))
check("old reader stops before the hinge", BL.WANIM.unpack(buf[BL.WREF.size:])[0] == BL.STATE_CLOSED)

# Phys tail roundtrip, and a short (version 1) buffer does not decode.
name = b"HDT Hair 01".ljust(40, b"\0")
bone = BL.PHYS_BONE.pack(name, -1, 0, 1.0, 2.0, 3.0, 0.0, 0.0, 0.0, 1.0)
actor = struct.pack("<2I", 0xABC, 1) + bone + b"\0" * ((BL.MAX_PHYS_BONES - 1) * BL.PHYS_BONE.size)
block = BL.PHYS_HDR.pack(BL.PHYS_MAGIC, 1, 2, 1) + actor
decoded = PB.decode_phys_block(block, 1)
check("phys bone name", decoded and decoded[0][0][0] == "HDT Hair 01")
check("phys bone pos", decoded and near(decoded[0][0][1], (1, 2, 3)))
whole = b"\0" * BL.ACTOR_PHYS_OFF + block
check("phys from full mapping", PB.decode_phys(whole, 1)[0][0][0] == "HDT Hair 01")
check("short v1 buffer has no phys tail", PB.decode_phys(b"\0" * 64, 1) == [])

body = {"NPC": ((0, 0, 0), (0, 0, 0, 1)), "HDT Hair 01": ((9, 9, 9), (0, 0, 0, 1))}
added = PB.merge_phys(body, [("HDT Hair 01", (1, 2, 3), (0, 0, 0, 1)), ("HDT Skirt 01", (4, 5, 6), (0, 0, 1, 0))])
check("body bone kept", body["HDT Hair 01"][0] == (9, 9, 9) and added == 1)
check("skirt added", "HDT Skirt 01" in body)
check("HDT is physics", PB.is_physics_bone("HDT Hair 01") and PB.is_physics_bone("SMP Skirt"))
check("helpers are not physics", not PB.is_physics_bone("CME L Breast") and not PB.is_physics_bone("Weapon"))
check("NPC hand is a skeleton bone", PB.keep_skeleton_bone("NPC L Hand [LHnd]") and not PB.is_physics_bone("NPC L Hand [LHnd]"))
check("HDT kept on the FBX skeleton", PB.keep_skeleton_bone("HDT Hair 01"))
check("minor cloth, not a thigh", PB.is_minor_bone("HDT Hair 01") and not PB.is_minor_bone("NPC L Thigh [LThg]"))
blender = open(os.path.join(ROOT, "tools", "npc_blender.py"), encoding="utf-8").read()
check("blender keeps the same physics bones", "def _keep_bone" in blender and "hdt" in blender and "ponytail" in blender)

# ---- door math ----
Rz90 = [0, -1, 0, 1, 0, 0, 0, 0, 1]
R_local, t_local = DM.local_delta(DM.IDENT, DM.IDENT, (100, 0, 0), Rz90, (100, 0, 0), (0, 0, 0))
check("open yaw is Rz90 in ref space", near(R_local, Rz90))
check("hinge stays put", near(DM.apply_local(R_local, t_local, (100, 0, 0)), (100, 0, 0)))
check("point orbits the hinge", near(DM.apply_local(R_local, t_local, (100, 50, 0)), (50, 0, 0)))

# Portcullis: same rotation, hinge slides up 100.
_Rl, tl = DM.local_delta(DM.IDENT, DM.IDENT, (0, 0, 0), DM.IDENT, (0, 0, 100), (0, 0, 0))
check("portcullis slides", near(tl, (0, 0, 100)) and near(DM.apply_local(_Rl, tl, (5, 0, 0)), (5, 0, 100)))

# Closed sample is the baseline: delta is zero, including when the hinge node is not at the root.
closed_R = Rz90
trans, quat = DM.ue_delta(*DM.local_delta(DM.IDENT, closed_R, (100, 0, 0), closed_R, (100, 0, 0), (0, 0, 0)))
check("closed hinge is identity in UE", DM.nearly_identity(trans, quat))

# UE mirror: Rz90 becomes Rz-90, and the Y translation flips with F.
trans, quat = DM.ue_delta(Rz90, (100, -100, 0))
check("UE yaw flipped by the FBX mirror", near(quat[2], -math.sin(math.pi / 4), 1e-5) and quat[0] == 0 and quat[1] == 0)
check("UE translation mirrors Y", near(trans, (100 * DM.U, 100 * DM.U, 0)))

track = DM.DoorTrack()
track.push(0.0, BL.STATE_CLOSED, DM.IDENT, (100, 0, 0), DM.IDENT, (0, 0, 0))
t0, q0 = track.component(0.0)
check("track closed", DM.nearly_identity(t0, q0))
track.push(1.0, BL.STATE_OPEN, Rz90, (100, 0, 0), DM.IDENT, (0, 0, 0))
mid_t, mid_q = track.component(0.5)
check("track mid-open is not shut", not DM.nearly_identity(mid_t, mid_q, ang_deg=5))
end_t, end_q = track.component(1.0)
check("track fully open", not DM.nearly_identity(end_t, end_q, ang_deg=20))
# Hinge point in UE should not have translated (rotation only). The component translation is the orbit
# correction, which is not zero; a vertex at the hinge in Skyrim space must still map back onto itself.
Rl, tl = DM.local_delta(track.Rref, track.R0, track.h0, Rz90, (100, 0, 0), track.pref)
check("tracked hinge fixed", near(DM.apply_local(Rl, tl, (100, 0, 0)), (100, 0, 0)))

# Cloth bone through the same component-space formula npc_live applies.
ident_q = (0, 0, 0, 1)
loc, rot = PB.component_pose(ident_q, (0, 0, 0), DM.IDENT, (0, 0, 0), ident_q, (0, 0, 0), (10, 0, 0), ident_q, 1.0)
check("bone offset scales to cm", near(loc, (10 * PB.U, 0, 0)))
check("bone rotation stays identity", near(rot, ident_q))
# A bone sitting on its rest pose (root at the origin, bone at its rest position) lands on the mesh ref translation.
loc2, rot2 = PB.component_pose(ident_q, (0, 0, 0), DM.IDENT, (10, 0, 0), ident_q, (3, 4, 5), (10, 0, 0), ident_q, 1.0)
check("rest pose uses the mesh translation", near(loc2, (3, 4, 5)) and near(rot2, ident_q))

print()
if fails:
    print("%d failed" % len(fails))
    sys.exit(1)
print("all checks passed")
