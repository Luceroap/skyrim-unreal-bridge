"""Load bridge_config for modules that live under unreal/SkyBridge.

The editor's Python path is this folder, not the repo root. Walk up to the
config module so a moved checkout still resolves area2 and the game folders.
"""
import os
import sys


def repo_root():
    d = os.path.dirname(os.path.abspath(__file__))
    for _ in range(8):
        if os.path.isfile(os.path.join(d, "bridge_config.py")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    env = os.environ.get("SKYBRIDGE_ROOT")
    if env:
        return env
    return os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))


ROOT_DIR = repo_root()
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import bridge_config

ROOT = bridge_config.ROOT
AREA = bridge_config.AREA
GAME = bridge_config.GAME
UE = bridge_config.UE
BACKUPS = bridge_config.BACKUPS
DOCUMENTS = bridge_config.DOCUMENTS
