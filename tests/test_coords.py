"""Skyrim -> Unreal position and rotation. The editor still asks Unreal for the final rotator."""
import math

import bridge_logic as BL


def test_position_swaps_x_and_y_and_scales():
    assert BL.sky_to_ue_xyz((10.0, 20.0, 30.0)) == (20.0 * BL.U, 10.0 * BL.U, 30.0 * BL.U)
    assert BL.U == 1.4287


def test_identity_rotation_axes_and_yaw():
    xa, za = BL.rotation_axes(BL.IDENTITY_ROT)
    assert xa == (0.0, 1.0, 0.0)
    assert za == (0.0, 0.0, 1.0)
    roll, pitch, yaw = BL.rotator_from_xz(xa, za)
    assert abs(roll) < 1e-6 and abs(pitch) < 1e-6
    assert abs(yaw - 90.0) < 1e-6  # Skyrim identity faces north; UE yaw 90 is that same facing


def test_camera_look_and_compass():
    fwd, up = BL.camera_look_axes(BL.IDENTITY_ROT)
    assert fwd == (1.0, 0.0, 0.0) and up == (0.0, 0.0, 1.0)
    assert BL.compass_heading(BL.IDENTITY_ROT) == 0.0
    # column 1 = east (Skyrim +X): heading 90, east
    east = (0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0)
    assert abs(BL.compass_heading(east) - 90.0) < 1e-6


def test_sun_from_the_packet_and_from_the_hour():
    elev, yaw = BL.sun_angles((0.0, 0.0, 0.0), (0.0, 0.0, 100.0))
    assert abs(elev - 90.0) < 1e-6
    # sun in the west (Skyrim -X): UE yaw uses atan2(-dx, -dy) = atan2(positive, 0) = 90
    elev, yaw = BL.sun_angles((0.0, 0.0, 0.0), (-100.0, 0.0, 0.0))
    assert abs(elev) < 1e-6 and abs(yaw - 90.0) < 1e-6
    elev, yaw = BL.hour_sun_angles(13.0)  # midpoint of 5.5 and 20.5
    assert abs(elev - 70.0) < 1e-6 and abs(yaw) < 1e-6
    elev, yaw = BL.hour_sun_angles(0.0)
    assert elev == -25.0 and yaw == 0.0
    # silence an unused import if a platform strips math; the compass uses it inside the module
    assert math.isfinite(yaw)
