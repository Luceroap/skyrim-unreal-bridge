"""live_bridge still imports on a machine with no Unreal, and its rules are the shared ones.

area2/test_spaced_names.py execs the module the same way (it strips the start() call).
This checks that wiring bridge_logic in did not break that, and that the names the
editor uses are the names the unit tests cover.
"""
import ctypes
import os
import sys
import types
from unittest import mock

import bridge_logic as BL

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(BL.__file__)))
LIVE = os.path.join(ROOT, "unreal", "SkyBridge", "live_bridge.py")


def test_delegates_match_and_the_module_still_execs():
    ctypes.windll = types.SimpleNamespace(kernel32=mock.Mock())
    sys.modules["unreal"] = mock.MagicMock()
    src = open(LIVE, encoding="utf-8").read()
    assert src.rstrip().endswith("start()")
    mod = types.ModuleType("live_bridge_under_test")
    mod.__file__ = LIVE
    code = src.rstrip()[:-len("start()")]
    exec(compile(code, LIVE, "exec"), mod.__dict__)
    assert mod.PKT_FMT == BL.PKT_FMT and mod.PKT_SIZE == BL.PKT_SIZE and mod.WORLD_SIZE == BL.WORLD_SIZE
    assert mod.U == BL.U
    assert mod.Live.asset_name("clutter/dining set/basictankard01.nif") == "clutter_dining_set_basictankard01"
    assert mod.Live.weather_family("SkyrimStorm") == "storm"
    assert mod.Live.WEATHER is BL.WEATHER
    forge = {"nif": "furniture/blacksmithforgemarkerwr.nif", "model": "furniture_blacksmithforgemarkerwr",
             "type": "FURN", "disabled": False, "parent": 0}
    assert mod.Live.city_keep(forge) is True
    assert mod.Live.near((0, 0, 0), (100, 100, 50)) is True
    assert mod.Live.near((0, 0, 0), (200, 200, 0)) is False
    xa, za = BL.rotation_axes(BL.IDENTITY_ROT)
    # ue_rotation asks Unreal; the axes it would pass are the tested ones
    assert hasattr(mod, "ue_rotation") and hasattr(mod, "sky_to_ue_pos")
    pos = mod.sky_to_ue_pos((10.0, 20.0, 30.0))
    assert (pos.x, pos.y, pos.z) == (20.0 * BL.U, 10.0 * BL.U, 30.0 * BL.U)
    assert (xa, za) == ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
