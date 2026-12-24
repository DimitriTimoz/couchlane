import json
import os
import stat
import subprocess
import threading
import time
import unittest
from unittest.mock import patch

from helpers import SandboxTest
from kyber_gaming import config, saves
from kyber_gaming.saves import SavesError

FAKE_LUDUSAVI = r"""#!/usr/bin/env python3
import json
import os
import sys

args = sys.argv[1:]
state_file = os.environ.get("FAKE_LUDUSAVI_STATE")
log_file = os.environ.get("FAKE_LUDUSAVI_LOG")

if log_file:
    with open(log_file, "a", encoding="utf-8") as f:
        f.write(json.dumps({"args": args, "home": os.environ.get("HOME")}) + "\n")

state = {}
if state_file and os.path.exists(state_file):
    with open(state_file, encoding="utf-8") as f:
        state = json.load(f)

mode = os.environ.get("FAKE_LUDUSAVI_MODE", "ok")
delay = float(os.environ.get("FAKE_LUDUSAVI_DELAY", "0"))
if delay > 0:
    import time
    time.sleep(delay)

if mode == "fail_cmd":
    sys.stderr.write("Unable to update manifest: network unreachable\n")
    sys.exit(1)

if mode == "empty":
    sys.exit(0)

if mode == "bad_json":
    sys.stdout.write("{not valid json")
    sys.exit(0)

if mode == "bad_type":
    sys.stdout.write(json.dumps(["unexpected"]))
    sys.exit(0)

cmd = None
for token in ("backup", "backups", "restore"):
    if token in args:
        cmd = token
        break

if cmd == "backup":
    if mode == "some_failed":
        print(json.dumps({
            "errors": {"someGamesFailed": True},
            "overall": {"totalGames": 1, "totalBytes": 42, "processedGames": 0, "processedBytes": 0},
            "games": {"RetroArch": {"decision": "Processed", "failed": True, "files": {}, "registry": {}}},
        }))
        sys.exit(0)
    if mode == "safety_fail":
        sys.stderr.write("disk full during safety backup\n")
        sys.exit(2)
    count = state.get("backup_calls", 0) + 1
    state["backup_calls"] = count
    if "--" in args:
        target = args[args.index("--") + 1]
        state.setdefault("safety_targets", []).append(target)
    if state_file:
        with open(state_file, "w", encoding="utf-8") as f:
            json.dump(state, f)
    print(json.dumps({
        "overall": {"totalGames": 2, "totalBytes": 300, "processedGames": 2, "processedBytes": 300},
        "games": {
            "RetroArch": {"decision": "Processed", "failed": False, "files": {}, "registry": {}},
            "Eglantine": {"decision": "Processed", "failed": False, "files": {}, "registry": {}},
        },
    }))
    sys.exit(0)

if cmd == "backups":
    if mode == "backups_bad_games":
        print(json.dumps({"games": "nope"}))
        sys.exit(0)
    calls = state.get("list_calls", 0) + 1
    state["list_calls"] = calls
    if state_file:
        with open(state_file, "w", encoding="utf-8") as f:
            json.dump(state, f)
    folder = os.environ.get("FAKE_BACKUP_DIR", "")
    games = state.get("games_output")
    if games is None:
        games = {
            "RetroArch": {
                "backupPath": os.path.join(folder, "RetroArch"),
                "backups": [
                    {"name": "backup-old.zip", "when": "2026-01-01T10:00:00Z", "locked": False},
                    {"name": "backup-new.zip", "when": "2026-02-01T10:00:00Z", "locked": False},
                ],
            }
        }
    print(json.dumps({"games": games}))
    sys.exit(0)

if cmd == "restore":
    if mode == "restore_fail":
        sys.stderr.write("archive corrupted\n")
        sys.exit(1)
    if "--backup" in args:
        state["restored_backup"] = args[args.index("--backup") + 1]
    if "--" in args:
        state["restored_game"] = args[args.index("--") + 1]
    if state_file:
        with open(state_file, "w", encoding="utf-8") as f:
            json.dump(state, f)
    print(json.dumps({
        "overall": {"totalGames": 1, "totalBytes": 120, "processedGames": 1, "processedBytes": 120},
        "games": {"RetroArch": {"decision": "Processed", "failed": False, "files": {}, "registry": {}}},
    }))
    sys.exit(0)

sys.stderr.write(f"unknown args: {args}\n")
sys.exit(1)
"""


