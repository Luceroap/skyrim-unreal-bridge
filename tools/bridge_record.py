"""Record a live Skyrim bridge session to a .skyrec file. Windows only.

Run it while Skyrim is in the world with the SKSE plugin loaded. It samples the
four mappings (camera, world, actors, gear) and writes compact records, so a
later replay does not need the game. Menus are recorded too: the plugin keeps
writing ui flags while a menu is open, which is the part automation cannot click
through.

    python tools/bridge_record.py --seconds 60 --out recordings/my_session.skyrec

Close this script before starting tools/bridge_replay.py. The two of them would
otherwise share the mappings with the game and fight over the same bytes.
"""
import argparse
import struct
import sys
import time

import bridge_logic as BL
import bridge_recording as BR


def _kernel32():
    import ctypes
    k32 = ctypes.windll.kernel32
    k32.OpenFileMappingW.restype = ctypes.c_void_p
    k32.MapViewOfFile.restype = ctypes.c_void_p
    k32.MapViewOfFile.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t]
    return k32


def open_mapping(name):
    k32 = _kernel32()
    h = k32.OpenFileMappingW(4, False, name)  # FILE_MAP_READ
    if not h:
        return None
    return k32.MapViewOfFile(h, 4, 0, 0, 0)


def read_stable(view, size, tries=4):
    """One seqlock read. None if the writer held the mapping for every try."""
    for _ in range(tries):
        before = struct.unpack_from("<I", BL.mem_read(view, 8, 4))[0]
        if before & 1:
            continue
        data = BL.mem_read(view, 0, size)
        after = struct.unpack_from("<I", BL.mem_read(view, 8, 4))[0]
        if BL.seq_stable(before, after):
            return data
    return None


def record(seconds, out_path, camera_hz=30.0, actor_hz=10.0, world_hz=5.0, gear_hz=1.0):
    cam = open_mapping(BR.MAPPING_NAME["camera"])
    if not cam:
        raise SystemExit("camera mapping Local\\SkyrimUnrealBridge_v1 is not open. "
                         "Start Skyrim with the SKSE plugin loaded, then run this again.")
    views = {"camera": cam}
    for name in ("world", "actors", "gear"):
        views[name] = open_mapping(BR.MAPPING_NAME[name])
    present = [n for n, v in views.items() if v]
    print("recording %s for %.0f s from %s" % (out_path, seconds, ", ".join(present)))

    records = []
    seen = {"camera": None, "world": None, "actors": None, "gear": None}
    next_ok = {"camera": 0.0, "world": 0.0, "actors": 0.0, "gear": 0.0}
    min_gap = {"camera": 1.0 / camera_hz, "world": 1.0 / world_hz, "actors": 1.0 / actor_hz, "gear": 1.0 / gear_hz}
    t0 = time.perf_counter()
    deadline = t0 + seconds
    while time.perf_counter() < deadline:
        t = time.perf_counter() - t0
        if views["camera"] and t >= next_ok["camera"]:
            raw = read_stable(views["camera"], BL.PKT_SIZE_V3)
            if raw and struct.unpack_from("<I", raw, 0)[0] == BL.CAMERA_MAGIC:
                seq = struct.unpack_from("<I", raw, 8)[0]
                if seq != seen["camera"]:
                    seen["camera"] = seq
                    records.append(BR.Record(BR.CHANNEL_CAMERA, BR.ENC_RAW, t, raw))
                    next_ok["camera"] = t + min_gap["camera"]
        if views["world"] and t >= next_ok["world"]:
            raw = read_stable(views["world"], BL.WORLD_SIZE)
            if raw and struct.unpack_from("<I", raw, 0)[0] == BL.WORLD_MAGIC:
                tick = struct.unpack_from("<I", raw, 12)[0]
                if tick != seen["world"]:
                    seen["world"] = tick
                    records.append(BR.Record(BR.CHANNEL_WORLD, BR.ENC_COMPACT, t, BL.compact_world_from_full(raw)))
            next_ok["world"] = t + min_gap["world"]
        if views["actors"] and t >= next_ok["actors"]:
            raw = read_stable(views["actors"], BL.ACTORS_SIZE)
            if raw and struct.unpack_from("<I", raw, 0)[0] == BL.ACTORS_MAGIC:
                seq = struct.unpack_from("<I", raw, 8)[0]
                if seq != seen["actors"]:
                    seen["actors"] = seq
                    records.append(BR.Record(BR.CHANNEL_ACTORS, BR.ENC_COMPACT, t, BL.compact_actors_from_full(raw)))
                    next_ok["actors"] = t + min_gap["actors"]
        if views["gear"] and t >= next_ok["gear"]:
            raw = read_stable(views["gear"], BL.GEAR_SIZE)
            if raw and struct.unpack_from("<I", raw, 0)[0] == BL.GEAR_MAGIC:
                tick = struct.unpack_from("<I", raw, 12)[0]
                if tick != seen["gear"]:
                    seen["gear"] = tick
                    records.append(BR.Record(BR.CHANNEL_GEAR, BR.ENC_COMPACT, t, BL.compact_gear_from_full(raw)))
            next_ok["gear"] = t + min_gap["gear"]
        time.sleep(0.005)

    header = {
        "note": "Recorded from the live shared-memory mappings. Replay with tools/bridge_replay.py after Skyrim is closed.",
        "seconds": seconds,
        "channels": present,
    }
    BR.write_recording(out_path, header, records)
    print("wrote %d records to %s" % (len(records), out_path))
    return records


def main(argv=None):
    p = argparse.ArgumentParser(description="Record SkyrimUnrealBridge shared memory to a .skyrec file.")
    p.add_argument("--seconds", type=float, default=30.0)
    p.add_argument("--out", default="recordings/session.skyrec")
    p.add_argument("--camera-hz", type=float, default=30.0)
    p.add_argument("--actor-hz", type=float, default=10.0)
    args = p.parse_args(argv)
    if sys.platform != "win32":
        raise SystemExit("bridge_record.py reads Windows shared memory. On this machine, generate or "
                         "inspect a file with tools/make_bridge_sample.py and tools/bridge_fake.py.")
    record(args.seconds, args.out, camera_hz=args.camera_hz, actor_hz=args.actor_hz)
    return 0


if __name__ == "__main__":
    sys.exit(main())
