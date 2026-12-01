"""Offline checks for the converter/plugin gaps. No Skyrim files and no Unreal.

  python tools/test_converter_gaps.py

Covers:
  * editor markers dropped, forge / tanning rack / smelter / Skyforge kept (Python + the C++ header)
  * synthetic NIFs for the block types the four missing Whiterun models use
  * space-named paths become underscore asset names, and area2/spaced_names_ok.txt exists
  * NPC hair tint read from a HairTint shader and applied to the material slot lookup
"""
import io, os, struct, subprocess, sys, tempfile, types
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import build_area
import marker_filter
import mesh_index
import nif2obj
import npc_hair_tint


def near(got, exp, eps=1e-3):
    assert len(got) == len(exp), (got, exp)
    for a, b in zip(got, exp):
        assert abs(a - b) < eps, (got, exp)


# ---------------------------------------------------------------- NIF builder (20.2.0.7, BS stream 100)

def _u8(buf, v):
    buf.write(struct.pack("<B", v))


def _u16(buf, v):
    buf.write(struct.pack("<H", v))


def _u32(buf, v):
    buf.write(struct.pack("<I", v))


def _i32(buf, v):
    buf.write(struct.pack("<i", v))


def _f(buf, *vals):
    buf.write(struct.pack("<%df" % len(vals), *vals))


def _lstr(buf, s):
    raw = s.encode("latin1")
    _u32(buf, len(raw))
    buf.write(raw)


def _sstr(buf, s):
    raw = s.encode("latin1")
    _u8(buf, len(raw))
    buf.write(raw)


def build_nif(blocks, strings):
    buf = io.BytesIO()
    buf.write(b"Gamebryo File Format, Version 20.2.0.7\n")
    _u32(buf, 0x14020007)
    _u8(buf, 1)
    _u32(buf, 12)
    _u32(buf, len(blocks))
    _u32(buf, 100)
    _sstr(buf, "")
    _sstr(buf, "")
    _sstr(buf, "")
    order = []
    for typ, _ in blocks:
        if typ not in order:
            order.append(typ)
    _u16(buf, len(order))
    for typ in order:
        _lstr(buf, typ)
    index = {typ: i for i, typ in enumerate(order)}
    for typ, _ in blocks:
        _u16(buf, index[typ])
    for _, body in blocks:
        _u32(buf, len(body))
    _u32(buf, len(strings))
    _u32(buf, max([len(s) for s in strings], default=0))
    for s in strings:
        _lstr(buf, s)
    _u32(buf, 0)
    for _, body in blocks:
        buf.write(body)
    return buf.getvalue()


def av(name=0, extras=(), translation=(0.0, 0.0, 0.0), scale=1.0):
    b = io.BytesIO()
    _i32(b, name)
    _u32(b, len(extras))
    for ref in extras:
        _i32(b, ref)
    _i32(b, -1)
    _u32(b, 14)
    _f(b, *translation)
    _f(b, 1, 0, 0, 0, 1, 0, 0, 0, 1)
    _f(b, scale)
    _i32(b, -1)
    return b.getvalue()


def node(children, extras=(), translation=(0.0, 0.0, 0.0), name=0):
    b = io.BytesIO()
    b.write(av(name, extras, translation))
    _u32(b, len(children))
    for child in children:
        _i32(b, child)
    return b.getvalue()


VF_VERTEX, VF_UV, VF_FULLPREC = 1, 2, 1 << 10


