# In-game test plan

Measure memory first. Aidan reports Whiterun alone at about 28 GB, which makes the session unplayable. Fill the Memory table as soon as `python play.py` prints `READY`, before the feature walk.

The feature walk is one ordered pass of about 15 minutes after that. It checks every feature described in `README.md`, using only commands, log strings, and paths that are in this repo. Anything the repo does not specify is marked TODO. Do not add that as a failure.

This session stays in Whiterun. Solitude, Windhelm, Markarth, Riften, and dungeons use the same city and interior log lines, and this pass does not travel there (see the TODOs).

Score each step with the Pass or Fail box. A known gap listed under "Known gaps" is a note, not a new failure. A high memory number is a filled-in row, not a fail of the feature steps. The pass bars for the cell-streaming work are TODOs in the Memory section.

## Setup / prereqs

Do these before the timed walk.

1. Run `python tools/healthcheck.py`.
   - Free commit should print `ok`. The script prints `<-- DANGER (<10)` or `low (<25)` when it is not.
   - `UnrealEditor.exe` must be `not running` or `running x1`. The script adds `<-- one editor only!` when two are running. `play.py` closes duplicates, and two editors have filled RAM before.
   - If `llama-server.exe` prints `running`, stop it before this session. The only script in the repo that kills it is `python tools/shot_session.py`, and that script also launches a photo session. TODO: there is no standalone "stop the local model only" command.
2. Confirm this empty file exists, or Skyrim will sit on the main menu: `D:\SteamLibrary\steamapps\common\Skyrim Special Edition\Data\SKSE\Plugins\SkyrimUnrealBridge.autoload`.
3. Confirm these files are absent. Each one turns a layer off:
   - `area2/no_autostart.txt` (the editor never starts `live_bridge`)
   - `area2/prefetch_on.txt` (city prefetch imported about 100 assets a minute and filled RAM)
   - `Data\SKSE\Plugins\SkyrimUnrealBridge.autodump` (continuous world dumps; a dump during load crashed Skyrim once)
4. If `area2/debug_flags.txt` exists, it must not contain `notick`, `nocity`, or `nodistant`. A missing file means those layers stay on. The file is not in this checkout.
5. Leave Skyrim's window at normal size for the whole session. Minimizing it has crashed Community Shaders.

Launch, in this order. `python play.py` does the order itself:

1. Background `tools/asset_service.py`, then `tools/tamriel_terrain.py --serve`.
2. Skyrim through SKSE, via `python start_bridge.py --no-overlay --skyrim-only`. The `.autoload` file loads the newest save. You do not click the main menu.
3. The Unreal editor on `unreal/SkyBridge/SkyBridge.uproject`, windowed at 1600x900, with `r.Streaming.PoolSize 3000`. This is the editor, not the README `-game` command.
4. When the actor stream shows someone in the world, and unless you passed `--keep-weather`, it writes `hour 8` and `weather SkyrimClearTU` into `D:\SteamLibrary\steamapps\common\Skyrim Special Edition\Data\SKSE\Plugins\SkyrimUnrealBridge.sky`. The plugin reads that file and deletes it.
5. `tools/npc_autobuild.py`.
6. `python start_bridge.py --remaster`, which puts the Unreal view over Skyrim and leaves Skyrim the keyboard focus. You play Skyrim and see Unreal.

Stop both with `python play.py --stop`.

`hour` writes Skyrim's game clock. It stays if you save. This pass sets morning, then 22:00, then morning again. `weather release` in the same `.sky` file gives weather control back to the game.

### Where the logs live

- Editor: `unreal/SkyBridge/Saved/Logs/SkyBridge.log` (and any newer `SkyBridge*.log` in that folder). Lines from this project are prefixed `[SkyBridgeLive]`, `[SkyBridgeLive] npc:`, `[SkyMaterials]`, `[LandTerrain]`, `[SkyBridgeTamriel]`, `[WeatherFX]`.
- Editor heartbeat, every 5 seconds: `[SkyBridgeLive] alive: <actors> actors, <queued> queued, <lights> lights`. `play.py` waits for `[SkyBridgeLive] alive: ` followed by a non-zero actor count.
- Boot failure: `[SkyBridgeLive] boot failed:`.
- SKSE log directory used by `tools/healthcheck.py` for `crash-*.log`: `%USERPROFILE%\OneDrive\Documents\My Games\Skyrim Special Edition\SKSE\`. Plugin lines from `plugin/src/main.cpp` are `SkyrimUnrealBridge: shared memory ready, packet size`, `SkyrimUnrealBridge: streaming started`, `SkyrimUnrealBridge: game hour set to`, `SkyrimUnrealBridge: weather override released`, `SkyrimUnrealBridge: dumped <n> references`, `SkyrimUnrealBridge: dumped <n> lights`, `SkyrimUnrealBridge: reference iteration faulted; dumping disabled for this session`, `SkyrimUnrealBridge: failed to create shared memory`. TODO: this repo never names the plugin log file inside that folder.
- Weather result, after a `weather` line: `D:\SteamLibrary\steamapps\common\Skyrim Special Edition\Data\SKSE\Plugins\SkyrimUnrealBridge.sky.out`. A hit starts with `forced weather `. A miss starts with `weather '` and contains `NOT FOUND`.

### How to run a probe, and how to take the screenshot

