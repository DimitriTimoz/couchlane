import os
import unittest
from unittest.mock import patch

from helpers import SandboxTest
from kyber_gaming import config, library, roms, session


class RomTest(SandboxTest):
    def setUp(self):
        super().setUp()
        patcher = patch.object(roms, "SYSTEM_CORES", self.path("cores"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def add(self, path, text="x"):
        path = os.path.join(config.GAMES_DIR, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def found(self):
        library._CACHE.clear()
        return {game["name"]: game for game in library.games()}

    def test_titles(self):
        for name, expected in (
            ("Some_Game (Europe) (En,Fr) [!].sfc", "Some Game"), ("Story, The - Part 2 (USA).nes", "The Story - Part 2"),
            ("Long Tale (USA) (Disc 2).cue", "Long Tale, disc 2"), ("[Game] Karts [v1.8][0400].xci", "Karts"), ("(1).gb", "(1)"),
        ):
            self.assertEqual(roms.title(name), expected)

    def test_a_console_needs_a_core(self):
        path = self.add("roms/snes/deep/Some Game (Europe).sfc")
        self.add("roms/snes/readme.txt")
        self.add("roms/snes/empty.sfc", "")
        self.assertEqual(self.found(), {})
        with patch.object(roms, "SYSTEM_CORES", self.path("cores")):
            os.makedirs(self.path("cores"))
            open(self.path("cores/snes9x_libretro.so"), "w", encoding="utf-8").close()
            game = self.found()["Some Game"]
            self.assertEqual((game["store"], game["launcher"], game["cover"]), ("snes", "retroarch", False))
            self.assertEqual(library.command(game["id"])[-2:], [self.path("cores/snes9x_libretro.so"), os.path.realpath(path)])
            # A core that the user downloaded is preferred.
            own = self.add("retroarch/cores/snes9x_libretro.so")
            self.assertEqual(library.command(self.found()["Some Game"]["id"])[-2], own)
        self.assertIsInstance(session.profile_of(game["id"]), session.Rom)

    def test_switch_games_and_covers(self):
        path = self.add("roms/eglantine/games/Karts [0100].nsp")
        cover = self.add("roms/eglantine/games/Karts [0100].jpg")
        self.add("roms/eglantine/updates/Karts update.nsp")
        os.symlink("eglantine/games", os.path.join(config.ROMS_DIR, "switch"))
        self.assertEqual(list(self.found()), ["Karts"])
        game = self.found()["Karts"]
        self.assertEqual(library.artwork(game["id"], "cover"), os.path.realpath(cover))
        self.assertEqual(library.command(game["id"])[1:], ["-f", "-g", os.path.realpath(path)])

    def test_discs_of_a_playlist_are_one_game(self):
        self.add("retroarch/cores/mednafen_psx_libretro.so")
        for i in (1, 2):
            self.add(f"roms/ps1/Tale (Disc {i}).cue")
            self.add(f"roms/ps1/Tale (Disc {i}).bin")
        self.assertEqual(set(self.found()), {"Tale, disc 1", "Tale, disc 2"})
        self.add("roms/ps1/Tale.m3u", "Tale (Disc 1).cue\nTale (Disc 2).cue\n")
        self.assertEqual(set(self.found()), {"Tale"})


if __name__ == "__main__":
    unittest.main()
