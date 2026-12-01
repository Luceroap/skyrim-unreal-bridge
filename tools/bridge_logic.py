"""Pure Python side of the Skyrim -> Unreal shared-memory layout.

Mirrors shared/BridgeShared.h (pack 4, little-endian). No Windows, no Unreal.
live_bridge, npc_live and remaster_watch call these helpers so a recording can
feed the same code a live Skyrim mapping does.

Camera tuple indexes (struct unpack of PKT_FMT, the v2 prefix the editor reads):
  0 magic, 1 version, 2 seq, 3 frame,
  4:7 player pos, 7:10 player angles (radians), 10:13 camera pos, 13:22 camera rot,
  22 fov, 23 game hour, 24 game days, 25 weather form, 26 cell form,
  27 weather editor id, 28 cell name, 29 worldspace name,
  30 ui flags,
  31:33 health, 33:35 magicka, 35:37 stamina,
  37 rain, 38 snow, 39 cloudy, 40 pleasant, 41 weather pct, 42 last weather form,
  43:46 sun pos, 46:49 sun color, 49:52 ambient, 52:55 fog color,
  55:58 sky upper, 58:61 horizon, 61 fog near, 62 fog far, 63 wind speed,
  64 crosshair (v3 only, PKT_FMT_V3).
"""
import math
import os
import struct

U = 1.4287  # Skyrim units -> centimetres (Blender export scale)

CAMERA_MAGIC = 0x42554B53  # 'SKUB'
WORLD_MAGIC = 0x444C5257   # 'WRLD'
ACTORS_MAGIC = 0x52544341  # 'ACTR'
GEAR_MAGIC = 0x52414547    # 'GEAR'

UI_SHOW_SKYRIM = 1 << 0
UI_MAIN_MENU = 1 << 1
UI_LOADING = 1 << 2
UI_COMBAT = 1 << 3
UI_SNEAKING = 1 << 4
UI_WEAPON = 1 << 5
UI_IN_WORLD = 1 << 6

# v2 is what live_bridge unpacks. v3 appends the crosshair. A v1 writer leaves the v2 tail zero.
PKT_FMT_V1 = "<4I21f2I64s64s64s"
PKT_FMT = "<4I21f2I64s64s64sI11fI21f"
PKT_FMT_V3 = PKT_FMT + "64s"
PKT_SIZE_V1 = struct.calcsize(PKT_FMT_V1)
PKT_SIZE = struct.calcsize(PKT_FMT)
PKT_SIZE_V3 = struct.calcsize(PKT_FMT_V3)

MAX_MODELS, MAX_REFS, MAX_LIGHTS, MODEL_LEN = 4096, 16384, 512, 128
HDR_FMT = "<8I"
HDR = struct.calcsize(HDR_FMT)
REF_FMT = "<II3f9ffI"
REF_SIZE = struct.calcsize(REF_FMT)
LIGHT_FMT = "<9f"
LIGHT_SIZE = struct.calcsize(LIGHT_FMT)
MODELS_OFF = HDR
REFS_OFF = MODELS_OFF + MAX_MODELS * MODEL_LEN
LIGHTS_OFF = REFS_OFF + MAX_REFS * REF_SIZE
WORLD_SIZE = LIGHTS_OFF + MAX_LIGHTS * LIGHT_SIZE

MAX_ACTORS = 96
MAX_BONES = 320
MAX_BONE_NAMES = 512
BONE_NAME_LEN = 40
SKEL_LEN = 96
ACTOR_NAME_LEN = 48
BONE_FMT = "<Hh3f4f"
BONE_SIZE = struct.calcsize(BONE_FMT)
ACTOR_PREFIX = 180  # header of ActorPose before the bone array
APOSE = ACTOR_PREFIX + MAX_BONES * BONE_SIZE
ACTOR_NAMES_OFF = HDR
ACTOR_POSES_OFF = ACTOR_NAMES_OFF + MAX_BONE_NAMES * BONE_NAME_LEN
ACTORS_SIZE = ACTOR_POSES_OFF + MAX_ACTORS * APOSE

MAX_GEAR_PATHS = 24
GEAR_PATH_LEN = 112
GEAR_SWAP_LEN = 200
GEAR_ACTOR_SIZE = 32 + MAX_GEAR_PATHS * GEAR_PATH_LEN + 2 * GEAR_PATH_LEN + MAX_GEAR_PATHS * GEAR_SWAP_LEN
GEAR_SIZE = HDR + MAX_ACTORS * GEAR_ACTOR_SIZE

assert PKT_SIZE_V1 == 300 and PKT_SIZE == 436 and PKT_SIZE_V3 == 500
assert REF_SIZE == 64 and LIGHT_SIZE == 36 and BONE_SIZE == 32
assert APOSE == 10420 and WORLD_SIZE == 1591328 and ACTORS_SIZE == 1020832
assert GEAR_ACTOR_SIZE == 7744 and ACTOR_PREFIX == 36 + SKEL_LEN + ACTOR_NAME_LEN