Host probes (normal Python, Skyrim can stay in front):

- `python area2/probe_state.py`
- `python area2/probe_player.py`
- `python area2/probe_stream_limbs.py 3`
- `python area2/test_spaced_names.py`
- `python area2/cap.py "Aela,Carlotta" 230 body`

Editor probes go through the exec hook. Do not write `area2/exec_request.py` yourself:

`python tools/ue_run.py area2/<script>.py [timeout_seconds]`

Stdout is printed, and the same text is written to `area2/exec_out.txt`. A dead editor prints `no answer (is live_bridge running?)`.

Screenshot for every in-game step: create an empty `area2/shot_request.txt`. The editor deletes it and writes `shot_ue.png` in the project root (1600x900). Then copy that png to a new name before the next shot, because the next request overwrites the same path. The editor log says `[SkyBridgeLive] screenshot requested` or `[SkyBridgeLive] screenshot failed:`.

`python tools/read_bridge.py` prints until you stop it with Ctrl+C. One or two lines is enough.

When `play.py` prints `READY`, stop and do the Memory section. Start the core checklist only after the table has four rows.

## Memory

Whiterun is the whole test. Aidan reports about 28 GB for the city alone. The editor log has already shown `UnrealEditor` private memory at 23.6-27.2 GB in the first minutes, and `HANDOFF_FOR_CHATGPT.md` says memory in use after 20 minutes must stay under 20 GB. This section records what this PC actually does. It does not set a pass mark on today's build.

Do the readings in order. Stand still about 15 seconds at each place so `memory_governor.py` can write `area2/memory_status.json` (it rewrites that file on a 10 second check). Leave the remaster view up. Take the Windows readings from another window. Clicking the Unreal window pauses Skyrim.

### What to read, and the command

- Task Manager, Details tab. Find `UnrealEditor.exe` (one row) and `SkyrimSE.exe`. Read the Memory column (working set). Add the Commit size column and read that too. The project treats commit as the number that fills the machine: `tools/healthcheck.py` prints free commit, and `memory_governor.private_gb` is the editor's private commit.
- GPU, whole adapter (Skyrim and Unreal share it). The same query `tools/healthcheck.py` runs:

  `nvidia-smi --query-gpu=utilization.gpu,memory.used,memory.total --format=csv,noheader`

- `python tools/healthcheck.py`. Keep the `MEMORY` line (free RAM and free commit) and the `PROC` lines for `UnrealEditor.exe` and `SkyrimSE.exe`. The `GPU` line is the nvidia-smi query above.
- Editor log `unreal/SkyBridge/Saved/Logs/SkyBridge.log`: `[SkyBridgeLive] memory: governor on`, then `[SkyBridgeLive] memory: level <n> (commit free <gb> GB, RAM free <gb> GB): texture pool <mb> MB, mip bias <n>`. Imports stop with `[SkyBridgeLive] memory: imports paused at <gb> GB private memory` once private commit reaches 18 GB, and resume under 14 GB. `area2/memory_status.json` holds `level`, `commit_free_gb`, `ram_free_gb`, `pool_mb`, `imports_paused`. `nomemgov` in `area2/debug_flags.txt` skips the governor after it first starts.
- Streaming pool from inside the editor, without the console: `python tools/ue_run.py area2/probe_tex.py`. It prints `r.Streaming.PoolSize`, `r.Streaming.LimitPoolSizeToVRAM`, `r.Streaming.MipBias`, and the other streaming cvars in that file.
- Full memory report: `python tools/ue_run.py area2/memrep.py`. That runs `memreport -full` and prints `actors` plus `loaded meshes` to the console and to `area2/exec_out.txt`. The script does not save the report body. Run it at READY and again at the market. Skip it at the gate and outside the city so the four stops stay short.
- On-screen stats: `stat memory`, `stat streaming`, and `memreport -full` typed into the Unreal console. TODO: this repo does not name the Unreal console key. `~` in `Photo_Shoot.bat` is the Skyrim console. The remaster view is click-through, so type these only after `python start_bridge.py --remaster-off`, then put the view back with `python start_bridge.py --remaster` before the feature walk. `stat memory` and `stat streaming` are overlays. `memreport -full` is the same command `area2/memrep.py` already sends.

### Where `memreport -full` writes

This repo does not name the folder and `DefaultEngine.ini` does not override it. Unreal's own command writes a text file under the project directory `unreal/SkyBridge/Saved/Profiling/MemReports/`. After the command, open the newest file there. `area2/memrep.py` only prints the actor and mesh counts. If that folder is missing, mark the file TODO and copy the editor log line from the same minute.

### The four stops

1. READY. As soon as `play.py` prints `READY`. You are wherever the newest save loaded. This is the baseline for Unreal process RAM and GPU VRAM.
2. Whiterun gate. The main gate, looking up the street.
3. Center. The market by the Gildergreen.
4. After leaving the city. Walk out the main gate, past the stables, onto the road, until the walls are behind you. Stand still 15 seconds. Today's governor unloads unused `/Game/Area2` and `/Game/Tamriel` packages only after they have been idle (`IDLE_S` is 300 seconds at pressure level 0, down to 20 seconds at level 3). A reading taken at once can still be high. Record it anyway.

