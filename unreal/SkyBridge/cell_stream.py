"""Cell streaming, instancing, and the memory presets for the live editor.

Skyrim cells are 4096 units. A cell is spawned while it is inside the load radius and
is kept until it falls outside a wider unload radius, so walking back and forth on a
border does not reload it. Repeated static models in a cell become one hierarchical
instanced mesh. Doors and other moving refs stay individual actors.

The 28 GB Whiterun figure is the Unreal editor process in Task Manager (system working
set), not the 16 GB of VRAM. Actors, loaded mesh/texture packages, and the editor's
CPU-side copies are what this module drops. VRAM is only reported.

Presets live in Config/memory_preset.txt (auto / low / medium / high). area2/memory_preset.txt
overrides that file when it exists. auto on a 32 GB PC is low, so Skyrim and the editor
can run together. Put nostream in area2/debug_flags.txt before launch to spawn the old way.
"""
import math, os, time

CELL = 4096.0
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
AREA = os.path.join(ROOT, "area2")
PRESET_FILE = os.path.join(HERE, "Config", "memory_preset.txt")
PRESET_OVERRIDE = os.path.join(AREA, "memory_preset.txt")

DYNAMIC_TYPES = frozenset(("DOOR", "ACTI", "CONT", "MSTT"))
_DOOR_WORDS = ("drawbridge", "portcullis")


class Preset(object):
    def __init__(self, name, load_cells, unload_cells, distant_cells, mountain_cells,
                 pool_mb, mip_bias, max_texture, drop_mips, instance_min,
                 import_stop_gb, import_resume_gb, look, ray_tracing):
        self.name = name
        self.load_cells = load_cells
        self.unload_cells = unload_cells
        self.distant_cells = distant_cells
        self.mountain_cells = mountain_cells
        self.pool_mb = pool_mb
        self.mip_bias = mip_bias
        self.max_texture = max_texture
        self.drop_mips = drop_mips
        self.instance_min = instance_min
        self.import_stop_gb = import_stop_gb
        self.import_resume_gb = import_resume_gb
        self.look = look
        self.ray_tracing = ray_tracing

    @property
    def distant_units(self):
        return self.distant_cells * CELL

    @property
    def mountain_units(self):
        return self.mountain_cells * CELL


# Radii are in cells (4096 Skyrim units, about 58 m). Unload is wider than load.
# pool_mb is the texture streaming pool. It is small on purpose: the editor was keeping
# a full CPU copy of every mip, and a 3-5 GB pool on top of that is how Whiterun hit 28 GB.
PRESETS = {
    "low": Preset("low", 2, 3, 10, 48, 768, 1.5, 1024, 1, 2, 10.0, 8.0, "low", False),
    "medium": Preset("medium", 3, 4, 18, 80, 1280, 0.5, 1024, 0, 2, 14.0, 11.0, "medium", False),
    "high": Preset("high", 4, 6, 30, 120, 2048, 0.0, 2048, 0, 2, 18.0, 14.0, "high", True),
}


def cell_of(x, y, cell=CELL):
    return (int(math.floor(float(x) / cell)), int(math.floor(float(y) / cell)))


def chebyshev(a, b):
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


def cells_in_radius(origin, radius):
    r = int(radius)
    ox, oy = origin
    out = set()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if max(abs(dx), abs(dy)) <= r:
                out.add((ox + dx, oy + dy))
    return out


def partition(origin, loaded, load_r, unload_r, available=None):
    """Which cells to spawn, keep, and unload.

    loaded is the set already resident. A cell outside the load radius stays resident
    until it is outside the unload radius (hysteresis). available limits spawns to
    cells that actually have refs; unload still applies to anything already resident.
    """
    want = cells_in_radius(origin, load_r)
    keep = cells_in_radius(origin, unload_r)
    if available is not None:
        want = want & set(available)
    load = sorted(want - set(loaded))
    unload = sorted(c for c in loaded if c not in keep)
    hold = sorted(c for c in loaded if c in keep)
    return load, hold, unload


def mentions_door(path):
    """True for door/gate meshes. 'outdoor' contains the letters door and is not a door."""
    p = (path or "").lower().replace("\\", "/")
    if "/doors/" in p or "/door/" in p:
        return True
    if any(w in p for w in _DOOR_WORDS):
        return True
    base = p.rsplit("/", 1)[-1].replace(".nif", "")
    base = base.replace("outdoor", "")
    if "door" in base:
        return True
    return base.endswith("gate") or "_gate" in base or "gate0" in base


