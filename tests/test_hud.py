"""The menu / HUD decisions remaster_watch makes from a packet, without a window."""
import bridge_logic as BL


def test_cover_skyrim_only_while_playing():
    assert BL.remaster_in_world(3, 10, BL.UI_IN_WORLD)
    assert not BL.remaster_in_world(3, 10, BL.UI_IN_WORLD | BL.UI_SHOW_SKYRIM)
    assert not BL.remaster_in_world(3, 0, BL.UI_IN_WORLD)
    assert not BL.remaster_in_world(3, 4, BL.UI_MAIN_MENU | BL.UI_SHOW_SKYRIM)
    # a v1 packet has no flags: a moving frame counts as in the world
    assert BL.remaster_in_world(1, 3, 0)
    assert not BL.remaster_in_world(1, 0, BL.UI_IN_WORLD)


def test_bars_and_crosshair():
    full = (100.0, 100.0, 50.0, 50.0, 80.0, 80.0)
    assert not BL.bars_busy(full, 0)
    assert BL.bars_busy(full, BL.UI_COMBAT)
    assert BL.bars_busy(full, BL.UI_WEAPON)
    hurt = (40.0, 100.0, 100.0, 100.0, 80.0, 100.0)
    assert BL.bars_busy(hurt, BL.UI_IN_WORLD)
    assert BL.crosshair_text(b"Talk\tSigurd\0rest") == "Talk\tSigurd"
    assert BL.crosshair_parts(BL.crosshair_text(b"Talk\tSigurd\0")) == ("Talk", "Sigurd")