At each stop: Task Manager, the nvidia-smi command, `python tools/healthcheck.py`. At READY and at the market, also `python tools/ue_run.py area2/memrep.py`. Copy `pool_mb` from `area2/memory_status.json` or from the `texture pool` log line.

### Table

Fill the cells in MB or GB as the tool printed them. Leave a cell blank if that tool failed, and write the error in Notes.

| Stop | UnrealEditor Memory | UnrealEditor Commit size | SkyrimSE Memory | GPU used / total | Free commit (healthcheck) | Texture pool MB | Notes |
|---|---|---|---|---|---|---|---|
| READY | | | | | | | |
| Whiterun gate | | | | | | | |
| Center (market) | | | | | | | |
| Outside the city | | | | | | | |

- [ ] Table filled
- [ ] Could not read a tool (say which)

Screenshot: empty `area2/shot_request.txt` at the gate, the market, and outside the gate. Copy `shot_ue.png` to `shot_mem_gate.png`, `shot_mem_center.png`, and `shot_mem_out.png`.

### Pass criteria for the cell-streaming work (TODO until that PR lands)

A separate change is adding cell streaming and unload, instancing, texture budgets, and quality presets. This repo does not have those pass numbers yet. When that PR is linked, score these. Until then, leave them unchecked and do not fail this session on them.

- [ ] TODO. After you leave Whiterun, Unreal's commit size and the `loaded meshes` line from `area2/memrep.py` drop compared with the market row, because cells behind you unload. The drop this PR requires is not stated in the repo yet.
- [ ] TODO. A quality preset changes the usage. Presets that exist today: `python tools/perf_profile.py fast`, `faster`, `fastest`, and `everyday` (everyday calls `python tools/max_quality.py --off`). The editor prints `profile applied: <name>` through `tools/ue_run.py`. `area2/quality.txt` may hold `low`, `medium`, `high`, `ultra`, `cinematic`, or `auto`, and a successful apply logs `[SkyBridgeLive] quality <tier>`. `apply_quality` runs once, from `live_bridge` startup. `atmosphere.py` says `python start_bridge.py --quality <tier>` writes the file, and `start_bridge.py` has no `--quality` argument. TODO: how to apply `quality.txt` on a running editor without a restart. Re-read the table after `python tools/perf_profile.py fastest` and after `fast`. The pool, the Task Manager commit, or the nvidia-smi used number should change. The size of that change is not specified yet.

`python tools/perf_profile.py fastest` is optional on this pass. It sets screen percentage 50 and shadow, GI, reflection, post process, effects, and foliage quality to 0. `t.MaxFPS 45` is in the shared base of `fast`, `faster`, and `fastest`. Run it only after the four rows are filled, then add a note on the table. `python tools/perf_profile.py everyday` puts the everyday settings back.

## Core checklist

### 0. Offline checks (before `play.py`, about 2 minutes)

- [ ] Pass
- [ ] Fail

- Launch: nothing. Skyrim and the editor stay closed.
- Where: not in game.
- Unreal: nothing on screen.
- Logs: none.
- Probes:
  - `python area2/test_spaced_names.py` prints `ok: spaced-name asset names, request gate and prefetch gate`.
  - `python tools/npc_material_coverage.py` prints `self-test: <n> cases, OK` and ends with `wrote area2/npc/material_coverage.json`.
  - `python area2/test_npc_math.py` is the pose-math check. It reads `area2/_pose_old.txt`, and that file is not in this checkout, so a missing-file error is TODO, not a pose failure. When the file is present the script prints `worst difference:` and `per bone: old`.
- Screenshot: none.

### 1. Launch, shared memory, time, weather, place (about 1 minute)

- [ ] Pass
- [ ] Fail

