"""Console games that go on where they were closed."""

import os
import unittest
from unittest.mock import patch

from helpers import SandboxTest
from couchlane import moments, resume

APP = "rom-1"
LOADS = {"savestate_auto_save": "true", "savestate_auto_load": "true"}
STARTS = {"savestate_auto_save": "true", "savestate_auto_load": "false"}


class ResumeTest(SandboxTest):
    def setUp(self):
        super().setUp()
        patcher = patch.object(moments, "runner", lambda app: ["retroarch", "/roms/Game [!].nes"] if app == APP else None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def play(self, seconds=600, asked=True):
        """RetroArch leaves these two files."""
        self.write("games/retroarch/states/Nestopia/Game [!].state.auto", b"state")
        self.write("games/retroarch/saves/Nestopia/Game [!].srm", b"progress")
        resume.closed(APP, seconds, asked)

    def test_a_game_goes_on_where_it_was_closed(self):
        self.assertEqual(resume.settings(APP, True, False), STARTS)
        self.play()
        self.assertEqual(resume.settings(APP, True, False), LOADS)
        self.assertEqual(resume.settings(APP, True, True), STARTS)
        self.assertEqual(resume.games(), {APP})
        self.assertEqual(set(resume.settings(APP, False, False).values()), {"false"})

    def test_a_restored_save_is_not_lost(self):
        self.play()
        self.write("games/retroarch/saves/Nestopia/Game [!].srm", b"older progress")
        self.assertEqual(resume.settings(APP, True, False), STARTS)
        self.assertEqual(resume.games(), set())

    def test_a_state_that_ends_the_game_is_not_used_again(self):
        self.play()
        self.play(seconds=3, asked=True)
        self.assertEqual(resume.settings(APP, True, False), LOADS, "the player closed it")
        self.play(seconds=3, asked=False)
        self.assertEqual(resume.settings(APP, True, False), STARTS)
        self.play()
        self.assertEqual(resume.settings(APP, True, False), LOADS)

    def test_an_older_state_does_not_replace_newer_progress(self):
        self.play()
        state = self.path("games/retroarch/states/Nestopia/Game [!].state.auto")
        os.utime(state, (1000, 1000))
        self.write("games/retroarch/saves/Nestopia/Game [!].srm", b"an hour later")
        resume.closed(APP, 3600, False)
        self.assertEqual(resume.settings(APP, True, False), STARTS)

    def test_a_game_with_the_same_name_on_another_console(self):
        self.play()
        self.write("games/retroarch/states/Another/Game [!].state.auto", b"other")
        self.write("games/retroarch/saves/Another/Game [!].srm", b"other")
        self.assertEqual(resume.settings(APP, True, False), LOADS)
        os.unlink(self.path("games/retroarch/states/Nestopia/Game [!].state.auto"))
        self.assertEqual(resume.settings(APP, True, False), STARTS)

    def test_other_games_have_no_state(self):
        resume.closed("rom-2", 600, True)
        self.assertEqual(resume.games(), set())
        self.assertFalse(resume.possible("steam-1"))


if __name__ == "__main__":
    unittest.main()
