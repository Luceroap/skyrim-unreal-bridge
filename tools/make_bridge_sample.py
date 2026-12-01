"""Build recordings/whiterun_gate_sample.skyrec from the documented packet layout.

The positions, form ids and model paths are made up. Nothing here is read from
Skyrim, from a plugin dump, or from a Bethesda file. The story is only so a test
(and a replay) has something to follow:

  0s   walk north toward a gate in the Whiterun worldspace, cloudy
  4s   the walker passes the gate and the weather becomes rain
  8s   load door: worldspace clears, cell is an interior
  12s  a menu opens (ui flag "show Skyrim", frame counter pauses)
  15s  the menu closes and the crosshair names an NPC

Run:  python tools/make_bridge_sample.py
"""
import os
import sys

import bridge_logic as BL
import bridge_recording as BR

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "recordings", "whiterun_gate_sample.skyrec")

# Synthetic. Not measured from the game.
GATE_POS = (20000.0, -6000.0, 0.0)
INTERIOR_POS = (800.0, 200.0, 64.0)
NPC_ID = 0xA11
NPC_BASE = 0x51
SIGURD = "Sigurd"


def phase_of(t):
    if t < 4.0:
        return "gate"
    if t < 8.0:
        return "rain"
    if t < 12.0:
        return "interior"
    if t < 15.0:
        return "menu"
    return "play"


def outdoor_pos(t):
    """North from y=-8000 to y=-4000 over the first 8 seconds. The gate is at y=-6000 (t=4)."""
    f = min(1.0, max(0.0, t / 8.0))
    return (20000.0, -8000.0 + 4000.0 * f, 150.0)


def weather_of(t):
    if t < 4.0:
        return dict(weather="SkyrimCloudy", weather_form=0x10, last_weather_form=0,
                    rain=0.0, snow=0.0, cloudy=1.0, pleasant=0.0, weather_pct=1.0, fog_far=18000.0)
    pct = min(1.0, t - 4.0)
    return dict(weather="SkyrimRain", weather_form=0x20, last_weather_form=0x10,
                rain=pct, snow=0.0, cloudy=1.0, pleasant=0.0, weather_pct=pct, fog_far=3500.0)


def place_of(t):
    if t < 8.0:
        pos = outdoor_pos(t)
        return pos, "Whiterun", "Whiterun", 0x100, pos
    return INTERIOR_POS, "Dragonsreach", "", 0x200, INTERIOR_POS


def camera_record(t, seq, frame):
    pos, cell, world, cell_form, _root = place_of(t)
    cam = (pos[0], pos[1], pos[2] + 40.0)
    wx = weather_of(t)
    phase = phase_of(t)
    flags = BL.UI_IN_WORLD
    if phase == "menu":
        flags |= BL.UI_SHOW_SKYRIM
    cross = "Talk\t" + SIGURD if phase == "play" else ""
    sun = (cam[0] + 2000.0, cam[1] + 500.0, cam[2] + 8000.0)
    blob = BL.pack_packet(
        version=3, seq=seq, frame=frame, player_pos=pos, player_angle=(0.0, 0.0, 0.0),
        cam_pos=cam, cam_rot=BL.IDENTITY_ROT, fov=85.0, game_hour=14.5, game_days=20.0,
        cell_form=cell_form, cell=cell, worldspace=world, ui_flags=flags,
        health=(40.0, 100.0), magicka=(100.0, 100.0), stamina=(80.0, 100.0),
        sun_pos=sun, sun_color=(1.0, 0.95, 0.85), fog_color=(0.55, 0.58, 0.62),
        sky_upper=(0.25, 0.40, 0.75), horizon=(0.62, 0.58, 0.50),
        fog_near=200.0, wind_speed=2.0, crosshair=cross, **wx)
    return BR.Record(BR.CHANNEL_CAMERA, BR.ENC_RAW, t, blob)


