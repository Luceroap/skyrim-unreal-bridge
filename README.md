# Skyrim Unreal Bridge

Live bridge from Skyrim Special Edition to Unreal Engine 5.8. An SKSE plugin streams the player, the camera, the time of day, the weather, the loaded world, NPC poses, and worn gear through Windows shared memory. An Unreal 5.8 project reads those blocks and re-renders the same world with Lumen, a real sun and sky, and PBR materials. Skyrim stays the simulation. Unreal is the picture.

Proof of concept, built by Aidan Lucero with AI coding agents (Claude, Codex, Cursor, and local models). Not affiliated with Bethesda, Microsoft, or Epic Games. The code is MIT licensed (`LICENSE`).

**What is in this repository:** original source, tools, and notes. No Skyrim, Bethesda, or mod files, and no Unreal Engine files or imported assets. You need your own legal copies of Skyrim SE, SKSE, CommonLibSSE-NG, and Unreal Engine 5.8.

## Overview

| Piece | Role |
|---|---|
| `plugin/src/main.cpp` | SKSE plugin (CommonLibSSE-NG, AE). Writes the shared-memory blocks. |
| `shared/BridgeShared.h` | Layout of those blocks. The Python struct formats must match it. |
| `unreal/SkyBridge/live_bridge.py` | Editor tick: camera, sun, sky, fog, lights, streamed statics, water, add-ons. |
| `unreal/SkyBridge/npc_live.py` | Spawn and pose NPCs and creatures from the actor and gear streams. |
| `unreal/SkyBridge/Content/Python/init_unreal.py` | Starts the tick after the editor has come up. |
| `tools/asset_service.py` | Background converter. The editor writes model names; the service turns NIFs into FBX. |
| `play.py` | One-click start and stop of Skyrim plus the editor. |
| `bridge_config.json` | Machine paths. Override with `SKYBRIDGE_*` environment variables. |

The project was developed on one PC (Windows 11, RTX 5080 16 GB, 31 GB RAM). `bridge_config.json` still carries that machine's game and engine locations so the existing checkout keeps working. Empty `root` means "the directory that contains `bridge_config.py`". See `bridge_config.py` for the variable names.

