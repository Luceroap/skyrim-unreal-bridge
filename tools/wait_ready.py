"""Block until the headless test launch says the player is in a stable cell.

    python tools/wait_ready.py [--timeout 180] [--poll 0.25]

Exit 0 when launchState is ready, 2 when the plugin reports failure,
3 when the installed plugin is older than packet version 4, 1 on timeout.
The mapping is Local\\SkyrimUnrealBridge_v1 (see shared/BridgeShared.h).
"""
import argparse
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from tools.test_launch import STATE_NAME, result_code, wait_ready


def windows_read_once():
    """One seqlock read of the camera packet. None if the mapping is not up yet."""
    import ctypes
    import ctypes.wintypes as wt
    import struct
    import time

    from tools.test_launch import MAGIC, PACKET_V4_SIZE, parse_packet

    k = ctypes.windll.kernel32
    k.OpenFileMappingW.restype = ctypes.c_void_p
    k.MapViewOfFile.restype = ctypes.c_void_p
    k.MapViewOfFile.argtypes = [ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.DWORD, ctypes.c_size_t]
    h = k.OpenFileMappingW(4, False, "Local\\SkyrimUnrealBridge_v1")
    if not h:
        return None
    p = k.MapViewOfFile(h, 4, 0, 0, 0)
    try:
        if not p:
            return None
        for _ in range(6):
            hdr = ctypes.string_at(p, 16)
            magic, ver, seq, frame = struct.unpack("<4I", hdr)
            if magic != MAGIC:
                return {"magic": magic, "version": ver, "seq": seq, "frame": frame, "bad_magic": True}
            if ver < 4:
                return {"magic": magic, "version": ver, "seq": seq, "frame": frame, "unsupported": True}
            if seq % 2:
                time.sleep(0.001)
                continue
            blob = ctypes.string_at(p, PACKET_V4_SIZE)
            seq2 = struct.unpack_from("<I", blob, 8)[0]
            if seq2 != seq or seq2 % 2:
                time.sleep(0.001)
                continue
            return parse_packet(blob)
        return {"busy": True}
    finally:
        if p:
            k.UnmapViewOfFile(ctypes.c_void_p(p))
        k.CloseHandle(ctypes.c_void_p(h))


def describe(view):
    if not view:
        return "no packet"
    if view.get("timed_out"):
        last = view.get("last")
        if not last:
            return "timed out before the plugin published a packet"
        return "timed out in %s (%s)" % (STATE_NAME.get(last.get("state"), "?"), last.get("detail") or "")
    if view.get("unsupported"):
        return "installed plugin packet is version %s (need 4). Rebuild the plugin and start Skyrim from start_bridge.py so it gets installed." % view.get("version")
    if view.get("bad_magic"):
        return "shared memory is not the bridge packet"
    name = STATE_NAME.get(view.get("state"), str(view.get("state")))
    detail = view.get("detail") or ""
    return "%s %s" % (name, detail)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Wait until the headless test launch is ready.")
    ap.add_argument("--timeout", type=float, default=180)
    ap.add_argument("--poll", type=float, default=0.25)
    args = ap.parse_args(argv)
    last_line = [None]

    def on_change(view):
        line = describe(view)
        if line != last_line[0]:
            print(line, flush=True)
            last_line[0] = line

    view = wait_ready(windows_read_once, timeout=args.timeout, poll=args.poll, on_change=on_change)
    code = result_code(view)
    print(describe(view), flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