- Launch: `python play.py`. Wait until it prints `READY`.
- Where: wherever the newest save loaded. The rest of this walk needs Whiterun (the gate, the main street, the market, Warmaiden's, the Bannered Mare, Jorrvaskr, Dragonsreach, the bridge, the stables). TODO: this repo has no teleport command. `Photo_Shoot.bat` only documents the console `~` then `tfc` for a free camera. If the save is not in Whiterun, walk there.
- Unreal: the remaster view covers Skyrim. You are looking at Unreal's picture of the same place. Play.py's console should have said `Skyrim is in the world` and `the Unreal editor is live`.
- Logs: editor `[SkyBridgeLive] ready; waiting for the Skyrim stream`, then `[SkyBridgeLive] alive: <n> actors, <n> queued, <n> lights` with actors greater than 0. SKSE log directory: `SkyrimUnrealBridge: shared memory ready` and `SkyrimUnrealBridge: streaming started`. After the sky file: `SkyrimUnrealBridge: game hour set to`.
- Probes:
  - `python area2/probe_state.py` prints `v1 open`, `world_v1 open`, `actors_v1 open`, `gear_v1 open`, `inWorld True`, and a `ws` value. In Whiterun that worldspace name is what `live_bridge.py` matches: `Whiterun`.
  - `python tools/read_bridge.py` prints a rising `frame`, non-zero `player` and `cam`, an `fov`, `hour` near 8, `weather=SkyrimClearTU`, a `cell`, and `ws=Whiterun`.
  - `python tools/read_world.py` prints `refs` and `lights` above 0.
- Screenshot: empty `area2/shot_request.txt`, then copy `shot_ue.png` to `shot_01_spawn.png`.
- The green on-screen line `Skyrim: live frame <n> | <hour>h | <weather> | <cell>` is drawn by `SkyrimCameraActor` when the project runs with the README `-game` command. `play.py` does not pass `-game`. TODO: this repo does not show that actor ticking inside the editor session `play.py` starts. Use `read_bridge.py` for this pass.

### 2. Gate to the main street: camera, buildings, walls, ground, distant world (about 3 minutes)

- [ ] Pass
- [ ] Fail

- Launch: already running. Keep the remaster view.
- Where: stand at the Whiterun gate, then walk up the main street toward the market. Look at the Bannered Mare, Breezehome, Warmaiden's (the blacksmith), the bridge, the castle walls, and Dragonsreach. Turn back toward the gate and look at the mountains and a pine.
- Unreal, all in the same view:
  - The picture follows the walk. Turning and looking up and down match. The debug grid stays off (`bDrawDebugGrid` is false in `SkyBridgeGameMode.cpp`).
  - Those buildings sit on the ground, not in the sky. Walls, stone stairs, and the cobble road are present (large references).
  - Mountain peaks carry snow on upward faces. A pine's needles are coloured cards, not white cards.
  - The street is lit by a sun, with a blue sky and separate clouds. The street is not inside a white fog bank. The ground has no holes where grass, rock, road, or dirt blend, and moss sits in cracks rather than as a solid sheet.
  - At your feet the ground has a fine grain. TODO: no probe reads `DetailTiling` or `DetailStrength`.
- Logs: heartbeat `alive:` keeps printing while you walk. On entering the worldspace, `[SkyBridgeLive] city Whiterun: <n> references` and `[SkyBridgeLive] distant world: <n> refs, <n> models`. A distant model logs `[SkyBridgeLive] distant: <model> x<n>`. `[SkyBridgeLive] cell water: <n> strips` (or `cell water: <n> planes`). TODO: `[LandTerrain]` and `[SkyBridgeTamriel]` only appear when those add-ons are loaded. `area2/addons.txt` is not in this checkout, so this plan cannot say they are on.
- Probes:
  - While you walk the street, `python area2/probe_player.py`. Pass is `timescale` near 20 (the script says `normal 20`) and a player speed in the ranges it prints (walk about 80, run about 250-300). A timescale near 14 is the old slow-motion bug.
  - `python tools/ue_run.py area2/probe_ground.py` prints a hit under the camera, with an actor label, folder, and mesh. `no hit` on every sample is a fail (no ground).
  - `python tools/ue_run.py area2/probe_dup.py` prints the city, preview, and streamed counts. Pass is `city&preview ids 0` and `preview&streamed 0` (the old double-draw that flickered).
  - `python tools/ue_run.py area2/probe_light_props.py` prints the sun, fog, cloud, atmosphere, and skylight property names, plus `r.Lumen.HardwareRayTracing` and `r.Shadow.Virtual.Enable`.
- Screenshot: from the gate looking along the street (`shot_02_street.png`) and from the gate looking out at the mountains (`shot_02_mountains.png`).

### 3. Market and Warmaiden's: city layer and the forge (about 2 minutes)

- [ ] Pass
- [ ] Fail

- Launch: already running.
- Where: Whiterun market, then Warmaiden's forge, the smelter, and the tanning rack. The plugin keeps models whose names contain forge, tanningrack, smelter, grindstone, workbench, anvil, enchant, alchemy, cookingpot, or sharpening, and drops other `marker` models.
- Unreal: the forge, smelter, and tanning rack are solid meshes. Shop signs may be missing; README records that they do not convert, so a missing sign is a known gap. The same spot must not contain two copies of one wall or planter (that z-fights).
- Logs: the `city Whiterun:` line from step 2. No new line is required just for standing at the forge.
- Probes: `python tools/stream_coverage.py` (host). It prints each model status and `refs by status`. A forge model listed as missing is a fail for this step.
- Screenshot: `shot_03_forge.png`, framed on Warmaiden's forge.

### 4. People, clothes, and the cow (about 3 minutes)

- [ ] Pass
- [ ] Fail

- Launch: already running. `play.py` already started `tools/npc_autobuild.py`.
- Where: the market (Carlotta is one of the two names `area2/cap.py` already uses), Jorrvaskr (Aela is the other), and the stables (`COORDINATION.md` records the highland cow in the Whiterun pen). The repo does not give their coordinates. Walk a short straight line so limbs have something to stream. Face someone and stand close.
- Unreal: people stand and walk in a human pose, not the arms-out rest pose, and they glide instead of jumping. Hair, eyes, and clothes use that person's textures (eyes not solid black, clothes not another outfit's texture). The cow is a posed, textured creature, not a static mesh. Weapons are a known gap until you see one: README and the agent log both say drawn weapons were not confirmed on screen. A missing weapon is a note.
- Logs: `[SkyBridgeLive] npc: ready: <key> (<n> bones, <n> materials)` for each mesh imported this session. Fail lines, if they appear: `[SkyBridgeLive] npc: import failed`, `no skeleton`, `no rest pose`, `npc material setup failed`.
- Probes:
  - `python tools/read_actors.py` prints actors, bone counts, and names. Player is actor 0. Pass is a count above 0 and named people plus, near the pen, a non-human skeleton.
  - `python tools/read_gear.py` prints `gear <n>:` with armor paths for those actors.
  - `python area2/probe_stream_limbs.py 3` prints `seq values seen` above 1, and per NPC whether the limbs moved.
  - `python tools/ue_run.py area2/probe_npc.py` prints `npcs:` and a speed per person.
  - `python tools/ue_run.py area2/probe_render_pose.py` prints `apply_pose available: True` and an upper-arm angle per person. Identical angles on every person means the rest pose is what you are seeing.
  - `python tools/ue_run.py area2/probe_arms6.py` only if step `probe_npc.py` listed a label containing `Aela`. It looks up Aela and prints `render` and `set` bone positions. Those two triples must match. With no Aela it raises `StopIteration`.
  - `python area2/cap.py "Aela,Carlotta" 230 body` writes `area2/body_all.png` (close-up, no camera move). Needs those two spawned.
  - `python tools/ue_run.py area2/cap_walkers.py 60` writes `area2/walkers_<k>_<i>.png` and `area2/walkers_report.txt` for up to three people who are actually walking.
