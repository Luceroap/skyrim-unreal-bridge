// What the headless launch should do next, given one observation of the menus.
// The plugin fills this from the game thread; the decisions themselves do not
// call Skyrim, so they can be checked without the game.
#pragma once

#include <cstdint>

namespace LaunchLogic
{
	enum class Action : std::uint8_t
	{
		Wait = 0,
		Dismiss,  // a popup is covering the menu; click its default button / hide it
		Load,     // main menu is clear; ask the save manager to load
		Coc,      // in the world, and the requested cell is not the current one
		Ready,
		Fail
	};

	enum class FailWhy : std::uint8_t
	{
		None = 0,
		StillOnMenu,
		Timeout
	};

	struct Input
	{
		bool mainMenu = false;
		bool loading = false;
		bool blocked = false;  // message box, Creations menu, or mod-manager menu
		bool inWorld = false;  // player 3D is loaded
		bool hasCell = false;  // player has a parent cell
		bool cellMatch = false;  // no coc requested, or the current cell/world matches
		bool wantCoc = false;
		bool cocSent = false;
		bool dismissPopups = true;
		int loadAttempts = 0;
		int sinceLoadSec = 0;
		bool loadEver = false;
		int stableForSec = 0;
		int stableNeedSec = 8;
		int elapsedSec = 0;
		int timeoutSec = 180;
	};

	struct Output
	{
		Action action = Action::Wait;
		FailWhy why = FailWhy::None;
	};

	inline Output Decide(const Input& in)
	{
		Output out;
		// Already in the requested cell counts as the coc having done its job,
		// so a save that is already there does not get moved.
		const bool cocDone = !in.wantCoc || in.cocSent || in.cellMatch;
		const bool placeOk = !in.wantCoc || in.cellMatch;
		const bool stableNow = in.inWorld && in.hasCell && !in.loading && !in.blocked && cocDone && placeOk;
		if (stableNow && in.stableForSec >= in.stableNeedSec) {
			out.action = Action::Ready;
			return out;
		}
		if (in.timeoutSec > 0 && in.elapsedSec >= in.timeoutSec) {
			out.action = Action::Fail;
			out.why = FailWhy::Timeout;
			return out;
		}
		// Click through startup popups (Creations / 10th Anniversary, and a
		// message box that swallowed the first load). Stop once the cell is
		// stable: a later in-game message box belongs to the player.
		if (in.blocked && in.dismissPopups) {
			out.action = Action::Dismiss;
			return out;
		}
		if (in.loading || in.blocked) {
			out.action = Action::Wait;
			return out;
		}
		if (in.inWorld && in.wantCoc && !in.cocSent && !in.cellMatch) {
			out.action = Action::Coc;
			return out;
		}
		if (in.inWorld) {
			out.action = Action::Wait;
			return out;
		}
		if (in.mainMenu) {
			const bool due = !in.loadEver || in.sinceLoadSec >= 20;
			if (due) {
				// Four tries. A second call while a load is actually running
				// hangs the game, so the caller waits 20 s and only retries
				// while the main menu is still up.
				if (in.loadAttempts >= 4) {
					out.action = Action::Fail;
					out.why = FailWhy::StillOnMenu;
					return out;
				}
				out.action = Action::Load;
				return out;
			}
		}
		out.action = Action::Wait;
		return out;
	}
}
