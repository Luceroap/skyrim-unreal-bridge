"""Unit tests for the headless test-launch helpers. No Skyrim, no shared memory.

    python tools/test_launch_selftest.py
"""
import os
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools.test_launch import (  # noqa: E402
    LAUNCH_FAILED, LAUNCH_FLAG_FAILED, LAUNCH_FLAG_READY, LAUNCH_READY,
    MAGIC, PACKET_V4_SIZE, apply_intro_skip, choose_save, parse_autoload_text,
    parse_flag_text, parse_packet, render_flag, restore_intro_text, result_code,
    transform_intro, undo_intro_skip, wait_ready,
)


def pack_launch(state, flags, detail, version=4, seq=2, frame=1):
    buf = bytearray(PACKET_V4_SIZE)
    struct.pack_into("<4I", buf, 0, MAGIC, version, seq, frame)
    struct.pack_into("<II", buf, 500, state, flags)
    raw = detail.encode("latin1")[:63]
    buf[508:508 + len(raw)] = raw
    return bytes(buf)


class FlagTests(unittest.TestCase):
    def test_missing_file_is_off(self):
        opt = parse_flag_text("enabled=1\n", file_present=False)
        self.assertFalse(opt["enabled"])

    def test_present_empty_is_on_with_defaults(self):
        opt = parse_flag_text("", file_present=True)
        self.assertTrue(opt["enabled"])
        self.assertEqual(opt["save"], "")
        self.assertEqual(opt["cell"], "")
        self.assertEqual(opt["stable"], 8)
        self.assertTrue(opt["skip_intro"])
        self.assertTrue(opt["dismiss_popups"])
        self.assertEqual(opt["timeout"], 180)

    def test_keys_and_comments(self):
        text = "# comment\n; also\nenabled = 0\nsave = Quicksave0\ncell=WhiterunBanneredMare\nstable=3\nskip_intro=no\ndismiss_popups=off\ntimeout=90\n"
        opt = parse_flag_text(text)
        self.assertFalse(opt["enabled"])
        self.assertEqual(opt["save"], "Quicksave0")
        self.assertEqual(opt["cell"], "WhiterunBanneredMare")
        self.assertEqual(opt["stable"], 3)
        self.assertFalse(opt["skip_intro"])
        self.assertFalse(opt["dismiss_popups"])
        self.assertEqual(opt["timeout"], 90)

    def test_stable_is_clamped(self):
        self.assertEqual(parse_flag_text("stable=0\n")["stable"], 1)
        self.assertEqual(parse_flag_text("stable=999\n")["stable"], 120)
        self.assertEqual(parse_flag_text("stable=nope\n")["stable"], 8)

    def test_render_roundtrip(self):
        opt = parse_flag_text(render_flag(save="Quick", cell="Whiterun", stable=5, timeout=60))
        self.assertTrue(opt["enabled"])
        self.assertEqual(opt["save"], "Quick")
        self.assertEqual(opt["cell"], "Whiterun")
        self.assertEqual(opt["stable"], 5)
        self.assertEqual(opt["timeout"], 60)


class AutoloadTests(unittest.TestCase):
    def test_empty_means_newest(self):
        self.assertEqual(parse_autoload_text(""), "")
        self.assertEqual(parse_autoload_text("# keep\n\n"), "")

    def test_bare_name_and_save_key(self):
        self.assertEqual(parse_autoload_text("Quicksave0\n"), "Quicksave0")
        self.assertEqual(parse_autoload_text("save=Save1\n"), "Save1")
        self.assertEqual(parse_autoload_text("# note\nsave=\n"), "")


class ChooseSaveTests(unittest.TestCase):
    FILES = [
        ("Quicksave0_AAAA_Aidan.ess", 10),
        ("Save1_BBBB_Aidan.ess", 20),
        ("Save1_BBBB_Aidan.ess.bak", 99),
        ("notes.txt", 100),
        ("autosave1_CCCC.ess", 15),
    ]

    def test_newest(self):
        self.assertEqual(choose_save(self.FILES, ""), "Save1_BBBB_Aidan")
        self.assertEqual(choose_save(self.FILES, "newest"), "Save1_BBBB_Aidan")
        self.assertEqual(choose_save(self.FILES, "LATEST"), "Save1_BBBB_Aidan")

    def test_exact_beats_substring(self):
        self.assertEqual(choose_save(self.FILES, "autosave1_CCCC"), "autosave1_CCCC")
        self.assertEqual(choose_save(self.FILES, "autosave1_CCCC.ess"), "autosave1_CCCC")

    def test_substring_picks_newest_match(self):
        self.assertEqual(choose_save(self.FILES, "aidan"), "Save1_BBBB_Aidan")

    def test_no_match(self):
        self.assertIsNone(choose_save(self.FILES, "does-not-exist"))

    def test_tie_uses_greater_name(self):
        files = [("b.ess", 5), ("a.ess", 5)]
        self.assertEqual(choose_save(files, ""), "b")


