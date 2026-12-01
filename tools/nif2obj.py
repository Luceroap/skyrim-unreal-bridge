"""Minimal Skyrim SE NIF (20.2.0.7, BS stream 100) geometry extractor -> Wavefront OBJ (+ MTL with diffuse texture names).

Handles NiNode transforms, BSTriShape and its SSE subclasses, and legacy NiTriShape / NiTriStrips.

These world models fail a reader that skips every skinned shape and every BSDynamicTriShape, which is
what the four Whiterun leftovers are made of (no game files are in this repo; the layouts are the
public NIF ones, covered by tools/test_converter_gaps.py):

  clutter/banners/genericbannerred01.nif
      Cloth banner. The visible card is a skinned BSTriShape (sometimes BSDynamicTriShape). Vertices
      sit in the shape or, when the shape data size is 0, in the NiSkinPartition. BSClothExtraData is
      the sim and is not replayed: the mesh is exported in its bind pose.
  clutter hanging animals (hangingrabbit01)
      Same idea: a skinned BSTriShape or BSDynamicTriShape hung from a short bone chain.
  clutter/books/spelltomerestorationlowpoly.nif
      BSLODTriShape (BSTriShape plus three LOD counts after the triangles).
  clutter/books/basicbook05.nif
      Legacy NiTriShape. Page shading is vertex colour, and on Skyrim (20.2.0.7) Color4 is 4 bytes,
      not 4 floats. Some books are NiTriStrips.

A shape that still cannot be read is skipped. One bad shape does not drop the rest of the file.
Skinned/animated data is not played back; the bind-pose positions are written so the prop is visible.
Usage: python -I nif2obj.py in.nif out.obj
"""
import struct, sys, os, io


class R:
    def __init__(self, b, p=0): self.b, self.p = b, p
    def u8(self): v = self.b[self.p]; self.p += 1; return v
    def u16(self): v, = struct.unpack_from("<H", self.b, self.p); self.p += 2; return v
    def u32(self): v, = struct.unpack_from("<I", self.b, self.p); self.p += 4; return v
    def i32(self): v, = struct.unpack_from("<i", self.b, self.p); self.p += 4; return v
    def u64(self): v, = struct.unpack_from("<Q", self.b, self.p); self.p += 8; return v
    def f(self, n=1):
        v = struct.unpack_from("<%df" % n, self.b, self.p); self.p += 4 * n
        return v[0] if n == 1 else v
    def sstr(self): n = self.u8(); s = self.b[self.p:self.p + n]; self.p += n; return s
    def lstr(self): n = self.u32(); s = self.b[self.p:self.p + n]; self.p += n; return s.decode("latin1")


def half(h):
    return struct.unpack("<e", struct.pack("<H", h))[0]


def parse(data):
    r = R(data)
    nl = data.index(b"\n")
    r.p = nl + 1
    ver = r.u32(); r.u8(); user = r.u32(); nblocks = r.u32(); bsver = r.u32()
    assert ver == 0x14020007 and bsver >= 83, (hex(ver), bsver)
    r.sstr(); r.sstr(); r.sstr()  # author, process script, export script
    ntypes = r.u16()
    types = [r.lstr() for _ in range(ntypes)]
    tidx = [r.u16() for _ in range(nblocks)]
    sizes = [r.u32() for _ in range(nblocks)]
    nstr = r.u32(); r.u32()
    strings = [r.lstr() for _ in range(nstr)]
    ngroups = r.u32(); [r.u32() for _ in range(ngroups)]
    blocks, pos = [], r.p
    for i in range(nblocks):
        blocks.append((types[tidx[i]], pos, sizes[i])); pos += sizes[i]
    return data, blocks, strings, bsver


def avobject(r):
    name = r.i32(); n = r.u32(); [r.i32() for _ in range(n)]; r.i32()  # NiObjectNET
    r.u32()  # flags
    t = r.f(3); rot = r.f(9); s = r.f(); r.i32()  # collision
    return name, t, rot, s