- Screenshot: `shot_04_npc.png` of a person from about two metres, and `shot_04_cow.png` of the pen. Keep `area2/body_all.png`.

### 5. Canals and the White River (about 2 minutes)

- [ ] Pass
- [ ] Fail

- Launch: already running.
- Where: Whiterun's canal and pool, then south from the market to the White River. README puts that water about 5500 units south of the market, cells 5,-4 and 6,-4, water height -4700.
- Unreal: canal and pool surfaces are water, not an empty stone channel and not a dark slab floating over the bank. The river fills the channel. Water moves. A flat sheet sticking out of the bank at a cell edge is the known LOD-terrain gap, so record it and continue.
- Logs: `[SkyBridgeLive] cell water: <n> strips` and `[SkyBridgeLive] water flow:`. `Invalid material [M_SkyWater] used on Nanite static mesh` means the canal fix did not apply.
- Probes: `python tools/ue_run.py area2/probe_water_nanite.py` prints `water components <n> still nanite 0`. `still nanite` above 0 is a fail.
- Screenshot: `shot_05_canal.png` and `shot_05_river.png`.

### 6. DLSS (no walking; about 1 minute)

- [ ] Pass
- [ ] Fail

- Launch: already running. No extra process.
- Where: stay where you are.
- Unreal: edges of a roof and a character should stay sharp after the first minute (textures stream in for about a minute after an editor start, and the picture stays soft until then).
- Logs: in `unreal/SkyBridge/Saved/Logs/SkyBridge.log`, README says to find `Creating NGX DLSS Feature SrcRect=2560x1440`, `DLAA(5)`, `DenoiseMode=DLSSRR`, and `NGXDLSSPreset=Preset L(12), NGXDLSSRRPreset=Preset E(5)`. The cvars this repo does set, in `unreal/SkyBridge/Config/DefaultEngine.ini` and `live_bridge.py`, are `r.NGX.DLSS.Enable=1`, `r.NGX.DLSS.DenoiserMode=1`, `r.NGX.DLSSRR.Preset=5`, `r.NGX.DLSS.Preset=12`. TODO: the NVIDIA plugin source is not in this repo, so this plan cannot prove those log sentences are still the exact text. If the search finds none of them, mark the step Fail and paste the nearest `DLSS` or `NGX` lines.
- Probes: none in `area2/`.
- Screenshot: `shot_06_sharp.png`, a roof edge filling the frame, taken after that first minute.

### 7. Night, torches, stars (about 2 minutes)

- [ ] Pass
- [ ] Fail

- Launch: already running. Write this file, then wait about 25 seconds (torches follow the clock on that delay):
  `D:\SteamLibrary\steamapps\common\Skyrim Special Edition\Data\SKSE\Plugins\SkyrimUnrealBridge.sky`
  with one line: `hour 22`. The plugin deletes the file.
- Where: the market or the main street, next to a brazier. Then look up.
- Unreal: braziers and torches are lit. The sky is a night sky (stars). Clouds and the sun disc are gone or below the horizon. The picture is dark, not a daytime exposure of a dark sky. Aurora stays off on this weather: the night-sky material enables it only when the weather editor id matches `*ClearSN*` or `*Aurora*`, and this session's weather is `SkyrimClearTU`. TODO: the repo gives no aurora weather editor id to write into the `.sky` file.
- Logs: SKSE `SkyrimUnrealBridge: game hour set to 22`. Heartbeat `lights` greater than 0. `[SkyBridgeLive] night sky:` is a failure string (the setup of the night dome threw).
- Probes:
  - `python tools/read_bridge.py` shows `hour` near 22.
  - `python tools/ue_run.py area2/probe_sky.py` prints `sky key` and `night` / `aurora` scalars. At this hour `night` should be up and `aurora` should be 0. TODO: the script prints the raw numbers and this repo does not state the pass threshold beyond the fade described in README (night fades in once the sun is about 8 degrees down).
- Screenshot: `shot_07_torch.png` including a brazier, and `shot_07_sky.png` of the sky. Do not run `area2/night_test.py` for this step. It forces the night scalars and intensity, and it expects `area2/night_mode.txt`, which is not in this checkout.

### 8. Rain, wet ground, puddles (about 2 minutes)

- [ ] Pass
- [ ] Fail

