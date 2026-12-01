// Compile-check for the parts of the test launch that do not need Skyrim.
//   g++ -std=c++20 -Wall -Wextra -Werror -Iplugin/src plugin/src/launch_selftest.cpp -o /tmp/launch_selftest
#include "../../shared/BridgeShared.h"
#include "launch_config.h"
#include "launch_logic.h"

#include <cstdio>
#include <string>
#include <string_view>
#include <vector>

static int g_failed = 0;

#define CHECK(cond)                                                                 \
	do {                                                                            \
		if (!(cond)) {                                                              \
			std::fprintf(stderr, "FAIL %s:%d %s\n", __FILE__, __LINE__, #cond);     \
			g_failed++;                                                             \
		}                                                                           \
	} while (0)

static void TestParse()
{
	auto off = LaunchConfig::ParseTestLaunch("enabled=1\n", false);
	CHECK(!off.enabled);
	auto on = LaunchConfig::ParseTestLaunch("", true);
	CHECK(on.enabled);
	CHECK(on.stableSeconds == 8);
	CHECK(on.skipIntro);
	auto text = LaunchConfig::ParseTestLaunch(
		"# c\nenabled=0\nsave=Quicksave0\ncell=WhiterunBanneredMare\nstable=3\nskip_intro=no\ndismiss_popups=off\ntimeout=90\n",
		true);
	CHECK(!text.enabled);
	CHECK(text.save == "Quicksave0");
	CHECK(text.cell == "WhiterunBanneredMare");
	CHECK(text.stableSeconds == 3);
	CHECK(!text.skipIntro);
	CHECK(!text.dismissPopups);
	CHECK(text.timeoutSeconds == 90);
	CHECK(LaunchConfig::ParseTestLaunch("stable=0\n", true).stableSeconds == 1);
	CHECK(LaunchConfig::ParseAutoloadSave("") == "");
	CHECK(LaunchConfig::ParseAutoloadSave("# n\n") == "");
	CHECK(LaunchConfig::ParseAutoloadSave("Quicksave0\n") == "Quicksave0");
	CHECK(LaunchConfig::ParseAutoloadSave("save=Save1\n") == "Save1");
}

static void TestChoose()
{
	std::vector<LaunchConfig::SaveFile> files = {
		{"Quicksave0_AAAA_Aidan.ess", 10},
		{"Save1_BBBB_Aidan.ess", 20},
		{"Save1_BBBB_Aidan.ess.bak", 99},
		{"notes.txt", 100},
		{"autosave1_CCCC.ess", 15},
	};
	auto is = [&](std::string_view selector, const char* stem) {
		auto got = LaunchConfig::ChooseSave(files, selector);
		return got && *got == stem;
	};
	CHECK(is("", "Save1_BBBB_Aidan"));
	CHECK(is("newest", "Save1_BBBB_Aidan"));
	CHECK(is("LATEST", "Save1_BBBB_Aidan"));
	CHECK(is("autosave1_CCCC", "autosave1_CCCC"));
	CHECK(is("autosave1_CCCC.ess", "autosave1_CCCC"));
	CHECK(is("aidan", "Save1_BBBB_Aidan"));
	CHECK(!LaunchConfig::ChooseSave(files, "does-not-exist"));
	std::vector<LaunchConfig::SaveFile> tie = {{"b.ess", 5}, {"a.ess", 5}};
	auto tied = LaunchConfig::ChooseSave(tie, "");
	CHECK(tied && *tied == "b");
}

static void TestLogic()
{
	using A = LaunchLogic::Action;
	using LaunchLogic::Decide;
	LaunchLogic::Input in;
	in.blocked = true;
	CHECK(Decide(in).action == A::Dismiss);
	in = {};
	in.mainMenu = true;
	CHECK(Decide(in).action == A::Load);
	in.loadEver = true;
	in.loadAttempts = 1;
	in.sinceLoadSec = 5;
	CHECK(Decide(in).action == A::Wait);
	in.sinceLoadSec = 20;
	CHECK(Decide(in).action == A::Load);
	in.loadAttempts = 4;
	CHECK(Decide(in).action == A::Fail);
	CHECK(Decide(in).why == LaunchLogic::FailWhy::StillOnMenu);
	in = {};
	in.mainMenu = true;
	in.loading = true;
	CHECK(Decide(in).action == A::Wait);
	in = {};
	in.inWorld = true;
	in.hasCell = true;
	in.cellMatch = true;
	in.stableForSec = 7;
	in.stableNeedSec = 8;
	CHECK(Decide(in).action == A::Wait);
	in.stableForSec = 8;
	CHECK(Decide(in).action == A::Ready);
	in = {};
	in.inWorld = true;
	in.hasCell = true;
	in.wantCoc = true;
	in.cellMatch = false;
	CHECK(Decide(in).action == A::Coc);
	in.cocSent = true;
	CHECK(Decide(in).action == A::Wait);
	in.cellMatch = true;
	in.stableForSec = 8;
	CHECK(Decide(in).action == A::Ready);
	in = {};
	in.inWorld = true;
	in.hasCell = true;
	in.wantCoc = true;
	in.cellMatch = true;
	in.stableForSec = 8;
	CHECK(Decide(in).action == A::Ready);
	in = {};
	in.blocked = true;
	in.dismissPopups = false;
	in.mainMenu = true;
	CHECK(Decide(in).action == A::Wait);
	in = {};
	in.inWorld = true;
	in.hasCell = true;
	in.cellMatch = true;
	in.stableForSec = 8;
	in.elapsedSec = 180;
	in.timeoutSec = 180;
	CHECK(Decide(in).action == A::Ready);
	in.stableForSec = 0;
	CHECK(Decide(in).action == A::Fail);
	CHECK(SkyBridge::kVersion == 4);
	CHECK(SkyBridge::kLaunchReady == 5);
}

int main()
{
	TestParse();
	TestChoose();
	TestLogic();
	if (g_failed) {
		std::fprintf(stderr, "%d checks failed\n", g_failed);
		return 1;
	}
	std::puts("launch_selftest ok");
	return 0;
}