def _reset_saves_state():
    with saves._lock:
        saves._state["running"] = False
        saves._state["finished"] = 0
        saves._state["error"] = None
        saves._state["games"] = 0
        saves._state["bytes"] = 0
        saves._restoring = False
        saves._cache["valid"] = False
        saves._cache["folder"] = None
        saves._cache["data"] = []


class SavesTestBase(SandboxTest):
    def setUp(self):
        super().setUp()
        _reset_saves_state()
        self.addCleanup(_reset_saves_state)
        self.bin_dir = self.path("bin")
        os.makedirs(self.bin_dir, exist_ok=True)
        self.fake_bin = os.path.join(self.bin_dir, "ludusavi")
        with open(self.fake_bin, "w", encoding="utf-8") as f:
            f.write(FAKE_LUDUSAVI)
        os.chmod(self.fake_bin, stat.S_IRWXU)
        self.state_file = self.path("fake_state.json")
        self.log_file = self.path("fake_log.jsonl")
        self.env_patch = patch.dict(os.environ, {
            "PATH": self.bin_dir + os.pathsep + os.environ.get("PATH", ""),
            "FAKE_LUDUSAVI_STATE": self.state_file,
            "FAKE_LUDUSAVI_LOG": self.log_file,
            "FAKE_BACKUP_DIR": saves.FOLDER(),
            "FAKE_LUDUSAVI_MODE": "ok",
            "FAKE_LUDUSAVI_DELAY": "0",
        })
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)

    def read_log(self):
        if not os.path.exists(self.log_file):
            return []
        with open(self.log_file, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def read_state(self):
        if not os.path.exists(self.state_file):
            return {}
        with open(self.state_file, encoding="utf-8") as f:
            return json.load(f)

    def write_state(self, data):
        with open(self.state_file, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def wait_until_idle(self, timeout=5.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not saves.status()["running"]:
                return saves.status()
            time.sleep(0.02)
        self.fail("backup did not finish in time")


class ConfigureTest(SavesTestBase):
    def test_folder_uses_config_games_dir_at_call_time(self):
        self.assertEqual(saves.FOLDER(), os.path.join(config.GAMES_DIR, "saves", "backups"))
        other = self.path("other-games")
        with patch.object(config, "GAMES_DIR", other):
            self.assertEqual(saves.FOLDER(), os.path.join(other, "saves", "backups"))

    def test_configure_writes_expected_defaults(self):
        cfg_path = saves.configure()
        expected_dir = os.path.join(config.HOME, ".config", "kyber-gaming", "ludusavi")
        self.assertEqual(cfg_path, os.path.join(expected_dir, "config.yaml"))
        self.assertTrue(os.path.isdir(saves.FOLDER()))
        with open(cfg_path, encoding="utf-8") as f:
            parsed = json.load(f)
        self.assertEqual(parsed["backup"]["path"], saves.FOLDER())
        self.assertEqual(parsed["restore"]["path"], saves.FOLDER())
        self.assertEqual(parsed["backup"]["format"]["chosen"], "zip")
        self.assertIn(parsed["backup"]["format"]["zip"]["compression"], ("zstd", "deflate"))
        self.assertEqual(parsed["backup"]["retention"]["full"], 5)
        self.assertEqual(parsed["backup"]["retention"]["differential"], 0)
        self.assertIsNone(parsed["cloud"]["remote"])
        self.assertFalse(parsed["cloud"]["synchronize"])

        roots = {(r["path"], r["store"]) for r in parsed["roots"]}
        self.assertIn((os.path.join(config.HOME, ".steam/debian-installation"), "steam"), roots)
        self.assertIn((os.path.join(config.HOME, ".config/heroic"), "heroic"), roots)
        self.assertIn((os.path.join(config.GAMES_DIR, "retroarch"), "other"), roots)

        custom = {g["name"]: g for g in parsed["customGames"]}
        self.assertEqual(set(custom["RetroArch"]["files"]), {
            os.path.join(config.GAMES_DIR, "retroarch/saves"),
            os.path.join(config.GAMES_DIR, "retroarch/states"),
        })
        self.assertEqual(custom["Eglantine"]["files"], [
            os.path.join(config.HOME, ".local/share/eden/nand/user/save"),
        ])

    def test_backup_success_and_status(self):
        self.assertTrue(saves.start_backup())
        st = self.wait_until_idle()
        self.assertTrue(st["available"])
        self.assertFalse(st["running"])
        self.assertGreater(st["finished"], 0)
        self.assertIsNone(st["error"])
        self.assertEqual(st["games"], 2)
        self.assertEqual(st["bytes"], 300)

        calls = self.read_log()
        self.assertEqual(len(calls), 1)
        args = calls[0]["args"]
        self.assertEqual(calls[0]["home"], config.HOME)
        self.assertIn("--config", args)
        self.assertEqual(args[args.index("--config") + 1], os.path.join(config.HOME, ".config", "kyber-gaming", "ludusavi"))
        self.assertIn("backup", args)
        self.assertIn("--force", args)
        self.assertIn("--api", args)
        self.assertNotIn("--try-manifest-update", args)

    def test_manifest_update_is_best_effort_when_cached(self):
        manifest = os.path.join(config.HOME, ".config", "kyber-gaming", "ludusavi", "manifest.yaml")
        self.write(os.path.relpath(manifest, self.root), "{}\n")
        self.assertTrue(saves.start_backup())
        self.wait_until_idle()
        args = self.read_log()[0]["args"]
        self.assertIn("--try-manifest-update", args)

    def test_backup_failure_and_some_games_failed(self):
        with patch.dict(os.environ, {"FAKE_LUDUSAVI_MODE": "fail_cmd"}):
            self.assertTrue(saves.start_backup())
            st = self.wait_until_idle()
            self.assertIn("network unreachable", st["error"])

        with patch.dict(os.environ, {"FAKE_LUDUSAVI_MODE": "some_failed"}):
            self.assertTrue(saves.start_backup())
            st = self.wait_until_idle()
            self.assertIn("RetroArch", st["error"])

    def test_backup_malformed_output(self):
        for mode in ("bad_json", "empty", "bad_type"):
            with self.subTest(mode), patch.dict(os.environ, {"FAKE_LUDUSAVI_MODE": mode}):
                self.assertTrue(saves.start_backup())
                st = self.wait_until_idle()
                self.assertIsNotNone(st["error"])

    def test_backup_timeout(self):
        with patch.object(saves, "_run_ludusavi", side_effect=subprocess.TimeoutExpired(["ludusavi"], 900)):
            self.assertTrue(saves.start_backup())
            st = self.wait_until_idle()
            self.assertIn("timed out", st["error"].lower())

    def test_backup_missing_binary(self):
        with patch.object(saves, "_binary", return_value=None):
            self.assertFalse(saves.start_backup())
            st = saves.status()
            self.assertFalse(st["available"])
            self.assertFalse(st["running"])
            self.assertIsNotNone(st["error"])

    def test_concurrent_backup_and_restore_refused(self):
        with patch.dict(os.environ, {"FAKE_LUDUSAVI_DELAY": "0.3"}):
            self.assertTrue(saves.start_backup())
            self.assertFalse(saves.start_backup())
            with self.assertRaises(SavesError) as ctx:
                saves.restore("RetroArch", "backup-new.zip")
            self.assertEqual(ctx.exception.code, 409)
            self.wait_until_idle()

    def test_priority_prefix_uses_nice_and_ionice_when_available(self):
        with patch.object(saves.shutil, "which", side_effect=lambda name: f"/usr/bin/{name}"):
            self.assertEqual(saves._priority_prefix(), ["/usr/bin/nice", "-n", "19", "/usr/bin/ionice", "-c", "3"])
        with patch.object(saves.shutil, "which", side_effect=lambda name: "/usr/bin/nice" if name == "nice" else None):
            self.assertEqual(saves._priority_prefix(), ["/usr/bin/nice", "-n", "19"])


class BackupsAndRestoreTest(SavesTestBase):
    def setUp(self):
        super().setUp()
        self.write("games/saves/backups/RetroArch/backup-old.zip", b"1234")
        self.write("games/saves/backups/RetroArch/backup-new.zip", b"1234567890")

    def test_backups_sorted_newest_first_with_sizes_and_cached(self):
        first = saves.backups()
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0]["game"], "RetroArch")
        self.assertEqual([b["id"] for b in first[0]["backups"]], ["backup-new.zip", "backup-old.zip"])
        self.assertEqual([b["bytes"] for b in first[0]["backups"]], [10, 4])
        self.assertGreater(first[0]["backups"][0]["when"], first[0]["backups"][1]["when"])

        # Cached until the next backup finishes.
        first[0]["backups"].clear()
        second = saves.backups()
        self.assertEqual(len(second[0]["backups"]), 2)
        self.assertEqual(self.read_state()["list_calls"], 1)

        saves.start_backup()
        self.wait_until_idle()
        saves.backups()
        self.assertEqual(self.read_state()["list_calls"], 2)

    def test_backups_never_reads_outside_backup_folder(self):
        self.write("secret/outside.zip", b"secret-bytes")
        self.write_state({
            "games_output": {
                "../../secret": {
                    "backupPath": self.path("secret"),
                    "backups": [
                        {"name": "outside.zip", "when": "2026-02-01T10:00:00Z", "locked": False},
                        {"name": "../outside.zip", "when": "2026-01-01T10:00:00Z", "locked": False},
                    ],
                }
            }
        })
        entries = saves.backups()
        self.assertEqual([b["bytes"] for b in entries[0]["backups"]], [0, 0])

    def test_backups_malformed_output_raises(self):
        for mode in ("bad_json", "empty", "backups_bad_games", "fail_cmd"):
            with self.subTest(mode), patch.dict(os.environ, {"FAKE_LUDUSAVI_MODE": mode}):
                _reset_saves_state()
                with self.assertRaises(SavesError):
                    saves.backups()

    def test_restore_validation(self):
        with self.assertRaises(SavesError) as ctx:
            saves.restore("", "backup-new.zip")
        self.assertEqual(ctx.exception.code, 400)
        with self.assertRaises(SavesError) as ctx:
            saves.restore("Unknown Game", "backup-new.zip")
        self.assertEqual(ctx.exception.code, 404)
        with self.assertRaises(SavesError) as ctx:
            saves.restore("RetroArch", "missing.zip")
        self.assertEqual(ctx.exception.code, 404)
        self.assertEqual(self.read_state().get("backup_calls", 0), 0)

    def test_restore_runs_safety_backup_first_then_exact_restore(self):
        result = saves.restore("RetroArch", "backup-old.zip")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["game"], "RetroArch")
        self.assertEqual(result["backup_id"], "backup-old.zip")

        calls = self.read_log()
        self.assertEqual(len(calls), 3)
        self.assertIn("backups", calls[0]["args"])
        self.assertIn("backup", calls[1]["args"])
        self.assertIn("--full-limit", calls[1]["args"])
        self.assertEqual(calls[1]["args"][-2:], ["--", "RetroArch"])
        self.assertIn("restore", calls[2]["args"])
        self.assertEqual(calls[2]["args"][calls[2]["args"].index("--backup") + 1], "backup-old.zip")
        self.assertEqual(calls[2]["args"][-2:], ["--", "RetroArch"])

        state = self.read_state()
        self.assertEqual(state["safety_targets"], ["RetroArch"])
        self.assertEqual(state["restored_backup"], "backup-old.zip")
        self.assertEqual(state["restored_game"], "RetroArch")

    def test_restore_aborts_if_safety_backup_fails(self):
        saves.backups()
        with patch.dict(os.environ, {"FAKE_LUDUSAVI_MODE": "safety_fail"}):
            with self.assertRaises(SavesError) as ctx:
                saves.restore("RetroArch", "backup-old.zip")
            self.assertIn("Safety backup failed", str(ctx.exception))
        state = self.read_state()
        self.assertNotIn("restored_backup", state)

    def test_start_backup_refused_while_restore_running(self):
        entered = threading.Event()
        release = threading.Event()
        orig_run = saves._run_ludusavi

        def slow_run(args, timeout, low_priority=False):
            if "restore" in args:
                entered.set()
                release.wait(timeout=3)
            return orig_run(args, timeout, low_priority=low_priority)

        with patch.object(saves, "_run_ludusavi", side_effect=slow_run):
            t = threading.Thread(target=saves.restore, args=("RetroArch", "backup-old.zip"))
            t.start()
            self.assertTrue(entered.wait(timeout=3))
            self.assertFalse(saves.start_backup())
            release.set()
            t.join(timeout=3)
        self.assertFalse(t.is_alive())


if __name__ == "__main__":
    unittest.main()
