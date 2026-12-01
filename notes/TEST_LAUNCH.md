# Headless test launch

Opt-in. Skyrim still boots straight into the newest save when only
`SkyrimUnrealBridge.autoload` exists. The extra path runs only when
`Data\SKSE\Plugins\SkyrimUnrealBridge.testlaunch` is present (or you pass
`--test-launch`). Delete that file, or run `--test-launch-off`, and the next
start is the normal one.

No keyboard or mouse. The plugin dismisses the Creations / message-box menus
through the game's own UI message queue (the Accept control), then calls
`BGSSaveLoadManager::Load`. It does not send keypresses: Skyrim pauses when
its window loses focus, so a fake key would be the unreliable path.

## What Aidan runs

Close Skyrim first. Rebuild the plugin (the new code is not in the installed DLL until this copy):

    cmake -S . -B build -G "Visual Studio 17 2022" -A x64 -DCMAKE_TOOLCHAIN_FILE=C:/vcpkg/scripts/buildsystems/vcpkg.cmake -DVCPKG_TARGET_TRIPLET=x64-windows-static-md
    cmake --build build --config Release

Then, from the repo:

    python start_bridge.py --test-launch --skyrim-only

That writes the flag file, blanks `sIntroSequence` in `Skyrim.ini` (backup under
`C:\Users\Aidan\SkyrimBackups\`), starts SKSE, and blocks until the packet says
ready or the plugin reports failure. A second terminal can run the same wait:

    python tools/wait_ready.py --timeout 180

Success: the SKSE log (`Documents\My Games\Skyrim Special Edition\SKSE\SkyrimUnrealBridge.log`)
shows `test launch armed`, then `ready in <cell>`, and `wait_ready.py` prints
`ready ...` and exits 0. `python tools/read_bridge.py` keeps working; the new
fields are appended after the version 3 crosshair.

Named save, then an interior (console `coc` editor id):

    python start_bridge.py --test-launch --skyrim-only --test-save Quicksave --test-cell WhiterunBanneredMare

`--test-save` is a filename, a stem, or a substring. Empty means newest.
The same name can live in `.autoload` (`save=Quicksave`, or a bare line). An
empty `.autoload` still means newest, which is what it meant before.

Flag file (`Data\SKSE\Plugins\SkyrimUnrealBridge.testlaunch`), all optional:

    enabled=1
    save=
    cell=
    stable=8
    skip_intro=1
    dismiss_popups=1
    timeout=180

`stable` is how many one-second checks the player 3D and parent cell must stay
loaded (no loading menu, and the requested cell if `cell=` is set) before ready.

## How to turn it off

    python start_bridge.py --test-launch-off

Do that while Skyrim is closed. It deletes the flag file and puts
`sIntroSequence` back from `test_launch_intro_original.json`. Deleting only the
flag file also disables the mode on the next start, but leaves the intro
skipped until `--test-launch-off`. `.autoload` is left in place, so normal
`python play.py` still loads a save.

## Checks that already ran (no game on this machine)

    python tools/test_launch_selftest.py
    g++ -std=c++20 -Wall -Wextra -Werror -Iplugin/src plugin/src/launch_selftest.cpp -o /tmp/launch_selftest && /tmp/launch_selftest

The plugin `.cpp` itself was not built here: CommonLibSSE-NG and the Windows SDK are not on this machine.

## Risks (Skyrim 1.6.1170)

Address-library ids the new code calls, AE id in parentheses:

| Call | SE / AE id | When |
|---|---|---|
| `LoadMostRecentSaveGame` | 34856 / 35766 | already used by `.autoload` |
| `BGSSaveLoadManager::Load` | 34819 / 35728 | a named save only. `Load(name, false)` skips the missing-content box |
| `UIMessageQueue::AddMessage` | 13530 / 13631 | hide Creations / mod-manager menus |
| `BSUIMessageData::SendUIStringMessage` (factory 22843 / 52875, UserEvents 516458 / 402638) | | Accept on `MessageBoxMenu` |
| `PlayerCharacter::CenterOnCell` | 39365 / 40437 | only if `cell=` is set |

Do not call `MessageBoxMenu::Create` with a `BSTArray` of buttons. That AE id is 52270, and it is missing from the 1.6.1130 and 1.6.1170 address libraries: CommonLib aborts the process with `Failed to find the id within the address library: 52270`. `SelectOption` uses the nearby id 52284, which may have moved in the same rebuild, so this mode does not call it either.

`CenterOnCell` (40437) is only reached when `cell=` is set. If that id is missing, the failure looks the same (the process aborts on the first coc). Run once with no `--test-cell` before trying a cell.

`sIntroSequence` is a static game string. The plugin writes a zero into the first byte. It does not call `Setting::SetString`, which would `free()` that pointer. If the byte is not writable, the ini edit from `--test-launch` is what skips the movie. `--test-launch` refuses to start when Skyrim is already running, because the plugin reads the flag at load.

Accept clicks button 0 of every message box that opens before the launch is ready (the Creations / 10th Anniversary popup). `dismiss_popups=0` leaves them alone, and then a box will block the load until `timeout`. After ready, the sink stops, so later dialogue boxes are left for the player.

A second `Load` while a load is in progress hangs the game. The old `.autoload` retry thread returns immediately while this mode is on, and a retry happens only after 20 seconds still on the main menu, at most four times.

Packet version went from 3 to 4 by appending `launchState`, `launchFlags`, and `launchDetail[64]` (offsets 500, 504, 508, size 572). Readers that unpack a fixed prefix (`live_bridge.py` version 2, `remaster_watch.py` version 3, `tools/read_bridge.py`) do not see the tail. A reader that rejects `version != 3` would ignore the stream; the ones in this repo use `>=`.

## TODO (not done in this change)

- Nobody ran it inside Skyrim 1.6.1170. The first real test is Aidan's, using the steps above.
- The plugin `.cpp` was not MSVC-built against `deps/CommonLibSSE-NG`.
- `live_bridge.py` was not taught the version 4 tail. It does not need it to keep streaming.
- If the Creations menu ignores both Accept and Hide, the launch sits in `menus` until `timeout`. The SKSE log line is `dismissing menus`. There is no keypress fallback.
