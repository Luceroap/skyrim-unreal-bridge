"""Headless test-launch flag file, save picking, intro-ini edit, and the ready wait.

The plugin reads Data/SKSE/Plugins/SkyrimUnrealBridge.testlaunch. This module is
what start_bridge.py and tools/wait_ready.py share. It does not touch the game.
Packet offsets match shared/BridgeShared.h (version 4 tail starts at byte 500).
"""
import json
import os
import struct

MAGIC = 0x42554B53
LAUNCH_IDLE, LAUNCH_BOOTING, LAUNCH_MENUS = 0, 1, 2
LAUNCH_LOADING, LAUNCH_IN_WORLD, LAUNCH_READY, LAUNCH_FAILED = 3, 4, 5, 6
LAUNCH_FLAG_ACTIVE, LAUNCH_FLAG_READY, LAUNCH_FLAG_FAILED = 1, 2, 4
OFF_LAUNCH_STATE, OFF_LAUNCH_FLAGS, OFF_LAUNCH_DETAIL = 500, 504, 508
DETAIL_LEN = 64
PACKET_V4_SIZE = 572
STATE_NAME = {
    0: "idle", 1: "booting", 2: "menus", 3: "loading",
    4: "in-world", 5: "ready", 6: "failed",
}
FLAG_NAME = "SkyrimUnrealBridge.testlaunch"
AUTOLOAD_NAME = "SkyrimUnrealBridge.autoload"


def _trim(s):
    return s.strip()


def _ieq(a, b):
    return a.lower() == b.lower()


def parse_bool(value, fallback):
    v = _trim(value)
    if v == "":
        return True
    if v.lower() in ("1", "true", "yes", "on"):
        return True
    if v.lower() in ("0", "false", "no", "off"):
        return False
    return fallback


def parse_int(value, fallback, lo, hi):
    v = _trim(value)
    if not v or v[0] == "-" or not v.isdigit() and not (v[0] == "-" and v[1:].isdigit()):
        if not v or not (v.lstrip("-").isdigit()):
            return fallback
    try:
        n = int(v)
    except ValueError:
        return fallback
    return max(lo, min(hi, n))


def _lines(text):
    for raw in text.splitlines():
        line = raw.strip()
        if line.endswith("\r"):
            line = line[:-1].strip()
        if not line or line[0] in "#;":
            continue
        yield line


def parse_flag_text(text, file_present=True):
    """key=value options. The file existing turns the mode on; enabled=0 turns it off."""
    opt = {
        "file_present": bool(file_present),
        "enabled": bool(file_present),
        "save": "",
        "cell": "",
        "stable": 8,
        "skip_intro": True,
        "dismiss_popups": True,
        "timeout": 180,
    }
    if not file_present:
        opt["enabled"] = False
        return opt
    for line in _lines(text or ""):
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key, val = key.strip(), val.strip()
        if _ieq(key, "enabled"):
            opt["enabled"] = parse_bool(val, opt["enabled"])
        elif _ieq(key, "save"):
            opt["save"] = val
        elif _ieq(key, "cell"):
            opt["cell"] = val
        elif _ieq(key, "stable"):
            opt["stable"] = parse_int(val, opt["stable"], 1, 120)
        elif _ieq(key, "skip_intro"):
            opt["skip_intro"] = parse_bool(val, opt["skip_intro"])
        elif _ieq(key, "dismiss_popups"):
            opt["dismiss_popups"] = parse_bool(val, opt["dismiss_popups"])
        elif _ieq(key, "timeout"):
            opt["timeout"] = parse_int(val, opt["timeout"], 5, 3600)
    return opt


def parse_autoload_text(text):
    """Empty, or comments only, means the newest save. A bare line or save= names one."""
    for line in _lines(text or ""):
        if "=" not in line:
            return line.strip()
        key, val = line.split("=", 1)
        if _ieq(key.strip(), "save"):
            return val.strip()
    return ""


