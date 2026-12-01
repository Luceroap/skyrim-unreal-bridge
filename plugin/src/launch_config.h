// Pure parsing for the headless test launch. No Skyrim headers, so it can be
// compiled and checked on a machine that does not have the game or CommonLib.
#pragma once

#include <cctype>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace LaunchConfig
{
	struct Options
	{
		bool filePresent = false;
		bool enabled = false;
		std::string save;  // empty = newest (or the .autoload line, if that names one)
		std::string cell;  // empty = do not coc
		int stableSeconds = 8;
		bool skipIntro = true;
		bool dismissPopups = true;
		int timeoutSeconds = 180;
	};

	struct SaveFile
	{
		std::string name;  // filename, including .ess
		std::int64_t mtime = 0;
	};

	inline bool Ieq(std::string_view a, std::string_view b)
	{
		if (a.size() != b.size()) {
			return false;
		}
		for (std::size_t i = 0; i < a.size(); ++i) {
			if (std::tolower(static_cast<unsigned char>(a[i])) != std::tolower(static_cast<unsigned char>(b[i]))) {
				return false;
			}
		}
		return true;
	}

	inline bool IContains(std::string_view hay, std::string_view needle)
	{
		if (needle.empty() || needle.size() > hay.size()) {
			return false;
		}
		for (std::size_t i = 0; i + needle.size() <= hay.size(); ++i) {
			if (Ieq(hay.substr(i, needle.size()), needle)) {
				return true;
			}
		}
		return false;
	}

	inline std::string_view Trim(std::string_view s)
	{
		while (!s.empty() && std::isspace(static_cast<unsigned char>(s.front()))) {
			s.remove_prefix(1);
		}
		while (!s.empty() && std::isspace(static_cast<unsigned char>(s.back()))) {
			s.remove_suffix(1);
		}
		return s;
	}

	inline bool IsEssFile(std::string_view name)
	{
		return name.size() > 4 && Ieq(name.substr(name.size() - 4), ".ess");
	}

	inline std::string EssStem(std::string_view filename)
	{
		if (IsEssFile(filename)) {
			filename.remove_suffix(4);
		}
		return std::string(filename);
	}

	inline bool ParseBool(std::string_view v, bool fallback)
	{
		v = Trim(v);
		if (v.empty()) {
			return true;
		}
		if (Ieq(v, "1") || Ieq(v, "true") || Ieq(v, "yes") || Ieq(v, "on")) {
			return true;
		}
		if (Ieq(v, "0") || Ieq(v, "false") || Ieq(v, "no") || Ieq(v, "off")) {
			return false;
		}
		return fallback;
	}

	inline int ParseInt(std::string_view v, int fallback, int lo, int hi)
	{
		v = Trim(v);
		if (v.empty()) {
			return fallback;
		}
		int sign = 1;
		std::size_t i = 0;
		if (v[0] == '-') {
			sign = -1;
			i = 1;
		}
		if (i >= v.size()) {
			return fallback;
		}
		int n = 0;
		for (; i < v.size(); ++i) {
			if (v[i] < '0' || v[i] > '9') {
				return fallback;
			}
			n = n * 10 + (v[i] - '0');
		}
		n *= sign;
		if (n < lo) {
			return lo;
		}
		if (n > hi) {
			return hi;
		}
		return n;
	}

	// key=value lines. Blank lines and lines starting with # or ; are ignored.
	// The file's existence is the switch: enabled defaults to true when the file
	// is present, and `enabled=0` turns it off without deleting the file.
	inline Options ParseTestLaunch(std::string_view text, bool filePresent)
	{
		Options opt;
		opt.filePresent = filePresent;
		opt.enabled = filePresent;
		if (!filePresent) {
			return opt;
		}
		std::size_t i = 0;
		while (i < text.size()) {
			std::size_t end = text.find('\n', i);
			if (end == std::string_view::npos) {
				end = text.size();
			}
			auto line = Trim(text.substr(i, end - i));
			if (!line.empty() && line.back() == '\r') {
				line.remove_suffix(1);
				line = Trim(line);
			}
			i = end + 1;
			if (line.empty() || line.front() == '#' || line.front() == ';') {
				continue;
			}
			const auto eq = line.find('=');
			if (eq == std::string_view::npos) {
				continue;
			}
			const auto key = Trim(line.substr(0, eq));
			const auto val = Trim(line.substr(eq + 1));
			if (Ieq(key, "enabled")) {
				opt.enabled = ParseBool(val, opt.enabled);
			} else if (Ieq(key, "save")) {
				opt.save = std::string(val);
			} else if (Ieq(key, "cell")) {
				opt.cell = std::string(val);
			} else if (Ieq(key, "stable")) {
				opt.stableSeconds = ParseInt(val, opt.stableSeconds, 1, 120);
			} else if (Ieq(key, "skip_intro")) {
				opt.skipIntro = ParseBool(val, opt.skipIntro);
			} else if (Ieq(key, "dismiss_popups")) {
				opt.dismissPopups = ParseBool(val, opt.dismissPopups);
			} else if (Ieq(key, "timeout")) {
				opt.timeoutSeconds = ParseInt(val, opt.timeoutSeconds, 5, 3600);
			}
		}
		return opt;
	}

	// .autoload used to be an empty flag. A first non-comment line now names a
	// save (a bare name, or `save=<name>`). Empty still means the newest save.
	inline std::string ParseAutoloadSave(std::string_view text)
	{
		std::size_t i = 0;
		while (i < text.size()) {
			std::size_t end = text.find('\n', i);
			if (end == std::string_view::npos) {
				end = text.size();
			}
			auto line = Trim(text.substr(i, end - i));
			if (!line.empty() && line.back() == '\r') {
				line.remove_suffix(1);
				line = Trim(line);
			}
			i = end + 1;
			if (line.empty() || line.front() == '#' || line.front() == ';') {
				continue;
			}
			const auto eq = line.find('=');
			if (eq == std::string_view::npos) {
				return std::string(line);
			}
			const auto key = Trim(line.substr(0, eq));
			if (Ieq(key, "save")) {
				return std::string(Trim(line.substr(eq + 1)));
			}
		}
		return {};
	}

	// selector empty / "newest" / "latest" -> newest .ess by mtime.
	// Otherwise an exact stem or filename match, else the newest substring match.
	// Returns the stem (no .ess). Files that are not *.ess are ignored, so
	// "Save.ess.bak" is not a save.
	inline std::optional<std::string> ChooseSave(const std::vector<SaveFile>& files, std::string_view selector)
	{
		selector = Trim(selector);
		const bool newest = selector.empty() || Ieq(selector, "newest") || Ieq(selector, "latest");
		const SaveFile* bestExact = nullptr;
		const SaveFile* bestSub = nullptr;
		const SaveFile* bestAny = nullptr;
		for (const auto& f : files) {
			if (!IsEssFile(f.name)) {
				continue;
			}
			if (!bestAny || f.mtime > bestAny->mtime || (f.mtime == bestAny->mtime && f.name > bestAny->name)) {
				bestAny = &f;
			}
			if (newest) {
				continue;
			}
			const auto stem = EssStem(f.name);
			const bool exact = Ieq(stem, selector) || Ieq(f.name, selector);
			if (exact) {
				if (!bestExact || f.mtime > bestExact->mtime || (f.mtime == bestExact->mtime && f.name > bestExact->name)) {
					bestExact = &f;
				}
			} else if (IContains(f.name, selector)) {
				if (!bestSub || f.mtime > bestSub->mtime || (f.mtime == bestSub->mtime && f.name > bestSub->name)) {
					bestSub = &f;
				}
			}
		}
		const SaveFile* pick = newest ? bestAny : (bestExact ? bestExact : bestSub);
		if (!pick) {
			return std::nullopt;
		}
		return EssStem(pick->name);
	}
}