def is_dynamic_ref(ref):
    """Doors, activators, containers, and moveable statics stay real actors.

    Another branch drives those actors. Everything else may be instanced.
    """
    if (ref.get("type") or "").upper() in DYNAMIC_TYPES:
        return True
    return mentions_door(ref.get("nif") or ref.get("model") or "")


def is_dynamic_model(model):
    return mentions_door(model)


def split_stream(queue, instance_min, mesh_ready):
    """Split a live-stream spawn queue into instanced batches, single actors, and not-ready refs.

    queue items are (rid, model, pos, rot, scale). A batch is one (cell, model) with at least
    instance_min static refs whose mesh is ready. Doors are always singles.
    """
    groups = {}
    singles = []
    pending = []
    for item in queue:
        _rid, model, pos, _rot, _scale = item
        if is_dynamic_model(model):
            singles.append(item)
            continue
        if not mesh_ready(model):
            pending.append(item)
            continue
        key = (cell_of(pos[0], pos[1]), model)
        groups.setdefault(key, []).append(item)
    batches = []
    for key, items in groups.items():
        if len(items) >= instance_min:
            batches.append((key, items))
        else:
            singles.extend(items)
    return batches, singles, pending


def read_preset_name():
    for path in (PRESET_OVERRIDE, PRESET_FILE):
        try:
            word = open(path).read().split()[0].lower()
        except (OSError, IndexError):
            continue
        if word:
            return word
    return "auto"


def detect_total_ram_gb():
    """Installed system RAM, or None when this process cannot ask Windows."""
    try:
        import ctypes
        class MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        s = MS()
        s.dwLength = ctypes.sizeof(s)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
            return None
        return s.ullTotalPhys / float(1 << 30)
    except Exception:
        return None


def resolve_preset(name=None, total_ram_gb=None):
    """auto on a 32 GB machine is low. Unknown RAM is also low: that is the safe side."""
    name = (name if name is not None else read_preset_name()).strip().lower()
    if name in PRESETS:
        return PRESETS[name]
    ram = total_ram_gb if total_ram_gb is not None else detect_total_ram_gb()
    if ram is None or ram <= 40.0:
        return PRESETS["low"]
    if ram <= 64.0:
        return PRESETS["medium"]
    return PRESETS["high"]


def launch_exec_cmds(preset=None, total_ram_gb=None):
    """Console commands for the editor process start, before any mesh is loaded.

    Distance fields and ray-tracing bottom-level structures are extra CPU copies of
    every mesh. They have to be off at startup; turning them off later does not free
    the copies already built. Comma-separated, which is what -ExecCmds expects.
    """
    p = preset or resolve_preset(None, total_ram_gb)
    rt = 1 if p.ray_tracing else 0
    cmds = [
        "r.Streaming.PoolSize %d" % p.pool_mb,
        "r.Streaming.UseFixedPoolSize 1",
        "r.Streaming.FullyLoadUsedTextures 0",
        "r.Streaming.MipBias %g" % p.mip_bias,
        "r.Streaming.DropMips %d" % p.drop_mips,
        "r.Streaming.MaxTempMemoryAllowed 64",
        "r.Streaming.LimitPoolSizeToVRAM 1",
        "r.Streaming.AmortizeCPUToGPUCopy 1",
        "r.Streaming.HiddenPrimitiveScale 0.25",
        "r.RayTracing %d" % rt,
        "r.Lumen.HardwareRayTracing %d" % rt,
        "r.GenerateMeshDistanceFields 0",
    ]
    return ",".join(cmds)


def memory_cvars(preset):
    return [c.strip() for c in launch_exec_cmds(preset).split(",")]


def configure_texture(texture, max_size):
    """Cap a texture that was just imported. Existing assets are left on disk.

    max_texture_size is applied before the first save so the cooked mips are smaller.
    never_stream stays off so the streaming pool can drop mips instead of pinning them.
    """
    if texture is None or not max_size:
        return texture
    try:
        texture.set_editor_property("never_stream", False)
    except Exception:
        pass
    try:
        current = int(texture.get_editor_property("max_texture_size") or 0)
        if current == 0 or current > int(max_size):
            texture.set_editor_property("max_texture_size", int(max_size))
    except Exception:
        pass
    try:
        bias = 0
        if int(max_size) <= 1024:
            bias = 1
        if int(texture.get_editor_property("lod_bias") or 0) < bias:
            texture.set_editor_property("lod_bias", bias)
    except Exception:
        pass
    return texture


