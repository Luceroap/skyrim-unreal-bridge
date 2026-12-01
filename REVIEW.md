# Review: Skyrim SE to Unreal 5.8 live bridge

Reviewed the SKSE plugin (`plugin/src/main.cpp`), the shared-memory layout (`shared/BridgeShared.h`), the editor tick (`unreal/SkyBridge/live_bridge.py`, `npc_live.py`, `weather_fx.py`), the packaged runtime (`SkyrimCameraActor.cpp`, `SkyNpcRuntime.cpp`), and the launchers. This pass fixed the bugs that are clearly wrong in the source. It did not start Skyrim or the editor, and it did not compile the plugin or the Unreal module (no game SDK and no engine in this environment). Rebuild both before trusting the new binary behavior.

Paths for the live tools now come from `bridge_config.json` (see `bridge_config.py`). Empty `root` means the repo directory. Environment variables `SKYBRIDGE_ROOT`, `SKYBRIDGE_SKYRIM`, `SKYBRIDGE_UE`, `SKYBRIDGE_UE_EDITOR`, `SKYBRIDGE_PYTHON`, `SKYBRIDGE_BACKUPS`, and `SKYBRIDGE_DOCUMENTS` override the file.

## Critical

### 1. Camera packet was copied with no seqlock
`live_bridge.tick_body` unpacked `Local\SkyrimUnrealBridge_v1` with one `ctypes.string_at` on every editor frame. The plugin writes that block by bumping `seq`, filling the struct, then bumping `seq` again. A reader in the middle gets a camera position from one frame and a rotation from the next. `make_rot_from_xz` on a mixed basis is how the view jumps.

`weather_fx._packet` did the same read.

**Fixed.** `bridge_shm.read_view` copies only when the seq it saw before the copy is even and still equal after. `Live.read_packet` uses it. `weather_fx` calls `read_packet`. A torn or missing snapshot keeps the previous camera for that frame.

### 2. The writer's seq increments were not a barrier
Every publish did `seq++` on a plain `uint32`. The readers treat an even seq as "stable". MSVC is allowed to move the payload stores outside that pair, which makes the retry in (1) succeed on a mixed snapshot. The C++ runtime already loaded `seq` through `volatile`; the writer did not publish through one.

**Fixed.** `SeqBegin` / `SeqEnd` in `plugin/src/main.cpp` store `seq` through a volatile pointer and place a sequentially consistent fence on each side of the payload. Used for the camera packet, the world block, the actor block, and the gear block.

### 3. The packaged camera kept a torn packet
`ASkyrimCameraActor::Tick` memcpy'd the packet and broke out of the retry only on a match, then always used `P`. If all four tries saw an odd seq, `P` was never written (it was not value-initialized) and the tick still read `P.magic`. `ReadWorld` also `return false` on the first torn header (`H.seq != S0`), so one in-progress publish dropped the whole update instead of retrying.

**Fixed.** The tick keeps the packet only when a try is stable, and the packet is value-initialized. `ReadWorld` retries when the seq or the counts disagree, and gives up only when a stable header has the wrong magic. Both sides take an acquire fence around the copy.

### 4. A failed `MapViewOfFile` was treated as a mapped view
`npc_live.stream_seq` stored the `MapViewOfFile` result and immediately called `string_at` on it. A NULL view is `0`, which is not `None`, so the next frame did not try again and read address 8. `read_gear` had the same shape. `start_bridge.stream_frame` unpacked 16 bytes without a NULL check. `remaster_watch.Packet.read` stored a NULL view and could do it on a timer.

`OpenFileMappingW` was also called without `argtypes`. On Windows that can pass a narrow string into the wide API, so the name `Local\SkyrimUnrealBridge_v1` does not match.

**Fixed.** `bridge_shm.map_view` sets `LPCWSTR` argument types, returns `None` when the view fails, and closes the handle on that failure. Callers store the pointer only when it is non-NULL. `stream_frame` unmaps and closes after a one-shot read.

The success path deliberately does **not** close the handle. The handle keeps the mapping name alive, so a restarted Skyrim reopens the same section and the editor's existing view stays valid. Closing it when the game exits orphans the view.

### 5. Gear was read while the plugin was writing it
`npc_live.read_gear` took `nActors` and then copied that many records with no seq check. `USkyNpcRuntime::Update` walked `ActorGear` straight out of the live mapping. A torn `nActors` is clamped to 96, so this is not a buffer overrun, but a torn weapon path attaches the wrong mesh for a frame and a missing NUL is only safe because the C++ side forces one.