# weather family -> (direct-sun factor, fog density, cloud coverage, cloud density, storm, rain, snow)
# Cloud numbers are on m_SimpleVolumetricCloud's own scale (coverage is a bias, density defaults to 0.008).
WEATHER = {"clear": (1.0, 0.003, -0.25, 0.008, 0.0, 0.0, 0.0), "cloud": (0.75, 0.005, 0.0, 0.010, 0.0, 0.0, 0.0),
           "overcast": (0.45, 0.008, 0.3, 0.012, 0.0, 0.0, 0.0), "fog": (0.4, 0.04, 0.2, 0.012, 0.0, 0.0, 0.0),
           "rain": (0.3, 0.02, 0.18, 0.013, 0.0, 1.0, 0.0), "storm": (0.15, 0.03, 0.3, 0.018, 0.5, 1.0, 0.0),
           "snow": (0.4, 0.015, 0.25, 0.012, 0.2, 0.0, 1.0)}

CITY_WORLDS = {"Whiterun": "whiterunworld", "Solitude": "solitudeworld", "Windhelm": "windhelmworld",
               "Markarth": "markarthworld", "Riften": "riftenworld"}
LOOSE_ITEMS = {"ALCH", "BOOK", "INGR", "MISC", "WEAP", "ARMO", "KEYM", "SLGM", "AMMO", "SCRL"}
REAL_MARKERS = ("forge", "tanningrack", "smelter", "grindstone", "anvil", "workbench", "enchant", "alchemy",
                "cookingpot", "cookingspit")

IDENTITY_ROT = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)


def mem_read(view, offset, size):
    """Bytes at offset. `view` is a buffer, an object with .read(offset, size), or a ctypes pointer (int)."""
    if size < 0 or offset < 0:
        raise ValueError("negative read")
    if isinstance(view, (bytes, bytearray, memoryview)):
        end = offset + size
        if end > len(view):
            raise ValueError("read past end of buffer (%d+%d > %d)" % (offset, size, len(view)))
        return bytes(view[offset:end])
    read = getattr(view, "read", None)
    if callable(read) and not isinstance(view, int):
        return read(offset, size)
    import ctypes
    return ctypes.string_at(view + offset, size)


def cstr(text, n, encoding="latin1"):
    raw = (text or "").encode(encoding, "replace")
    if len(raw) >= n:
        raw = raw[:n - 1]
    return raw + b"\0" * (n - len(raw))


def cstr_decode(blob, encoding="latin1"):
    if isinstance(blob, str):
        return blob
    return blob.split(b"\0", 1)[0].decode(encoding, "replace")


def read_camera_tuple(view):
    """v2 unpack live_bridge and npc_live use (the crosshair tail is not included)."""
    return struct.unpack(PKT_FMT, mem_read(view, 0, PKT_SIZE))


def read_camera_any(view):
    """remaster_watch: v2 prefix, and the crosshair when version >= 3."""
    v = read_camera_tuple(view)
    if v[1] >= 3:
        v = struct.unpack(PKT_FMT_V3, mem_read(view, 0, PKT_SIZE_V3))
    return v


def packet_dict(v):
    """Named fields for a camera tuple from read_camera_tuple / read_camera_any / a v1 unpack."""
    d = {
        "magic": v[0], "version": v[1], "seq": v[2], "frame": v[3],
        "player_pos": v[4:7], "player_angle": v[7:10], "cam_pos": v[10:13], "cam_rot": v[13:22],
        "fov": v[22], "game_hour": v[23], "game_days": v[24],
        "weather_form": v[25], "cell_form": v[26],
        "weather": cstr_decode(v[27]), "cell": cstr_decode(v[28]), "worldspace": cstr_decode(v[29]),
    }
    if len(v) > 30:
        d.update(ui_flags=v[30], health=v[31:33], magicka=v[33:35], stamina=v[35:37],
                 rain=v[37], snow=v[38], cloudy=v[39], pleasant=v[40], weather_pct=v[41],
                 last_weather_form=v[42], sun_pos=v[43:46], sun_color=v[46:49],
                 ambient_color=v[49:52], fog_color=v[52:55], sky_upper=v[55:58], horizon=v[58:61],
                 fog_near=v[61], fog_far=v[62], wind_speed=v[63])
    else:
        d.update(ui_flags=0, health=(0.0, 0.0), magicka=(0.0, 0.0), stamina=(0.0, 0.0),
                 rain=0.0, snow=0.0, cloudy=0.0, pleasant=0.0, weather_pct=0.0, last_weather_form=0,
                 sun_pos=(0.0, 0.0, 0.0), sun_color=(0.0, 0.0, 0.0), ambient_color=(0.0, 0.0, 0.0),
                 fog_color=(0.0, 0.0, 0.0), sky_upper=(0.0, 0.0, 0.0), horizon=(0.0, 0.0, 0.0),
                 fog_near=0.0, fog_far=0.0, wind_speed=0.0)
    if len(v) > 64:
        d["crosshair"] = cstr_decode(v[64], "utf-8")
    else:
        d["crosshair"] = ""
    return d


def parse_packet(data):
    """Parse a v1, v2 or v3 packet. Short v1 buffers do not invent a crosshair."""
    if len(data) < 8:
        raise ValueError("packet shorter than the magic and version")
    version = struct.unpack_from("<I", data, 4)[0]
    if version >= 3 and len(data) >= PKT_SIZE_V3:
        tup = struct.unpack(PKT_FMT_V3, data[:PKT_SIZE_V3])
    elif version >= 2 and len(data) >= PKT_SIZE:
        tup = struct.unpack(PKT_FMT, data[:PKT_SIZE])
    elif len(data) >= PKT_SIZE_V1:
        tup = struct.unpack(PKT_FMT_V1, data[:PKT_SIZE_V1])
    elif len(data) >= PKT_SIZE:
        tup = struct.unpack(PKT_FMT, data[:PKT_SIZE])
    else:
        raise ValueError("packet has %d bytes, v1 needs %d" % (len(data), PKT_SIZE_V1))
    if tup[0] != CAMERA_MAGIC:
        raise ValueError("bad camera magic %08X" % tup[0])
    out = packet_dict(tup)
    out["tuple"] = tup
    return out