def vert_desc(stride, uv_off, full=False):
    flags = VF_VERTEX | VF_UV | (VF_FULLPREC if full else 0)
    desc = (stride // 4) & 0xF
    desc |= ((uv_off // 4) & 0xF) << 8
    desc |= (flags & 0xFFFF) << 44
    return desc


def _pack_vert(pos, uv, full):
    if full:
        return struct.pack("<3f", *pos) + struct.pack("<2f", *uv)
    return struct.pack("<3f", *pos) + struct.pack("<2e", *uv)


def sse_shape(verts, uvs, tris, skin=-1, translation=(0.0, 0.0, 0.0), dynamic=None, tail=b"", full_uv=False):
    stride = 20 if full_uv else 16
    raw = b"".join(_pack_vert(v, uv, full_uv) for v, uv in zip(verts, uvs))
    tri = b"".join(struct.pack("<3H", *t) for t in tris)
    body = av(0, translation=translation)
    body += struct.pack("<4f", 0, 0, 0, 0)
    body += struct.pack("<iii", skin, -1, -1)
    body += struct.pack("<Q", vert_desc(stride, 12, full_uv))
    body += struct.pack("<HHI", len(tris), len(verts), len(raw) + len(tri))
    body += raw + tri
    if dynamic is not None:
        body += struct.pack("<II", 0, len(dynamic) * 16)
        for p in dynamic:
            body += struct.pack("<4f", p[0], p[1], p[2], 1.0)
    return body + tail


def extract(blocks, strings=("Banner",)):
    fd, path = tempfile.mkstemp(suffix=".nifbin")
    os.close(fd)
    try:
        open(path, "wb").write(build_nif(blocks, list(strings)))
        return nif2obj.extract(path)
    finally:
        os.remove(path)


TRI = [(0, 1, 2)]
VERTS = [(1.0, 2.0, 3.0), (4.0, 0.0, 0.0), (0.0, 5.0, 0.0)]
UVS = [(0.5, 0.25), (0.0, 0.0), (1.0, 1.0)]


def test_sse_shape_ignores_root_transform():
    # Root translation must not move the mesh. The shape's own translation does.
    root = node([1], translation=(100.0, 0.0, 0.0))
    shape = sse_shape(VERTS, UVS, TRI, translation=(10.0, 20.0, 30.0))
    got = extract([("BSFadeNode", root), ("BSTriShape", shape)])
    assert len(got) == 1, got
    near(got[0][1][0], (11.0, 22.0, 33.0))
    near(got[0][2][0], (0.5, 0.75))  # v flipped
    assert got[0][3] == [(0, 1, 2)]


def test_bslod_and_cloth_extra():
    # spelltomerestorationlowpoly: BSLODTriShape is a BSTriShape plus 3 LOD counts.
    # genericbanner: a cloth extra-data block must not hide the visible shape.
    root = node([2], extras=(1,))
    cloth = b"\x00" * 8
    shape = sse_shape(VERTS, UVS, TRI, tail=struct.pack("<III", 1, 1, 0))
    got = extract([
        ("BSFadeNode", root),
        ("BSClothExtraData", cloth),
        ("BSLODTriShape", shape),
    ])
    assert len(got) == 1 and got[0][3] == [(0, 1, 2)], got
    near(got[0][1][0], VERTS[0])


def test_dynamic_positions_win():
    # hangingrabbit / face-style BSDynamicTriShape: the buffer is zeros, the Vector4 array is the mesh.
    zeros = [(0.0, 0.0, 0.0)] * 3
    dyn = [(9.0, 8.0, 7.0), (6.0, 5.0, 4.0), (3.0, 2.0, 1.0)]
    root = node([1])
    shape = sse_shape(zeros, UVS, TRI, dynamic=dyn)
    got = extract([("NiNode", root), ("BSDynamicTriShape", shape)])
    assert len(got) == 1, got
    near(got[0][1][0], dyn[0])
    near(got[0][1][2], dyn[2])


def test_skinned_shape_bind_pose():
    # A skin link used to drop the shape. Banner/book bind-pose vertices in the shape are kept.
    root = node([1])
    shape = sse_shape(VERTS, UVS, TRI, skin=0)
    got = extract([("BSFadeNode", root), ("BSTriShape", shape)])
    assert len(got) == 1 and got[0][3] == [(0, 1, 2)], got
    near(got[0][1][1], VERTS[1])


def test_skin_partition_when_shape_is_empty():
    # Data size 0: positions live in the NiSkinPartition (common for skinned cloth cards).
    part = io.BytesIO()
    raw = b"".join(_pack_vert(v, uv, False) for v, uv in zip(VERTS, UVS))
    _u32(part, 1)
    _u32(part, len(raw))
    _u32(part, 16)
    part.write(struct.pack("<Q", vert_desc(16, 12)))
    part.write(raw)
    _u16(part, 3)   # verts
    _u16(part, 1)   # tris
    _u16(part, 0)   # bones
    _u16(part, 0)   # strips
    _u16(part, 0)   # weights
    _u8(part, 0)    # vertex map
    _u8(part, 0)    # vertex weights
    _u8(part, 0)    # faces
    _u8(part, 0)    # bone indices
    _u8(part, 0)
    _u8(part, 0)
    part.write(struct.pack("<Q", vert_desc(16, 12)))
    part.write(struct.pack("<3H", 0, 1, 2))
    empty = av(0) + struct.pack("<4f", 0, 0, 0, 0) + struct.pack("<iii", 2, -1, -1)
    empty += struct.pack("<Q", vert_desc(16, 12)) + struct.pack("<HHI", 0, 0, 0)
    skin = struct.pack("<iii", -1, 3, 0)
    got = extract([
        ("BSFadeNode", node([1])),
        ("BSTriShape", empty),
        ("NiSkinInstance", skin),
        ("NiSkinPartition", part.getvalue()),
    ])
    assert len(got) == 1 and got[0][3] == [(0, 1, 2)], got
    near(got[0][1][0], VERTS[0])
    near(got[0][2][0], (0.5, 0.75))


def test_full_precision_uvs():
    root = node([1])
    uvs = [(0.25, 0.75), (0.0, 0.0), (1.0, 0.0)]
    shape = sse_shape(VERTS, uvs, TRI, full_uv=True)
    got = extract([("BSFadeNode", root), ("BSTriShape", shape)])
    near(got[0][2][0], (0.25, 0.25))


def _legacy_data(verts, uvs, tris=None, strips=None, colors=True):
    b = io.BytesIO()
    _i32(b, 0)
    _u16(b, len(verts))
    _u8(b, 0)
    _u8(b, 0)
    _u8(b, 1)
    for v in verts:
        _f(b, *v)
    _u16(b, 1)
    _u32(b, 0)
    _u8(b, 0)
    _f(b, 0, 0, 0, 0)
    _u8(b, 1 if colors else 0)
    if colors:
        b.write(b"\x10\x20\x30\xff" * len(verts))
    for u, v in uvs:
        _f(b, u, v)
    _u16(b, 0)
    _i32(b, -1)
    if strips is None:
        _u16(b, len(tris))
        _u32(b, len(tris) * 3)
        _u8(b, 1)
        for t in tris:
            b.write(struct.pack("<3H", *t))
    else:
        _u16(b, 2)
        _u16(b, 1)
        _u16(b, len(strips))
        _u8(b, 1)
        for i in strips:
            _u16(b, i)
    return b.getvalue()


def _legacy_shape(data_ref, skin=-1):
    body = av(0)
    body += struct.pack("<ii", data_ref, skin)
    body += struct.pack("<I", 0)
    body += struct.pack("<iB", 0, 0)
    body += struct.pack("<ii", -1, -1)
    return body


def test_nitrishape_byte_colors_and_skin():
    # basicbook05: legacy NiTriShape, 4-byte vertex colours, and a skin link that must not drop it.
    root = node([1])
    data = _legacy_data(VERTS, [(0.5, 0.25), (0.0, 0.0), (1.0, 1.0)], TRI, colors=True)
    got = extract([
        ("NiNode", root),
        ("NiTriShape", _legacy_shape(2, skin=0)),
        ("NiTriShapeData", data),
    ])
    assert len(got) == 1 and got[0][3] == [(0, 1, 2)], got
    near(got[0][1][0], VERTS[0])
    near(got[0][2][0], (0.5, 0.75))


def test_nitristrips():
    verts = VERTS + [(0.0, 0.0, 6.0)]
    uvs = UVS + [(0.0, 1.0)]
    root = node([1])
    data = _legacy_data(verts, uvs, strips=[0, 1, 2, 3], colors=False)
    got = extract([
        ("NiNode", root),
        ("NiTriStrips", _legacy_shape(2)),
        ("NiTriStripsData", data),
    ])
    assert len(got) == 1, got
    assert got[0][3] == [(0, 1, 2), (1, 3, 2)], got[0][3]
    assert len(got[0][1]) == 4


def test_bad_shape_does_not_drop_the_rest():
    root = node([1, 2])
    good = sse_shape(VERTS, UVS, TRI)
    got = extract([
        ("BSFadeNode", root),
        ("BSTriShape", good),
        ("BSTriShape", b"\x00\x01\x02\x03"),
    ])
    assert len(got) == 1 and got[0][3] == [(0, 1, 2)], got


def test_cloth_only_is_empty_not_an_error():
    got = extract([("BSFadeNode", node([])), ("BSClothExtraData", b"\x00" * 4)])
    assert got == []


# ---------------------------------------------------------------- markers

MARKER_CASES = [
    ("furniture/blacksmithforgemarkerwr.nif", False),
    ("Meshes\\Furniture\\BlacksmithForgeMarkerWR.nif", False),
    ("furniture/tanningrackmarker.nif", False),
    ("furniture/smeltermarker.nif", False),
    ("furniture/blacksmithingskyforgemarker.nif", False),
    ("furniture/grindstonemarker.nif", False),
    ("furniture/sharpeningwheelmarker.nif", False),
    ("furniture/woodchoppingblockmarker.nif", False),
    ("furniture/alchemyworkbenchmarker.nif", False),
    ("dlc01/furniture/smeltermarker.nif", False),
    ("architecture/whiterun/wrhouse01.nif", False),
    ("clutter/common/chair01.nif", False),
    ("markers/xmarker.nif", True),
    ("markers/xmarkerheading.nif", True),
    ("meshes/markers/mapmarker.nif", True),
    ("furniture/markers/idlemarker.nif", True),
    ("clutter/idlemarker.nif", True),
    ("furniture/sitmarker.nif", True),
    ("furniture/leanmarker01.nif", True),
    ("furniture/noblesitmarker.nif", True),
    ("markers/doorloadmarker.nif", True),
    ("some/cocmarkerheading.nif", True),
    ("fx/markerlight.nif", True),
]


def test_marker_filter_python():
    for path, drop in MARKER_CASES:
        got = marker_filter.is_helper_marker(path)
        assert got is drop, (path, drop, got)


def test_marker_filter_cpp():
    src = os.path.join(ROOT, "plugin", "test_marker_filter.cpp")
    out = os.path.join(tempfile.gettempdir(), "test_marker_filter")
    subprocess.check_call(["g++", "-std=c++17", "-I", os.path.join(ROOT, "plugin", "src"), src, "-o", out],
                          stdout=subprocess.DEVNULL)
    subprocess.check_call([out])


def _load_live():
    import ctypes
    sys.modules["unreal"] = mock.MagicMock()
    if not hasattr(ctypes, "windll"):
        ctypes.windll = mock.MagicMock()
    src = open(os.path.join(ROOT, "unreal", "SkyBridge", "live_bridge.py"), encoding="utf-8").read()
    assert src.rstrip().endswith("start()")
    lb = types.ModuleType("live_bridge")
    lb.__dict__["__file__"] = os.path.join(ROOT, "unreal", "SkyBridge", "live_bridge.py")
    exec(compile(src.rstrip()[:-len("start()")], "live_bridge.py", "exec"), lb.__dict__)
    return lb.Live


def test_live_bridge_keeps_furniture_markers():
    Live = _load_live()

    def item(nif):
        return {"nif": nif, "model": nif[:-4].replace("/", "_").replace(" ", "_"),
                "disabled": False, "parent": 0, "type": "STAT"}

    assert Live.city_keep(item("furniture/blacksmithforgemarkerwr.nif")) is True
    assert Live.city_keep(item("furniture/blacksmithingskyforgemarker.nif")) is True
    assert Live.city_keep(item("furniture/tanningrackmarker.nif")) is True
    assert Live.city_keep(item("furniture/smeltermarker.nif")) is True
    assert Live.city_keep(item("furniture/woodchoppingblockmarker.nif")) is True
    assert Live.city_keep(item("markers/xmarker.nif")) is False
    assert Live.city_keep(item("furniture/sitmarker.nif")) is False
    assert Live.is_helper_marker("furniture/blacksmithforgemarkerwr.nif") is False


# ---------------------------------------------------------------- spaced names

def test_spaced_asset_names():
    assert build_area.asset("clutter/dining set/basictankard01.nif") == "clutter_dining_set_basictankard01"
    assert build_area.asset("architecture/falmer hut/largehut.nif") == "architecture_falmer_hut_largehut"
    assert build_area.asset("architecture/whiterun/wrhouse01.nif") == "architecture_whiterun_wrhouse01"
    assert " " not in build_area.asset("clutter/chopping block/axe01.nif")
    assert mesh_index.key("Clutter/Dining Set/BasicTankard01.nif") == "clutter_dining_set_basictankard01"
    assert mesh_index.key("meshes/architecture/falmer hut/largehut.nif") == "architecture_falmer_hut_largehut"
    flag = os.path.join(ROOT, "area2", "spaced_names_ok.txt")
    assert os.path.exists(flag), flag
    Live = _load_live()
    assert Live.asset_name("clutter/dining set/basictankard01.nif") == build_area.asset("clutter/dining set/basictankard01.nif")
    tmp = tempfile.mkdtemp()
    build_area.mark_spaced_names(tmp)
    assert os.path.exists(os.path.join(tmp, "spaced_names_ok.txt"))


# ---------------------------------------------------------------- hair tint

def _shader(stype, tint, tex_index):
    b = io.BytesIO()
    _u32(b, stype)
    _i32(b, 0)
    _u32(b, 0)
    _i32(b, -1)
    _u32(b, 0)
    _u32(b, 0)
    _f(b, 0, 0, 1, 1)
    _i32(b, tex_index)
    _f(b, 0, 0, 0)
    _f(b, 1)
    _u32(b, 0)
    _f(b, 1, 0, 1)
    _f(b, 1, 1, 1)
    _f(b, 1, 0, 0)
    if stype == 6:
        _f(b, *tint)
    return b.getvalue()


def _texset(path):
    raw = path.encode("latin1")
    return struct.pack("<I", 1) + struct.pack("<I", len(raw)) + raw


def _face_shape(shader_index):
    return av(0) + struct.pack("<4f", 0, 0, 0, 0) + struct.pack("<iii", -1, shader_index, -1)


def test_hair_tint_from_face_nif_to_slot():
    tint = (0.15, 0.08, 0.04)
    path = "C:/Data/textures/actors/character/hair/Jenassa.dds"
    blocks = [
        ("BSDynamicTriShape", _face_shape(1)),
        ("BSLightingShaderProperty", _shader(6, tint, 2)),
        ("BSShaderTextureSet", _texset(path)),
    ]
    fd, nif = tempfile.mkstemp(suffix=".nifbin")
    os.close(fd)
    open(nif, "wb").write(build_nif(blocks, ["hair"]))
    try:
        got = npc_hair_tint.tints(nif)
    finally:
        os.remove(nif)
    key = "textures\\actors\\character\\hair\\jenassa.dds"
    assert list(got) == [key], got
    assert got[key] == [0.15, 0.08, 0.04]

    # a non-hair shader stores no tint
    plain = [
        ("BSTriShape", _face_shape(1)),
        ("BSLightingShaderProperty", _shader(1, tint, 2)),
        ("BSShaderTextureSet", _texset(path)),
    ]
    fd, nif = tempfile.mkstemp(suffix=".nifbin")
    os.close(fd)
    open(nif, "wb").write(build_nif(plain, ["hair"]))
    try:
        assert npc_hair_tint.tints(nif) == {}
    finally:
        os.remove(nif)

    area = tempfile.mkdtemp()
    os.makedirs(os.path.join(area, "npc", "obj"))
    slot = "textures_actors_character_hair_jenassa_dds"
    mtl = os.path.join(area, "npc", "obj", "npc_00013b9d.mtl")
    open(mtl, "w").write("newmtl %s\n# skyrim diffuse: %s\n" % (slot, key))
    assert npc_hair_tint.annotate_mtl(mtl, got) == 1
    text = open(mtl).read()
    assert "# skyrim hair tint: 0.1500 0.0800 0.0400" in text
    assert npc_hair_tint.tint_for_slot(slot, "00013b9d", area) == [0.15, 0.08, 0.04]
    # truncated slot name (Unreal cuts long material names) still matches
    assert npc_hair_tint.tint_for_slot(slot[:24], "00013b9d", area) == [0.15, 0.08, 0.04]
    npc_hair_tint.record(os.path.join(area, "npc", "hair_tint.json"), "13b9d", got)
    # comment removed: the json fallback still finds the colour by diffuse path
    open(mtl, "w").write("newmtl %s\n# skyrim diffuse: textures/actors/character/hair/jenassa.dds\n" % slot)
    assert npc_hair_tint.tint_for_slot(slot, "00013b9d", area) == [0.15, 0.08, 0.04]
    # brows share the one hair colour when the brow texture itself has no tint
    brow = "textures_actors_character_brows_jenassa_dds"
    open(mtl, "a").write("newmtl %s\n# skyrim diffuse: textures\\actors\\character\\brows\\jenassa.dds\n" % brow)
    assert npc_hair_tint.tint_for_slot(brow, "00013b9d", area) == [0.15, 0.08, 0.04]


def test_npc_live_uses_the_same_tint():
    import ctypes
    sys.modules["unreal"] = mock.MagicMock()
    if not hasattr(ctypes, "windll"):
        ctypes.windll = mock.MagicMock()
    sys.path.insert(0, os.path.join(ROOT, "unreal", "SkyBridge"))
    import npc_live
    area = tempfile.mkdtemp()
    os.makedirs(os.path.join(area, "npc", "obj"))
    slot = "textures_actors_character_hair_jenassa_dds"
    mtl = os.path.join(area, "npc", "obj", "npc_00013b9d.mtl")
    open(mtl, "w").write(
        "newmtl %s\n# skyrim diffuse: textures\\actors\\character\\hair\\jenassa.dds\n"
        "# skyrim hair tint: 0.2000 0.1000 0.0500\n" % slot)
    npc_live.AREA = area
    assert npc_live._hair_tint("00013b9d", slot) == [0.2, 0.1, 0.05]
    assert npc_live._hair_tint("00013b9d", "textures_clothes_farmclothes") is None


def main():
    test_sse_shape_ignores_root_transform()
    test_bslod_and_cloth_extra()
    test_dynamic_positions_win()
    test_skinned_shape_bind_pose()
    test_skin_partition_when_shape_is_empty()
    test_full_precision_uvs()
    test_nitrishape_byte_colors_and_skin()
    test_nitristrips()
    test_bad_shape_does_not_drop_the_rest()
    test_cloth_only_is_empty_not_an_error()
    test_marker_filter_python()
    test_marker_filter_cpp()
    test_live_bridge_keeps_furniture_markers()
    test_spaced_asset_names()
    test_hair_tint_from_face_nif_to_slot()
    test_npc_live_uses_the_same_tint()
    print("ok: marker filter, nif blocks, spaced names, hair tint")


if __name__ == "__main__":
    main()