def build_status(preset_name, ram_gb, commit_gb, vram_used_mb, vram_total_mb,
                 actors, cells, instances, mode="editor"):
    return {
        "preset": preset_name,
        "ram_gb": None if ram_gb is None else round(ram_gb, 2),
        "commit_gb": None if commit_gb is None else round(commit_gb, 2),
        "vram_used_mb": vram_used_mb,
        "vram_total_mb": vram_total_mb,
        "actors": int(actors),
        "cells": int(cells),
        "instances": int(instances),
        "mode": mode,
    }


def format_readout(st):
    """One line for the log and the editor screen. RAM is the working set Task Manager shows."""
    if st.get("ram_gb") is None:
        ram = "RAM n/a"
    else:
        ram = "RAM %.1f GB" % st["ram_gb"]
    if st.get("vram_used_mb") is None:
        vram = "VRAM n/a"
    else:
        vram = "VRAM %d/%d MB" % (st["vram_used_mb"], st["vram_total_mb"] or 0)
    return "SkyBridge %s %s | %s | %s | actors %d | cells %d | inst %d" % (
        st.get("preset") or "?", st.get("mode") or "editor", ram, vram,
        st.get("actors") or 0, st.get("cells") or 0, st.get("instances") or 0)


class Handle(object):
    def __init__(self, actor, comp, ids, mesh_name, kind):
        self.actor = actor
        self.comp = comp
        self.ids = list(ids)
        self.mesh_name = mesh_name
        self.kind = kind