class IntroTests(unittest.TestCase):
    SAMPLE = "[General]\nsLanguage=ENGLISH\n\n[Display]\niSize W=1920\n"

    def test_adds_blank_sequence_under_general(self):
        new, old = transform_intro(self.SAMPLE, "")
        self.assertIsNone(old)
        self.assertIn("[General]\nsIntroSequence=\nsLanguage=ENGLISH\n", new)

    def test_replaces_existing_and_restores(self):
        src = "[General]\nSIntroSequence=BGS_Logo.bik\n"
        new, old = transform_intro(src, "")
        self.assertEqual(old, "BGS_Logo.bik")
        self.assertIn("SIntroSequence=\n", new)
        self.assertIn("SIntroSequence=BGS_Logo.bik", restore_intro_text(new, old))

    def test_restore_removes_added_line(self):
        new, old = transform_intro(self.SAMPLE, "")
        back = restore_intro_text(new, old)
        self.assertNotIn("sIntroSequence", back)
        self.assertIn("sLanguage=ENGLISH", back)

    def test_file_backup_is_reversible(self):
        with tempfile.TemporaryDirectory() as tmp:
            ini = os.path.join(tmp, "Skyrim.ini")
            backup = os.path.join(tmp, "intro.json")
            with open(ini, "w", encoding="utf-8") as handle:
                handle.write(self.SAMPLE)
            self.assertTrue(apply_intro_skip(ini, backup, copy_dir=tmp))
            with open(ini, encoding="utf-8") as handle:
                self.assertIn("sIntroSequence=\n", handle.read())
            self.assertTrue(undo_intro_skip(ini, backup))
            with open(ini, encoding="utf-8") as handle:
                self.assertNotIn("sIntroSequence", handle.read())
            self.assertFalse(os.path.exists(backup))


class WaitTests(unittest.TestCase):
    def test_ready_after_boot(self):
        states = [
            pack_launch(1, 1, "test launch"),
            pack_launch(3, 1, "loading newest"),
            pack_launch(LAUNCH_READY, 1 | LAUNCH_FLAG_READY, "ready Whiterun"),
        ]
        clock = {"t": 0.0}

        def read_once():
            return parse_packet(states.pop(0))

        def now():
            return clock["t"]

        def sleep(dt):
            clock["t"] += dt

        seen = []
        view = wait_ready(read_once, timeout=10, poll=0.25, now=now, sleep=sleep, on_change=seen.append)
        self.assertEqual(result_code(view), 0)
        self.assertEqual(view["detail"], "ready Whiterun")
        self.assertEqual([s["state"] for s in seen], [1, 3, 5])

    def test_failed_does_not_wait_out_the_timeout(self):
        clock = {"t": 0.0}

        def read_once():
            return parse_packet(pack_launch(LAUNCH_FAILED, 1 | LAUNCH_FLAG_FAILED, "still on the main menu"))

        view = wait_ready(read_once, timeout=100, poll=1, now=lambda: clock["t"], sleep=lambda dt: clock.__setitem__("t", clock["t"] + dt))
        self.assertEqual(result_code(view), 2)
        self.assertLess(clock["t"], 5)

    def test_odd_seq_is_retried(self):
        blobs = [pack_launch(1, 1, "x", seq=3), pack_launch(LAUNCH_READY, LAUNCH_FLAG_READY, "ready", seq=4)]
        clock = {"t": 0.0}

        def read_once():
            return parse_packet(blobs.pop(0))

        view = wait_ready(read_once, timeout=5, poll=0.1, now=lambda: clock["t"], sleep=lambda dt: clock.__setitem__("t", clock["t"] + dt))
        self.assertEqual(result_code(view), 0)

    def test_old_plugin_fails_fast(self):
        blob = bytearray(500)
        struct.pack_into("<4I", blob, 0, MAGIC, 3, 2, 0)
        view = wait_ready(lambda: parse_packet(bytes(blob)), timeout=30, poll=1, now=lambda: 0, sleep=lambda dt: None)
        self.assertEqual(result_code(view), 3)

    def test_timeout_while_mapping_is_missing(self):
        clock = {"t": 0.0}

        def sleep(dt):
            clock["t"] += dt

        view = wait_ready(lambda: None, timeout=1, poll=0.5, now=lambda: clock["t"], sleep=sleep)
        self.assertEqual(result_code(view), 1)
        self.assertTrue(view["timed_out"])

    def test_header_version_and_size(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "shared", "BridgeShared.h"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("kVersion = 4", text)
        self.assertIn("kLaunchReady = 5", text)
        v3 = struct.calcsize("<4I21f2I64s64s64sI11fI21f64s")
        self.assertEqual(v3, 500)
        self.assertEqual(struct.calcsize("<4I21f2I64s64s64sI11fI21f64sII64s"), PACKET_V4_SIZE)


if __name__ == "__main__":
    unittest.main()
