"""Write a .skyrec file back into the Skyrim bridge shared-memory mappings. Windows only.

Close Skyrim first. This process creates Local\\SkyrimUnrealBridge_v1, _world_v1,
_actors_v1 and _gear_v1 and fills them at the recorded rate. Then start the Unreal
side the usual way (play.py, or the editor). It reads those names and cannot tell
a replay from the game. Stop this script and the mappings disappear with it.

    python tools/bridge_replay.py recordings/whiterun_gate_sample.skyrec
    python tools/bridge_replay.py recordings/my_session.skyrec --loop --speed 1

The sample recording is synthetic (tools/make_bridge_sample.py). A session you
recorded yourself is tools/bridge_record.py. On Linux or macOS, where there is
no named shared memory, use tools/bridge_fake.py --dump, or set SKYBRIDGE_RECORDING
so the Python consumers read the file directly.
"""
import argparse
import sys
import time

import bridge_recording as BR


def _create_mappings():
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileMappingW.restype = ctypes.c_void_p
    k32.CreateFileMappingW.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_wchar_p]
    k32.MapViewOfFile.restype = ctypes.c_void_p
    k32.MapViewOfFile.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t]
    invalid = ctypes.c_void_p(-1)
    page_readwrite = 0x04
    file_map_all = 0x000F001F
    opened = {}
    for name, mapping in BR.MAPPING_NAME.items():
        size = BR.MAPPING_SIZE[name]
        handle = k32.CreateFileMappingW(invalid, None, page_readwrite, 0, size, mapping)
        if not handle:
            raise OSError(ctypes.get_last_error(), "CreateFileMappingW failed for " + mapping)
        ptr = k32.MapViewOfFile(handle, file_map_all, 0, 0, size)
        if not ptr:
            raise OSError(ctypes.get_last_error(), "MapViewOfFile failed for " + mapping)
        opened[name] = (handle, ptr, size)
    return k32, opened


def _memmove(ptr, data):
    import ctypes
    ctypes.memmove(ptr, data, len(data))


def publish_mapping(ptr, blob):
    """Seqlock write: odd seq, body, even seq. Matches publish() in bridge_recording."""
    import ctypes
    import struct
    seq = struct.unpack_from("<I", blob, 8)[0] & ~1
    odd = struct.pack("<I", seq | 1)
    even = struct.pack("<I", seq)
    ctypes.memmove(ptr + 8, odd, 4)
    if len(blob) > 12:
        ctypes.memmove(ptr + 12, blob[12:], len(blob) - 12)
    ctypes.memmove(ptr, blob[:8], 8)
    ctypes.memmove(ptr + 8, even, 4)


def play(path, speed=1.0, loop=False):
    header, records = BR.read_recording(path)
    if not records:
        raise SystemExit("recording has no samples: %s" % path)
    _k32, opened = _create_mappings()
    print("replaying %s  (%.2f s, %d records, speed %s%s)" % (
        path, BR.duration_of(records), len(records), speed, ", looping" if loop else ""))
    print("mappings are live. Start Unreal / the bridge Python. Ctrl+C stops the replay and drops the mappings.")
    note = header.get("note")
    if note:
        print(note)
    try:
        while True:
            grouped = []
            for rec in records:
                if grouped and abs(grouped[-1][0] - rec.t) < 1e-6:
                    grouped[-1][1].append(rec)
                else:
                    grouped.append((rec.t, [rec]))
            prev = grouped[0][0]
            for t, batch in grouped:
                delay = BR.frame_delay(prev, t, speed)
                if delay:
                    time.sleep(delay)
                prev = t
                for rec in batch:
                    name = BR.CHANNEL_NAME[rec.channel]
                    blob = bytearray(BR.expand_record(rec))
                    _handle, ptr, size = opened[name]
                    if len(blob) < size and name == "camera":
                        # drop a stale crosshair when this sample is a shorter packet
                        import ctypes
                        ctypes.memset(ptr + len(blob), 0, size - len(blob))
                    publish_mapping(ptr, blob)
            if not loop:
                break
    except KeyboardInterrupt:
        print("replay stopped")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="Replay a .skyrec file into the bridge shared-memory mappings.")
    p.add_argument("recording")
    p.add_argument("--speed", type=float, default=1.0)
    p.add_argument("--loop", action="store_true")
    args = p.parse_args(argv)
    if sys.platform != "win32":
        raise SystemExit("bridge_replay.py writes Windows shared memory (Local\\SkyrimUnrealBridge_*). "
                         "Here, run: python tools/bridge_fake.py %s --dump" % args.recording)
    if args.speed <= 0:
        raise SystemExit("--speed must be positive")
    return play(args.recording, speed=args.speed, loop=args.loop)


if __name__ == "__main__":
    sys.exit(main())
