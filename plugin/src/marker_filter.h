#pragma once
// Invisible editor / AI markers vs real furniture whose path happens to contain "marker".
// Keep this in sync with tools/marker_filter.py (same keep list, same drop list, same order).
#include <string>

inline bool SkyBridgeIsHelperMarker(const std::string& path)
{
	std::string m = path;
	for (char& c : m) {
		if (c == '\\') {
			c = '/';
		} else if (c >= 'A' && c <= 'Z') {
			c = static_cast<char>(c - 'A' + 'a');
		}
	}
	if (m.compare(0, 7, "meshes/") == 0) {
		m = m.substr(7);
	}
	if (m.find("marker") == std::string::npos) {
		return false;
	}
	// Real meshes. "forge" covers blacksmithforgemarkerwr and the Skyforge (blacksmithingskyforgemarker).
	static const char* const kKeep[] = {
		"forge", "tanningrack", "smelter", "grindstone", "workbench", "anvil", "enchant", "alchemy",
		"cookingpot", "cookingspit", "sharpening", "choppingblock", "weaponrack", "oven"
	};
	for (const char* part : kKeep) {
		if (m.find(part) != std::string::npos) {
			return false;
		}
	}
	if (m.compare(0, 8, "markers/") == 0 || m.find("/markers/") != std::string::npos) {
		return true;
	}
	const auto slash = m.rfind('/');
	const std::string file = slash == std::string::npos ? m : m.substr(slash + 1);
	if (file.compare(0, 6, "marker") == 0) {
		return true;
	}
	static const char* const kDrop[] = {
		"xmarker", "idlemarker", "leanmarker", "sitmarker", "sleepmarker", "laymarker", "walkmarker",
		"mapmarker", "loadmarker", "portalmarker", "travelmarker", "northmarker", "cocmarker",
		"headingmarker", "doorload", "editormarker", "targetmarker", "spawnmarker", "patrolmarker",
		"contmarker"
	};
	for (const char* part : kDrop) {
		if (file.find(part) != std::string::npos) {
			return true;
		}
	}
	// Not a known helper. Drawing an unknown "*marker*" mesh is safer than hiding another forge.
	return false;
}