def mat_mul(parent, t, rot, s):
    """parent: (R(9), t(3), s). returns composed (R, t, s)."""
    pr, pt, ps = parent
    R9 = [sum(pr[i * 3 + k] * rot[k * 3 + j] for k in range(3)) for i in range(3) for j in range(3)]
    tt = tuple(ps * sum(pr[i * 3 + k] * t[k] for k in range(3)) + pt[i] for i in range(3))
    return (R9, tt, ps * s)


def xform(m, v):
    r, t, s = m
    return tuple(s * sum(r[i * 3 + k] * v[k] for k in range(3)) + t[i] for i in range(3))


def _uv_at(data, base, uvoff, desc):
    """UV from a BSVertexDesc. Bit 45 = has UVs, bit 54 = full-precision (float) UVs; otherwise half floats."""
    if not (desc & (1 << 45)):
        return (0.0, 0.0)
    try:
        if desc & (1 << 54):
            u, v = struct.unpack_from("<2f", data, base + uvoff)
        else:
            u, v = struct.unpack_from("<2e", data, base + uvoff)
    except Exception:
        return (0.0, 0.0)
    return (u, 1.0 - v)


def _read_sse_mesh(data, r, end, dynamic):
    """BSTriShape vertex buffer (also BSLODTriShape / BSSubIndexTriShape / BSDynamicTriShape).

    Returns (verts, uvs, tris) in shape space, or None. BSDynamicTriShape stores the real positions
    in a Vector4 array after the particle-data size; the buffer positions are often zeros.
    """
    if r.p + 8 > end:
        return None
    desc = r.u64()
    stride = (desc & 0xF) * 4
    save = r.p
    found = None
    for tri_u32 in (False, True):
        need = (4 if tri_u32 else 2) + 2 + 4
        if save + need > end:
            continue
        r.p = save
        ntri = r.u32() if tri_u32 else r.u16()
        nvert = r.u16()
        dsize = r.u32()
        if stride and nvert > 0 and ntri > 0 and dsize == nvert * stride + ntri * 6 and r.p + dsize <= end:
            found = (ntri, nvert)
            break
    if not found:
        return None
    ntri, nvert = found
    voff = ((desc >> 4) & 0xF) * 4
    uvoff = ((desc >> 8) & 0xF) * 4
    if voff + 12 > stride:
        return None
    verts, uvs = [], []
    base0 = r.p
    for i in range(nvert):
        base = base0 + i * stride
        verts.append(struct.unpack_from("<3f", data, base + voff))
        uvs.append(_uv_at(data, base, uvoff, desc))
    r.p = base0 + nvert * stride
    if r.p + ntri * 6 > end:
        return None
    tris = []
    for i in range(ntri):
        a, b, c = struct.unpack_from("<3H", data, r.p + i * 6)
        if a < nvert and b < nvert and c < nvert:
            tris.append((a, b, c))
    r.p += ntri * 6
    if not tris:
        return None
    if dynamic and r.p + 8 <= end:
        psize = struct.unpack_from("<I", data, r.p)[0]
        nxt = r.p + 4
        if psize == 0 or nxt + psize <= end:
            if psize and nxt + psize <= end:
                nxt += psize
            if nxt + 4 <= end:
                dynsize = struct.unpack_from("<I", data, nxt)[0]
                if dynsize == nvert * 16 and nxt + 4 + dynsize <= end:
                    verts = [struct.unpack_from("<3f", data, nxt + 4 + i * 16) for i in range(nvert)]
    return verts, uvs, tris