def exterior_world():
    models = [
        "architecture/whiterun/wrgate01.nif",
        "furniture/blacksmithforgemarkerwr.nif",
        "clutter/dining set/basictankard01.nif",
    ]
    refs = [
        {"id": 0x1001, "model": models[0], "pos": GATE_POS, "rot": BL.IDENTITY_ROT, "scale": 1.0, "flags": 1},
        # same model, same pose: the spawn path keeps one copy so the two do not z-fight
        {"id": 0x1002, "model": models[0], "pos": GATE_POS, "rot": BL.IDENTITY_ROT, "scale": 1.0, "flags": 1},
        {"id": 0x1003, "model": models[1], "pos": (20150.0, -5900.0, 0.0), "rot": BL.IDENTITY_ROT, "scale": 1.0, "flags": 1},
        {"id": 0x1004, "model": models[2], "pos": (19900.0, -6200.0, 40.0), "rot": BL.IDENTITY_ROT, "scale": 1.0, "flags": 1},
    ]
    lights = [{"pos": (GATE_POS[0], GATE_POS[1], 120.0), "col": (1.0, 0.55, 0.2),
               "radius": 400.0, "fade": 1.0, "dimmer": 1.0}]
    return BL.pack_world(models, refs, lights, seq=2, tick=1)


def interior_world():
    models = ["furniture/chair01.nif", "clutter/dining set/basictankard01.nif"]
    refs = [
        {"id": 0x2001, "model": models[0], "pos": (800.0, 200.0, 0.0), "rot": BL.IDENTITY_ROT, "scale": 1.0, "flags": 1},
        {"id": 0x2002, "model": models[1], "pos": (820.0, 220.0, 70.0), "rot": BL.IDENTITY_ROT, "scale": 1.0, "flags": 1},
    ]
    lights = [{"pos": (800.0, 200.0, 180.0), "col": (1.0, 0.75, 0.45),
               "radius": 280.0, "fade": 1.0, "dimmer": 0.8}]
    return BL.pack_world(models, refs, lights, seq=4, tick=2)


def actor_record(t, seq):
    pos, _cell, _world, _form, root = place_of(t)
    # a small swing so the arm is not a copy of the root
    swing = ((t * 3.0) % 2.0) - 1.0
    bones = [
        (0, -1, root, (0.0, 0.0, 0.0, 1.0)),
        (1, 0, (root[0] + 30.0, root[1] + 10.0 * swing, root[2] + 40.0), (0.0, 0.05 * swing, 0.0, 1.0)),
    ]
    blob = BL.pack_actor(NPC_ID, NPC_BASE, 0, root, 0.0, 1.0, "actors/character/skeleton.nif", SIGURD, bones)
    payload = BL.pack_actors(["NPC", "NPC L UpperArm [LUar]"], [blob], seq=seq, tick=int(t * 5) + 1)
    return BR.Record(BR.CHANNEL_ACTORS, BR.ENC_COMPACT, t, payload)


def gear_record():
    actor = BL.pack_gear_actor(NPC_ID, NPC_BASE, ["armor/iron/cuirass_1.nif"], face_id=NPC_BASE)
    return BR.Record(BR.CHANNEL_GEAR, BR.ENC_COMPACT, 0.0, BL.pack_gear([actor], seq=2, tick=1))


def build_records():
    records = [
        BR.Record(BR.CHANNEL_WORLD, BR.ENC_COMPACT, 0.0, exterior_world()),
        BR.Record(BR.CHANNEL_WORLD, BR.ENC_COMPACT, 8.0, interior_world()),
        gear_record(),
    ]
    frame = 1
    held = None
    steps = 181  # 0.0 .. 18.0 inclusive at 10 Hz
    for i in range(steps):
        t = i / 10.0
        phase = phase_of(t)
        if phase == "menu":
            if held is None:
                held = frame
            use = held
        else:
            if held is not None:
                frame = held + 1
                held = None
            use = frame
            frame += 1
        records.append(camera_record(t, seq=2 + i * 2, frame=use))
        if i % 2 == 0:
            records.append(actor_record(t, seq=2 + i * 2))
    return records


def header():
    return {
        "scene": "whiterun_gate",
        "synthetic": True,
        "note": "Synthetic sample generated from shared/BridgeShared.h. Positions and names are made up; "
                "this file is not a capture of Skyrim and contains no game assets.",
        "beats": [
            {"t_ms": 0, "name": "gate_walk"},
            {"t_ms": 4000, "name": "weather_rain"},
            {"t_ms": 8000, "name": "interior"},
            {"t_ms": 12000, "name": "menu_open"},
            {"t_ms": 15000, "name": "menu_close"},
        ],
    }


def main(argv=None):
    path = OUT
    if argv:
        path = argv[0]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    records = build_records()
    BR.write_recording(path, header(), records)
    print("wrote %s (%d records)" % (path, len(records)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
