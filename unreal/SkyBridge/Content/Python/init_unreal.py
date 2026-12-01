"""Project startup: start the Skyrim live bridge once the editor is fully up (avoids -ExecutePythonScript, which closed the editor)."""
import os, sys
import unreal

def _sky_dir():
    d = os.path.dirname(os.path.abspath(__file__))
    for _ in range(8):
        if os.path.isfile(os.path.join(d, "live_bridge.py")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent
    return None


_SB = _sky_dir()
if _SB and _SB not in sys.path:
    sys.path.insert(0, _SB)


def _disable_file():
    try:
        from sb_paths import AREA
        return os.path.join(AREA, "no_autostart.txt")
    except Exception:
        if not _SB:
            return ""
        return os.path.join(os.path.dirname(os.path.dirname(_SB)), "area2", "no_autostart.txt")


DISABLE = _disable_file()
_state = {"n": 0, "h": None}


def _boot(dt):
    _state["n"] += 1
    if _state["n"] < 240:                       # ~ a few seconds of ticks so the editor finishes loading
        return
    unreal.unregister_slate_post_tick_callback(_state["h"])
    if DISABLE and os.path.exists(DISABLE):
        return
    if _SB and _SB not in sys.path:
        sys.path.insert(0, _SB)
    try:
        import live_bridge          # noqa: F401  (module start() runs on import)
    except Exception as e:
        unreal.log_error("[SkyBridgeLive] boot failed: %s" % e)


_state["h"] = unreal.register_slate_post_tick_callback(_boot)
