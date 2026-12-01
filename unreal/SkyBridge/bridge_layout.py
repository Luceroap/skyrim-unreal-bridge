"""Shared-memory sizes for the Skyrim -> Unreal bridge.

Mirrors shared/BridgeShared.h. Version 1 readers stop at WORLD_V1_SIZE / ACTORS_V1_SIZE.
Version 2 appends a door-hinge tail on the world block and a cloth/hair bone tail on the actor block.
The camera packet stays version 3; nothing was inserted in front of an existing field.
"""
import struct

PACKET_VERSION = 3
WORLD_VERSION = 2
ACTORS_VERSION = 2
WORLD_MAGIC = 0x444C5257
ACTORS_MAGIC = 0x52544341
ANIM_MAGIC = 0x4D494E41  # 'ANIM'
PHYS_MAGIC = 0x53594850  # 'PHYS'

DOOR_OPENABLE = 1
DOOR_HINGE = 2
STATE_NONE, STATE_OPEN, STATE_OPENING, STATE_CLOSED, STATE_CLOSING = 0, 1, 2, 3, 4

MAX_MODELS, MAX_REFS, MAX_LIGHTS, MODEL_LEN = 4096, 16384, 512, 128
MAX_ACTORS, MAX_BONES, MAX_BONE_NAMES, BONE_NAME_LEN = 96, 320, 512, 40
MAX_PHYS_BONES = 48

HDR = struct.Struct("<8I")                 # 32
WREF = struct.Struct("<II3f9ffI")          # 64
WANIM_HDR = struct.Struct("<4I")           # 16
WANIM = struct.Struct("<II3f9f")           # 56
ABONE = struct.Struct("<Hh3f4f")           # 32
PHYS_HDR = struct.Struct("<4I")            # 16
PHYS_BONE = struct.Struct("<40shH3f4f")    # 72, packed exactly like the C struct under pack(4)

assert HDR.size == 32
assert WREF.size == 64
assert WANIM_HDR.size == 16
assert WANIM.size == 56
assert ABONE.size == 32
assert PHYS_HDR.size == 16
assert PHYS_BONE.size == 72

WORLD_V1_SIZE = HDR.size + MAX_MODELS * MODEL_LEN + MAX_REFS * WREF.size + MAX_LIGHTS * (9 * 4)
WORLD_ANIM_OFF = WORLD_V1_SIZE
WORLD_SIZE = WORLD_ANIM_OFF + WANIM_HDR.size + MAX_REFS * WANIM.size

ACTOR_HEADER = 32
ACTOR_POSE_HEADER = 180
ACTOR_POSE = ACTOR_POSE_HEADER + MAX_BONES * ABONE.size
ACTORS_V1_SIZE = ACTOR_HEADER + MAX_BONE_NAMES * BONE_NAME_LEN + MAX_ACTORS * ACTOR_POSE
PHYS_ACTOR = 8 + MAX_PHYS_BONES * PHYS_BONE.size
ACTOR_PHYS_OFF = ACTORS_V1_SIZE
ACTORS_SIZE = ACTOR_PHYS_OFF + PHYS_HDR.size + MAX_ACTORS * PHYS_ACTOR

assert PHYS_ACTOR == 3464
assert ACTOR_POSE_HEADER == 180