- Launch: already running. Write `SkyrimUnrealBridge.sky` with one line: `weather SkyrimOvercastRain`. That editor id is the rain example in `SkyrimCameraActor.cpp`. Give it a few seconds. Wetness builds over about a minute and dries over about four, so this step looks for streaks immediately and for the start of wet ground, not for a fully soaked street.
- Where: the main street, then a stone wall.
- Unreal: rain streaks around the camera, a darker exposure, wet stone, and puddles on flat ground. Walls look damp. The clouds stay broken shapes rather than one flat grey sheet. Rain is not blocked by roofs; README records that as unfinished, so rain under a roof is a known gap.
- Logs: `SkyrimUnrealBridge.sky.out` starts with `forced weather SkyrimOvercastRain`. `[SkyBridgeLive] cloud material:` or `[SkyBridgeLive] weather param` means that part of the sky setup threw.
- Probes:
  - `python tools/read_bridge.py` shows a weather editor id containing `Rain`.
  - `python tools/ue_run.py area2/probe_sky.py` includes rain in the printed sky key `(elev, fam, wet, snow, rain)`.
- Screenshot: `shot_08_rain.png` of the street.
- Put the weather back when you leave this step. Write `weather release` into the `.sky` file. SKSE logs `SkyrimUnrealBridge: weather override released`.
- TODO for snow: the only snow-like editor id named in the repo is `SkyrimStormSnow` (a comment in `SkyrimCameraActor.cpp`). `live_bridge.weather_family` checks `storm` before `snow`, and that id contains `storm`, so this plan will not tell you to write it and expect snowfall. No other snow editor id is given.

### 9. HUD, menu, and the activation prompt (about 1 minute)

- [ ] Pass
- [ ] Fail

