// Compile: g++ -std=c++17 -I plugin/src plugin/test_marker_filter.cpp -o /tmp/test_marker_filter
#include "marker_filter.h"
#include <cstdio>
#include <string>

static int g_failed = 0;

static void expect(const char* path, bool drop)
{
	const bool got = SkyBridgeIsHelperMarker(path);
	if (got != drop) {
		std::printf("FAIL %s  expected %s  got %s\n", path, drop ? "drop" : "keep", got ? "drop" : "keep");
		++g_failed;
	}
}

int main()
{
	expect("furniture/blacksmithforgemarkerwr.nif", false);
	expect("Meshes\\Furniture\\BlacksmithForgeMarkerWR.nif", false);
	expect("furniture/tanningrackmarker.nif", false);
	expect("furniture/smeltermarker.nif", false);
	expect("furniture/blacksmithingskyforgemarker.nif", false);
	expect("furniture/grindstonemarker.nif", false);
	expect("furniture/sharpeningwheelmarker.nif", false);
	expect("furniture/woodchoppingblockmarker.nif", false);
	expect("furniture/alchemyworkbenchmarker.nif", false);
	expect("dlc01/furniture/smeltermarker.nif", false);
	expect("architecture/whiterun/wrhouse01.nif", false);
	expect("clutter/common/chair01.nif", false);

	expect("markers/xmarker.nif", true);
	expect("markers/xmarkerheading.nif", true);
	expect("meshes/markers/mapmarker.nif", true);
	expect("furniture/markers/idlemarker.nif", true);
	expect("clutter/idlemarker.nif", true);
	expect("furniture/sitmarker.nif", true);
	expect("furniture/leanmarker01.nif", true);
	expect("furniture/noblesitmarker.nif", true);
	expect("markers/doorloadmarker.nif", true);
	expect("some/cocmarkerheading.nif", true);
	expect("fx/markerlight.nif", true);

	if (g_failed) {
		std::printf("%d marker-filter cases failed\n", g_failed);
		return 1;
	}
	std::printf("ok: marker filter keeps forge, tanning rack, smelter, skyforge\n");
	return 0;
}
