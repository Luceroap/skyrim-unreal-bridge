#include "RE/Skyrim.h"
#include "SKSE/SKSE.h"

#include "launch_config.h"
#include "launch_logic.h"
#include "test_launch.h"

#include "../../shared/BridgeShared.h"

#include <atomic>
#include <chrono>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include <windows.h>

// Headless test launch. Everything here is off unless
// Data/SKSE/Plugins/SkyrimUnrealBridge.testlaunch exists at plugin load.
//
// Menus are driven through the UI message queue (the same path a controller
// Accept takes), not by pretending to press keys. Skyrim pauses when its
// window loses focus, so a keypress would be unreliable anyway.
//
// Address-library ids this calls on Skyrim 1.6.1170 (AE id in parentheses):
//   BGSSaveLoadManager::Load              34819 / 35728   (only for a named save)
//   BGSSaveLoadManager::LoadMostRecentSaveGame  34856 / 35766  (already used)
//   UIMessageQueue::AddMessage            13530 / 13631
//   UIMessageQueue singleton              514285 / 400445
//   UserEvents singleton                  516458 / 402638
//   MessageDataFactoryManager singleton   22843 / 52875   (BSUIMessageData::SendUIStringMessage)
//   INISettingCollection singleton        524557 / 411155
//   PlayerCharacter::CenterOnCell         39365 / 40437   (only when cell= is set)
// Not called, on purpose: MessageBoxMenu::Create's BSTArray overload (AE 52270)
// is missing from the 1.6.1130 and 1.6.1170 address libraries and aborts the
// process. MessageBoxMenu::SelectOption walks that same area (AE 52284) and
// is avoided for the same reason.

namespace
{
	namespace fs = std::filesystem;

	const fs::path kFlag = "Data/SKSE/Plugins/SkyrimUnrealBridge.testlaunch";
	const fs::path kAutoload = "Data/SKSE/Plugins/SkyrimUnrealBridge.autoload";

	std::atomic<bool> g_active{ false };
	std::atomic<bool> g_dismiss{ false };
	std::atomic<std::uint32_t> g_state{ SkyBridge::kLaunchIdle };
	std::atomic<std::uint32_t> g_flags{ 0 };
	std::mutex g_mu;
	char g_detail[64] = {};
	LaunchConfig::Options g_opt;

	std::string ReadAll(const fs::path& path)
	{
		std::ifstream in(path, std::ios::binary);
		if (!in) {
			return {};
		}
		return std::string(std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>());
	}

	std::string Clip(std::string s)
	{
		if (s.size() > 63) {
			s.resize(63);
		}
		return s;
	}

	void Publish(std::uint32_t state, std::uint32_t flags, const std::string& detail)
	{
		g_state.store(state, std::memory_order_relaxed);
		g_flags.store(flags, std::memory_order_relaxed);
		const auto text = Clip(detail);
		std::lock_guard<std::mutex> lock(g_mu);
		std::memset(g_detail, 0, sizeof g_detail);
		std::memcpy(g_detail, text.data(), text.size());
	}

	void CopyCap(char* dst, std::size_t n, const char* src)
	{
		std::memset(dst, 0, n);
		if (src && n) {
			std::strncpy(dst, src, n - 1);
		}
	}

	// sIntroSequence's buffer belongs to the game (lowercase 's' = not heap).
	// Setting::SetString() would free() that pointer. One byte, guarded.
	int BlankCString(char* s)
	{
		if (!s) {
			return 0;
		}
		__try {
			s[0] = '\0';
			return 1;
		} __except (EXCEPTION_EXECUTE_HANDLER) {
			return 0;
		}
	}

	void BlankIntroSetting()
	{
		auto* ini = RE::INISettingCollection::GetSingleton();
		auto* setting = ini ? ini->GetSetting("sIntroSequence:General") : nullptr;
		if (!setting || !setting->data.s) {
			SKSE::log::info("SkyrimUnrealBridge test launch: sIntroSequence is not in memory; the ini file edit skips the movie");
			return;
		}
		if (BlankCString(setting->data.s)) {
			SKSE::log::info("SkyrimUnrealBridge test launch: cleared sIntroSequence in memory");
		} else {
			SKSE::log::warn("SkyrimUnrealBridge test launch: sIntroSequence is not writable; the ini file edit skips the movie");
		}
	}

	struct ResolvedSave
	{
		bool mostRecent = false;
		std::string stem;
		std::string error;
	};

