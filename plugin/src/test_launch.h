#pragma once

#include <cstdint>

namespace SkyBridge
{
	struct Packet;
}

// Opt-in headless launch. Off unless Data/SKSE/Plugins/SkyrimUnrealBridge.testlaunch
// exists when the plugin loads. See notes/TEST_LAUNCH.md.
namespace TestLaunch
{
	bool Active();
	// The camera packet, owned by main.cpp. Null until the mapping exists.
	SkyBridge::Packet* PacketPointer();
	void OnPluginLoad();
	void OnDataLoaded();
	// Copy the latest launch state into the packet. Call inside the seqlock.
	void CopyInto(SkyBridge::Packet* packet);
	// Normal play (test launch off): honor a save name written in .autoload.
	void LoadFromAutoloadFile();
}
