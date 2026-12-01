"""Which model paths are invisible editor markers.

The plugin (plugin/src/marker_filter.h) and the city/interior layers use the same rule.
True means "do not draw this". Crafting stations whose file name contains "marker"
are real meshes and return False:

  furniture/blacksmithforgemarkerwr.nif   Warmaiden's forge
  furniture/tanningrackmarker.nif          tanning rack
  furniture/smeltermarker.nif              smelter
  furniture/blacksmithingskyforgemarker.nif  Skyforge

Anything else with "marker" in the path that is not an editor/AI helper is kept too
(chopping block, weapon rack, and names this list does not know yet).
"""

# Substrings of a real visible mesh. Checked before the editor-marker rules so a forge
# is never dropped just because the file also says "marker".
KEEP_PARTS = (
    "forge",
    "tanningrack",
    "smelter",
    "grindstone",
    "workbench",
    "anvil",
    "enchant",
    "alchemy",
    "cookingpot",
    "cookingspit",
    "sharpening",
    "choppingblock",
    "weaponrack",
    "oven",
)

# Matched against the file name only. A folder named "sit" must not hide a mesh.
DROP_IN_FILE = (
    "xmarker",
    "idlemarker",
    "leanmarker",
    "sitmarker",
    "sleepmarker",
    "laymarker",
    "walkmarker",
    "mapmarker",
    "loadmarker",
    "portalmarker",
    "travelmarker",
    "northmarker",
    "cocmarker",
    "headingmarker",
    "doorload",
    "editormarker",
    "targetmarker",
    "spawnmarker",
    "patrolmarker",
    "contmarker",
)


def is_helper_marker(path):
    m = (path or "").lower().replace("\\", "/")
    if m.startswith("meshes/"):
        m = m[7:]
    if "marker" not in m:
        return False
    if any(part in m for part in KEEP_PARTS):
        return False
    if m.startswith("markers/") or "/markers/" in m:
        return True
    file_name = m.rsplit("/", 1)[-1]
    if file_name.startswith("marker"):
        return True
    if any(part in file_name for part in DROP_IN_FILE):
        return True
    return False