	std::vector<LaunchConfig::SaveFile> ListSaves()
	{
		std::vector<LaunchConfig::SaveFile> out;
		auto logDir = SKSE::log::log_directory();
		if (!logDir) {
			return out;
		}
		const fs::path dir = logDir->parent_path() / "Saves";
		std::error_code ec;
		if (!fs::exists(dir, ec)) {
			return out;
		}
		for (fs::directory_iterator it(dir, ec); !ec && it != fs::directory_iterator(); it.increment(ec)) {
			std::error_code fc;
			if (ec || fc || !it->is_regular_file(fc)) {
				continue;
			}
			const auto name = it->path().filename().string();
			if (!LaunchConfig::IsEssFile(name)) {
				continue;
			}
			std::error_code tc;
			const auto mt = it->last_write_time(tc);
			if (tc) {
				continue;
			}
			LaunchConfig::SaveFile file;
			file.name = name;
			file.mtime = static_cast<std::int64_t>(mt.time_since_epoch().count());
			out.push_back(std::move(file));
		}
		return out;
	}

	ResolvedSave ResolveSave(const std::string& selector)
	{
		ResolvedSave out;
		if (selector.empty() || LaunchConfig::Ieq(selector, "newest") || LaunchConfig::Ieq(selector, "latest")) {
			out.mostRecent = true;
			return out;
		}
		const auto files = ListSaves();
		if (files.empty()) {
			// The Documents folder can be redirected. Hand the name to the game anyway.
			out.stem = LaunchConfig::EssStem(selector);
			SKSE::log::warn("SkyrimUnrealBridge test launch: no .ess files seen; asking the game to load '{}'", out.stem);
			return out;
		}
		const auto pick = LaunchConfig::ChooseSave(files, selector);
		if (!pick) {
			out.error = "no save matching '" + selector + "'";
			return out;
		}
		out.stem = *pick;
		return out;
	}

	template <class F>
	bool OnGameThread(F fn, int waitMs = 5000)
	{
		auto* tasks = SKSE::GetTaskInterface();
		if (!tasks) {
			return false;
		}
		auto done = std::make_shared<std::atomic<bool>>(false);
		tasks->AddTask([fn = std::move(fn), done]() mutable {
			fn();
			done->store(true);
		});
		for (int i = 0; i < waitMs / 20 && !done->load(); ++i) {
			std::this_thread::sleep_for(std::chrono::milliseconds(20));
		}
		return done->load();
	}

	void RequestLoad(const ResolvedSave& save)
	{
		const auto stem = save.stem;
		const auto recent = save.mostRecent;
		OnGameThread([stem, recent] {
			auto* mgr = RE::BGSSaveLoadManager::GetSingleton();
			if (!mgr) {
				return;
			}
			if (recent) {
				mgr->LoadMostRecentSaveGame();
			} else {
				// false: do not pop the "content no longer present" message box.
				mgr->Load(stem.c_str(), false);
			}
		});
	}

	void DismissOpenMenus()
	{
		auto* ui = RE::UI::GetSingleton();
		auto* queue = RE::UIMessageQueue::GetSingleton();
		if (!ui || !queue || !g_dismiss.load()) {
			return;
		}
		if (auto* events = RE::UserEvents::GetSingleton(); events && ui->IsMenuOpen("MessageBoxMenu")) {
			RE::BSUIMessageData::SendUIStringMessage("MessageBoxMenu", RE::UI_MESSAGE_TYPE::kUserEvent, events->accept);
		}
		const char* hide[] = { "Creation Club Menu", "Mod Manager Menu", "Marketplace Menu" };
		for (const char* name : hide) {
			if (ui->IsMenuOpen(name)) {
				queue->AddMessage(name, RE::UI_MESSAGE_TYPE::kHide, nullptr);
			}
		}
	}

	struct Snap
	{
		bool ok = false;
		bool mainMenu = false;
		bool loading = false;
		bool messageBox = false;
		bool creationClub = false;
		bool modManager = false;
		bool inWorld = false;
		bool hasCell = false;
		char cellEdid[64] = {};
		char cellName[64] = {};
		char worldEdid[64] = {};
		char worldName[64] = {};
	};