def render_flag(save="", cell="", stable=8, skip_intro=True, dismiss_popups=True, timeout=180):
    return (
        "# Headless test launch. Delete this file to disable.\n"
        "# python start_bridge.py --test-launch-off   restores Skyrim.ini and deletes this file.\n"
        "enabled=1\n"
        "save=%s\n"
        "cell=%s\n"
        "stable=%d\n"
        "skip_intro=%d\n"
        "dismiss_popups=%d\n"
        "timeout=%d\n"
    ) % (save or "", cell or "", int(stable), 1 if skip_intro else 0, 1 if dismiss_popups else 0, int(timeout))


def is_ess(name):
    return len(name) > 4 and name.lower().endswith(".ess")


def ess_stem(name):
    return name[:-4] if is_ess(name) else name


def _better(new, old):
    """new/old are (name, mtime). Newer mtime wins; equal mtime, greater name wins."""
    if old is None:
        return True
    if new[1] != old[1]:
        return new[1] > old[1]
    return new[0] > old[0]


def choose_save(files, selector):
    """files: iterable of (filename, mtime). Returns the .ess stem, or None.

    Empty selector, "newest", and "latest" pick the newest .ess. Otherwise an
    exact stem or filename wins over a substring. Non-.ess names are ignored,
    so Save.ess.bak is not a save.
    """
    selector = (selector or "").strip()
    newest = selector == "" or selector.lower() in ("newest", "latest")
    best_any = best_exact = best_sub = None
    for name, mtime in files:
        if not is_ess(name):
            continue
        item = (name, mtime)
        if _better(item, best_any):
            best_any = item
        if newest:
            continue
        stem = ess_stem(name)
        if _ieq(stem, selector) or _ieq(name, selector):
            if _better(item, best_exact):
                best_exact = item
        elif selector.lower() in name.lower():
            if _better(item, best_sub):
                best_sub = item
    pick = best_any if newest else (best_exact or best_sub)
    return ess_stem(pick[0]) if pick else None


def parse_packet(blob):
    """One snapshot of the camera mapping. busy=True means read it again."""
    if blob is None:
        return None
    if len(blob) < 16:
        return {"short": True}
    magic, ver, seq, frame = struct.unpack_from("<4I", blob, 0)
    out = {"magic": magic, "version": ver, "seq": seq, "frame": frame}
    if magic != MAGIC:
        out["bad_magic"] = True
        return out
    if seq % 2:
        out["busy"] = True
        return out
    if ver < 4:
        out["unsupported"] = True
        return out
    if len(blob) < PACKET_V4_SIZE:
        out["short"] = True
        return out
    state, flags = struct.unpack_from("<II", blob, OFF_LAUNCH_STATE)
    raw = blob[OFF_LAUNCH_DETAIL:OFF_LAUNCH_DETAIL + DETAIL_LEN]
    detail = raw.split(b"\0", 1)[0].decode("latin1", "replace")
    out.update(
        state=state, flags=flags, detail=detail,
        ready=bool(flags & LAUNCH_FLAG_READY) or state == LAUNCH_READY,
        failed=bool(flags & LAUNCH_FLAG_FAILED) or state == LAUNCH_FAILED,
    )
    return out


def wait_ready(read_once, timeout=180, poll=0.05, now=None, sleep=None, on_change=None):
    """Block until the plugin reports ready or failed, or the timeout.

    read_once() returns a packet dict (parse_packet) or None when the mapping
    is not there yet. now() and sleep(seconds) are injectable for tests.
    """
    import time
    now = now or time.monotonic
    sleep = sleep or time.sleep
    deadline = now() + timeout
    last_key = None
    last = None
    while True:
        view = read_once()
        if view and view.get("busy"):
            sleep(min(poll, 0.01))
            if now() >= deadline:
                return {"timed_out": True, "last": last}
            continue
        if view and view.get("unsupported"):
            view["timed_out"] = False
            return view
        if view and not view.get("short") and not view.get("bad_magic"):
            key = (view.get("state"), view.get("detail"))
            if key != last_key:
                last_key = key
                if on_change:
                    on_change(view)
            last = view
            if view.get("ready"):
                view["timed_out"] = False
                return view
            if view.get("failed"):
                view["timed_out"] = False
                return view
        if now() >= deadline:
            return {"timed_out": True, "last": last}
        sleep(poll)