**Fixed.** Both sides copy one seqlock snapshot (`read_view` of the whole gear block in Python, `ReadGearLocked` in C++). A failed snapshot keeps the previous gear dict.

### 6. A bad model index aborted the world apply
`apply_world` indexed `models[mi]` for every ref. One out-of-range index raised, the tick handler logged it, and lights plus preview cleanup for that update never ran. The same class of bug had already stopped streamed lights once (see the old README notes).

**Fixed.** `nRefs`, `nModels`, and `nLights` are clamped to the header maximums. A ref whose model index is past the table is skipped. The ref stays in `seen`, so a single bad index does not destroy the actor that is already spawned.

### 7. `Stat` did not check the actor-value owner
`Stat` called `player->AsActorValueOwner()` and used the pointer. The player is checked non-NULL before this, but the cast is not guaranteed. A NULL there is a game crash on the main thread, inside the camera publish, which also leaves `seq` odd so every reader spins.

**Fixed.** NULL player or NULL owner writes zeros and returns.

### 8. The pump queued a task every 8 ms even when the game thread was not draining them
`PumpThread` calls `AddTask` for `Sample` on every wake, `ScanActors` at ~30 Hz, and the world and gear scans at ~1 Hz. SKSE runs those on the game thread. During a load the queue grows without a cap. When the game resumes it runs the backlog back to back (hundreds of world scans and actor snapshots).

**Fixed.** One queued flag per stream (`g_qSample`, `g_qActors`, `g_qGear`, `g_qWorld`, `g_qDump`). A new task is posted only when the previous one has finished. The cost is a skipped sample while a load is in progress, which is what we want.

If `Sample` ever throws a C++ exception, `g_qSample` stays true and camera updates stop until Skyrim restarts. `Sample` does not throw today.

## High

### 9. Actor name table was not clamped
`read_actors` built `range(hdr[5])` names from the header. A stable-but-corrupt `nBoneNames` allocates a huge list on the editor thread. The writer caps the table at 512, and the seqlock makes a torn header fail the retry, but the reader should not trust the count.

**Fixed.** Magic must be `ACTR`, actor count is capped at 96, bone-name count is capped at 512.

### 10. Degenerate bone matrices divided by zero
`MatToQuat` divides by `s`. A bad `NiMatrix3` makes `s` zero or NaN and writes inf into the pose stream.

**Fixed.** That bone becomes the identity quaternion. The rest of the skeleton is unchanged.

### 11. Armor alternate-texture count was unbounded
Both gear loops walked `numAlternateTextures` as long as the pointer was non-NULL. The walk sits inside an SEH guard, so an access violation is caught, but a huge count hitches the game thread first.

**Fixed.** The loop stops at 16 entries.

### 12. Shared-memory handles leaked when the view failed
`OpenGearMapping`, `OpenActorsMapping`, `OpenWorldMapping`, and `OpenMapping` returned false without `CloseHandle` if `MapViewOfFile` failed. The success path must keep the handle (same reason as item 4).

**Fixed.** Failure closes the handle and stores it in `g_*Handle` only after the view exists.

### 13. Autoload thread read the packet off the game thread
`AutoLoadRetryThread` read `g_packet->frame` while `Sample` writes the packet. An aligned `uint32` does not tear on x86, but it is still a data race.

**Fixed.** The read goes through a `volatile` packet pointer.

### 14. Debug-file polls and mapping opens ran every editor frame
`tick_body` called `os.path.exists` on `shot_request.txt` and `exec_request.py` every slate tick. While Skyrim was not running, `OpenFileMappingW` ran every frame too.

**Fixed.** The debug files are checked at 4 Hz. Mapping open is retried at 2 Hz until it succeeds. `start()` returns immediately if a tick is already registered, so a second import does not call `new_blank_map` again or stack another callback. The first start still opens a blank map; that part is unchanged (see below).

### 15. Rest-pose files in the packaged runtime were hardcoded to one user
`LoadRest` looked in `ProjectDir/area2/...` (that path does not exist; the project lives in `unreal/SkyBridge`) and then `C:/Users/Aidan/SkyrimUnrealBridge`.

**Fixed.** Candidates are the project dir, `SKYBRIDGE_ROOT`, a non-empty `root` in `bridge_config.json`, and `ProjectDir/../../`.