	Snap Capture()
	{
		auto box = std::make_shared<Snap>();
		const bool ran = OnGameThread([box] {
			auto* ui = RE::UI::GetSingleton();
			auto* player = RE::PlayerCharacter::GetSingleton();
			if (ui) {
				box->mainMenu = ui->IsMenuOpen("Main Menu");
				box->loading = ui->IsMenuOpen("Loading Menu") || ui->IsMenuOpen("LoadWaitSpinner");
				box->messageBox = ui->IsMenuOpen("MessageBoxMenu");
				box->creationClub = ui->IsMenuOpen("Creation Club Menu");
				box->modManager = ui->IsMenuOpen("Mod Manager Menu") || ui->IsMenuOpen("Marketplace Menu");
			}
			if (player && player->Is3DLoaded()) {
				box->inWorld = true;
				if (auto* cell = player->GetParentCell()) {
					box->hasCell = true;
					CopyCap(box->cellEdid, sizeof box->cellEdid, cell->GetFormEditorID());
					CopyCap(box->cellName, sizeof box->cellName, cell->GetName());
				}
				if (auto* world = player->GetWorldspace()) {
					CopyCap(box->worldEdid, sizeof box->worldEdid, world->GetFormEditorID());
					CopyCap(box->worldName, sizeof box->worldName, world->GetName());
				}
			}
			box->ok = true;
		});
		if (!ran) {
			return {};
		}
		return *box;
	}

	bool Matches(const Snap& snap, const std::string& want)
	{
		return LaunchConfig::Ieq(snap.cellEdid, want) || LaunchConfig::Ieq(snap.cellName, want) ||
		       LaunchConfig::Ieq(snap.worldEdid, want) || LaunchConfig::Ieq(snap.worldName, want);
	}

	bool CenterOn(const std::string& cell)
	{
		auto ok = std::make_shared<bool>(false);
		OnGameThread([cell, ok] {
			if (auto* player = RE::PlayerCharacter::GetSingleton()) {
				*ok = player->CenterOnCell(cell.c_str());
			}
		});
		return *ok;
	}

	class MenuSink : public RE::BSTEventSink<RE::MenuOpenCloseEvent>
	{
	public:
		RE::BSEventNotifyControl ProcessEvent(const RE::MenuOpenCloseEvent* event, RE::BSTEventSource<RE::MenuOpenCloseEvent>*) override
		{
			if (!event || !event->opening || !g_dismiss.load()) {
				return RE::BSEventNotifyControl::kContinue;
			}
			const char* raw = event->menuName.c_str();
			if (!raw) {
				return RE::BSEventNotifyControl::kContinue;
			}
			const std::string name(raw);
			auto* tasks = SKSE::GetTaskInterface();
			if (!tasks) {
				return RE::BSEventNotifyControl::kContinue;
			}
			// Next frame, so we are not inside the menu's own open handler.
			tasks->AddTask([name] {
				if (!g_dismiss.load()) {
					return;
				}
				auto* ui = RE::UI::GetSingleton();
				if (!ui || !ui->IsMenuOpen(name)) {
					return;
				}
				if (_stricmp(name.c_str(), "MessageBoxMenu") == 0) {
					if (auto* events = RE::UserEvents::GetSingleton()) {
						RE::BSUIMessageData::SendUIStringMessage("MessageBoxMenu", RE::UI_MESSAGE_TYPE::kUserEvent, events->accept);
						SKSE::log::info("SkyrimUnrealBridge test launch: accepted MessageBoxMenu");
					}
					return;
				}
				const char* hide[] = { "Creation Club Menu", "Mod Manager Menu", "Marketplace Menu" };
				for (const char* menu : hide) {
					if (_stricmp(name.c_str(), menu) == 0) {
						if (auto* queue = RE::UIMessageQueue::GetSingleton()) {
							queue->AddMessage(menu, RE::UI_MESSAGE_TYPE::kHide, nullptr);
							SKSE::log::info("SkyrimUnrealBridge test launch: hid {}", menu);
						}
					}
				}
			});
			return RE::BSEventNotifyControl::kContinue;
		}
	};

	MenuSink g_sink;

