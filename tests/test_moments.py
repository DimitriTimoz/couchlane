"""Moments of console games, with a stand-in for the emulator."""

import os
import threading
import time
import unittest
from unittest.mock import patch

from helpers import SandboxTest
from couchlane import config, library, moments

APP = "rom-1"


class Emulator:
    """Answers on its standard input like RetroArch: it writes the slot of the player."""

    def __init__(self, folder, data=b"state", stem="Some Game [!]"):
        self.path, self.data = os.path.join(folder, f"{stem}.state"), data

    def write(self, request):
        assert request == b"SAVE_STATE\n"

        def answer():
            time.sleep(0.05)
            for path, data in ((self.path, self.data), (self.path + ".png", b"picture")):
                with open(path, "wb") as f:
                    f.write(data)
        if self.data is not None:
            threading.Thread(target=answer).start()

    def flush(self):
        pass


class MomentTest(SandboxTest):
    def setUp(self):
        super().setUp()
        self.states = self.path("games/retroarch/states/Nestopia")
        os.makedirs(self.states)
        self.rom = self.write("games/roms/nes/Some Game [!].nes")
        self.write("games/retroarch/saves/Some Game [!].srm", b"progress")
        for name, value in (("command", lambda app: ["/usr/bin/retroarch", "-L", "core.so", self.rom] if app == APP else None),
                            ("games", lambda: [{"id": APP, "name": "Some Game"}])):
            patcher = patch.object(library, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def take(self, emulator=None, app=APP):
        moment = moments.reserve()
        moments.store(moment, moments.Snapshot(app, emulator or Emulator(self.states)), b"\x89PNG")
        return moment

    def test_the_states_of_the_player_stay_as_they_were(self):
        slot = self.write("games/retroarch/states/Nestopia/Some Game [!].state", b"mine")
        os.utime(slot, (1000, 1000))
        moment = self.take()
        self.assertEqual(self.read(f"games/moments/{moment}/state"), b"state")
        self.assertEqual(self.read(f"games/moments/{moment}/save"), b"progress")
        self.assertEqual(os.listdir(self.states), ["Some Game [!].state"])
        self.assertEqual((self.read("games/retroarch/states/Nestopia/Some Game [!].state"), os.stat(slot).st_mtime), (b"mine", 1000))
        os.unlink(slot)
        self.take()
        self.assertEqual(os.listdir(self.states), [])

    def test_a_game_that_closes_meanwhile_keeps_its_last_state(self):
        name = "games/retroarch/states/Nestopia/Some Game [!].state.auto"
        self.write(name, b"yesterday")

        class Closing(Emulator):
            def flush(emulator):
                self.write(name, b"just now")
        self.take(Closing(self.states))
        self.assertEqual(self.read(name), b"just now")

    def test_a_game_with_the_same_name_on_another_console(self):
        self.write("games/retroarch/saves/Another/Some Game [!].srm", b"not mine")
        self.assertEqual(self.read(f"games/moments/{self.take()}/save"), b"progress")
        os.unlink(self.path("games/retroarch/saves/Some Game [!].srm"))
        self.assertFalse(os.path.exists(self.path(f"games/moments/{self.take()}/save")))
        self.write("games/retroarch/saves/Nestopia/Some Game [!].srm", b"mine")
        self.assertEqual(self.read(f"games/moments/{self.take()}/save"), b"mine")

    def test_a_moment_is_played_away_from_the_saves_of_the_player(self):
        argv = moments.command(self.take())
        self.assertEqual(argv[-1], self.rom)
        with open(argv[argv.index("--appendconfig") + 1], encoding="utf-8") as f:
            settings = dict(line.strip().replace('"', "").split(" = ") for line in f)
        self.assertTrue(settings["savefile_directory"].startswith(config.RUN_DIR))
        self.assertTrue(settings["savestate_directory"].startswith(config.RUN_DIR))
        self.assertEqual(settings["config_save_on_exit"], "false")
        self.assertEqual(self.read("run/moment/states/Some Game [!].state.auto"), b"state")
        self.assertEqual(self.read("run/moment/saves/Some Game [!].srm"), b"progress")

    def test_a_moment_of_a_moment(self):
        first = self.take()
        moments.command(first)
        second = self.take(Emulator(self.path("run/moment/states"), b"later"), moments.PREFIX + first)
        self.assertEqual(self.read(f"games/moments/{second}/state"), b"later")
        self.assertEqual({m["app"] for m in moments.listing()["moments"]}, {APP})

    def test_nothing_is_left_when_the_emulator_does_not_answer(self):
        with patch.object(moments, "ANSWER_SECONDS", 0.3), self.assertRaises(moments.MomentError):
            self.take(Emulator(self.states, None))
        self.assertEqual(os.listdir(self.path("games/moments")), [])
        moments.reserve()
        moments.clean()
        self.assertEqual(os.listdir(self.path("games/moments")), [])

    def test_a_full_disk_is_left_alone(self):
        with patch.object(moments, "KEEP_FREE", 1 << 80), self.assertRaisesRegex(OSError, "almost full"):
            moments.reserve()
        self.assertEqual(os.listdir(self.path("games/moments")), [])

    def test_names_cannot_leave_the_folder(self):
        for moment in ("../saves", "", None, "0123", 5):
            for action in (moments.delete, moments.command, moments.shared):
                with self.subTest(moment=moment), self.assertRaises(moments.MomentError):
                    action(moment)
        for key in ("", ".", "../x.y", None):
            self.assertIsNone(moments.opened(key))

    def test_a_link_works_until_it_is_ended(self):
        moment = self.take()
        self.assertIsNone(moments.opened(f"{moment}."))
        key = moments.share(moment, True)["key"]
        self.assertEqual(moments.share(moment, True)["key"], key)
        self.assertEqual(moments.opened(key), moment)
        moments.share(moment, False)
        self.assertIsNone(moments.opened(key))
        self.assertNotEqual(moments.share(moment, True)["key"], key)


if __name__ == "__main__":
    unittest.main()