def pack_packet(version=3, seq=2, frame=1, player_pos=(0.0, 0.0, 0.0), player_angle=(0.0, 0.0, 0.0),
                cam_pos=(0.0, 0.0, 0.0), cam_rot=None, fov=80.0, game_hour=12.0, game_days=1.0,
                weather_form=0, cell_form=0, weather="", cell="", worldspace="", ui_flags=0,
                health=(0.0, 0.0), magicka=(0.0, 0.0), stamina=(0.0, 0.0), rain=0.0, snow=0.0,
                cloudy=0.0, pleasant=0.0, weather_pct=1.0, last_weather_form=0, sun_pos=(0.0, 0.0, 0.0),
                sun_color=(1.0, 1.0, 1.0), ambient_color=(0.2, 0.2, 0.2), fog_color=(0.5, 0.5, 0.5),
                sky_upper=(0.2, 0.4, 0.8), horizon=(0.5, 0.5, 0.6), fog_near=0.0, fog_far=10000.0,
                wind_speed=0.0, crosshair=""):
    if cam_rot is None:
        cam_rot = IDENTITY_ROT
    if len(cam_rot) != 9:
        raise ValueError("cam_rot is 9 row-major floats")
    head = struct.pack(
        "<4I21f2I", CAMERA_MAGIC, version, seq, frame,
        player_pos[0], player_pos[1], player_pos[2],
        player_angle[0], player_angle[1], player_angle[2],
        cam_pos[0], cam_pos[1], cam_pos[2],
        *cam_rot, fov, game_hour, game_days, weather_form, cell_form)
    body = head + cstr(weather, 64) + cstr(cell, 64) + cstr(worldspace, 64)
    if version < 2:
        return body
    tail = struct.pack(
        "<I11fI21f", ui_flags,
        health[0], health[1], magicka[0], magicka[1], stamina[0], stamina[1],
        rain, snow, cloudy, pleasant, weather_pct, last_weather_form,
        sun_pos[0], sun_pos[1], sun_pos[2],
        sun_color[0], sun_color[1], sun_color[2],
        ambient_color[0], ambient_color[1], ambient_color[2],
        fog_color[0], fog_color[1], fog_color[2],
        sky_upper[0], sky_upper[1], sky_upper[2],
        horizon[0], horizon[1], horizon[2],
        fog_near, fog_far, wind_speed)
    body += tail
    if version >= 3:
        body += cstr(crosshair, 64, "utf-8")
    return body


# ---------------------------------------------------------------- positions and rotations
def sky_to_ue_xyz(p):
    """Skyrim (x east, y north, z up) -> Unreal centimetres (x north, y east, z up)."""
    return (p[1] * U, p[0] * U, p[2] * U)


def rotation_axes(R):
    """Skyrim row-major R -> (x_axis, z_axis) passed to UE MakeRotFromXZ.

    The mesh path is A = C * R * diag(1, -1, 1): mirror Y, then swap rows 0 and 1
    (Unreal's X/Y vs Skyrim's X/Y). Same arithmetic as live_bridge.ue_rotation.
    """
    rf = [R[0], -R[1], R[2], R[3], -R[4], R[5], R[6], -R[7], R[8]]

    def at(r, c):
        row = (1, 0, 2)[r]
        return rf[row * 3 + c]

    xa = (at(0, 0), at(1, 0), at(2, 0))
    za = (at(0, 2), at(1, 2), at(2, 2))
    return xa, za


def camera_look_axes(rot):
    """Viewport forward / up: camera matrix column 1 and column 2, X and Y swapped."""
    fwd = (rot[4], rot[1], rot[7])
    up = (rot[5], rot[2], rot[8])
    return fwd, up


def compass_heading(rot):
    """Degrees clockwise from north. Camera forward is column 1; X east, Y north."""
    return math.degrees(math.atan2(rot[1], rot[4])) % 360.0


def hour_sun_angles(hour, rise=5.5, sett=20.5):
    """Fallback sun when the packet has no sun-disc position. Returns (elev_deg, yaw_deg)."""
    t = (hour - rise) / (sett - rise)
    day = 0.0 < t < 1.0
    elev = 70.0 * math.sin(math.pi * t) if day else -25.0
    yaw = (t - 0.5) * 2.0 * 90.0 if day else 0.0
    return elev, yaw


def sun_angles(cam_pos, sun_pos):
    """Elevation and yaw of Skyrim's sun disc relative to the camera, in degrees.

    Yaw is the UE directional-light yaw: axes swapped and negated, so the light
    points from the sun toward the player.
    """
    d = (sun_pos[0] - cam_pos[0], sun_pos[1] - cam_pos[1], sun_pos[2] - cam_pos[2])
    n = math.sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]) or 1.0
    elev = math.degrees(math.asin(max(-1.0, min(1.0, d[2] / n))))
    yaw = math.degrees(math.atan2(-d[0], -d[1]))
    return elev, yaw


