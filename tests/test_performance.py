"""The frame limit and the measurements of a game."""

import os
import tempfile
import unittest
from unittest.mock import patch

import helpers  # noqa: F401
from couchlane import config, performance, records


class PerformanceTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = os.path.join(folder.name, ".config/kyber-gaming/mangohud.conf")
        for target in (patch.object(config, "HOME", folder.name), patch.object(performance, "CONFIG_FILE", self.file)):
            target.start()
            self.addCleanup(target.stop)

    def read(self):
        with open(self.file, encoding="utf-8") as f:
            return f.read().split("\n")

    def test_the_file_follows_the_game_and_is_never_replaced(self):
        records.set_performance("steam-70", fps=40, overlay=True)
        performance.apply(performance.status("steam-70"))
        self.assertIn("fps_limit=40", self.read())
        self.assertNotIn("no_display", self.read())
        same = os.stat(self.file).st_ino
        performance.apply(performance.status("epic-Fortnite"))
        self.assertIn("fps_limit=0", self.read())
        self.assertIn("no_display", self.read())
        self.assertEqual(os.stat(self.file).st_ino, same)

    def test_emulators_and_applications_have_none(self):
        for app in ("rom-1", "retroarch", "eglantine", "browser", "desktop"):
            self.assertEqual((performance.status(app), performance.environment(app)), (None, {}))
        self.assertEqual(performance.environment("steam")["MANGOHUD"], "1")
        with patch.dict(os.environ, COUCHLANE_GAME_TOOLS="false"):
            self.assertIsNone(performance.status("steam-70"))

    def test_a_damaged_choice_is_none(self):
        config.write_json(records._file("preferences.json"), {"performance": {"a": {"fps": "x", "overlay": 1}, "b": 3}}, 0o600)
        for app in "ab":
            self.assertEqual(records.performance(app), {"fps": 0, "overlay": False})