class CellLayer(object):
    """One radius, one folder, a set of refs bucketed by cell. The host does the spawning."""

    def __init__(self, name, host, load_cells, unload_cells, instance_min=2,
                 cell_size=CELL, folder="SkyBridge/Stream", cull_cm=0):
        self.name = name
        self.host = host
        self.load_cells = load_cells
        self.unload_cells = unload_cells
        self.instance_min = instance_min
        self.cell_size = cell_size
        self.folder = folder
        self.cull_cm = cull_cm
        self.payload = {}
        self.resident = set()
        self.by_id = {}
        self._retry = 0.0
        self._gc = False
        self._freed = []

    def set_refs(self, refs):
        self.clear()
        buckets = {}
        for ref in refs:
            pos = ref.get("pos") or (0.0, 0.0, 0.0)
            buckets.setdefault(cell_of(pos[0], pos[1], self.cell_size), []).append(ref)
        self.payload = buckets

    def clear(self):
        for cell in list(self.resident):
            self._unload_cell(cell)
        self.resident.clear()
        self.payload = {}
        self._flush(force=True)

    def owns(self, rid):
        return rid in self.by_id

    def update(self, x, y, budget, now=None):
        origin = cell_of(x, y, self.cell_size)
        now = time.time() if now is None else now
        load, _hold, unload = partition(origin, self.resident, self.load_cells, self.unload_cells,
                                         available=self.payload.keys())
        for cell in unload:
            self._unload_cell(cell)
            self.resident.discard(cell)
        for cell in load:
            self.resident.add(cell)
        order = sorted(self.resident, key=lambda c: (chebyshev(c, origin), c[0], c[1]))
        for cell in order:
            if budget <= 0:
                break
            if self._done(cell):
                continue
            budget = self._spawn_cell(cell, budget, now)
        self._flush()
        return budget

    def retire(self, rid):
        handle = self.by_id.get(rid)
        if handle is None:
            return False
        self._detach(rid, handle)
        return True

    def drop_far_payloads(self, x, y, keep_cells):
        """Forget ref lists for cells we are not showing and will not show soon."""
        origin = cell_of(x, y, self.cell_size)
        dropped = 0
        for cell in list(self.payload):
            if cell in self.resident:
                continue
            if chebyshev(cell, origin) <= keep_cells:
                continue
            dropped += len(self.payload.pop(cell))
        return dropped

    def stats(self):
        instances = 0
        actors = 0
        seen = set()
        for handle in self.by_id.values():
            if id(handle) in seen:
                continue
            seen.add(id(handle))
            actors += 1
            if handle.kind == "batch":
                instances += len(handle.ids)
        return {"cells": len(self.resident), "actors": actors, "instances": instances,
                "payload_cells": len(self.payload), "refs": len(self.by_id)}

    def _done(self, cell):
        refs = self.payload.get(cell) or []
        return bool(refs) and all(r["id"] in self.by_id for r in refs)

    def _spawn_cell(self, cell, budget, now):
        retry = now - self._retry >= 3.0
        if retry:
            self._retry = now
        groups = {}
        singles = []
        for ref in self.payload.get(cell) or []:
            if ref["id"] in self.by_id:
                continue
            model = ref.get("model") or ""
            if is_dynamic_ref(ref):
                singles.append(ref)
                continue
            if not self.host.mesh_ready(model):
                if retry:
                    self.host.request(model, ref.get("nif") or model)
                continue
            groups.setdefault(model, []).append(ref)
        for model, items in groups.items():
            if budget <= 0:
                break
            if len(items) >= self.instance_min:
                handle = self.host.spawn_batch(model, items, self.folder, self.cull_cm)
                if handle is None:
                    continue
                for ref in items:
                    self.by_id[ref["id"]] = handle
                budget -= 1
            else:
                singles.extend(items)
        for ref in singles:
            if budget <= 0:
                break
            model = ref.get("model") or ""
            if not is_dynamic_ref(ref) and not self.host.mesh_ready(model):
                if retry:
                    self.host.request(model, ref.get("nif") or model)
                continue
            if is_dynamic_ref(ref) and not self.host.mesh_ready(model):
                if retry:
                    self.host.request(model, ref.get("nif") or model)
                continue
            handle = self.host.spawn_actor(ref, self.folder)
            if handle is None:
                continue
            self.by_id[ref["id"]] = handle
            budget -= 1
        return budget

    def _detach(self, rid, handle):
        self.by_id.pop(rid, None)
        empty = self.host.remove_instance(handle, rid)
        if empty:
            self.host.destroy(handle)
            self._freed.append(handle.mesh_name)
            self._gc = True

    def _unload_cell(self, cell):
        ids = [r["id"] for r in self.payload.get(cell) or [] if r["id"] in self.by_id]
        # also ids that point at this cell if payload was already dropped
        if not ids:
            ids = [rid for rid, h in list(self.by_id.items()) if getattr(h, "_cell", None) == cell]
        seen = set()
        for rid in ids:
            handle = self.by_id.get(rid)
            if handle is None or id(handle) in seen:
                continue
            # detach every id of this handle that lives in the cell
            members = [i for i in list(handle.ids) if i in self.by_id and self._id_cell(i) == cell]
            if not members:
                members = [rid]
            for i in members:
                if i in self.by_id:
                    self._detach(i, handle)
            seen.add(id(handle))

    def _id_cell(self, rid):
        for cell, refs in self.payload.items():
            for ref in refs:
                if ref["id"] == rid:
                    return cell
        return None

    def _mesh_used(self, name):
        for handle in self.by_id.values():
            if handle.mesh_name == name:
                return True
        return False

    def _flush(self, force=False):
        if not self._gc and not force:
            self._freed = []
            return
        self._gc = False
        names = [n for n in self._freed if n and not self._mesh_used(n)]
        self._freed = []
        if names:
            self.host.unload_assets(names)
        self.host.gc()