def rotator_from_xz(x_axis, z_axis):
    """UE MakeRotFromXZ, in degrees (roll, pitch, yaw).

    live_bridge still asks Unreal for the rotator. This follows FRotationMatrix::MakeFromXZ
    and FMatrix::Rotator so a test can check a known yaw without the editor.
    With roll 0, UE's Y axis is (-sin(yaw), cos(yaw), 0); pitch does not move it.
    """
    def norm(v):
        n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
        if n < 1e-8:
            return (0.0, 0.0, 0.0)
        return (v[0] / n, v[1] / n, v[2] / n)

    def dot(a, b):
        return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]

    def cross(a, b):
        return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])

    new_x = norm(x_axis)
    z = norm(z_axis)
    if abs(dot(new_x, z)) > 0.999:
        z = (1.0, 0.0, 0.0) if abs(new_x[2]) > 0.9 else (0.0, 0.0, 1.0)
    proj = dot(z, new_x)
    new_z = norm((z[0] - new_x[0] * proj, z[1] - new_x[1] * proj, z[2] - new_x[2] * proj))
    new_y = cross(new_z, new_x)
    pitch = math.degrees(math.atan2(new_x[2], math.sqrt(new_x[0] ** 2 + new_x[1] ** 2) or 1e-12))
    yaw = math.degrees(math.atan2(new_x[1], new_x[0]))
    # Y axis of FRotator(pitch, yaw, 0): roll sine is 0, so pitch drops out of that row.
    sy_axis = (-math.sin(math.radians(yaw)), math.cos(math.radians(yaw)), 0.0)
    roll = math.degrees(math.atan2(dot(new_z, sy_axis), dot(new_y, sy_axis)))
    return roll, pitch, yaw


# ---------------------------------------------------------------- weather
def weather_family(name):
    w = (name or "").lower()
    for key, parts in (("storm", ("storm", "blizzard")), ("rain", ("rain",)), ("snow", ("snow",)),
                       ("fog", ("fog", "mist")), ("overcast", ("overcast",)), ("cloud", ("cloud",))):
        if any(s in w for s in parts):
            return key
    return "clear"


def streamed_weather(v):
    """Packet v2 classification -> the 7-tuple update_sky used to compute inline.

    Return is (sun factor, fog density, cloud coverage, cloud density, storm, rain, snow).
    `pleasant` is in the packet (v[40]) and is not used; the volumetric clouds already
    carry that as a low coverage.
    """
    rain, snow, cloudy = v[37], v[38], v[39]
    storm = max(0.0, rain - 0.5) * 2.0 if "storm" in v[27].split(b"\0")[0].decode("latin1").lower() else 0.0
    clear = max(0.0, 1.0 - max(rain, snow, cloudy))
    mul = 1.0 * clear + 0.6 * cloudy * (1 - rain) + 0.3 * rain + 0.4 * snow * (1 - rain)
    mul = max(0.1, min(1.0, mul - 0.15 * storm))
    fog_far = v[62]
    fog = 0.003 if fog_far <= 0 else max(0.002, min(0.05, 0.001 + 500.0 / fog_far))
    cov = min(0.3, -0.25 + 0.25 * cloudy + 0.43 * rain + 0.45 * snow + 0.12 * storm)
    dens = 0.008 + 0.002 * cloudy + 0.005 * rain + 0.004 * snow + 0.005 * storm
    return mul, fog, cov, dens, storm, rain, snow


def exposure_bias(sun_factor):
    """EV bias update_sky writes. Clear is about -0.3, a dim storm is darker."""
    return -0.3 - 0.25 * (1.0 - sun_factor)


def step_weather_accum(wx, rain, snow, now):
    """Wetness / snow cover / rain amount. Mutates wx (keys wet, snow, rain, t) like update_sky."""
    dt = min(1.0, now - wx["t"])
    wx["t"] = now
    wx["wet"] = min(1.0, wx["wet"] + dt / 60.0) if rain > 0 else max(0.0, wx["wet"] - dt / 240.0)
    wx["snow"] = min(1.0, wx["snow"] + dt / 120.0) if snow > 0 else max(0.0, wx["snow"] - dt / 300.0)
    wx["rain"] += (rain - wx["rain"]) * min(1.0, dt / 3.0)
    return wx


def night_aurora(weather, coverage, rain, snow, elev):
    """(night, aurora) scalars for the night-sky dome. Aurora in *ClearSN* / *Aurora* weathers."""
    w = (weather or "").lower().replace("_", "")
    clear = max(0.0, min(1.0, -coverage / 0.25)) * (1.0 - min(1.0, rain + snow))
    night = max(0.0, min(1.0, (2.0 - elev) / 10.0)) * clear
    aurora = 1.0 if "aurora" in w or "clearsn" in w else 0.0
    return night, aurora


def srgb_to_linear(rgb):
    return tuple(c ** 2.2 for c in rgb)


# ---------------------------------------------------------------- city / interior dedupe
def near(p, q, d=300.0):
    return abs(p[0] - q[0]) + abs(p[1] - q[1]) + abs(p[2] - q[2]) < d


def cell_key(pos):
    """16-unit cell used to drop a preview piece that sits on a streamed ref."""
    return (round(pos[0] / 16.0), round(pos[1] / 16.0), round(pos[2] / 16.0))