def _read_partition(data, block):
    """Positions, UVs and triangles out of an SSE NiSkinPartition (vertices live here when the shape data size is 0)."""
    typ, pos, size = block
    end = pos + size
    pr = R(data, pos)
    if pr.p + 4 + 4 + 4 + 8 > end:
        return None
    npart = pr.u32()
    dsize = pr.u32()
    vsize = pr.u32()
    desc = pr.u64()
    if not vsize or dsize < vsize or dsize % vsize or pr.p + dsize > end:
        return None
    nvert = dsize // vsize
    stride = vsize
    voff = ((desc >> 4) & 0xF) * 4
    uvoff = ((desc >> 8) & 0xF) * 4
    if voff + 12 > stride:
        return None
    verts, uvs = [], []
    base0 = pr.p
    for i in range(nvert):
        base = base0 + i * stride
        verts.append(struct.unpack_from("<3f", data, base + voff))
        uvs.append(_uv_at(data, base, uvoff, desc))
    pr.p = base0 + dsize
    tris = []
    for _ in range(npart):
        if pr.p + 10 > end:
            return None
        nv, nt, pnb, nstrips, nw = pr.u16(), pr.u16(), pr.u16(), pr.u16(), pr.u16()
        if pr.p + pnb * 2 > end:
            return None
        pr.p += pnb * 2
        if pr.p >= end:
            return None
        if pr.u8():
            if pr.p + nv * 2 > end:
                return None
            pr.p += nv * 2
        if pr.p >= end:
            return None
        if pr.u8():
            if pr.p + nv * max(nw, 0) * 4 > end:
                return None
            pr.p += nv * nw * 4
        if pr.p + nstrips * 2 > end:
            return None
        pr.p += nstrips * 2
        if pr.p >= end:
            return None
        if pr.u8():
            face_bytes = (nt * 3 if not nstrips else 0) * 2
            if pr.p + face_bytes > end:
                return None
            pr.p += face_bytes
        if pr.p >= end:
            return None
        if pr.u8():
            if pr.p + nv * max(nw, 0) > end:
                return None
            pr.p += nv * nw
        if pr.p + 2 + 8 + nt * 6 > end:
            return None
        pr.u8(); pr.u8(); pr.u64()
        for i in range(nt):
            a, b, c = struct.unpack_from("<3H", data, pr.p + i * 6)
            if a < nvert and b < nvert and c < nvert:
                tris.append((a, b, c))
        pr.p += nt * 6
    if not tris:
        return None
    return verts, uvs, tris


def _partition_geometry(data, blocks, skin_ref):
    """Bind-pose geometry for a skinned shape whose vertices are not in the shape block."""
    try:
        if skin_ref < 0 or skin_ref >= len(blocks):
            return None
        typ, pos, size = blocks[skin_ref]
        if "Skin" not in typ or "Partition" in typ:
            return None
        sk = R(data, pos)
        if sk.p + 12 > pos + size:
            return None
        sk.i32()
        part_ref = sk.i32()
        sk.i32()
        if part_ref < 0 or part_ref >= len(blocks) or blocks[part_ref][0] != "NiSkinPartition":
            return None
        return _read_partition(data, blocks[part_ref])
    except Exception:
        return None


def _nuv(dflags):
    if not (dflags & 1):
        return 0
    n = dflags & 63
    return n if n else 1


def _strips_to_tris(strips):
    tris = []
    for pts in strips:
        for i in range(len(pts) - 2):
            a, b, c = pts[i], pts[i + 1], pts[i + 2]
            if a == b or b == c or a == c:
                continue
            tris.append((a, c, b) if i % 2 else (a, b, c))
    return tris


def _legacy_finish(data, r, end, nv, dflags, strips):
    nuv = _nuv(dflags)
    if r.p + nv * nuv * 8 + 2 + 4 + 2 > end:
        return None
    uvs = [(0.0, 0.0)] * nv
    if nuv:
        for i in range(nv):
            u, v = struct.unpack_from("<2f", data, r.p + i * 8)
            uvs[i] = (u, 1.0 - v)
        r.p += nv * nuv * 8
    r.u16()  # consistency flags
    r.i32()  # additional data
    ntri = r.u16()
    if strips:
        if r.p + 2 > end:
            return None
        nstrips = r.u16()
        if r.p + nstrips * 2 + 1 > end:
            return None
        lengths = [r.u16() for _ in range(nstrips)]
        has = r.u8()
        strip_pts = []
        if has:
            if r.p + sum(lengths) * 2 > end:
                return None
            for length in lengths:
                strip_pts.append([r.u16() for _ in range(length)])
        tris = _strips_to_tris(strip_pts)
    else:
        if r.p + 4 + 1 > end:
            return None
        r.u32()  # num triangle points
        has = r.u8()
        tris = []
        if has:
            if r.p + ntri * 6 > end:
                return None
            for i in range(ntri):
                a, b, c = struct.unpack_from("<3H", data, r.p + i * 6)
                if a < nv and b < nv and c < nv:
                    tris.append((a, b, c))
            r.p += ntri * 6
    if not tris:
        return None
    return uvs, tris