- Launch: remaster view still up (`play.py` already ran `start_bridge.py --remaster`, which starts `remaster_watch.py`).
- Where: face a living person (Aela if she is in Jorrvaskr) so the crosshair sits on them. Then open the inventory, the map, and talk to them. The repo describes those screens as menus, the map, and dialogue. It does not name the keys.
- Unreal: in the world you see a compass, a crosshair, and the prompt under the crosshair in the form the watcher draws from packet v3 (`E Talk / <name>`). Health, magicka, and stamina bars show in combat, with a weapon drawn, or when a bar is not full. The inventory, the map, dialogue, and a loading screen show Skyrim's own frame instead of Unreal.
- Logs: none. `remaster_watch.py` does not log. TODO: there is no log line that proves the watcher is alive.
- Probes: `python area2/probe_state.py`. In the world, `inWorld True` and `menu False`. With the inventory open, `menu True`.
- Screenshot: `shot_09_prompt.png` with the crosshair on a person, and `shot_09_menu.png` of the inventory (Skyrim's menu visible).

### 10. Bannered Mare interior, and a door (about 2 minutes)

- [ ] Pass
- [ ] Fail

- Launch: already running.
- Where: walk through the Bannered Mare door. Dragonsreach, Jorrvaskr, and Breezehome are the same check if you are closer to one of those. Step back outside through the same door.
- Unreal, inside: the room's furniture is present, including crafting stations the stream drops. Terrain, the river, distant mountains, the sky dome, and clouds are hidden. Lamps light the room. The door mesh is in the doorway.
- Door: README says doors still do not open in Unreal, because the open motion is a node inside the nif and it is not streamed. Record whether the door swung. A door that stays closed is the known gap. A missing doorway is a fail.
- Logs: `[SkyBridgeLive] interior <editor id>: <n> references`. TODO: the editor id string lives in `area2/interiors_whiterun.json`, which is generated and not in this checkout. Pass is that line with a non-zero count after you are inside, plus `cell=` changing in `read_bridge.py`. Do not require a guessed editor id.
- Probes:
  - `python tools/ue_run.py area2/probe_sky.py` prints `interior` as the second field. Inside, that value is set.
  - Do not run `area2/test_interior.py` on this pass. It temporarily replaces `live.seen_ids`.
- Screenshot: `shot_10_inn.png` from just inside the door, showing the door and the room.

### 11. One-shot reference dump at the gate (after the 15 minutes, if the game is still up)

- [ ] Pass
- [ ] Fail
- [ ] Skipped, out of time

- Launch: already running. Be in the world for at least a minute, and stay still about 20 seconds. The plugin waits until the cell has been stable about 20 seconds. Dumping during load crashed Skyrim once.
- Where: the Whiterun gate.
- Unreal: no change expected.
- Logs: SKSE `SkyrimUnrealBridge: dumped <n> references` and `SkyrimUnrealBridge: dumped <n> lights`. A fault logs `SkyrimUnrealBridge: reference iteration faulted; dumping disabled for this session` and is a fail for the dump only.
- What to do: create an empty `D:\SteamLibrary\steamapps\common\Skyrim Special Edition\Data\SKSE\Plugins\SkyrimUnrealBridge.dump`. The plugin deletes it. Current code appends `SkyrimUnrealBridge_refs_all.tsv`, appends a position line to `SkyrimUnrealBridge_centers.txt`, and writes `SkyrimUnrealBridge_lights.tsv`, all under the SKSE log directory. README's `SkyrimUnrealBridge_refs.tsv` is not what `DumpRefs` writes now.
- Probes: none in `area2/`. Compare with `python tools/compare_refs.py "<tsv>" <placements.csv>`. The script's default centre, if you omit the extra numbers, is player x 20848, y -7352, radius 11000. README passes `area2/placements.csv`. The script docstring names `area/placements.csv`. TODO: neither csv is in this checkout, so skip the compare if the file you have is missing and keep the tsv.
- `python tools/auto_build.py` rebuilds from `refs_all.tsv`, kills `UnrealEditor.exe`, and reopens it with `-game -windowed -ResX=1280 -ResY=720` (the README manual command, not `play.py`). Leave it for another session.
- Screenshot: none.

### 12. Overlay, then put the remaster view back (after the 15 minutes)

- [ ] Pass
- [ ] Fail
- [ ] Skipped, out of time

- Launch, in order:
  1. `python start_bridge.py --remaster-off`
  2. `python start_bridge.py --overlay-only`
  3. When you have looked, `python start_bridge.py --remaster`
- Where: the main street, both windows showing the same stretch of road.
- Unreal: after step 2 the Unreal window is borderless, click-through, and partly transparent over Skyrim, and Skyrim keeps keyboard focus. Buildings and the street should sit on the same pixels as Skyrim. After step 3 you are back to the full Unreal picture.
- Logs: `start_bridge.py --remaster` prints `remaster view on: Unreal`.
- Probes: none.
- Screenshot: `shot_12_overlay.png` during the overlay (copy `shot_ue.png` aside). `python tools/capture_window.py` takes a covered window: `python tools/capture_window.py SkyrimSE.exe shot_12_skyrim.png` from the repo root. The docstring is `python capture_window.py <exe> <out.png>` and the file lives in `tools/`.

### Other README features this 15-minute walk does not visit

- Solitude, Windhelm, Markarth, Riften: the same check as step 3. The log is `[SkyBridgeLive] city <Name>: <n> references` for `Solitude`, `Windhelm`, `Markarth`, `Riften`. Models import when you enter that city. TODO: no 15-minute route reaches them.
- Dungeons: `[SkyBridgeLive] interior <editor id>:` once the streamed ids match `area2/dungeon_index.json`. TODO: the repo names no dungeon to walk to, and the index is generated data, not in this checkout.
- Continuous recording (`SkyrimUnrealBridge.autodump`) and `python tools/auto_build.py`: left off on purpose. The one-shot dump in step 11 is the dump feature.
- Dragons: no spawn is arranged. A dragon that happens to be nearby should pose, textured, within the creature cap (`CREATURE_SLOTS = 6` in `npc_live.py`). TODO: nothing in the repo puts a dragon near Whiterun for this pass.
- Building yaw was derived on paper (`skyrim yaw + 90 deg`) and README says it was not verified visually. If a wall faces the wrong way, note it on step 2. It is already an open item.
- These models are already recorded as converter failures, so a missing one is not a new fail: `genericbannerred01`, `hangingrabbit01`, `spelltomerestorationlowpoly`, `basicbook05`.

## Known gaps (record them, do not score them as new failures)

- Doors, gates, and drawbridges do not animate open in Unreal.
- Rain is not hidden under roofs.
- Shop signs do not convert.
- Drawn weapons, helmet hair hiding, and dragons have not been confirmed live.
- A handful of placements ignore pitch and roll (mostly rubble).
- One space-named model is still called out in the briefing: `clutter/chopping block/axe01.nif`. The spaced-name gate is step 0. Seeing that axe in the world is TODO: the repo does not name a place to stand.

## Troubleshooting

Run `python tools/healthcheck.py` first. Read the `MEMORY`, `PROC`, `STREAM`, and `EDITOR` lines.

- `STREAM v1 missing` or `read_bridge.py` exiting with `mapping not found`: Skyrim is not running, or the plugin did not load. SKSE log: `SkyrimUnrealBridge: failed to create shared memory`, or no `streaming started` line. A freshly built DLL can be blocked by Smart App Control (WinError 4551). The README test is `python -I -c "import ctypes,sys; ctypes.WinDLL(sys.argv[1])" <dll>`. Do not change that Windows setting. Rebuild and retry later.
- `inWorld False`, or `cam` and `player` stuck at `0,0,0` while `frame` stays 0: you are in a menu or the save has not loaded. The `.autoload` file must exist. `play.py` waits up to 10 minutes, then prints `timed out waiting`.
- Heartbeat missing: `area2/no_autostart.txt` stops the bridge, or the editor log shows `[SkyBridgeLive] boot failed:`. `notick` in `area2/debug_flags.txt` still logs the heartbeat, then returns, so the camera, the world, and `area2/shot_request.txt` do not run. A request file that sits there and never becomes `shot_ue.png` is that case.
- Skyrim frozen, `frame` not climbing in `read_bridge.py`: another window has focus. Click Skyrim. The Unreal window is supposed to sit over it and leave Skyrim the keyboard.
- Editor crash, next launch stuck on Restore Packages: move `unreal/SkyBridge/Saved/Autosaves/PackageRestoreData.json` aside (rename it). Also close `CrashReportClientEditor.exe`. Crash text in the editor log: `Assertion failed`, `Fatal error`, `Unhandled Exception`. Skyrim crash logs: `crash-*.log` in the SKSE log directory above.
- Editor private memory climbing, PC stuttering: one `UnrealEditor.exe` only. `python play.py --stop`, then start again. Do not turn on path tracing. Do not create `area2/prefetch_on.txt` for this pass.
- Picture is solid white: README says `r.DefaultFeature.AutoExposure.ExtendDefaultLuminanceRange=True` is missing from the engine config.
- `sky.out` says `NOT FOUND`: the editor id was wrong. The plugin writes the names it did find into that same file. `weather release` clears an override that did apply.
- `shot_ue.png` never appears: editor log `[SkyBridgeLive] screenshot failed:`, or `ue_run` printed `no answer`.
- `probe_arms6.py` errors: Aela is not spawned. Use the `npcs:` line from `probe_npc.py`.
- Dump writes nothing: the cell was not stable, or the fault line above disabled dumping for the session.
- NPC `BoneContainer.cpp` / skeleton-less mesh crash: briefing records a guard in `npc_live.py` (2026-10-29). If it still crashes, keep the editor log line and stop the session. Do not start a second editor to retry.

Restore the clock when you are done if you do not want 22:00 saved. Write `hour 8` into `SkyrimUnrealBridge.sky`.

## Per-PR test sections

`### PR <number> <title> — do: <one in-game action>. pass: <what you should see>. proof: <log line or area2 command>.`

Each stub below is inferred from the code that is already in the repo. The PR link is not. Replace `PR link pending` with the number when that pull opens, and replace each TODO with the pass bar that pull names.

### Replay harness + CI

PR link pending.

The repo has no replay harness and no GitHub workflow. TODO: the command to play a recording back, the CI job name, and what a green run prints. When the PR names them, run that command with Skyrim closed and confirm the job on the PR is green.

### Converter gaps / marker filter

PR link pending.

Do this at Warmaiden's during step 3. The plugin's `IsHelperMarker` keeps a model whose path contains `marker` only when it also contains forge, tanningrack, smelter, grindstone, workbench, anvil, enchant, alchemy, cookingpot, or sharpening. Pass on today's build: the forge, the smelter, and the tanning rack are meshes, and an idle or sit marker is not a mesh in the street. `python tools/stream_coverage.py` lists models the stream has that Unreal does not. Known converter misses, already not new failures: `genericbannerred01`, `hangingrabbit01`, `spelltomerestorationlowpoly`, `basicbook05`. TODO: the extra models that pull will start converting, and the exact `area2/failed.txt` lines that must disappear.

### Doors + NPC physics

PR link pending.

Door: step 10, the Bannered Mare door. Today the door mesh stays shut, because the open motion is inside the nif and is not streamed. Pass for that pull: the Unreal door swings with the door in Skyrim. TODO: the log line or bone name that pull will add.

NPC physics: the market, close on a walking person. `plugin/src/main.cpp` skips a bone when its name starts with `CME `, `MOV `, `HDT `, or `Weapon` (also `Default `, `Ankle `, `Reverse `, `Extra`, `Back `, `Quiver`, `Shield`). `npc_live.py` imports the FBX with `create_physics_asset` false. Hair and cloth do not simulate. TODO: what that pull turns on (cloth, hair, a collision channel) and which `area2` probe prints it. Until then, record whether a cloak or hair moves on its own in `shot_04_npc.png`.

### Code review + README restructure

PR link pending.

No in-game picture to score. After that pull, read the README against this file. The launch that works is `python play.py` (editor, 1600x900, then `--remaster`). The README still also documents `UnrealEditor.exe ... -game -windowed -ResX=1280 -ResY=720`. TODO: which of those the restructure keeps as the one people should run. Pass is that a person can start the bridge from the README without this test plan.

### Memory / cell streaming

PR link pending.

Use the Memory section. The four rows are the data. TODO pass bars, not scored on this session: Unreal commit and `loaded meshes` drop after you leave the city, and a quality preset changes the pool or the process size. Presets already in the repo are `python tools/perf_profile.py fast|faster|fastest|everyday` and the words in `area2/quality.txt`. Instancing already exists for distant models (`[SkyBridgeLive] distant: <model> x<n>`) and for cell water. TODO: which meshes that pull moves onto instances, and the actor-count drop to look for in `area2/memrep.py`.

### Menu bypass

PR link pending.

`python play.py` already loads the newest save when `SkyrimUnrealBridge.autoload` exists, so this session never clicks the main menu. Pass on today's build: `python area2/probe_state.py` prints `inWorld True` and `mainmenu False` without a menu click. TODO: what the new bypass changes (a path that works with the autoload file removed, a different menu, a key). If that pull deletes the need for the autoload file, repeat one launch with the file renamed aside and put it back after the check.

### Landscape textures

PR link pending.

The main street, looking down at the road, during step 2. `land_terrain_live.py` builds `/Game/LandTerrain/M_LandTerrain` and logs `[LandTerrain] spawned <n> tiles` and `[LandTerrain] built M_LandTerrain`. It runs only when `area2/addons.txt` contains its module name (`live_bridge` logs `[SkyBridgeLive] addon on: <name>`). That addons file is not in this checkout. The agent log says the blended tiles worked for 8 tiles around Whiterun after a grey checkerboard and a pale-sand look. Pass when that pull is in: the street shows blended road and dirt, not a grey checker and not a flat pale sand, and the `[LandTerrain]` line is in the editor log. TODO: the addon module name to put in `addons.txt`, and how many tiles count as enough.