class Host(object):
    """Unreal editor side of CellLayer. Tests use their own host with the same methods."""

    def __init__(self, live):
        self.live = live

    def mesh_ready(self, model):
        name = self.live.asset_name(model) if model.endswith(".nif") else model
        mesh = self.live.mesh(name)
        return mesh is not None

    def request(self, model, nif):
        name = self.live.asset_name(nif if str(nif).endswith(".nif") else model)
        src = nif if str(nif).endswith(".nif") else model
        if not str(src).endswith(".nif"):
            return
        try:
            self.live.request(name, src)
        except Exception:
            pass

    def _mesh(self, model):
        name = self.live.asset_name(model) if str(model).endswith(".nif") else model
        return name, self.live.mesh(name)

    def spawn_batch(self, model, refs, folder, cull_cm):
        import unreal
        name, mesh = self._mesh(model)
        if mesh is None:
            return None
        actor, comp = _make_instanced(self.live, mesh, "Batch_%s_%s" % (folder.split("/")[-1], name[:40]))
        if comp is None:
            return None
        self.live.fix_slots(comp, mesh)
        nif = refs[0].get("nif") or model
        self.live.water_slots(comp, nif)
        if cull_cm:
            try:
                comp.set_cull_distances(0, int(cull_cm))
            except Exception:
                pass
        transforms = []
        ids = []
        for ref in refs:
            pos = ref.get("pos") or (0, 0, 0)
            rot = ref.get("rot") or (1, 0, 0, 0, 1, 0, 0, 0, 1)
            scale = ref.get("scale", 1.0) or 1.0
            transforms.append(unreal.Transform(_pos(pos), _rot(rot), unreal.Vector(scale, scale, scale)))
            ids.append(ref["id"])
        comp.add_instances(transforms, False, True)
        actor.set_folder_path(folder)
        if getattr(self.live, "_interior", False) and "Distant" in folder:
            actor.set_is_temporarily_hidden_in_editor(True)
        handle = Handle(actor, comp, ids, name, "batch")
        if "Distant" in folder or "Tamriel" in folder:
            self.live.distant_actors = getattr(self.live, "distant_actors", [])
            self.live.distant_actors.append(actor)
            built = self.live.distant_built = getattr(self.live, "distant_built", set())
            built.update(ids)
        else:
            city = self.live.city = getattr(self.live, "city", {})
            meta = self.live.__dict__.setdefault("city_meta", {})
            for ref in refs:
                city[ref["id"]] = actor
                meta[ref["id"]] = (ref.get("nif") or model, ref.get("pos"))
        return handle

    def spawn_actor(self, ref, folder):
        import unreal
        model = ref.get("model") or ""
        name, mesh = self._mesh(model)
        if mesh is None:
            return None
        pos = ref.get("pos") or (0, 0, 0)
        rot = ref.get("rot") or (1, 0, 0, 0, 1, 0, 0, 0, 1)
        scale = ref.get("scale", 1.0) or 1.0
        actor = self.live.spawn(unreal.StaticMeshActor, _pos(pos), _rot(rot))
        comp = actor.static_mesh_component
        comp.set_static_mesh(mesh)
        self.live.fix_slots(comp, mesh)
        self.live.water_slots(comp, ref.get("nif") or model)
        if abs(scale - 1.0) > 1e-3:
            actor.set_actor_scale3d(unreal.Vector(scale, scale, scale))
        actor.set_folder_path(folder)
        city = self.live.city = getattr(self.live, "city", {})
        meta = self.live.__dict__.setdefault("city_meta", {})
        city[ref["id"]] = actor
        meta[ref["id"]] = (ref.get("nif") or model, pos)
        return Handle(actor, comp, [ref["id"]], name, "actor")

    def remove_instance(self, handle, rid):
        if rid not in handle.ids:
            return len(handle.ids) == 0
        idx = handle.ids.index(rid)
        handle.ids.pop(idx)
        if handle.kind == "batch" and handle.comp is not None:
            try:
                handle.comp.remove_instance(idx)
            except Exception:
                pass
        city = getattr(self.live, "city", None)
        if city is not None:
            city.pop(rid, None)
        meta = self.live.__dict__.get("city_meta")
        if meta is not None:
            meta.pop(rid, None)
        built = getattr(self.live, "distant_built", None)
        if built is not None:
            built.discard(rid)
        return len(handle.ids) == 0

    def destroy(self, handle):
        actor = handle.actor
        if actor is None:
            return
        try:
            actor.destroy_actor()
        except Exception:
            pass
        distant = getattr(self.live, "distant_actors", None)
        if distant and actor in distant:
            distant.remove(actor)
        city = getattr(self.live, "city", None)
        if city:
            for rid in list(handle.ids):
                if city.get(rid) is actor:
                    city.pop(rid, None)

    def unload_assets(self, names):
        release_unused(self.live, names)

    def gc(self):
        try:
            import unreal
            unreal.SystemLibrary.collect_garbage()
        except Exception:
            pass


def _pos(pos):
    import live_bridge
    return live_bridge.sky_to_ue_pos(pos)


def _rot(rot):
    import live_bridge
    if rot is None:
        import unreal
        return unreal.Rotator(0, 0, 0)
    return live_bridge.ue_rotation(rot)


