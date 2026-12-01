"""Weather family, streamed classification, wetness and the night-sky scalars."""
import bridge_logic as BL


def _packet(**kw):
    base = dict(version=3, weather="SkyrimCloudy", rain=0.0, snow=0.0, cloudy=0.0, pleasant=1.0,
                fog_far=10000.0, frame=1, ui_flags=BL.UI_IN_WORLD)
    base.update(kw)
    return BL.parse_packet(BL.pack_packet(**base))["tuple"]


def test_family_order_storm_before_rain():
    assert BL.weather_family("SkyrimClear") == "clear"
    assert BL.weather_family("SkyrimCloudy") == "cloud"
    assert BL.weather_family("SkyrimOvercast") == "overcast"
    assert BL.weather_family("SkyrimFog") == "fog"
    assert BL.weather_family("SomeMist") == "fog"
    assert BL.weather_family("SkyrimRain") == "rain"
    assert BL.weather_family("SkyrimSnow") == "snow"
    assert BL.weather_family("SkyrimStorm") == "storm"
    assert BL.weather_family("WinterholdBlizzard") == "storm"
    assert set(BL.WEATHER) == {"clear", "cloud", "overcast", "fog", "rain", "storm", "snow"}


def test_streamed_weather_numbers():
    # rain 1, cloudy 1, storm in the name, fog far 1000
    v = _packet(weather="SkyrimStorm", rain=1.0, cloudy=1.0, fog_far=1000.0)
    mul, fog, cov, dens, storm, rain, snow = BL.streamed_weather(v)
    assert rain == 1.0 and snow == 0.0 and storm == 1.0
    assert abs(mul - 0.15) < 1e-9
    assert abs(fog - 0.05) < 1e-9
    assert abs(cov - 0.3) < 1e-9
    assert abs(dens - 0.020) < 1e-9
    # pleasant is stored and does not move the result
    other = _packet(weather="SkyrimStorm", rain=1.0, cloudy=1.0, fog_far=1000.0, pleasant=0.0)
    assert BL.streamed_weather(other) == BL.streamed_weather(v)
    # no storm in the name: the rain term is not doubled into storm
    plain = _packet(weather="SkyrimRain", rain=1.0, cloudy=1.0, fog_far=1000.0)
    assert BL.streamed_weather(plain)[4] == 0.0
    # missing fog distance uses the clear-weather density
    assert BL.streamed_weather(_packet(fog_far=0.0))[1] == 0.003


def test_exposure_wetness_and_aurora():
    assert abs(BL.exposure_bias(1.0) - (-0.3)) < 1e-9
    assert abs(BL.exposure_bias(0.1) - (-0.525)) < 1e-9
    wx = {"wet": 0.0, "snow": 0.0, "rain": 0.0, "t": 0.0}
    BL.step_weather_accum(wx, 1.0, 0.0, 60.0)
    assert abs(wx["wet"] - 1.0) < 1e-9 and wx["snow"] == 0.0
    BL.step_weather_accum(wx, 0.0, 1.0, 60.0 + 120.0)
    assert abs(wx["snow"] - 1.0) < 1e-9
    assert abs(wx["wet"] - 0.5) < 1e-9  # 120 s of a 240 s dry-out
    night, aurora = BL.night_aurora("SkyrimClearSN", -0.25, 0.0, 0.0, -8.0)
    assert night == 1.0 and aurora == 1.0
    night, aurora = BL.night_aurora("SkyrimRain", 0.2, 1.0, 0.0, -8.0)
    assert night == 0.0 and aurora == 0.0
    assert BL.srgb_to_linear((1.0, 0.0, 0.5))[2] == 0.5 ** 2.2
