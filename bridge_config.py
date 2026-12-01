"""Machine paths for the Skyrim -> Unreal bridge.

Edit bridge_config.json (next to this file) or set an environment variable.
An empty json value means "use the default" (repo directory, this Python,
~/SkyrimBackups, or the Skyrim documents folder).

Environment variables win over the json file:
  SKYBRIDGE_ROOT, SKYBRIDGE_SKYRIM, SKYBRIDGE_UE, SKYBRIDGE_UE_EDITOR,
  SKYBRIDGE_PYTHON, SKYBRIDGE_BACKUPS, SKYBRIDGE_DOCUMENTS, SKYBRIDGE_CONFIG
"""
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))


def _load_json():
    path = os.environ.get("SKYBRIDGE_CONFIG") or os.path.join(_HERE, "bridge_config.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except FileNotFoundError:
        pass
    except Exception as exc:
        sys.stderr.write("bridge_config: could not read %s (%s)\n" % (path, exc))
    return {}


def _pick(env_name, key, data, default):
    env = os.environ.get(env_name)
    if env:
        return env
    val = data.get(key) if isinstance(data, dict) else None
    if isinstance(val, str) and val.strip():
        return val
    return default


def _documents(data):
    chosen = _pick("SKYBRIDGE_DOCUMENTS", "documents", data, "")
    if chosen:
        return chosen
    home = os.environ.get("USERPROFILE") or os.path.expanduser("~")
    one = os.path.join(home, "OneDrive", "Documents", "My Games", "Skyrim Special Edition")
    plain = os.path.join(home, "Documents", "My Games", "Skyrim Special Edition")
    if os.path.isdir(one):
        return one
    if os.path.isdir(plain):
        return plain
    return one


_DATA = _load_json()
ROOT = os.path.abspath(_pick("SKYBRIDGE_ROOT", "root", _DATA, _HERE))
GAME = _pick("SKYBRIDGE_SKYRIM", "skyrim", _DATA, r"D:\SteamLibrary\steamapps\common\Skyrim Special Edition")
UE_ENGINE = _pick("SKYBRIDGE_UE", "unreal_engine", _DATA, r"D:\UE_5.8")
UE = _pick(
    "SKYBRIDGE_UE_EDITOR",
    "unreal_editor",
    _DATA,
    os.path.join(UE_ENGINE, "Engine", "Binaries", "Win64", "UnrealEditor.exe"),
)
PYTHON = _pick("SKYBRIDGE_PYTHON", "python", _DATA, "") or sys.executable
AREA = os.path.join(ROOT, "area2")
DOCUMENTS = _documents(_DATA)
BACKUPS = _pick("SKYBRIDGE_BACKUPS", "backups", _DATA, "") or os.path.join(
    os.environ.get("USERPROFILE") or os.path.expanduser("~"), "SkyrimBackups"
)
PREFS = os.path.join(DOCUMENTS, "SkyrimPrefs.ini")