def _make_instanced(live, mesh, label):
    import unreal
    actor = live.spawn(unreal.Actor)
    sds = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
    root = sds.k2_gather_subobject_data_for_instance(actor)[0]
    cls = getattr(unreal, "HierarchicalInstancedStaticMeshComponent", None) or unreal.InstancedStaticMeshComponent
    sds.add_new_subobject(unreal.AddNewSubobjectParams(parent_handle=root, new_class=cls))
    comp = actor.get_components_by_class(unreal.InstancedStaticMeshComponent)[0]
    comp.set_static_mesh(mesh)
    comp.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
    try:
        comp.set_editor_property("has_per_instance_hit_proxies", False)
    except Exception:
        pass
    actor.set_actor_label(label[:80])
    return actor, comp


def release_unused(live, names):
    """Drop mesh packages no component still references. Safe to call with a fake live in tests."""
    names = [n for n in names if n]
    if not names:
        return 0
    try:
        import memory_governor
        return memory_governor.release_names(live, names)
    except Exception:
        return 0


class BridgeStream(object):
    def __init__(self, live):
        self.live = live
        self.host = Host(live)
        self._apply_radii()
        self._distant_loaded = False
        self._stream_batches = {}          # (cell, model) -> Handle
        self.stats_extra = {}

    def _preset(self):
        return getattr(self.live, "mem_preset", None) or PRESETS["low"]

    def _apply_radii(self):
        p = self._preset()
        self.city = CellLayer("city", self.host, p.load_cells, p.unload_cells, p.instance_min,
                              folder="SkyBridge/City")
        self.distant = CellLayer("distant", self.host, p.distant_cells, p.distant_cells + 2, p.instance_min,
                                 folder="SkyBridge/Distant", cull_cm=300000)
        self.mountains = CellLayer("mountains", self.host, p.mountain_cells, p.mountain_cells + 4, p.instance_min,
                                   folder="SkyBridge/Distant", cull_cm=0)

    def streaming(self):
        return "nostream" not in getattr(self.live, "_flags", ())

    def set_city(self, refs):
        self._apply_radii()
        self.city.set_refs(refs)

    def clear_city(self):
        self.city.clear()

    def pump_city(self, x, y, budget):
        if not self.streaming():
            return budget
        return self.city.update(x, y, budget)

    def owns_city(self, rid):
        return self.city.owns(rid)

    def retire_city(self, rid):
        return self.city.retire(rid)

    def distant_tick(self, budget=4):
        if not self.streaming():
            return
        if not self._distant_loaded:
            self._load_distant()
        cam = getattr(self.live, "cam_sky", None)
        if cam is None:
            return
        if getattr(self.live, "_interior", False):
            self.clear_distant()
            return
        self.distant.update(cam[0], cam[1], max(1, budget // 2))
        self.mountains.update(cam[0], cam[1], max(1, budget // 2))

    def _load_distant(self):
        self._distant_loaded = True
        path = os.path.join(AREA, "distant_refs.json")
        if not os.path.exists(path) or "nodistant" in getattr(self.live, "_flags", ()):
            return
        import json
        items = json.load(open(path))
        mountains, rest = [], []
        for it in items:
            kind = (it.get("kind") or "").lower()
            nif = (it.get("nif") or "").lower()
            if kind in ("mountain", "cliff") or nif.startswith(("landscape/mountains/", "landscape/cliffs/")):
                mountains.append(it)
            else:
                rest.append(it)
        self.mountains.set_refs(mountains)
        self.distant.set_refs(rest)
        del items, mountains, rest
        self.live.distant = {}
        self.live.distant_todo = []
        self.live.distant_built = getattr(self.live, "distant_built", set())
        self.live.distant_actors = getattr(self.live, "distant_actors", [])

    def clear_distant(self):
        self.distant.clear()
        self.mountains.clear()
        self._distant_loaded = True

    def take_stream(self, queue, budget):
        """Instance repeated static stream refs. Doors and unique refs go back to the caller."""
        if not self.streaming() or budget <= 0:
            return queue, budget
        p = self._preset()

        def ready(model):
            return self.host.mesh_ready(model)

        batches, singles, pending = split_stream(queue, p.instance_min, ready)
        # ask for meshes we cannot instance yet, but do not drop them
        for item in pending:
            self.host.request(item[1], item[1])
        keep = list(singles) + list(pending)
        for (cell, model), items in batches:
            if budget <= 0:
                keep.extend(items)
                continue
            self._add_stream_batch(cell, model, items)
            budget -= 1
        return keep, budget

    def _add_stream_batch(self, cell, model, items):
        import unreal
        name, mesh = self.host._mesh(model)
        if mesh is None:
            return
        key = (cell, name)
        handle = self._stream_batches.get(key)
        fresh = handle is None or handle.actor is None
        if fresh:
            actor, comp = _make_instanced(self.live, mesh, "Stream_%d_%d_%s" % (cell[0], cell[1], name[:24]))
            if comp is None:
                return
            self.live.fix_slots(comp, mesh)
            self.live.water_slots(comp, model)
            actor.set_folder_path("SkyBridge/World")
            handle = Handle(actor, comp, [], name, "batch")
            self._stream_batches[key] = handle
        transforms = []
        for rid, _model, pos, rot, scale in items:
            if rid in self.live.actors:
                continue
            scale = scale or 1.0
            transforms.append(unreal.Transform(_pos(pos), _rot(rot), unreal.Vector(scale, scale, scale)))
            handle.ids.append(rid)
            self.live.actors[rid] = {"instanced": True, "batch": key, "model": model, "pos": pos,
                                     "rot": rot, "scale": scale, "mesh": name}
        if transforms:
            handle.comp.add_instances(transforms, False, True)

    def drop_stream_instance(self, rid):
        cur = self.live.actors.get(rid)
        if not cur or not cur.get("instanced"):
            return False
        handle = self._stream_batches.get(cur.get("batch"))
        if handle is None:
            return False
        empty = self.host.remove_instance(handle, rid)
        if empty:
            self.host.destroy(handle)
            self._stream_batches.pop(cur.get("batch"), None)
            self.host._gc = True
            release_unused(self.live, [handle.mesh_name])
            self.host.gc()
        return True

    def extract_stream(self, rid, pos, rot):
        """A streamed instance started moving: replace it with a real actor the other code can move."""
        import unreal
        cur = self.live.actors.get(rid)
        if not cur or not cur.get("instanced"):
            return None
        model = cur["model"]
        scale = cur.get("scale", 1.0) or 1.0
        name = cur.get("mesh")
        self.drop_stream_instance(rid)
        mesh = self.live.mesh(name) if name else None
        if mesh is None:
            self.live.actors.pop(rid, None)
            return None
        actor = self.live.spawn(unreal.StaticMeshActor, _pos(pos), _rot(rot))
        comp = actor.static_mesh_component
        comp.set_static_mesh(mesh)
        self.live.fix_slots(comp, mesh)
        self.live.water_slots(comp, model)
        if abs(scale - 1.0) > 1e-3:
            actor.set_actor_scale3d(unreal.Vector(scale, scale, scale))
        try:
            comp.set_mobility(unreal.ComponentMobility.MOVABLE)
        except Exception:
            pass
        actor.set_folder_path("SkyBridge/World")
        self.live.actors[rid] = {"actor": actor, "model": model, "pos": pos, "rot": rot,
                                 "movable": True, "scale": scale}
        return actor

    def counts(self):
        parts = [self.city.stats(), self.distant.stats(), self.mountains.stats()]
        cells = sum(p["cells"] for p in parts)
        instances = sum(p["instances"] for p in parts)
        batch_actors = len(self._stream_batches)
        stream_instances = sum(len(h.ids) for h in self._stream_batches.values())
        return {"cells": cells, "instances": instances + stream_instances,
                "stream_batches": batch_actors, "parts": parts}


def attach(live):
    st = getattr(live, "_stream", None)
    if st is None or not isinstance(st, BridgeStream):
        st = live._stream = BridgeStream(live)
    return st


def _apply_cvars(preset):
    try:
        import unreal
    except Exception:
        return
    for cmd in memory_cvars(preset):
        try:
            unreal.SystemLibrary.execute_console_command(None, cmd)
        except Exception:
            pass


def prepare(live):
    """Call before the world is built. Picks the preset and sets the streaming pool."""
    preset = resolve_preset()
    live.mem_preset = preset
    _apply_cvars(preset)
    try:
        import memory_governor
        memory_governor.configure(preset.pool_mb, preset.mip_bias, preset.import_stop_gb, preset.import_resume_gb)
    except Exception:
        pass
    try:
        import unreal
        unreal.log("[SkyBridgeLive] memory preset %s (pool %d MB, mip bias %g, max texture %d, load %d / unload %d cells)" %
                   (preset.name, preset.pool_mb, preset.mip_bias, preset.max_texture, preset.load_cells, preset.unload_cells))
    except Exception:
        pass
    return preset


def finish(live):
    """Call after atmosphere.apply_quality so a low preset is not overwritten by a heavy look."""
    preset = getattr(live, "mem_preset", None) or resolve_preset()
    live.mem_preset = preset
    if preset.name == "low":
        try:
            import atmosphere
            atmosphere.apply_quality(live, "low")
        except Exception:
            pass
    elif not os.path.exists(os.path.join(AREA, "quality.txt")):
        try:
            import atmosphere
            atmosphere.apply_quality(live, preset.look)
        except Exception:
            pass
    _apply_cvars(preset)
    try:
        import memory_governor
        memory_governor.configure(preset.pool_mb, preset.mip_bias, preset.import_stop_gb, preset.import_resume_gb)
    except Exception:
        pass


def _working_set_and_commit():
    try:
        import memory_governor
        commit = memory_governor.private_gb()
    except Exception:
        commit = None
    ws = None
    try:
        import ctypes
        class Counters(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_ulong), ("page_fault_count", ctypes.c_ulong),
                        ("peak_working_set", ctypes.c_size_t), ("working_set", ctypes.c_size_t),
                        ("quota_peak_paged", ctypes.c_size_t), ("quota_paged", ctypes.c_size_t),
                        ("quota_peak_nonpaged", ctypes.c_size_t), ("quota_nonpaged", ctypes.c_size_t),
                        ("pagefile_usage", ctypes.c_size_t), ("peak_pagefile_usage", ctypes.c_size_t),
                        ("private_usage", ctypes.c_size_t)]
        k32 = ctypes.WinDLL("kernel32")
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        fn = k32.K32GetProcessMemoryInfo
        fn.argtypes = [ctypes.c_void_p, ctypes.POINTER(Counters), ctypes.c_ulong]
        fn.restype = ctypes.c_int
        c = Counters()
        c.cb = ctypes.sizeof(c)
        if fn(k32.GetCurrentProcess(), ctypes.byref(c), c.cb):
            ws = c.working_set / float(1 << 30)
            if commit is None:
                commit = c.private_usage / float(1 << 30)
    except Exception:
        pass
    return ws, commit


_vram_cache = {"t": 0.0, "v": (None, None)}


def query_vram():
    """Best-effort (used MB, total MB). Secondary to system RAM. None when nvidia-smi is absent."""
    now = time.time()
    if now - _vram_cache["t"] < 5.0:
        return _vram_cache["v"]
    _vram_cache["t"] = now
    try:
        import subprocess, sys
        flags = 0x08000000 if sys.platform == "win32" else 0
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total",
                              "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=2, creationflags=flags)
        if out.returncode == 0 and out.stdout.strip():
            used, total = out.stdout.strip().splitlines()[0].split(",")
            _vram_cache["v"] = (int(used.strip()), int(total.strip()))
            return _vram_cache["v"]
    except Exception:
        pass
    _vram_cache["v"] = (None, None)
    return _vram_cache["v"]


def readout(live, level_actors=None):
    st = attach(live)
    counts = st.counts()
    # live.actors includes instanced stream refs; level_actors is the real editor count when known
    actors = level_actors if level_actors is not None else (
        len(getattr(live, "actors", {})) + len(getattr(live, "city", {})) + len(getattr(live, "light_actors", [])))
    ram, commit = _working_set_and_commit()
    used, total = query_vram()
    preset = getattr(live, "mem_preset", None)
    status = build_status(preset.name if preset else "?", ram, commit, used, total,
                          actors, counts["cells"], counts["instances"], mode="editor")
    status["commit_note"] = "Task Manager Memory is ram_gb (working set). commit_gb is private commit."
    status["stream_batches"] = counts["stream_batches"]
    live.mem_stats = status
    return format_readout(status)


def paint(live, text):
    try:
        import unreal
        world = unreal.EditorLevelLibrary.get_editor_world()
        unreal.SystemLibrary.print_string(world, text, True, False, unreal.LinearColor(0.75, 1.0, 0.75, 1.0), 5.5)
    except Exception:
        pass