def city_keep(it):
    """True when the city/interior json layer should draw this reference.

    Drops disabled refs, enable-parented (quest) refs, loose items, asset names that
    still contain a space, effect meshes, and 'marker' nifs that are not real
    crafting stations. Same rules as Live.city_keep.
    """
    m = it["nif"]
    if it["disabled"] or it["parent"] or it["type"] in LOOSE_ITEMS or " " in it["model"]:
        return False
    if m.startswith(("effects/", "fx")) or "/fx" in m:
        return False
    return "marker" not in m or any(k in m for k in REAL_MARKERS)


def exact_twin(pos, rot, others):
    """True when a streamed ref repeats one already spawned (same spot and rotation).

    `others` is an iterable of (pos, rot). Distance is Manhattan < 3, each rotation
    component within 0.01. That is the z-fight filter in Live.spawn_some.
    """
    for dpos, drot in others:
        if near(dpos, pos, 3.0) and all(abs(a - b) < 0.01 for a, b in zip(drot, rot)):
            return True
    return False


def city_ref_covered(it, streamed_by_nif, placed_by_nif, blocked_ids):
    """True when Live.city_some would skip this json ref.

    blocked_ids: already spawned, already in the city layer, in the large-ref preview,
    or drawn by the distant layer. A streamed ref of the same nif within 300 units
    means a mod moved it. Another city piece of the same nif within 3 units is a twin.
    """
    if it["id"] in blocked_ids:
        return True
    if any(near(p, it["pos"]) for p in streamed_by_nif.get(it["nif"], ())):
        return True
    if any(near(p, it["pos"], 3.0) for p in placed_by_nif.get(it["nif"], ())):
        return True
    return False


def city_ids_replaced_by_stream(model, pos, rid, city_ids_by_model, meta, city_ids):
    """City actors Live.spawn_some destroys once the stream owns that spot.

    city_ids_by_model maps a nif to city-layer ids. meta[city_id] is (nif, pos).
    city_ids is every city-layer id (the same form id is removed even if the model differs).
    A different id of the same model within 300 units is removed too.
    """
    hits = {c for c in city_ids_by_model.get(model, ()) if near(meta[c][1], pos)}
    if rid in city_ids:
        hits.add(rid)
    return hits


def pick_interior(seen_ids, interior_of, dungeon_of, probe_count):
    """Which dumped interior the streamed form ids belong to.

    Returns (key, dungeon_edid_to_load). key is 'int:<edid>' or ''.
    Five votes win. Below that, dungeon probe ids are counted and a cell is loaded
    when the hits reach min(5, probe count). Same rule as Live.interior_key,
    without the 2-second cache or the file read.
    """
    votes = {}
    for rid in seen_ids:
        edid = interior_of.get(rid)
        if edid:
            votes[edid] = votes.get(edid, 0) + 1
    best = max(votes, key=votes.get) if votes else None
    load = ""
    if not (best and votes[best] >= 5):
        dv = {}
        for rid in seen_ids:
            edid = dungeon_of.get(rid)
            if edid:
                dv[edid] = dv.get(edid, 0) + 1
        best = max(dv, key=dv.get) if dv else None
        if best and dv[best] >= min(5, probe_count(best)):
            votes[best] = 5
            load = best
    key = "int:" + best if best and votes.get(best, 0) >= 5 else ""
    return key, load


# ---------------------------------------------------------------- asset names
def asset_name(model):
    """requests.txt is split on whitespace, so 'clutter/dining set/x.nif' -> clutter_dining_set_x."""
    if model.endswith(".nif"):
        return model[:-4].replace("/", "_").replace(" ", "_")
    return model


def spaced_ok(nif, now, cache_t, cache_ok, flag_exists):
    """Whether a nif path with a space may be requested yet.

    Returns (ok, cache_t, cache_ok). Paths without a space are always ok.
    The spaced_names_ok.txt check is cached for 30 seconds, matching Live.spaced_ok.
    flag_exists is a bool, or a callable evaluated only when the cache expires.
    """
    if " " not in nif:
        return True, cache_t, cache_ok
    if now - cache_t > 30.0:
        exists = flag_exists() if callable(flag_exists) else flag_exists
        cache_t, cache_ok = now, bool(exists)
    return cache_ok, cache_t, cache_ok


def flag_file_exists(path):
    return os.path.exists(path)


# ---------------------------------------------------------------- HUD decisions (remaster_watch, without the window)
def remaster_in_world(version, frame, ui_flags):
    """True when Unreal should cover Skyrim: in the world, no menu, frame advancing.

    The foreground-window check stays in remaster_watch (it needs Win32).
    """
    if version >= 2:
        flags = ui_flags
    else:
        flags = UI_IN_WORLD if frame else UI_SHOW_SKYRIM
    return bool((flags & UI_IN_WORLD) and not (flags & UI_SHOW_SKYRIM) and frame > 0)


def bars_busy(stats, flags):
    """True when the HUD bars should be up: combat, weapon drawn, or a pool not full.

    `stats` is the six floats (health, max, magicka, max, stamina, max).
    """
    pairs = ((stats[0], stats[1]), (stats[2], stats[3]), (stats[4], stats[5]))
    frac = [max(0.0, min(1.0, c / m)) if m > 0 else 1.0 for c, m in pairs]
    return bool((flags & (UI_COMBAT | UI_WEAPON)) or min(frac) < 0.999)


def crosshair_text(blob):
    return cstr_decode(blob, "utf-8") if not isinstance(blob, str) else blob


