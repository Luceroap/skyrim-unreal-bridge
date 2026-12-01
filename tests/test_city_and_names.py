"""City / interior dedupe and spaced asset names. These are the rules in live_bridge."""
import bridge_logic as BL

IDENT = BL.IDENTITY_ROT


def ref(nif, model, **kw):
    it = {"id": 1, "nif": nif, "model": model, "type": "STAT", "disabled": False, "parent": 0,
          "pos": (0.0, 0.0, 0.0), "rot": IDENT, "scale": 1.0}
    it.update(kw)
    return it


def test_city_keep():
    assert BL.city_keep(ref("architecture/whiterun/wrgate01.nif", "architecture_whiterun_wrgate01"))
    assert BL.city_keep(ref("furniture/blacksmithforgemarkerwr.nif", "furniture_blacksmithforgemarkerwr"))
    assert not BL.city_keep(ref("markers/idlemarker.nif", "markers_idlemarker"))
    assert not BL.city_keep(ref("effects/fxfire.nif", "effects_fxfire"))
    assert not BL.city_keep(ref("clutter/fx/spark.nif", "clutter_fx_spark"))
    assert not BL.city_keep(ref("clutter/dining set/cup.nif", "old style name"))  # space still in the asset name
    assert not BL.city_keep(ref("weapons/iron/sword.nif", "weapons_iron_sword", type="WEAP"))
    assert not BL.city_keep(ref("architecture/whiterun/wrgate01.nif", "architecture_whiterun_wrgate01", disabled=True))
    assert not BL.city_keep(ref("architecture/whiterun/wrgate01.nif", "architecture_whiterun_wrgate01", parent=0x123))
    assert BL.CITY_WORLDS["Whiterun"] == "whiterunworld"


def test_dedupe_rules():
    gate = (20000.0, -6000.0, 0.0)
    assert BL.exact_twin(gate, IDENT, [(gate, IDENT)])
    assert BL.exact_twin((gate[0] + 1.0, gate[1], gate[2]), IDENT, [(gate, IDENT)])
    assert not BL.exact_twin((gate[0] + 10.0, gate[1], gate[2]), IDENT, [(gate, IDENT)])
    tilted = list(IDENT)
    tilted[0] = 0.0
    assert not BL.exact_twin(gate, tuple(tilted), [(gate, IDENT)])

    piece = ref("architecture/whiterun/wrgate01.nif", "architecture_whiterun_wrgate01", id=0x1001, pos=gate)
    assert BL.city_ref_covered(piece, {}, {}, {0x1001})
    assert BL.city_ref_covered(piece, {"architecture/whiterun/wrgate01.nif": [(gate[0] + 100, gate[1], gate[2])]}, {}, set())
    assert not BL.city_ref_covered(piece, {"architecture/whiterun/wrgate01.nif": [(gate[0] + 500, gate[1], gate[2])]}, {}, set())
    assert BL.city_ref_covered(piece, {}, {"architecture/whiterun/wrgate01.nif": [gate]}, set())
    # a streamed ref of the same form id removes the city actor; a neighbour within 300 does too
    meta = {0x1001: (piece["nif"], gate), 0x1009: (piece["nif"], (gate[0] + 50, gate[1], gate[2]))}
    by_model = {piece["nif"]: {0x1001, 0x1009}}
    assert BL.city_ids_replaced_by_stream(piece["nif"], gate, 0x1001, by_model, meta, {0x1001, 0x1009}) >= {0x1001, 0x1009}
    assert BL.city_ids_replaced_by_stream("other.nif", gate, 0x1001, by_model, meta, {0x1001}) == {0x1001}

    assert BL.cell_key((0.0, 0.0, 0.0)) == BL.cell_key((7.0, -7.0, 4.0))
    assert BL.cell_key((0.0, 0.0, 0.0)) != BL.cell_key((100.0, 0.0, 0.0))


def test_interior_votes():
    interior = {i: "Dragonsreach" for i in range(1, 6)}
    key, load = BL.pick_interior(range(1, 6), interior, {}, lambda e: 0)
    assert key == "int:Dragonsreach" and load == ""
    key, load = BL.pick_interior(range(1, 5), {i: "Dragonsreach" for i in range(1, 5)}, {}, lambda e: 0)
    assert key == "" and load == ""
    # four interior votes lose to five dungeon probes
    dungeon = {i: "BleakFalls" for i in range(10, 15)}
    seen = list(range(1, 5)) + list(range(10, 15))
    key, load = BL.pick_interior(seen, {i: "Dragonsreach" for i in range(1, 5)}, dungeon, lambda e: 8)
    assert key == "int:BleakFalls" and load == "BleakFalls"
    # a tie keeps the cell that was voted first
    both = {i: "First" for i in range(1, 6)}
    both.update({i: "Second" for i in range(6, 11)})
    key, _load = BL.pick_interior(range(1, 11), both, {}, lambda e: 0)
    assert key == "int:First"


def test_spaced_names_and_the_cache():
    assert BL.asset_name("clutter/dining set/basictankard01.nif") == "clutter_dining_set_basictankard01"
    assert BL.asset_name("architecture/whiterun/wrhouse01.nif") == "architecture_whiterun_wrhouse01"
    assert BL.asset_name("already_an_asset") == "already_an_asset"
    assert " " not in BL.asset_name("clutter/dining set/x.nif")
    calls = {"n": 0}

    def missing():
        calls["n"] += 1
        return False

    ok, t, cached = BL.spaced_ok("clutter/dining set/x.nif", 100.0, 0.0, True, missing)
    assert ok is False and calls["n"] == 1 and t == 100.0
    ok, t, cached = BL.spaced_ok("clutter/dining set/x.nif", 120.0, t, cached, missing)
    assert ok is False and calls["n"] == 1
    ok, _t, _cached = BL.spaced_ok("architecture/whiterun/wrhouse01.nif", 120.0, t, cached, missing)
    assert ok is True and calls["n"] == 1
    ok, t, cached = BL.spaced_ok("clutter/dining set/x.nif", 131.0, t, cached, lambda: True)
    assert ok is True and cached is True
