"""Hair colours of the converted NPCs. Skyrim draws hair/brow textures in grey and multiplies them by the NPC's hair colour,
which the FaceGen head NIF stores as the 'Hair Tint Color' of BSLightingShaderProperty shader type 6 (HairTint).
Writes area2/npc/hair_tint.json: {face form id (8 hex): {texture path (lower case): [r, g, b]}}.
  python npc_hair_tint.py [--dump <face.nif>]"""
import glob, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nif2obj import R, parse, avobject

ROOT = r"C:\Users\Aidan\SkyrimUnrealBridge"
NPC = os.path.join(ROOT, "area2", "npc")
HAIR_TINT = 6


def norm_tex(path):
    """Texture path as the mtl comment and hair_tint.json store it: lower case, backslashes, from 'textures\\' on."""
    t = (path or "").strip().lower().replace("/", "\\")
    i = t.find("textures\\")
    if i >= 0:
        t = t[i:]
    elif t:
        t = "textures\\" + t.lstrip("\\")
    return t


def shader_info(data, blocks, ref):
    """(shader type, texture-set diffuse path, hair tint or None) of a BSLightingShaderProperty (Skyrim SE layout)."""
    if ref < 0 or "Lighting" not in blocks[ref][0]:
        return None
    r = R(data, blocks[ref][1])
    stype = r.u32()
    r.i32(); k = r.u32(); [r.i32() for _ in range(k)]; r.i32()        # name, extra data, controller
    r.u32(); r.u32(); r.f(4)                                          # flags 1/2, uv offset + scale
    ts = r.i32()
    r.f(3); r.f(1); r.u32()                                           # emissive colour, multiple, clamp mode
    r.f(1); r.f(1); r.f(1)                                            # alpha, refraction, glossiness
    r.f(3); r.f(1); r.f(1); r.f(1)                                    # specular colour, strength, lighting effects 1/2
    tint = list(r.f(3)) if stype == HAIR_TINT else None
    tex = None
    if ts >= 0:
        rr = R(data, blocks[ts][1])
        if rr.u32():
            tex = rr.lstr()
    return stype, tex, tint


def tints(path):
    data, blocks, strings, bsver = parse(open(path, "rb").read())
    out = {}
    for typ, pos, size in blocks:
        if typ not in ("BSTriShape", "BSDynamicTriShape"):
            continue
        r = R(data, pos)
        avobject(r)
        r.f(4); r.i32(); shader = r.i32()
        info = shader_info(data, blocks, shader)
        if info and info[2] and info[1]:
            out[norm_tex(info[1])] = [round(max(0.0, min(1.0, c)), 4) for c in info[2]]
    return out


def record(json_path, form_id, tint_map):
    """Merge one NPC's {texture path: [r, g, b]} into hair_tint.json under the 8-digit form id the editor looks up."""
    key = str(form_id).lower().strip()
    if key.startswith("0x"):
        key = key[2:]
    key = key.zfill(8)[-8:]
    try:
        res = json.load(open(json_path))
    except Exception:
        res = {}
    if not isinstance(res, dict):
        res = {}
    cleaned = {}
    for path, rgb in (tint_map or {}).items():
        if not path or not rgb:
            continue
        cleaned[norm_tex(path)] = [round(max(0.0, min(1.0, float(c))), 4) for c in list(rgb)[:3]]
    if not cleaned:
        return res.get(key)
    res[key] = cleaned
    os.makedirs(os.path.dirname(os.path.abspath(json_path)), exist_ok=True)
    json.dump(res, open(json_path, "w"), indent=1, sort_keys=True)
    return cleaned