def crosshair_parts(text):
    """('verb', 'name') from '<verb>\\t<name>'. A string with no tab is a name only."""
    if not text:
        return "", ""
    verb, sep, name = text.partition("\t")
    if not sep:
        return "", verb
    return verb, name


# ---------------------------------------------------------------- world / actor / gear packets
def _require_magic(blob, magic, what):
    got = struct.unpack_from("<I", blob, 0)[0]
    if got != magic:
        raise ValueError("%s magic %08X, expected %08X" % (what, got, magic))


def pack_world(models, refs, lights, seq=2, tick=1, version=1):
    """Compact world record: header, then tightly packed model slots, refs and lights.

    refs: dicts with id, model (index or nif string), pos, rot, scale, flags.
    lights: dicts with pos, col, radius, fade, dimmer.
    """
    model_index = {m: i for i, m in enumerate(models)}
    if len(models) > MAX_MODELS or len(refs) > MAX_REFS or len(lights) > MAX_LIGHTS:
        raise ValueError("world record exceeds the shared-memory caps")
    parts = [struct.pack("<8I", WORLD_MAGIC, version, seq, tick, len(refs), len(models), len(lights), 0)]
    for m in models:
        parts.append(cstr(m, MODEL_LEN))
    for ref in refs:
        mi = ref["model"]
        if isinstance(mi, str):
            mi = model_index[mi]
        rot = ref.get("rot", IDENTITY_ROT)
        pos = ref["pos"]
        parts.append(struct.pack(REF_FMT, ref["id"], mi, pos[0], pos[1], pos[2], *rot,
                                 float(ref.get("scale", 1.0)), int(ref.get("flags", 1))))
    for lit in lights:
        pos, col = lit["pos"], lit["col"]
        parts.append(struct.pack(LIGHT_FMT, pos[0], pos[1], pos[2], col[0], col[1], col[2],
                                 float(lit.get("radius", 256.0)), float(lit.get("fade", 1.0)),
                                 float(lit.get("dimmer", 1.0))))
    return b"".join(parts)


def expand_world(payload):
    """Place a compact (or already full) world record into a WORLD_SIZE buffer."""
    buf = bytearray(WORLD_SIZE)
    if len(payload) == WORLD_SIZE:
        buf[:] = payload
        _require_magic(buf, WORLD_MAGIC, "world")
        return buf
    if len(payload) < HDR:
        raise ValueError("world payload too short")
    _require_magic(payload, WORLD_MAGIC, "world")
    _, _, _, _, nref, nmod, nlight, _ = struct.unpack_from("<8I", payload, 0)
    if nmod > MAX_MODELS or nref > MAX_REFS or nlight > MAX_LIGHTS:
        raise ValueError("world counts exceed the mapping")
    need = HDR + nmod * MODEL_LEN + nref * REF_SIZE + nlight * LIGHT_SIZE
    if len(payload) != need:
        raise ValueError("world compact size %d, header says %d" % (len(payload), need))
    buf[:HDR] = payload[:HDR]
    off = HDR
    mbytes = nmod * MODEL_LEN
    buf[MODELS_OFF:MODELS_OFF + mbytes] = payload[off:off + mbytes]
    off += mbytes
    rbytes = nref * REF_SIZE
    buf[REFS_OFF:REFS_OFF + rbytes] = payload[off:off + rbytes]
    off += rbytes
    lbytes = nlight * LIGHT_SIZE
    buf[LIGHTS_OFF:LIGHTS_OFF + lbytes] = payload[off:off + lbytes]
    return buf


def parse_world(buf):
    """Read a full world mapping the way Live.apply_world does. Returns (header, models, refs, lights)."""
    if len(buf) < WORLD_SIZE:
        buf = expand_world(buf)
    _require_magic(buf, WORLD_MAGIC, "world")
    hdr = struct.unpack_from(HDR_FMT, buf, 0)
    _, _, _, _, nref, nmod, nlight, _ = hdr
    models = []
    for i in range(nmod):
        slot = buf[MODELS_OFF + i * MODEL_LEN:MODELS_OFF + (i + 1) * MODEL_LEN]
        models.append(cstr_decode(slot))
    refs = []
    for i in range(nref):
        r = struct.unpack_from(REF_FMT, buf, REFS_OFF + i * REF_SIZE)
        refs.append({"id": r[0], "model": r[1], "nif": models[r[1]] if r[1] < len(models) else "",
                     "pos": r[2:5], "rot": r[5:14], "scale": r[14], "flags": r[15]})
    lights = []
    for i in range(nlight):
        vals = struct.unpack_from(LIGHT_FMT, buf, LIGHTS_OFF + i * LIGHT_SIZE)
        lights.append({"pos": vals[0:3], "col": vals[3:6], "radius": vals[6], "fade": vals[7], "dimmer": vals[8]})
    return hdr, models, refs, lights


def pack_bone(name_index, parent, pos, quat):
    return struct.pack(BONE_FMT, name_index, parent, pos[0], pos[1], pos[2], quat[0], quat[1], quat[2], quat[3])