Several agents edit this tree at once. Commit only the files you changed (`git add <paths>`, never `git add -A`, and never reset, checkout, stash, or clean over someone else's work). `.gitignore` excludes generated data (`area/`, `area2/` except `*.py`), `build/`, `deps/`, Unreal `Binaries` / `Intermediate` / `Saved` / `Content` (except `Content/Python`), meshes, textures, binaries, screenshots, and logs.

## Setup

1. Install, from official sources: Visual Studio 2022, CMake, vcpkg, SKSE for Skyrim SE 1.6.1170, CommonLibSSE-NG, Unreal Engine 5.8, and Python 3.12. Blender is used by the mesh exporters.
2. Copy `bridge_config.json` and set:
   - `skyrim`: the Skyrim Special Edition folder (the one that contains `skse64_loader.exe`).
   - `unreal_engine` and `unreal_editor`: your UE 5.8 install and `UnrealEditor.exe`.
   - `backups`: where plugin and INI backups go.
   - `documents`: `Documents/My Games/Skyrim Special Edition` (OneDrive path on the original PC).
   - `root`: leave empty unless the repo is not the directory you launch from.
   - `python`: leave empty to use the interpreter that launched the script.
3. Build the plugin (from `plugin/`, with your vcpkg path):

```
cmake -S . -B build -G "Visual Studio 17 2022" -A x64 -DCMAKE_TOOLCHAIN_FILE=C:/vcpkg/scripts/buildsystems/vcpkg.cmake -DVCPKG_TARGET_TRIPLET=x64-windows-static-md
cmake --build build --config Release
```

`start_bridge.py` copies `build/Release/SkyrimUnrealBridge.dll` into `Data\SKSE\Plugins` the next time it launches Skyrim. It will not copy while the game is running. It backs the previous DLL up under the `backups` path and test-loads the new one with `ctypes.WinDLL` first.

4. Build the Unreal module when C++ under `unreal/SkyBridge/Source` changes:

```
D:\UE_5.8\Engine\Build\BatchFiles\Build.bat SkyBridgeEditor Win64 Development -Project=<repo>\unreal\SkyBridge\SkyBridge.uproject
```

Use the editor path from your config, not this example, if your install is somewhere else.

5. Keep `Data/SKSE/Plugins/SkyrimUnrealBridge.autoload`. While that empty file exists, the plugin loads the newest save from the main menu. Delete it to stop that. Do not click through Skyrim's menus and do not start Skyrim by another route. `python play.py` is the launcher.

Unreal's build wants the .NET Framework SDK registered. The original machine could not run the admin installer, so a stub is registered at `HKCU\SOFTWARE\Microsoft\Microsoft SDKs\NETFXSDK\4.6.2` pointing at `stub\NETFXSDK\4.6.2\`. Installing `Microsoft.Net.Component.4.8.SDK` from the Visual Studio installer is the proper fix; delete the stub key afterwards. Known-good module binaries, when they exist, live in `unreal/SkyBridge/Binaries/known_good`.

## Run

Start and stop:

```
python play.py
python play.py --stop
```

`play.py` starts Skyrim (the plugin loads the newest save by itself) and the Unreal editor together, waits until both are live, puts the editor over Skyrim, and gives Skyrim the keyboard. `Play.bat` is the same entry. `python play.py --keep-weather` does not force a morning clear. `demo.py` and `Launch_Demo.bat` are the older one-click path; `play.py` replaced them.

Other launch flags (`start_bridge.py`, which `play.py` calls):

```
python start_bridge.py                         # Skyrim + Unreal + overlay
python start_bridge.py --overlay-only          # re-apply the overlay
python start_bridge.py --no-overlay --opacity 130
python start_bridge.py --remaster              # fullscreen viewport over Skyrim, click-through
python start_bridge.py --remaster-off
python start_bridge.py --skyrim-only
python start_bridge.py --skyrim-profile-off    # restore Skyrim's graphics settings
python start_bridge.py --full-skyrim-graphics  # do not apply the cheap Skyrim profile
```

Skyrim must be borderless or windowed. The `.ps1` files are older equivalents of the Python launchers. Use Python.

Manual path, if you are not using `play.py`:

1. Start Skyrim with `skse64_loader.exe`.
2. `python tools/read_bridge.py` prints the live camera packet. `python tools/read_world.py`, `tools/read_actors.py`, and `tools/read_gear.py` print the other blocks.
3. Launch `UnrealEditor.exe` on `unreal/SkyBridge/SkyBridge.uproject`. Do **not** pass `-ExecutePythonScript=`. That flag makes the editor quit. `Content/Python/init_unreal.py` starts the bridge about 240 ticks after startup. Create `area2/no_autostart.txt` to skip that.

While it is running:

- Editor exec: `python tools/ue_run.py file.py` (writes `area2/exec_request.py`; output comes back in `area2/exec_out.txt`).
- Screenshot from the tick: create `area2/shot_request.txt`. The tick writes `shot_ue.png` in the repo root.
- Skyrim clock and weather: write `hour 22` or `weather <EditorID>` into `Data/SKSE/Plugins/SkyrimUnrealBridge.sky`. `weather release` gives control back. The file is deleted once read.
- `python tools/healthcheck.py` prints processes, memory, shared memory, and the editor heartbeat.
- `python tools/shot_session.py` and `Photo_Shoot.bat` are the photo session (F8 4K, F9 8K, F5 time, F6 weather, F7 release).
- `python tools/perf_profile.py fast|faster|fastest|everyday` caps the editor (45 fps in the profiles) so Skyrim keeps some GPU time.
- `python tools/max_quality.py` is the heavy showcase look. `python tools/set_cvar.py "r.X 1"` sets a console variable.
- `python tools/sky_extras.py on|night|off` toggles haze, the cloud band, moons, planets, and aurora.

Add-on layers are listed in `area2/addons.txt` (one module name per line). `live_bridge` calls `spawn` once, `update` every tick, and `clear` when the line is removed. Twenty errors in a row switch a module off. `area2/debug_flags.txt` tokens include `notick`, `nocam`, `noworld`, `noimport`, `notamriel`, `nodistant`, `nonpc`, `nocity`, `nomemgov`.

Position conversion, validated against the game: Skyrim `(x, y, z)` becomes Unreal `(y, x, z)` times `1.4287` (centimetres per Skyrim unit). `unreal.Rotator(a, b, c)` in Python is `(roll, pitch, yaw)`. Always pass `yaw=`, `pitch=`, and `roll=` by keyword.

## Architecture

Four named shared-memory sections, all seqlocks (`seq` odd while the plugin writes, even when the snapshot is stable). Readers are `bridge_shm.py` (Python) and the matching loops in `SkyrimCameraActor.cpp` / `SkyNpcRuntime.cpp`.

| Mapping | Contents | Rate |
|---|---|---|
| `Local\SkyrimUnrealBridge_v1` | Camera, player, time, weather, cell, worldspace, UI flags, vitals, sun, fog, crosshair text. Packet version 3. | ~125 Hz |
| `Local\SkyrimUnrealBridge_world_v1` | Up to 4096 model names, 16384 refs, 512 lights. | ~1 Hz |
| `Local\SkyrimUnrealBridge_actors_v1` | Up to 96 actors, 320 bones each, world-space position and quaternion. | ~30 Hz |
| `Local\SkyrimUnrealBridge_gear_v1` | Armor, weapons, and creature body paths per actor. | ~1 Hz |

`uiFlags` on the camera packet: bit 0 show Skyrim (menu, dialogue, loading, main menu, or player not loaded), bit 1 main menu, bit 2 loading, bit 3 combat, bit 4 sneaking, bit 5 weapon drawn, bit 6 player 3D is loaded. Flags are written even at the main menu. Version 2 readers ignore the version 3 crosshair tail (`"<verb>\t<name>"`).

The plugin walks loaded cells one at a time, plus large references (`worldSpace->largeRefData`) and the persistent cell. Worldspace "large references" (Whiterun walls, castle, stairs) are not in the grid cell lists. Helper markers are dropped; forge, tanning rack, smelter, grindstone, workbench, anvil, enchanting, alchemy, cooking pot, and sharpening stations are kept even though their nif names contain "marker". Recording every loaded ref to a TSV is off unless `SkyrimUnrealBridge.autodump` exists. A one-shot `SkyrimUnrealBridge.dump` writes `SkyrimUnrealBridge_refs.tsv` and deletes itself. Do not dump during a load; the plugin waits until the cell has been stable.

`live_bridge.py` moves the editor camera, builds the sun, moon, SkyAtmosphere, volumetric clouds, height fog, and exposure, and spawns a static mesh per streamed reference (folder `SkyBridge`). Missing models are appended to `area2/requests.txt`. `tools/asset_service.py` converts NIF to OBJ to FBX (loose files win over BSAs) and lists finished names in `area2/ready.txt`. The tick imports at most one of those per second, and it skips a mesh that already exists (re-importing a mesh that is in use crashes the renderer). `Editor.AsyncStaticMeshCompilation=0`. `USkyBridgeViewLibrary::EnsureMeshRenderable` (`ensure_mesh_renderable` in Python) rejects a mesh with no render data.

Layers on top of the stream, roughly in the order they were added:

- Large-ref preview from `area2/large_preview.json` until the stream delivers the same form id.
- Distant mountains, cliffs, rocks, and trees as one instanced mesh per model (`area2/distant_refs.json`). The live stream skips those form ids.
- City layer (`area2/world_<edid>.json`) for references the stream has not delivered. A streamed copy with the same form id replaces the preview. Enable-parented and loose items stay with the stream so the save's state wins.
- Interior and dungeon cells from `area2/interiors_*.json`. Indoors, terrain, water, distant world, sky dome, and clouds hide. Dungeon cells load one file when streamed form ids match the probes in `area2/dungeon_index.json`.
- Water: single-layer water material, cell water clipped to LAND (`area2/water_quads.csv`), flow from `tools/water_flow.py`.
- Terrain: baked tiles, then full-resolution blended LAND (`land_terrain_live.py`, `/Game/LandTerrain`). LOD terrain from `.btr` meshes sits under the distant world.
- Weather: volumetric cloud coverage from Skyrim's weather classification, wetness, snow, puddles, rain streaks (`SpawnRainField`), night sky dome, exterior vs interior exposure.
- Master material `M_SkyMaster` plus `MI_<key>` instances (`remaster_materials.py`): specular from Skyrim's mask, optional `_rmaos`, foliage shading, decal lift, detail grain, fabric and skin profiles.
- NPCs: `npc_live.py` imports `area2/npc/export/npc_<baseId>.fbx`, spawns up to 12 actors (6 of those slots reserved for creatures), and poses bones from the stream. Motion between 30 Hz samples is interpolated. `PoseableMeshComponent` does not tick in the editor world; `SkyBridgeViewLibrary::ApplyPose` pushes the pose. A mesh with no skeleton is skipped (`BoneContainer.cpp:165` otherwise).
- Add-ons: grass, atmosphere tiers, memory governor, mountain mist, night sky, fire, weather FX. The memory governor unloads idle meshes and shrinks the texture pool as commit gets tight.

`remaster_watch.py` (started with `--remaster`) shows the Unreal window only when the player is in the world and Skyrim is the foreground window. Otherwise you see Skyrim's own frame (inventory, map, loading, main menu). It draws a click-through HUD: compass, bars, crosshair, and the activation prompt from the version 3 packet.

The packaged game under `Source/SkyBridgeRuntime` and `ASkyrimCameraActor` reads the same blocks without Python. NPC support there (`USkyNpcRuntime`) mirrors `npc_live.py` for a cooked build. It does not yet carry every editor-only layer, and a cook is required before new materials or meshes show up in the packaged exe.

Asset names replace `/` and spaces with `_` (`clutter/dining set/x.nif` becomes `clutter_dining_set_x`). `area2/spaced_names_ok.txt` must exist before the editor requests nifs whose real path contains a space; otherwise a whitespace-split request list would poison `failed.txt`.

## Troubleshooting

- **Smart App Control** blocks some freshly built unsigned DLLs (`WinError 4551`). Test with `python -I -c "import ctypes,sys; ctypes.WinDLL(sys.argv[1])" <dll>` before restarting Skyrim. A rebuild sometimes produces a binary that is allowed. Do not turn Smart App Control off.
- **Only one `UnrealEditor.exe`.** A second editor plus Skyrim has exhausted commit and frozen the machine (editor private commit has been seen at 35-50 GB). Check free commit before a heavy step. `python tools/healthcheck.py`.
- **Do not minimize Skyrim.** Community Shaders crashes on a zero-size render target.
- **Commit, not RAM, is the limit.** A local model process holding tens of GB will stop Skyrim reaching the world. Path tracing on the full scene (`viewmode pathtracing`) has taken the editor from about 15 GB to 35 GB. Prefetch of other cities and dungeons is opt-in: `area2/prefetch_on.txt`.
- **White image:** `r.DefaultFeature.AutoExposure.ExtendDefaultLuminanceRange=True` is missing. Night exposure is floored so night does not look like day.
- **Editor asks to restore packages after a crash:** move `unreal/SkyBridge/Saved/Autosaves/PackageRestoreData.json` aside (rename, do not delete) and close `CrashReportClientEditor.exe` before launching again.
- **Skyrim never reaches the world:** almost always low commit, or a second Skyrim start while the editor is hung. The first launch after a reboot sometimes dies; a Bethesda launcher window can block `skse64_loader.exe`. Run the loader again.
- **Skyrim in slow motion:** SSE Display Tweaks `MinimumFramerate=60` caps each step at 1/60 s while the shared GPU only reaches the mid-40s. The remaster profile sets `MinimumFramerate=20`. Do not set Display Tweaks `Resolution` plus `BorderlessUpscale`; that has deadlocked the main menu.
- **Skyrim pauses when another window is focused.** The editor window sits over the game and Skyrim keeps keyboard focus on purpose. `bAlwaysActive=1` in `SkyrimPrefs.ini` is not enough by itself. Do not poll `tasklist` from a windowless process without `CREATE_NO_WINDOW` (`0x08000000`); each call can steal focus.
- **Uninstall the plugin:** delete `SkyrimUnrealBridge.dll` and the `.autoload` file from `Data\SKSE\Plugins`.
- **DLSS:** only NVIDIA's official plugin. The "DLSS 5" one-click mod ships a leaked NVIDIA build plus ReShade as `dxgi.dll`. It is not installed. Official DLSS in this project runs as DLAA at the editor viewport resolution when the plugin is present. Ray Reconstruction presets are set in `DefaultEngine.ini` and `build_environment`.
- **`D3D12.ResidencyManagement=0` is not a fix.** It hung the GPU at startup. Shadow-casting point lights are capped (8 in the earlier GPU crash, tiered later in `atmosphere.py`) because of "too many residency sets".
- **Texture pool:** `r.Streaming.PoolSize` has lived at 5000, then 3000, so Skyrim and the editor can share RAM. The memory governor lowers it further when commit is tight. Right after an editor start, textures stream in for about a minute and the picture is soft.
- **Black screen at the main menu:** the remaster view was covering Skyrim while the clock read hour 0 (Unreal midnight). `remaster_watch` hides Unreal until `uiFlags` says in-world.
- **Camera at the world origin while the player is in the world:** the packet can report `camPos=(0,0,0)` with an identity rotation even when `uiFlags` has the in-world bit. NPCs then spawn relative to the origin and get culled. See `REVIEW.md`. Needs a live session to confirm a fix.
- **Skeleton editor crash:** assigning a skeleton-less mesh to a poseable or skeletal component asserts in `BoneContainer.cpp`. Both the Python and C++ NPC paths refuse that mesh.
- **Processes started from a tool shell die when the shell exits.** Start long-running helpers with WMI `Win32_Process.Create` or a visible `Start-Process`. Hotkey tools need the interactive session.
- **Firewall prompt for UnrealEditor:** not required. Traffic is local shared memory.
- **Ollama on this PC:** versions at or after 0.40.13 do not follow a directory junction for models. The user env `OLLAMA_MODELS` points at the real folder. Do not point it at the junction.

Skyrim graphics while the remaster view covers the game are reduced on purpose (60 fps cap, cheaper shadows, no SSAO/SSR/DOF/volumetrics/grass, `iTexMipMapSkip=2`, shorter LOD). Originals are in the profile backup JSON under the backups path. Community Shaders effects are turned down the same way. Undo with `--skyrim-profile-off`. Physics plugins (hdtSMP64, SMP-NPC crash fix, cbp) stay enabled. Open Animation Replacer and Immersive Equipment Displays stay installed; parking them breaks OAR configs.

## Changelog

The notes below are the history that used to be appended to this file. Later entries override earlier ones where they disagree. `REVIEW.md` is the 2026-12 robustness pass.

### 2026-10-27, first playable slice

Plugin builds, loads in Skyrim 1.6.1170, and streams from Whiterun (hour advancing, weather, positions). The Unreal project compiles and shows a live readout. Eight Whiterun buildings were exported (Bannered Mare, Breezehome, Blacksmith, house02, guardhouse, castle tower, bridge, castle main) through BSA to NIF to OBJ to Blender to FBX, with vanilla diffuse textures only, placed from `Skyrim.esm`. Yaw was derived on paper and not yet checked in game. The DLSS 5 one-click mod was not installed.

Mesh tools: `tools/bsa.py`, `nif2obj.py`, `textures.py`, `blender_export.py`, `unreal/SkyBridge/import_whiterun.py`, `tools/blender_preview.py`.

`tools/esm_area.py` dumped Whiterun architecture within 65 m of the gate (155 models, 417 placements), later widened to 11000 units (213 models, 790 placements, LOD proxies dropped). Terrain from the WhiterunWorld heightmap (7 LAND tiles) plus vertex colour and a tiling ground texture. Alpha-masked materials for 12 near-binary textures. Pitch and roll were still ignored (about 20 tilted placements, mostly rubble). The sky debug grid is off (`bDrawDebugGrid`).

Reconstructing from `Skyrim.esm` alone duplicated objects from other worldspaces and missed mod-added refs. The plugin can dump loaded refs (`SkyrimUnrealBridge.dump`, then `tools/compare_refs.py`). At the gate, 89/120 architecture objects matched exactly; the rest were within 2-14 units (animated doors); 40 mod-added objects existed only in the live dump. Cumulative dumps append when the player moves more than 2500 units (`SkyrimUnrealBridge_refs_all.tsv`). `python tools/auto_build.py` rebuilds from that record. One early build: 448 merged refs, 121 models, 400 placements.

`unreal.Rotator` positional arguments had pitched the terrain 90 degrees and pointed the sun the wrong way. Keyword arguments fixed it. The editor is launched without `-ExecutePythonScript` because that flag quit the editor; `init_unreal.py` starts the bridge. Large references are streamed by the plugin and, until that build is installed, placed from `area2/large_preview.json`.

Walking the game's cell list crashed about a minute after load (`TES::ForEachReferenceInRange`, bad pointer, `SkyrimSE.exe+030B0B3`). Recording is off unless `.autodump` or `.dump` is present, and the walk is wrapped in SEH. A fault disables dumping for the session. Skyrim can still crash on exit with this mod list; that is separate from the bridge.

### 2026-10-27, lighting, weather, cities

Photoreal lighting: real-strength sun (100000 lux times weather, 0.53 degree disc, cloud shadows), moon, SkyAtmosphere, volumetric clouds, volumetric fog, histogram auto-exposure in EV100, hardware ray-traced Lumen, virtual shadow maps, TSR. Point lights are in candelas. If the image is white, the extended luminance range cvar is missing. `import_ready` no longer re-imports meshes that are already in use.

Input latency went from about 113 ms to about 45 ms (`r.OneFrameThreadLag=0`, `r.GTSyncType=1`), Lumen quality 1, actors static until they move. The Skyrim profile makes the hidden game frame cheap. Display Tweaks `Resolution` plus `BorderlessUpscale` froze the main menu and was removed.

Decal shapes (moss and similar, shader flags) z-fought and drew as solid sheets. They are masked and pushed toward the camera (`IsDecal`, `area2/tex/decal_textures.txt`). Blend layers such as `wrfieldgrass01` stay opaque (they are ground layers, not decals) but keep a lift so they do not fight the ground. Mountain LOD comes from terrain `.btr`. `M_SkyMaster` carries specular masks, wetness, and snow. Weather follows Skyrim's blended classification, not only the weather name. Rain streaks are a GPU-instanced field (`SpawnRainField`, 12000 instances). Rivers and lakes come from LOD water, later replaced by per-cell planes clipped to LAND (`area2/water_quads.csv`) because full-cell planes floated as slabs. Water on Nanite canal meshes is forced off Nanite on those components (`M_SkyWater` is rejected on Nanite).

`remaster_watch.py` hides Unreal on menus and draws the HUD. A ctypes overflow on `UpdateLayeredWindow` (64-bit HDC with no `argtypes`) had killed it; argument types were added. `tasklist` from that process had been opening a terminal every second and pausing Skyrim; the polls are hidden.

Distant world: about 43k mountain, cliff, rock, and tree refs around Whiterun, one instanced actor per model, streamed copies of those form ids skipped. The planet top of the atmosphere is Skyrim sea level so the camera is not underground. Height fog follows the camera. Cloud parameters on `m_SimpleVolumetricCloud` are a bias and a small density; the old 0-1 values drew no clouds. Puddles use `area2/tex/puddlenoise.png` and fade out by 60-160 m. Tree colour maps that the converter skipped are filled by `tools/fill_textures.py`.

City layer from `tools/distant_world.py --world <edid>` for the five hold capitals. The "marker" filter was hiding Warmaiden's forge and other crafting stations; the plugin keeps the real station meshes. Effect cards (`textures/effects/*`) map to a hidden material. `apply_world` had been throwing every second on a bad duplicate-check index, which also stopped lights; that index was fixed and lights returned (93 in Whiterun). `import_ready` tracks names, because `ready.txt` gets rewritten. `tick` is re-entered by imports and bails out while already inside a tick.

Whiterun interiors (27 cells, 10875 refs) and the other hold cities, then 569 dungeon cells in 13 files with a probe index so only one cell is loaded. Models with spaces in their names (108 models, about 10.6k refs) were split by `str.split` in the request files. Asset names now use underscores, and the editor waits for `area2/spaced_names_ok.txt`.

Official DLSS 4.5 plugin for UE 5.8 (not the leaked DLL) runs as DLAA at native viewport resolution when installed. Preset L for the upscaler and Preset E for Ray Reconstruction. Streaming pool, anisotropy 16, a little sharpen. Close-range detail grain on `M_SkyMaster` (`DetailTiling`, `DetailStrength`).

Night sky is an Is Sky dome (`M_NightSky`): atmosphere, sun and moon discs, stars, aurora in clear northern weathers. Wet walls at 35% in the rain. Distant trees out to 3 km. Other cities' models prefetch in batches of 40, and only when `area2/prefetch_on.txt` exists after a session imported almost 2000 assets and the editor reached about 53 GB private.

Slow motion: game clock at 74% of real time because Display Tweaks `MinimumFramerate=60` met a ~44 fps shared GPU. Profile sets 20.

### 2026-10-27, NPCs

NPCs jumped at 15 Hz and posing them dominated the frame. They now glide between stream samples on a clock slightly behind the stream, and limb updates are budgeted (nearest first, less often when far). Pose math is quaternion form of the same matrix math.

Poses were stored but not drawn: a poseable component only refreshes bones on its own tick, which does not run in the editor. `ApplyPose` sets them in one call. Texture names collided (`Jenassa.dds` in hair, eyes, and brows became one PNG). `tools/npc_tex_alias.py` writes unique names. Hair and eyes are two-sided cut-outs; skin uses a subsurface profile. Actors Skyrim is not drawing keep a frozen skeleton while the root moves; those play a recorded gait instead of sliding in the bind pose.

Creatures use the race skeleton and skin addons. A highland cow was the first one verified. Up to 6 of the 12 NPC slots are reserved for the nearest creatures. Weapons attach to the streamed `WEAPON` node while drawn. Guards can borrow a template face. Generated actors (`0xFF` form ids) and some light-plugin FaceGen lookups are still open. Facial animation is not streamed.

### 2026-10-29 to 2026-11-04

Full-resolution blended terrain (`land_terrain_live.py`) compiled and replaced the pale baked ground around Whiterun (vertex-colour output, PNG alpha, sRGB decode). Eight tiles around Whiterun; trimmed LOD not built. NPC materials gained per-kind profiles (cloth, leather, metal, skin, eyes, hair) in `remaster_materials.py` and `npc_material_types.py`. Anti-aliasing quality 0 smeared moving NPCs and was raised. A C++ NPC runtime for the packaged game was compiled into a copy of the terrain-fix build; the pak was not recooked, and it was not verified in a live scene (Skyrim was at the main menu, actor count 0).

A live test on 2026-11-04 found the camera packet stuck at the origin while the player was in the world, so the Unreal view and the NPC cull both sat at the wrong place. That is still open (`REVIEW.md`).

### 2026-12-01, robustness pass

Seqlock reads and writes, NULL mapping views, the gear snapshot, model-index bounds, the actor-value NULL check, the task-queue cap, and the path config. Details, including what was deliberately not changed, are in `REVIEW.md`.