def result_code(view):
    """0 ready, 2 plugin failure, 3 old plugin, 1 timeout or no packet."""
    if not view or view.get("timed_out"):
        return 1
    if view.get("unsupported"):
        return 3
    if view.get("ready"):
        return 0
    if view.get("failed"):
        return 2
    return 1


def _ini_lines(text):
    return text.replace("\r\n", "\n").replace("\r", "\n").split("\n")


def transform_intro(text, value=""):
    """Set sIntroSequence under [General]. Returns (new_text, previous or None if absent)."""
    lines = _ini_lines(text)
    if lines and lines[-1] == "":
        lines = lines[:-1]
    old = None
    found = False
    section = ""
    general_at = None
    for i, ln in enumerate(lines):
        stripped = ln.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1].strip().lower()
            if section == "general" and general_at is None:
                general_at = i
            continue
        if stripped.startswith(("#", ";")) or "=" not in ln:
            continue
        key = ln.split("=", 1)[0].strip()
        if key.lower() == "sintrosequence":
            old = ln.split("=", 1)[1]
            lines[i] = "%s=%s" % (key, value)
            found = True
            break
    if not found:
        row = "sIntroSequence=%s" % value
        if general_at is None:
            if lines and lines[-1] != "":
                lines.append("")
            lines.append("[General]")
            lines.append(row)
        else:
            lines.insert(general_at + 1, row)
    body = "\n".join(lines)
    if body and not body.endswith("\n"):
        body += "\n"
    return body, (None if not found else old)


def restore_intro_text(text, old_value):
    """Put sIntroSequence back. old_value None removes the line this mode added."""
    lines = _ini_lines(text)
    if lines and lines[-1] == "":
        lines = lines[:-1]
    out = []
    done = False
    for ln in lines:
        stripped = ln.strip()
        if not done and not stripped.startswith(("#", ";")) and "=" in ln:
            key = ln.split("=", 1)[0].strip()
            if key.lower() == "sintrosequence":
                done = True
                if old_value is None:
                    continue
                out.append("%s=%s" % (key, old_value))
                continue
        out.append(ln)
    body = "\n".join(out)
    if body and not body.endswith("\n"):
        body += "\n"
    return body


def _read(path):
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def apply_intro_skip(ini_path, backup_json, copy_dir=None):
    """Blank sIntroSequence. Original value is kept once in backup_json. Returns True if the file changed."""
    if not os.path.exists(ini_path):
        return False
    os.makedirs(os.path.dirname(backup_json) or ".", exist_ok=True)
    recorded = None
    if os.path.exists(backup_json):
        with open(backup_json, encoding="utf-8") as handle:
            recorded = json.load(handle)
    original = _read(ini_path)
    if recorded is None:
        if copy_dir:
            import shutil
            import time
            os.makedirs(copy_dir, exist_ok=True)
            shutil.copy2(ini_path, os.path.join(copy_dir, "Skyrim.ini.%s" % time.strftime("%Y%m%d-%H%M%S")))
        new_text, old = transform_intro(original, "")
        with open(backup_json, "w", encoding="utf-8") as handle:
            json.dump({"path": ini_path, "sIntroSequence": old}, handle, indent=1)
    else:
        new_text, _old = transform_intro(original, "")
    if new_text != original.replace("\r\n", "\n").replace("\r", "\n"):
        _write(ini_path, new_text)
        return True
    return False


def undo_intro_skip(ini_path, backup_json):
    """Restore sIntroSequence from backup_json and delete the backup. Returns True if restored."""
    if not os.path.exists(backup_json) or not os.path.exists(ini_path):
        return False
    with open(backup_json, encoding="utf-8") as handle:
        recorded = json.load(handle)
    restored = restore_intro_text(_read(ini_path), recorded.get("sIntroSequence"))
    _write(ini_path, restored)
    os.remove(backup_json)
    return True


def write_flag_file(path, **opts):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    _write(path, render_flag(**opts))


def ensure_empty_autoload(path):
    """Create a zero-byte .autoload if it is missing. Leave an existing one alone."""
    if os.path.exists(path):
        return False
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    open(path, "wb").close()
    return True