def pack_actor(actor_id, base_id, flags, pos, yaw, scale, skeleton, name, bones):
    """One ActorPose prefix plus only the bones that are filled in (not all 320).

    bones: list of (name_index, parent, pos, quat).
    """
    if len(bones) > MAX_BONES:
        raise ValueError("too many bones")
    prefix = struct.pack("<4I3ff", actor_id, base_id, flags, len(bones), pos[0], pos[1], pos[2], yaw, float(scale))
    prefix += cstr(skeleton, SKEL_LEN) + cstr(name, ACTOR_NAME_LEN)
    if len(prefix) != ACTOR_PREFIX:
        raise ValueError("actor prefix is %d bytes, layout says %d" % (len(prefix), ACTOR_PREFIX))
    body = [prefix]
    for name_index, parent, bpos, quat in bones:
        body.append(pack_bone(name_index, parent, bpos, quat))
    return b"".join(body)


def pack_actors(bone_names, actors, seq=2, tick=1, version=1):
    """Compact actor record. actors are the blobs from pack_actor, in order."""
    if len(bone_names) > MAX_BONE_NAMES or len(actors) > MAX_ACTORS:
        raise ValueError("actor record exceeds the shared-memory caps")
    parts = [struct.pack("<8I", ACTORS_MAGIC, version, seq, tick, len(actors), len(bone_names), 0, 0)]
    for nm in bone_names:
        parts.append(cstr(nm, BONE_NAME_LEN))
    parts.extend(actors)
    return b"".join(parts)


def expand_actors(payload):
    buf = bytearray(ACTORS_SIZE)
    if len(payload) == ACTORS_SIZE:
        buf[:] = payload
        _require_magic(buf, ACTORS_MAGIC, "actors")
        return buf
    if len(payload) < HDR:
        raise ValueError("actor payload too short")
    _require_magic(payload, ACTORS_MAGIC, "actors")
    _, _, _, _, n_actors, n_names, _, _ = struct.unpack_from("<8I", payload, 0)
    if n_actors > MAX_ACTORS or n_names > MAX_BONE_NAMES:
        raise ValueError("actor counts exceed the mapping")
    off = HDR
    name_bytes = n_names * BONE_NAME_LEN
    if off + name_bytes > len(payload):
        raise ValueError("actor names run past the payload")
    buf[:HDR] = payload[:HDR]
    buf[ACTOR_NAMES_OFF:ACTOR_NAMES_OFF + name_bytes] = payload[off:off + name_bytes]
    off += name_bytes
    for i in range(n_actors):
        if off + ACTOR_PREFIX > len(payload):
            raise ValueError("actor %d prefix past the payload" % i)
        n_bones = struct.unpack_from("<I", payload, off + 12)[0]
        if n_bones > MAX_BONES:
            raise ValueError("actor %d has %d bones" % (i, n_bones))
        take = ACTOR_PREFIX + n_bones * BONE_SIZE
        if off + take > len(payload):
            raise ValueError("actor %d bones past the payload" % i)
        dest = ACTOR_POSES_OFF + i * APOSE
        buf[dest:dest + take] = payload[off:off + take]
        off += take
    if off != len(payload):
        raise ValueError("actor compact size %d, consumed %d" % (len(payload), off))
    return buf


def parse_actors(buf):
    """Actors the way npc_live.read_actors parses them (full mapping or compact)."""
    if len(buf) < ACTORS_SIZE:
        buf = expand_actors(buf)
    _require_magic(buf, ACTORS_MAGIC, "actors")
    hdr = struct.unpack_from("<8I", buf, 0)
    n_actors = min(hdr[4], MAX_ACTORS)
    n_names = min(hdr[5], MAX_BONE_NAMES)
    names = []
    for i in range(n_names):
        slot = buf[ACTOR_NAMES_OFF + i * BONE_NAME_LEN:ACTOR_NAMES_OFF + (i + 1) * BONE_NAME_LEN]
        names.append(cstr_decode(slot))
    actors = []
    for i in range(n_actors):
        o = ACTOR_POSES_OFF + i * APOSE
        actor_id, base, flags, n_bones = struct.unpack_from("<4I", buf, o)
        pos = struct.unpack_from("<3f", buf, o + 16)
        yaw, scale = struct.unpack_from("<ff", buf, o + 28)
        skel = cstr_decode(buf[o + 36:o + 132])
        nm = cstr_decode(buf[o + 132:o + 180])
        bones = {}
        n_bones = min(n_bones, MAX_BONES)
        for name_i, parent, x, y, z, qx, qy, qz, qw in struct.iter_unpack(BONE_FMT, buf[o + 180:o + 180 + n_bones * 32]):
            if name_i < len(names):
                bones[names[name_i]] = ((x, y, z), (qx, qy, qz, qw), parent)
        actors.append({"id": actor_id, "base": base, "flags": flags, "pos": pos, "yaw": yaw, "scale": scale,
                       "skel": skel, "name": nm, "bones": bones, "n_bones": n_bones})
    return hdr, names, actors


def pack_gear_actor(actor_id, base_id, paths, flags=0, face_id=0, weapon_flags=0, worn_slots=0, creature=0,
                    weapons=("", ""), swaps=()):
    buf = bytearray(GEAR_ACTOR_SIZE)
    n = min(len(paths), MAX_GEAR_PATHS)
    struct.pack_into("<8I", buf, 0, actor_id, base_id, n, flags, face_id, weapon_flags, worn_slots, creature)
    for i, path in enumerate(list(paths)[:MAX_GEAR_PATHS]):
        slot = 32 + i * GEAR_PATH_LEN
        buf[slot:slot + GEAR_PATH_LEN] = cstr(path, GEAR_PATH_LEN)
    for i, path in enumerate(list(weapons)[:2]):
        slot = 32 + MAX_GEAR_PATHS * GEAR_PATH_LEN + i * GEAR_PATH_LEN
        buf[slot:slot + GEAR_PATH_LEN] = cstr(path, GEAR_PATH_LEN)
    base = 32 + MAX_GEAR_PATHS * GEAR_PATH_LEN + 2 * GEAR_PATH_LEN
    for i, swap in enumerate(list(swaps)[:MAX_GEAR_PATHS]):
        slot = base + i * GEAR_SWAP_LEN
        buf[slot:slot + GEAR_SWAP_LEN] = cstr(swap, GEAR_SWAP_LEN)
    return bytes(buf)


