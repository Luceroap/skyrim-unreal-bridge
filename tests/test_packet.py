"""Camera / world / actor / gear packet layout, including the v2 and v3 tails."""
import struct

import bridge_logic as BL


def test_sizes_match_the_header():
    assert BL.PKT_SIZE_V1 == 300
    assert BL.PKT_SIZE == 436
    assert BL.PKT_SIZE_V3 == 500
    assert BL.WORLD_SIZE == 32 + 4096 * 128 + 16384 * 64 + 512 * 36
    assert BL.APOSE == 180 + 320 * 32
    assert BL.GEAR_ACTOR_SIZE == 32 + 24 * 112 + 2 * 112 + 24 * 200


def test_v1_v2_v3_roundtrip_and_indexes():
    common = dict(frame=7, player_pos=(1.0, 2.0, 3.0), cam_pos=(4.0, 5.0, 6.0), fov=90.0,
                  game_hour=13.25, weather="SkyrimCloudy", cell="Whiterun", worldspace="Whiterun",
                  weather_form=0x10, cell_form=0x100)
    v1 = BL.parse_packet(BL.pack_packet(version=1, **common))
    assert v1["version"] == 1 and v1["weather"] == "SkyrimCloudy" and v1["ui_flags"] == 0
    assert v1["crosshair"] == "" and len(v1["tuple"]) == 30
    assert len(BL.pack_packet(version=1, **common)) == BL.PKT_SIZE_V1

    v2 = BL.pack_packet(version=2, ui_flags=BL.UI_IN_WORLD, rain=0.25, fog_far=4000.0,
                        health=(10.0, 20.0), crosshair="ignored", **common)
    assert len(v2) == BL.PKT_SIZE
    # a v2 reader (live_bridge) unpacks this exact format
    tup = struct.unpack(BL.PKT_FMT, v2)
    assert tup[0] == BL.CAMERA_MAGIC and tup[1] == 2 and tup[3] == 7
    assert tup[10:13] == (4.0, 5.0, 6.0)
    assert tup[27].split(b"\0")[0] == b"SkyrimCloudy"
    assert tup[29].split(b"\0")[0] == b"Whiterun"
    assert tup[30] == BL.UI_IN_WORLD and tup[37] == 0.25 and tup[62] == 4000.0
    assert tup[31:33] == (10.0, 20.0)
    parsed = BL.parse_packet(v2)
    assert parsed["fog_far"] == 4000.0 and parsed["crosshair"] == ""

    v3 = BL.pack_packet(version=3, ui_flags=BL.UI_IN_WORLD | BL.UI_WEAPON, crosshair="Talk\tSigurd", **common)
    assert len(v3) == BL.PKT_SIZE_V3
    wide = struct.unpack(BL.PKT_FMT_V3, v3)
    assert wide[64].split(b"\0")[0] == b"Talk\tSigurd"
    # the v2 prefix the editor reads does not include the crosshair, and the rest matches
    assert struct.unpack(BL.PKT_FMT, v3[:BL.PKT_SIZE]) == wide[:64]
    assert BL.parse_packet(v3)["crosshair"] == "Talk\tSigurd"
    assert BL.crosshair_parts("Talk\tSigurd") == ("Talk", "Sigurd")
    assert BL.crosshair_parts("Door") == ("", "Door")


def test_read_camera_any_matches_remaster_watch():
    blob = bytearray(BL.PKT_SIZE_V3)
    raw = BL.pack_packet(version=3, seq=4, frame=3, ui_flags=BL.UI_IN_WORLD, crosshair="Open\tGate")
    blob[:len(raw)] = raw
    v = BL.read_camera_any(blob)
    assert v[1] == 3 and v[2] == 4 and BL.crosshair_text(v[64]) == "Open\tGate"
    short = BL.read_camera_tuple(blob)
    assert len(short) == 64 and short[2] == 4


def test_seqlock_and_world_actor_gear_roundtrip():
    assert BL.seq_stable(4, 4) and not BL.seq_stable(5, 5) and not BL.seq_stable(4, 6)

    models = ["architecture/whiterun/wrgate01.nif", "clutter/dining set/basictankard01.nif"]
    refs = [{"id": 0x1001, "model": models[0], "pos": (1.0, 2.0, 3.0), "rot": BL.IDENTITY_ROT, "scale": 1.5, "flags": 1},
            {"id": 0x1004, "model": models[1], "pos": (9.0, 8.0, 7.0), "scale": 1.0, "flags": 1}]
    lights = [{"pos": (1.0, 2.0, 3.0), "col": (1.0, 0.5, 0.0), "radius": 400.0, "fade": 0.5, "dimmer": 0.8}]
    _hdr, got_models, got_refs, got_lights = BL.parse_world(BL.pack_world(models, refs, lights, seq=2, tick=9))
    assert got_models == models
    assert got_refs[0]["id"] == 0x1001 and got_refs[0]["scale"] == 1.5 and got_refs[0]["nif"] == models[0]
    assert got_refs[1]["nif"] == models[1]
    assert got_lights[0]["radius"] == 400.0 and got_lights[0]["dimmer"] == 0.8
    assert _hdr[2] == 2 and _hdr[3] == 9

    bones = [(0, -1, (1.0, 2.0, 3.0), (0.0, 0.0, 0.0, 1.0)),
             (1, 0, (4.0, 5.0, 6.0), (0.0, 0.0, 0.1, 1.0))]
    actor = BL.pack_actor(0xA11, 0x51, 0, (1.0, 2.0, 3.0), 0.2, 1.0, "actors/character/skeleton.nif", "Sigurd", bones)
    payload = BL.pack_actors(["NPC", "NPC L UpperArm [LUar]"], [actor], seq=6, tick=3)
    hdr, names, actors = BL.parse_actors(payload)
    assert names == ["NPC", "NPC L UpperArm [LUar]"]
    assert actors[0]["name"] == "Sigurd" and actors[0]["base"] == 0x51
    assert actors[0]["bones"]["NPC"][0] == (1.0, 2.0, 3.0)
    assert actors[0]["bones"]["NPC L UpperArm [LUar]"][2] == 0  # parent index
    assert hdr[2] == 6

    gear = BL.pack_gear([BL.pack_gear_actor(0xA11, 0x51, ["armor/iron/cuirass_1.nif"], weapon_flags=1,
                                            weapons=("weapons/iron/sword.nif", ""), face_id=0x51)])
    _gh, gears = BL.parse_gear(gear)
    assert gears[0]["paths"] == ["armor/iron/cuirass_1.nif"]
    assert gears[0]["weapons"] == ["weapons/iron/sword.nif", ""]
    assert gears[0]["weapon_flags"] == 1 and gears[0]["face"] == 0x51