def _legacy_geom(data, blocks, dref):
    """NiTriShapeData / NiTriStripsData. Skyrim vertex colours are 4 bytes; 16-byte colours are accepted
    only when that size is the one that lands on the end of the block."""
    if dref < 0 or dref >= len(blocks):
        return None
    typ, pos, size = blocks[dref]
    if "Tri" not in typ:
        return None
    end = pos + size
    strips = "Strip" in typ
    r = R(data, pos)
    try:
        if r.p + 9 > end:
            return None
        r.i32()  # group id, present on Bethesda streams (bs version >= 34)
        nv = r.u16()
        r.u8(); r.u8(); hasv = r.u8()
        if not hasv or nv == 0 or r.p + nv * 12 > end:
            return None
        pts = [r.f(3) for _ in range(nv)]
        if r.p + 7 > end:
            return None
        dflags = r.u16()
        r.u32()  # material CRC
        if r.u8():
            if r.p + nv * 12 > end:
                return None
            r.p += nv * 12
            if dflags & 0x1000:
                if r.p + nv * 24 > end:
                    return None
                r.p += nv * 24
        if r.p + 17 > end:
            return None
        r.p += 16  # bounding centre + radius
        has_c = r.u8()
        starts = [r.p]
        if has_c:
            starts = [r.p + nv * sz for sz in (4, 16) if r.p + nv * sz <= end]
        for start in starts:
            trial = R(data, start)
            got = _legacy_finish(data, trial, end, nv, dflags, strips)
            if got and (trial.p == end or trial.p + 2 == end):
                uvs, tris = got
                return pts, uvs, tris
        return None
    except Exception:
        return None


def _skinned_as_static(path):
    """Last-resort reader for a file whose shapes are all skinned the way NPC bodies are (partition
    vertex attributes + a skeleton). Props are left in shape space (creature mode: no bone offset)."""
    try:
        import contextlib, npc_skin
        prev = npc_skin.CREATURE
        npc_skin.CREATURE = True
        npc_skin.SKEL.clear()
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                sk = npc_skin.meshes(path)
        finally:
            npc_skin.CREATURE = prev
        return [(s["name"], [tuple(v) for v in s["verts"]], [tuple(u) for u in s["uvs"]], [tuple(t) for t in s["tris"]], s["texture"]) for s in sk if s["tris"]]
    except Exception:
        return []


def _shape_name(strings, name, idx):
    return strings[name] if 0 <= name < len(strings) else "shape%d" % idx