def pack_gear(actors, seq=2, tick=1, version=1):
    """actors are blobs from pack_gear_actor."""
    if len(actors) > MAX_ACTORS:
        raise ValueError("gear record exceeds the cap")
    parts = [struct.pack("<8I", GEAR_MAGIC, version, seq, tick, len(actors), 0, 0, 0)]
    for blob in actors:
        if len(blob) != GEAR_ACTOR_SIZE:
            raise ValueError("gear actor is %d bytes" % len(blob))
        parts.append(blob)
    return b"".join(parts)


def expand_gear(payload):
    buf = bytearray(GEAR_SIZE)
    if len(payload) == GEAR_SIZE:
        buf[:] = payload
        _require_magic(buf, GEAR_MAGIC, "gear")
        return buf
    if len(payload) < HDR:
        raise ValueError("gear payload too short")
    _require_magic(payload, GEAR_MAGIC, "gear")
    n = struct.unpack_from("<8I", payload, 0)[4]
    if n > MAX_ACTORS:
        raise ValueError("gear count exceeds the cap")
    need = HDR + n * GEAR_ACTOR_SIZE
    if len(payload) != need:
        raise ValueError("gear compact size %d, header says %d" % (len(payload), need))
    buf[:need] = payload
    return buf


def parse_gear(buf):
    if len(buf) < GEAR_SIZE:
        buf = expand_gear(buf)
    _require_magic(buf, GEAR_MAGIC, "gear")
    hdr = struct.unpack_from("<8I", buf, 0)
    n = min(hdr[4], MAX_ACTORS)
    actors = []
    for i in range(n):
        o = HDR + i * GEAR_ACTOR_SIZE
        actor_id, base, count, flags, face, wfl, worn, creature = struct.unpack_from("<8I", buf, o)
        paths = []
        for k in range(min(count, MAX_GEAR_PATHS)):
            slot = o + 32 + k * GEAR_PATH_LEN
            paths.append(cstr_decode(buf[slot:slot + GEAR_PATH_LEN]))
        weapons = []
        for k in range(2):
            slot = o + 32 + MAX_GEAR_PATHS * GEAR_PATH_LEN + k * GEAR_PATH_LEN
            weapons.append(cstr_decode(buf[slot:slot + GEAR_PATH_LEN]))
        actors.append({"id": actor_id, "base": base, "n": count, "flags": flags, "face": face,
                       "weapon_flags": wfl, "worn_slots": worn, "creature": creature,
                       "paths": paths, "weapons": weapons})
    return hdr, actors


def compact_world_from_full(buf):
    """Slice the used prefix out of a full world mapping (for the recorder)."""
    _, _, seq, tick, nref, nmod, nlight, _ = struct.unpack_from("<8I", buf, 0)
    nref, nmod, nlight = min(nref, MAX_REFS), min(nmod, MAX_MODELS), min(nlight, MAX_LIGHTS)
    parts = [struct.pack("<8I", WORLD_MAGIC, struct.unpack_from("<I", buf, 4)[0], seq, tick, nref, nmod, nlight, 0)]
    parts.append(buf[MODELS_OFF:MODELS_OFF + nmod * MODEL_LEN])
    parts.append(buf[REFS_OFF:REFS_OFF + nref * REF_SIZE])
    parts.append(buf[LIGHTS_OFF:LIGHTS_OFF + nlight * LIGHT_SIZE])
    return b"".join(parts)


def compact_actors_from_full(buf):
    _, version, seq, tick, n_actors, n_names, _, _ = struct.unpack_from("<8I", buf, 0)
    n_actors, n_names = min(n_actors, MAX_ACTORS), min(n_names, MAX_BONE_NAMES)
    parts = [struct.pack("<8I", ACTORS_MAGIC, version, seq, tick, n_actors, n_names, 0, 0)]
    parts.append(buf[ACTOR_NAMES_OFF:ACTOR_NAMES_OFF + n_names * BONE_NAME_LEN])
    for i in range(n_actors):
        base = ACTOR_POSES_OFF + i * APOSE
        n_bones = min(struct.unpack_from("<I", buf, base + 12)[0], MAX_BONES)
        parts.append(buf[base:base + ACTOR_PREFIX + n_bones * BONE_SIZE])
    return b"".join(parts)


def compact_gear_from_full(buf):
    _, version, seq, tick, n, _, _, _ = struct.unpack_from("<8I", buf, 0)
    n = min(n, MAX_ACTORS)
    return struct.pack("<8I", GEAR_MAGIC, version, seq, tick, n, 0, 0, 0) + buf[HDR:HDR + n * GEAR_ACTOR_SIZE]


def seq_stable(before, after):
    """Seqlock: an even seq that did not change across the read."""
    return before == after and (before % 2 == 0)
