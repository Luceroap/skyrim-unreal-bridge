"""Cross-platform stand-in for the four shared-memory mappings.

The Unreal-side Python (live_bridge, npc_live, remaster_watch) asks view_for(name)
before it opens a Windows file mapping. When a recording is installed, or the
environment variable SKYBRIDGE_RECORDING points at a .skyrec file, they read the
recording instead of Skyrim. Nothing is installed by default, so a normal play
session is unchanged.

    python tools/bridge_fake.py recordings/whiterun_gate_sample.skyrec --dump
    python tools/bridge_fake.py recordings/whiterun_gate_sample.skyrec --at 12.5

On Windows, tools/bridge_replay.py writes the same bytes into the real mappings
so the editor can follow a recording with Skyrim closed.
"""
import argparse
import os
import sys
import time

import bridge_logic as BL
import bridge_recording as BR

_session = None


class Session:
    """In-memory mappings that follow a recording."""

    def __init__(self, path, autoplay=True, speed=1.0, loop=True):
        self.path = path
        self.header, self.records = BR.read_recording(path)
        self.duration = BR.duration_of(self.records)
        self.autoplay = autoplay
        self.speed = speed
        self.loop = loop
        self.buffers = BR.empty_buffers()
        self._t = 0.0
        self._applied = None
        self._t0 = time.perf_counter()
        self.seek(0.0)

    def now(self):
        if not self.autoplay:
            return self._t
        elapsed = (time.perf_counter() - self._t0) * self.speed
        if self.loop and self.duration > 0:
            elapsed %= self.duration
        elif self.duration > 0:
            elapsed = min(elapsed, self.duration)
        return elapsed

    def seek(self, t):
        self._t = float(t)
        self._t0 = time.perf_counter() - (self._t / self.speed if self.speed else 0.0)
        self._publish(self._t)
        return self._t

    def _publish(self, t):
        chosen = BR.latest_by_channel(self.records, t)
        key = tuple(sorted((ch, rec.t, len(rec.payload)) for ch, rec in chosen.items()))
        if key == self._applied:
            return
        self._applied = key
        for rec in chosen.values():
            name = BR.CHANNEL_NAME[rec.channel]
            expanded = bytearray(BR.expand_record(rec))
            dst = self.buffers[name]
            if name == "camera" and len(expanded) < len(dst):
                dst[len(expanded):] = b"\0" * (len(dst) - len(expanded))
            BR.publish(dst, expanded)

    def view(self, name):
        self._publish(self.now())
        if name in self.buffers:
            return self.buffers[name]
        for short, mapping in BR.MAPPING_NAME.items():
            if name == mapping:
                return self.buffers[short]
        return None

    def camera_at(self, t):
        self.seek(t)
        return BL.parse_packet(self.buffers["camera"])


def install(path, autoplay=True, speed=1.0, loop=True):
    """Make view_for serve this recording. Returns the Session."""
    global _session
    _session = Session(path, autoplay=autoplay, speed=speed, loop=loop)
    return _session


def uninstall():
    global _session
    _session = None


def view_for(name):
    """The recording's buffer for a mapping name, or None when no recording is active.

    SKYBRIDGE_RECORDING is read on the first call. A bad path raises, so a requested
    recording is not silently replaced by a live mapping.
    """
    global _session
    if _session is None:
        env = os.environ.get("SKYBRIDGE_RECORDING")
        if not env:
            return None
        install(env)
    if _session is None:
        return None
    return _session.view(name)


def _flags(ui):
    names = []
    for bit, label in ((BL.UI_SHOW_SKYRIM, "show_skyrim"), (BL.UI_MAIN_MENU, "main_menu"),
                       (BL.UI_LOADING, "loading"), (BL.UI_COMBAT, "combat"),
                       (BL.UI_SNEAKING, "sneak"), (BL.UI_WEAPON, "weapon"),
                       (BL.UI_IN_WORLD, "in_world")):
        if ui & bit:
            names.append(label)
    return ",".join(names) if names else "0"


def dump(path):
    header, records = BR.read_recording(path)
    print("recording %s" % path)
    note = header.get("note") or header.get("scene") or ""
    if note:
        print(note)
    counts = {}
    for rec in records:
        counts[BR.CHANNEL_NAME[rec.channel]] = counts.get(BR.CHANNEL_NAME[rec.channel], 0) + 1
    print("duration %.2fs  records %s" % (BR.duration_of(records), counts))
    session = Session(path, autoplay=False, loop=False)
    beats = header.get("beats") or []
    if not beats:
        beats = [{"t_ms": 0, "name": "start"}]
    for beat in beats:
        t = beat.get("t", beat.get("t_ms", 0) / 1000.0)
        cam = session.camera_at(t)
        _, models, refs, _lights = BL.parse_world(session.buffers["world"])
        _hdr, _names, actors = BL.parse_actors(session.buffers["actors"])
        print("  t=%5.2f  %-12s  %-16s  cell=%-14s  ws=%-10s  flags=%s  xhair=%r  refs=%d actors=%d" % (
            t, beat.get("name", ""), cam["weather"], cam["cell"], cam["worldspace"] or "-",
            _flags(cam["ui_flags"]), cam["crosshair"], len(refs), len(actors)))
        if models:
            print("           models: %s" % ", ".join(models))


def main(argv=None):
    p = argparse.ArgumentParser(description="Play a SkyBridge recording into in-memory mappings and print it.")
    p.add_argument("recording")
    p.add_argument("--dump", action="store_true", help="print the beats and exit (no Windows needed)")
    p.add_argument("--at", type=float, default=None, help="print the camera packet at this time, in seconds")
    args = p.parse_args(argv)
    if args.dump or args.at is None:
        dump(args.recording)
    if args.at is not None:
        session = Session(args.recording, autoplay=False, loop=False)
        cam = session.camera_at(args.at)
        print("t=%.3f frame=%s hour=%.2f cam=%s weather=%s ws=%r flags=%s crosshair=%r" % (
            args.at, cam["frame"], cam["game_hour"],
            ",".join("%.0f" % c for c in cam["cam_pos"]), cam["weather"], cam["worldspace"],
            _flags(cam["ui_flags"]), cam["crosshair"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