def annotate_mtl(mtl_path, tint_map):
    """Write '# skyrim hair tint: r g b' under each matching '# skyrim diffuse:' line. Returns how many were written."""
    if not mtl_path or not os.path.exists(mtl_path):
        return 0
    by_tex = {}
    for path, rgb in (tint_map or {}).items():
        if path and rgb:
            by_tex[norm_tex(path)] = [float(c) for c in list(rgb)[:3]]
    lines = open(mtl_path, errors="replace").read().splitlines()
    out, n = [], 0
    for line in lines:
        if line.startswith("# skyrim hair tint:"):
            continue
        out.append(line)
        if line.startswith("# skyrim diffuse:"):
            tint = by_tex.get(norm_tex(line.split(":", 1)[1]))
            if tint:
                out.append("# skyrim hair tint: %.4f %.4f %.4f" % tuple(tint))
                n += 1
    had = any(line.startswith("# skyrim hair tint:") for line in lines)
    if n or had:
        open(mtl_path, "w").write("\n".join(out) + "\n")
    return n


def _parse_mtl(path):
    mats, cur = [], None
    if not path or not os.path.exists(path):
        return mats
    for line in open(path, errors="replace"):
        line = line.strip()
        if line.startswith("newmtl "):
            cur = {"name": line[7:].strip().lower(), "diffuse": None, "tint": None}
            mats.append(cur)
        elif cur is None:
            continue
        elif line.startswith("# skyrim diffuse:"):
            cur["diffuse"] = line.split(":", 1)[1].strip()
        elif line.startswith("# skyrim hair tint:"):
            parts = line.split(":", 1)[1].split()
            if len(parts) >= 3:
                cur["tint"] = [float(parts[0]), float(parts[1]), float(parts[2])]
    return mats


def _match_mat(slot, mats):
    s = (slot or "").lower()
    if not s:
        return None
    for mat in mats:
        if mat["name"] == s:
            return mat
    # Unreal truncates long material slot names. Accept a unique prefix of a long name.
    prefs = [mat for mat in mats if len(s) >= 20 and mat["name"].startswith(s) and len(mat["name"]) > len(s)]
    if len(prefs) == 1:
        return prefs[0]
    return None


def _clamp_rgb(rgb):
    return [round(max(0.0, min(1.0, float(c))), 4) for c in list(rgb)[:3]]


def tint_for_slot(slot, form_key, area):
    """Linear hair colour for one material slot of npc_<form_key>, or None.

    Prefer the tint written on the mtl (npc_build / annotate_mtl). Fall back to hair_tint.json
    matched by the slot's diffuse path. If the face has a single hair colour and the slot is
    hair, brow, beard or scalp, use that colour: Skyrim multiplies all of those by one tint.
    """
    key = str(form_key).lower().strip()
    for prefix in ("npc_",):
        if key.startswith(prefix):
            key = key[len(prefix):]
    if key.endswith(".mtl"):
        key = key[:-4]
        if key.startswith("npc_"):
            key = key[4:]
    mats = _parse_mtl(os.path.join(area, "npc", "obj", "npc_%s.mtl" % key))
    hit = _match_mat(slot, mats)
    if hit and hit.get("tint"):
        return _clamp_rgb(hit["tint"])
    face = {}
    try:
        face = json.load(open(os.path.join(area, "npc", "hair_tint.json"))).get(key) or {}
    except Exception:
        face = {}
    if hit and hit.get("diffuse"):
        found = face.get(norm_tex(hit["diffuse"]))
        if found:
            return _clamp_rgb(found)
    low = (slot or "").lower()
    if face and any(part in low for part in ("hair", "brow", "beard", "scalp")):
        cols = list(face.values())
        if cols and all(col == cols[0] for col in cols):
            return _clamp_rgb(cols[0])
    return None


if __name__ == "__main__":
    if "--dump" in sys.argv:
        print(json.dumps(tints(sys.argv[sys.argv.index("--dump") + 1]), indent=1))
        sys.exit()
    res = {}
    for f in glob.glob(os.path.join(NPC, "nif", "actors", "character", "facegendata", "facegeom", "*", "*.nif")):
        try:
            t = tints(f)
        except Exception as e:
            print("FAILED", f, e)
            continue
        if t:
            res[os.path.basename(f)[:-4].lower().zfill(8)] = t
    json.dump(res, open(os.path.join(NPC, "hair_tint.json"), "w"), indent=1, sort_keys=True)
    print(len(res), "faces with hair tint")