### 16. Live scripts hardcoded `C:\Users\Aidan\SkyrimUnrealBridge`
The editor tick, NPC tick, startup script, atmosphere, grass, terrain, memory governor, materials, asset import, water flow, offline import, `play.py`, `start_bridge.py`, `demo.py`, `remaster_watch.py`, and `tools/asset_service.py` each embedded the profile path (and, for the launchers, the game and engine paths).

**Fixed for those files.** They import `bridge_config` / `sb_paths`. Aidan's game, engine, backups, and documents paths are the values in `bridge_config.json`, not copies in each script.

## Left for Aidan

These are real, and they were not changed because a safe one-line fix would either change behavior that is still intentional or needs a live editor to prove.

### Editor crashes that the re-entry guard does not remove
`tick` sets `_in_tick` so a slate tick pumped by an import returns instead of touching a half-built mesh. That guard is already in place and was left as-is. The import itself still runs on the slate thread (`import_ready`, one FBX per second, and `exec()` of `area2/exec_request.py`). Past crashes (`EnsureMeshRenderable`, `LODResource.bBuffersInlined`, `python311.dll` access violation during a bone probe) came from that. Moving imports and the exec hook off the slate tick is the remaining fix. Do not remove the guard.

`start()` still calls `new_blank_map(False)` the first time. That is how the live session gets a clean level. It will discard unsaved editor work if the bridge module loads into a level you meant to keep.

`offline_preview.py` registering a slate callback and crashing at frame 4 is unchanged. The briefing's workaround stands: use `python play.py` and `tools/showcase_shot.py`.

### Plugin limits
`SKSEPluginLoad` still returns true when the mapping cannot be created, so the game runs and simply never streams. Failing the load is a worse default.

`grid->length` is read before the per-cell SEH guard. A dangling `gridCells` pointer still crashes. The reference walk inside each cell is guarded, which is the crash that was fixed on 2026-10-27.

World-header `pad` (status bits) is updated with `|=` outside the seqlock. On x86 an aligned 32-bit write does not tear, but a reader can observe a mix of status bits. Do not put gameplay data in `pad`.

The plugin change is source only. Rebuild with the cmake line in the README and let `start_bridge.py` install the DLL the next time Skyrim is started from there. It will not copy over a running game. Smart App Control may block the new unsigned DLL; the existing test-load in `install_plugin` is the right check. Do not change that Windows setting.

### Performance still on the table
A consistent actor snapshot is about 1 MB and is copied when the seq changes (~30 Hz). The world snapshot is about 1.6 MB once a second. That copy is the correct seqlock. The next win is a generation counter or a dirty set so Python does not walk every bone of every actor it is not posing. Limb posing is already budgeted (`POSE_BUDGET` in `npc_live.py`).

`update_sky`, the viewport camera set, and `npc_live._smooth` run every frame on purpose.

Editor commit still grows across a long session. Prefetch stays opt-in (`area2/prefetch_on.txt`). Do not turn on path tracing on the full scene. Keep a single `UnrealEditor.exe`.

### Gameplay gaps (not this pass)
- Doors, gates, and drawbridges open by a node inside the nif. The stream has the ref transform, not the open state.
- On 2026-11-04 the camera packet stayed at `(0,0,0)` with identity rotation while `uiFlags` said the player was in the world. That needs a live session. This pass does not guess at it.
- Helmet hair hiding, weapons, and dragons were never fully verified live. The skeleton-less mesh guard in `npc_live.mesh_for` and in `SkyNpcRuntime` is what stops the `BoneContainer.cpp:165` editor crash. Leave it.
- Rain is not occluded by roofs.
- TSR ghosts posed NPCs because `PoseableMeshComponent` has no skinned velocity. The C++ runtime's `USkyNpcMeshComponent` is the intended fix and was not recooked here.
- One-shot scripts still embed `C:\Users\Aidan\...`: `import_area.py`, `import_whiterun.py`, `apply_textures.py`, `fix_slots.py`, `upgrade_materials.py`, `audit_slots.py`, `tools/skyrim_lightweight.py`, `tools/npc_*.py`, the `*.bat` launchers, and most of `area2/*.py`. Point new work at `bridge_config` instead of copying the profile path again.

### What this environment could not verify
`python -m py_compile` passed for the edited Python, and `bridge_shm.py` checks the seqlock helper (stable copy, odd seq rejected, seq change during the copy rejected). The plugin and the Unreal module were not compiled. After you rebuild, confirm with `python tools/read_bridge.py` and `python tools/read_actors.py` that seq stays even between updates, and with one editor session that NPCs still pose and the view does not jump.