	void WorkerRun(LaunchConfig::Options opt)
	{
		std::string selector = opt.save;
		if (selector.empty()) {
			std::error_code ec;
			if (fs::exists(kAutoload, ec)) {
				selector = LaunchConfig::ParseAutoloadSave(ReadAll(kAutoload));
			}
		}
		const ResolvedSave save = ResolveSave(selector);
		if (!save.error.empty()) {
			Publish(SkyBridge::kLaunchFailed, SkyBridge::kLaunchFlagActive | SkyBridge::kLaunchFlagFailed, save.error);
			SKSE::log::error("SkyrimUnrealBridge test launch: {}", save.error);
			g_dismiss.store(false);
			return;
		}
		SKSE::log::info("SkyrimUnrealBridge test launch: save '{}' cell '{}' stable {}s",
			save.mostRecent ? std::string("newest") : save.stem, opt.cell.empty() ? std::string("(none)") : opt.cell, opt.stableSeconds);

		const auto started = std::chrono::steady_clock::now();
		LaunchLogic::Input in;
		in.wantCoc = !opt.cell.empty();
		in.dismissPopups = opt.dismissPopups;
		in.stableNeedSec = opt.stableSeconds;
		in.timeoutSec = opt.timeoutSeconds;
		std::string lastCell;
		LaunchLogic::Action lastAction = LaunchLogic::Action::Wait;

		while (true) {
			in.elapsedSec = static_cast<int>(std::chrono::duration_cast<std::chrono::seconds>(std::chrono::steady_clock::now() - started).count());
			const Snap snap = Capture();
			const std::string cellKey = snap.cellEdid[0] ? std::string(snap.cellEdid) : std::string(snap.cellName);
			if (cellKey != lastCell) {
				in.stableForSec = 0;
				lastCell = cellKey;
			}
			in.mainMenu = snap.ok && snap.mainMenu;
			in.loading = snap.ok && snap.loading;
			in.blocked = snap.ok && (snap.messageBox || snap.creationClub || snap.modManager);
			in.inWorld = snap.ok && snap.inWorld;
			in.hasCell = snap.ok && snap.hasCell;
			in.cellMatch = opt.cell.empty() || (snap.ok && Matches(snap, opt.cell));

			const bool cocDone = !in.wantCoc || in.cocSent || in.cellMatch;
			const bool placeOk = !in.wantCoc || in.cellMatch;
			const bool settled = in.inWorld && in.hasCell && !in.loading && !in.blocked && cocDone && placeOk;
			in.stableForSec = settled ? in.stableForSec + 1 : 0;

			const LaunchLogic::Output decision = LaunchLogic::Decide(in);
			if (decision.action != lastAction) {
				SKSE::log::info("SkyrimUnrealBridge test launch: action {} at {}s", static_cast<int>(decision.action), in.elapsedSec);
				lastAction = decision.action;
			}

			using A = LaunchLogic::Action;
			if (decision.action == A::Dismiss) {
				Publish(SkyBridge::kLaunchMenus, SkyBridge::kLaunchFlagActive, "dismissing menus");
				OnGameThread([] { DismissOpenMenus(); });
				if (in.loadEver) {
					in.sinceLoadSec++;
				}
			} else if (decision.action == A::Load) {
				const std::string label = save.mostRecent ? "loading newest" : Clip("loading " + save.stem);
				Publish(SkyBridge::kLaunchLoading, SkyBridge::kLaunchFlagActive, label);
				SKSE::log::info("SkyrimUnrealBridge test launch: {}", label);
				RequestLoad(save);
				in.loadAttempts++;
				in.loadEver = true;
				in.sinceLoadSec = 0;
				in.stableForSec = 0;
			} else if (decision.action == A::Coc) {
				Publish(SkyBridge::kLaunchInWorld, SkyBridge::kLaunchFlagActive, Clip("coc " + opt.cell));
				SKSE::log::info("SkyrimUnrealBridge test launch: coc {}", opt.cell);
				if (!CenterOn(opt.cell)) {
					const std::string why = Clip("coc failed: " + opt.cell);
					Publish(SkyBridge::kLaunchFailed, SkyBridge::kLaunchFlagActive | SkyBridge::kLaunchFlagFailed, why);
					SKSE::log::error("SkyrimUnrealBridge test launch: {}", why);
					g_dismiss.store(false);
					return;
				}
				in.cocSent = true;
				in.stableForSec = 0;
			} else if (decision.action == A::Ready) {
				const std::string where = cellKey.empty() ? std::string("world") : cellKey;
				Publish(SkyBridge::kLaunchReady, SkyBridge::kLaunchFlagActive | SkyBridge::kLaunchFlagReady, Clip("ready " + where));
				SKSE::log::info("SkyrimUnrealBridge test launch: ready in {}", where);
				g_dismiss.store(false);
				return;
			} else if (decision.action == A::Fail) {
				const char* why = decision.why == LaunchLogic::FailWhy::StillOnMenu ? "still on the main menu" : "timed out";
				Publish(SkyBridge::kLaunchFailed, SkyBridge::kLaunchFlagActive | SkyBridge::kLaunchFlagFailed, why);
				SKSE::log::error("SkyrimUnrealBridge test launch: {}", why);
				g_dismiss.store(false);
				return;
			} else {
				if (in.inWorld && in.wantCoc && !in.cellMatch) {
					const std::string now = cellKey.empty() ? std::string("?") : cellKey;
					Publish(SkyBridge::kLaunchInWorld, SkyBridge::kLaunchFlagActive, Clip("waiting for " + opt.cell + " now " + now));
				} else if (in.inWorld) {
					Publish(SkyBridge::kLaunchInWorld, SkyBridge::kLaunchFlagActive, Clip("settling " + (cellKey.empty() ? std::string("cell") : cellKey)));
				} else if (in.loadEver) {
					Publish(SkyBridge::kLaunchLoading, SkyBridge::kLaunchFlagActive, "loading");
				} else {
					Publish(SkyBridge::kLaunchMenus, SkyBridge::kLaunchFlagActive, in.mainMenu ? "main menu" : "waiting for main menu");
				}
				if (in.loadEver) {
					in.sinceLoadSec++;
				}
			}
			std::this_thread::sleep_for(std::chrono::seconds(1));
		}
	}