def extract(path):
    data, blocks, strings, bsver = parse(open(path, "rb").read())
    shapes = []  # (name, verts, uvs, tris, texture)

    def tex_of(shader_ref):
        try:
            if shader_ref < 0:
                return None
            typ, pos, size = blocks[shader_ref]
            if "ShaderProperty" not in typ or "Lighting" not in typ:
                return None
            r = R(data, pos)
            r.u32()  # Skyrim shader type (precedes NiObjectNET in BSLightingShaderProperty)
            n = r.i32(); k = r.u32(); [r.i32() for _ in range(k)]; r.i32()
            r.u32(); r.u32(); r.f(4)
            ts = r.i32()
            if ts < 0:
                return None
            t2, p2, _ = blocks[ts]
            rr = R(data, p2); cnt = rr.u32()
            return rr.lstr() if cnt else None
        except Exception:
            return None

    def visit(idx, parent):
        if idx < 0 or idx >= len(blocks):
            return
        typ, pos, size = blocks[idx]
        r = R(data, pos)
        try:
            if typ in ("NiNode", "BSFadeNode", "BSLeafAnimNode", "BSMultiBoundNode", "BSOrderedNode", "BSValueNode", "BSBlastNode", "BSDamageStage", "BSMasterParticleSystem") or typ.endswith("Node"):
                name, t, rot, s = avobject(r)
                # Skyrim replaces the root node's own transform with the object's placement, so the root's local transform
                # in the NIF (rotated by 90/180 deg in ~19 of our models: benches, bridge, signs...) must be ignored.
                m = parent if idx == 0 else mat_mul(parent, t, rot, s)
                n = r.u32()
                for c in [r.i32() for _ in range(n)]:
                    if c >= 0:
                        visit(c, m)
            elif typ in ("NiTriShape", "NiTriStrips"):
                # Legacy geometry, including books with vertex colours. A skin link used to drop the whole shape;
                # the positions in NiTriShapeData are the bind pose and are enough to draw the prop.
                name, t, rot, s = avobject(r)
                m = mat_mul(parent, t, rot, s)
                dref = r.i32(); skin = r.i32()
                nmat = r.u32()
                if nmat > 64 or r.p + nmat * 8 + 13 > len(data):
                    return
                r.p += nmat * 8
                r.i32(); r.u8()
                shader = r.i32(); alpha = r.i32()
                got = _legacy_geom(data, blocks, dref)
                if not got:
                    return
                pts, uvs, tris = got
                shapes.append((_shape_name(strings, name, idx), [xform(m, p_) for p_ in pts], uvs, tris, tex_of(shader)))
            elif "TriShape" in typ:
                # BSTriShape, BSLODTriShape, BSSubIndexTriShape, BSDynamicTriShape. Skinned shapes are kept
                # (bind pose). Cloth extra data on the node is ignored: there is nothing to draw in it.
                name, t, rot, s = avobject(r)
                m = mat_mul(parent, t, rot, s)
                if r.p + 28 > len(data):
                    return
                r.f(4)
                skin = r.i32(); shader = r.i32(); alpha = r.i32()
                got = _read_sse_mesh(data, r, pos + size, "Dynamic" in typ)
                if got is None and skin >= 0:
                    got = _partition_geometry(data, blocks, skin)
                if not got:
                    return
                verts, uvs, tris = got
                shapes.append((_shape_name(strings, name, idx), [xform(m, p_) for p_ in verts], uvs, tris, tex_of(shader)))
        except Exception:
            return

    ident = ([1, 0, 0, 0, 1, 0, 0, 0, 1], (0.0, 0.0, 0.0), 1.0)
    try:
        visit(0, ident)
    except Exception:
        pass
    if not shapes:
        shapes = _skinned_as_static(path)
    return shapes


def write_obj(shapes, obj_path, mtl_name=None):
    base = os.path.splitext(os.path.basename(obj_path))[0]
    mtl_path = os.path.splitext(obj_path)[0] + ".mtl"
    off = 1
    mats = {}
    with open(obj_path, "w") as f, open(mtl_path, "w") as m:
        f.write("mtllib %s.mtl\n" % base)
        for name, verts, uvs, tris, tex in shapes:
            mat = (tex or "none").replace("\\", "_").replace("/", "_").replace(".", "_")
            if mat not in mats:
                mats[mat] = 1
                m.write("newmtl %s\nKd 0.8 0.8 0.8\n" % mat)
                if tex: m.write("# skyrim diffuse: %s\n" % tex)
            f.write("o %s\nusemtl %s\n" % (name or "shape", mat))
            for v in verts: f.write("v %.4f %.4f %.4f\n" % v)
            for u in uvs: f.write("vt %.5f %.5f\n" % u)
            for a, b, c in tris:
                f.write("f %d/%d %d/%d %d/%d\n" % (a + off, a + off, b + off, b + off, c + off, c + off))
            off += len(verts)


if __name__ == "__main__":
    shapes = extract(sys.argv[1])
    write_obj(shapes, sys.argv[2])
    print(sys.argv[1], "->", len(shapes), "shapes,", sum(len(s[1]) for s in shapes), "verts,", sum(len(s[3]) for s in shapes), "tris")
