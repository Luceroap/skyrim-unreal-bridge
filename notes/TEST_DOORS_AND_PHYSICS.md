# Test door hinges and cloth/hair bones (for Aidan)

Nothing here was run inside Skyrim or Unreal. The plugin is off until you create a flag file, same as `.autodump`.
Offline check first, from the repo root:

```
python tools/test_door_physics.py
```

That must print `all checks passed`. It checks the shared-memory sizes against `shared/BridgeShared.h` and the door/bone math.

## Build and install the plugin

The new DLL is larger (the world and actor mappings grew). Old Unreal still reads the front of each mapping.

```
cmake --build build --config Release
python -I -c "import ctypes,sys; ctypes.WinDLL(sys.argv[1])" build\Release\SkyrimUnrealBridge.dll
```

If Smart App Control blocks it (WinError 4551), rebuild once more and test-load again. Do not change that setting.
`start_bridge.py` / `play.py` copies the DLL the next time it starts Skyrim. Do not copy it while Skyrim is running.
Quit with `python play.py --stop` first. One editor only.

The log line on load is `shared memory ready, packet size ...`. After you are in the world, the SKSE log
(`Documents\My Games\Skyrim Special Edition\SKSE\SkyrimUnrealBridge.log`) stays quiet until a flag file exists.
When a flag is picked up (about a second) it logs `door hinge streaming on` or `cloth/hair bone streaming on`.
If a door probe faults eight times it logs `disabling hinge streaming for this session` and stops, instead of crashing.

## Doors

1. Create an empty file `Data\SKSE\Plugins\SkyrimUnrealBridge.doors` (the game directory, next to `.autoload`).
2. Load a save in Whiterun, near a door that is shut. `python tools/read_world.py` should show `door tail` with
   `nAnims` greater than 0, and a few lines `door index ... state 3` (3 = closed). State 0 means "no open state".
3. Start the editor the usual way (`python play.py`). In the editor log, there should be no repeating `doors:` errors.
4. Open a single door (Breezehome, Bannered Mare, a house). In Unreal the same mesh should swing on its hinge over
   about a second, and shut again when you close it. `read_world.py` state goes 3 (closed) -> 2 (opening) -> 1 (open)
   -> 4 (closing) -> 3.
5. A portcullis or drawbridge should slide or swing, not stay put. A city gate that is two references (two doors)
   should open as two pieces.
6. Walk through with the door open: you should not see the Unreal mesh left shut in the doorway, and you should not
   see it orbit around the middle of the building (that means the hinge point is wrong).
7. Delete the flag file. Within a second the doors in Unreal return to the shut mesh and `nAnims` goes back to 0.
   Putting `nodoors` in `area2/debug_flags.txt` does the same on the Unreal side only.

Known limit: one nif that contains two swinging panels (both leaves in one mesh) follows a single hinge. If a door
picks the frame instead of the panel, note the nif name in `notes/AGENT_LOG.md`.

## Cloth and hair

1. Create an empty file `Data\SKSE\Plugins\SkyrimUnrealBridge.physicsbones`.
2. Stand next to an NPC whose hair or cloak is simulated in Skyrim (HDT-SMP / FSMP). `python tools/read_actors.py`
   should print `cloth/hair tail` and a non-zero extra-bone count for that actor. Body bone counts stay as they were
   (the extra bones are not taking the 320 slots).
3. The Unreal mesh only moves those bones if the FBX actually has them. Rebuild that NPC
   (`python tools/npc_batch.py` or the usual npc build) so `npc_blender.py` keeps HDT/SMP/hair/skirt/cape bones, then
   let the editor reimport. Until that rebuild, the stream is live but the old mesh has nothing to skin to those names.
4. In the editor, at conversation distance, hair and a cloak should sway when they sway in Skyrim. Past about 10 m
   those bones are skipped on purpose (same as fingers).
5. `nophys` in `area2/debug_flags.txt` stops applying the extra bones. Delete the flag file and the tail count goes to 0.
   CME / MOV / Weapon nodes stay unstreamed; they are helpers, and the visible breast/body bones were already in the body pose.

If the SKSE log says the probe disabled itself, delete the flag, restart Skyrim, and try again. Do not leave the flag
in place on a build that faults.