	void Worker(LaunchConfig::Options opt)
	{
		try {
			WorkerRun(std::move(opt));
		} catch (const std::exception& ex) {
			const std::string why = Clip(std::string("error ") + ex.what());
			Publish(SkyBridge::kLaunchFailed, SkyBridge::kLaunchFlagActive | SkyBridge::kLaunchFlagFailed, why);
			SKSE::log::error("SkyrimUnrealBridge test launch: {}", why);
			g_dismiss.store(false);
		} catch (...) {
			Publish(SkyBridge::kLaunchFailed, SkyBridge::kLaunchFlagActive | SkyBridge::kLaunchFlagFailed, "error");
			SKSE::log::error("SkyrimUnrealBridge test launch: unknown error");
			g_dismiss.store(false);
		}
	}
}

namespace TestLaunch
{
	bool Active()
	{
		return g_active.load();
	}

	void CopyInto(SkyBridge::Packet* packet)
	{
		if (!packet) {
			return;
		}
		packet->launchState = g_state.load(std::memory_order_relaxed);
		packet->launchFlags = g_flags.load(std::memory_order_relaxed);
		std::lock_guard<std::mutex> lock(g_mu);
		std::memcpy(packet->launchDetail, g_detail, sizeof packet->launchDetail);
	}

	void OnPluginLoad()
	{
		std::error_code ec;
		const bool present = fs::exists(kFlag, ec);
		g_opt = LaunchConfig::ParseTestLaunch(present ? ReadAll(kFlag) : std::string(), present);
		g_active.store(g_opt.enabled);
		if (!g_opt.enabled) {
			if (present) {
				SKSE::log::info("SkyrimUnrealBridge: test launch file present with enabled=0");
			}
			return;
		}
		g_dismiss.store(g_opt.dismissPopups);
		Publish(SkyBridge::kLaunchBooting, SkyBridge::kLaunchFlagActive, "test launch");
		// Streaming has not started, so this is the only writer. Sample() copies
		// the same fields once the pump is running.
		if (auto* packet = PacketPointer()) {
			packet->seq++;
			CopyInto(packet);
			packet->seq++;
		}
		if (g_opt.skipIntro) {
			BlankIntroSetting();
		}
		SKSE::log::info("SkyrimUnrealBridge: test launch armed (save '{}' cell '{}')",
			g_opt.save.empty() ? "newest-or-autoload" : g_opt.save.c_str(),
			g_opt.cell.empty() ? "(none)" : g_opt.cell.c_str());
	}

	void OnDataLoaded()
	{
		if (!g_active.load()) {
			return;
		}
		if (auto* ui = RE::UI::GetSingleton()) {
			ui->AddEventSink<RE::MenuOpenCloseEvent>(&g_sink);
		} else {
			SKSE::log::warn("SkyrimUnrealBridge test launch: UI missing at data-loaded; the poll will dismiss menus");
		}
		std::thread(Worker, g_opt).detach();
	}

	void LoadFromAutoloadFile()
	{
		if (g_active.load()) {
			return;
		}
		std::error_code ec;
		if (!fs::exists(kAutoload, ec)) {
			return;
		}
		const auto selector = LaunchConfig::ParseAutoloadSave(ReadAll(kAutoload));
		const ResolvedSave save = ResolveSave(selector);
		if (!save.error.empty()) {
			SKSE::log::error("SkyrimUnrealBridge autoload: {}", save.error);
			return;
		}
		SKSE::log::info("SkyrimUnrealBridge autoload: {}", save.mostRecent ? "newest save" : save.stem.c_str());
		auto* tasks = SKSE::GetTaskInterface();
		if (!tasks) {
			return;
		}
		const auto stem = save.stem;
		const auto recent = save.mostRecent;
		tasks->AddTask([stem, recent] {
			auto* mgr = RE::BGSSaveLoadManager::GetSingleton();
			if (!mgr) {
				return;
			}
			if (recent) {
				mgr->LoadMostRecentSaveGame();
			} else {
				mgr->Load(stem.c_str(), false);
			}
		});
	}
}
