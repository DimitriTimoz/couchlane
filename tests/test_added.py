"""Games that come from no store."""

import http.server
import io
import os
import struct
import subprocess
import tarfile
import threading
import time
import unittest
import zipfile
from unittest.mock import patch

from helpers import SandboxTest
from kyber_gaming import added, archives, config, library, programs, storage

WINDOWS = b"MZ" + bytes(200)


def elf(library=False):
    header = b"\x7fELF\x02\x01\x01" + bytes(9) + struct.pack("<HHIQQQIHHHHHH", 3, 62, 1, 0, 64, 0, 0, 64, 56, 1, 0, 0, 0)
    return header + struct.pack("<I", 1 if library else 3) + bytes(52)


class ProgramTest(SandboxTest):
    def best(self, name="Some Game", windows=False):
        found = programs.find(self.path("game"), name, windows)
        return found[0]["path"] if found else None

    def test_titles(self):
        for name, expected in (
            ("KSA_linux-x64_v2025.11.4.2733.tar.gz", "KSA"), ("setup_some_game_1.2.3_(64bit).exe", "Some Game"),
            ("Some-Game-2-win64.zip", "Some Game 2"), ("SomeGame.v1.0.7z", "SomeGame"), ("1234.zip", "1234"),
            ("openttd-16.0-linux-generic-amd64.tar.xz", "Openttd"), ("Portal 2.zip", "Portal 2"),
        ):
            self.assertEqual(programs.title(name), expected, name)

    def test_the_game_is_found_among_its_tools(self):
        for name, data in (("KSA", elf()), ("createdump", elf()), ("Brutal.Monitor.Subprocess", elf()), ("libfoo.so", elf(True)),
                           ("engine", elf(True)), ("Brutal.dll", WINDOWS), ("notes", b"text"), ("tools/fix.sh", b"#!/bin/sh")):
            self.write(f"game/{name}", data)
        self.assertEqual(self.best("Kitten Space Agency"), "KSA")
        self.assertNotIn("engine", [p["path"] for p in programs.find(self.path("game"))])

    def test_windows_games(self):
        for name in ("SomeGame.exe", "UnityCrashHandler64.exe", "SomeGame_Data/x.exe", "_Redist/vcredist_x64.exe", "unins000.exe",
                     "setup.exe"):
            self.write(f"game/{name}", WINDOWS)
        self.assertEqual(self.best(), "SomeGame.exe")
        found = {p["path"]: p for p in programs.find(self.path("game"))}
        self.assertTrue(found["setup.exe"]["installer"])
        self.assertFalse(found["unins000.exe"]["installer"])
        self.assertFalse(found["unins000.exe"]["likely"])

    def test_a_shortcut_shows_the_game_after_an_installer(self):
        self.write("game/Program Files/Studio/bin/zz.exe", WINDOWS)
        self.write("game/Program Files/Studio/aa.exe", WINDOWS)
        self.write("game/windows/notepad.exe", WINDOWS)
        self.write("game/ProgramData/Microsoft/Windows/Start Menu/Programs/G.lnk",
                   b"L\0\0\0C:\\Program Files\\Studio\\bin\\zz.exe\0")
        self.assertEqual(self.best(windows=True), "Program Files/Studio/bin/zz.exe")
        self.assertEqual(len(programs.find(self.path("game"), windows=True)), 2)


class Site(http.server.BaseHTTPRequestHandler):
    data, cut = os.urandom(3_000_000), False

    def do_GET(self):
        if self.path == "/page":
            return self.answer(200, b"<html>", "text/html")
        start = int(self.headers.get("Range", "bytes=0-")[6:-1])
        body = self.data[start:]
        self.send_response(206 if start else 200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition", 'attachment; filename="../Some Game.zip"')
        self.send_header("ETag", '"1"')
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.cut and not start:
            body = body[:1_200_000]
        self.wfile.write(body)
        self.close_connection = True

    def answer(self, code, body, kind):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class AddedTest(SandboxTest):
    def setUp(self):
        super().setUp()
        os.makedirs(self.path("games/downloads"))
        added._jobs.clear()
        library._CACHE.clear()
        for target in (patch.object(archives, "MIN_FREE", 0), patch.object(added, "prepare_windows", lambda *_: None)):
            target.start()
            self.addCleanup(target.stop)

    def wait(self, info):
        job = added._jobs[info["id"]]
        end = time.monotonic() + 20
        while not job.done and time.monotonic() < end:
            time.sleep(0.01)
        self.assertTrue(job.done)
        return job

    def tar(self, name, files, links=()):
        with tarfile.open(self.path("games/downloads", name), "w:gz") as archive:
            for path, data in files.items():
                member = tarfile.TarInfo(path)
                member.size, member.mode = len(data), 0o644
                archive.addfile(member, io.BytesIO(data))
            for path, target in links:
                member = tarfile.TarInfo(path)
                member.type, member.linkname = tarfile.SYMTYPE, target
                archive.addfile(member)

    def game(self, game_id):
        library._CACHE.clear()
        return next((g for g in library.games() if g["id"] == game_id), None)

    def install(self, name="KSA.tar.gz", title="KSA", update=None):
        return self.wait(added.install(name, title, update))

    def test_an_archive_becomes_a_game(self):
        self.tar("KSA.tar.gz", {"KSA-1/KSA": elf(), "KSA-1/libx.so.1": elf(True), "KSA-1/data.txt": b"1"}, [("KSA-1/libx.so", "libx.so.1")])
        job = self.install()
        self.assertIsNone(job.error)
        game = self.game("own-ksa")
        self.assertEqual((game["name"], game["installed"], game["setup"], game["store"]), ("KSA", True, False, "own"))
        self.assertEqual(library.command("own-ksa"), ["/usr/local/bin/kyber-gaming", "run-added", "own-ksa"])
        self.assertTrue(os.access(self.path("games/added/ksa/files/KSA"), os.X_OK))
        self.assertTrue(os.path.islink(self.path("games/added/ksa/files/libx.so")))
        with self.assertRaises(storage.StorageError):
            added.install("KSA.tar.gz", "KSA")

    def test_an_update_keeps_saves_and_choices(self):
        self.tar("KSA.tar.gz", {"KSA-1/KSA": elf(), "KSA-1/other": elf(), "KSA-1/data.txt": b"1"})
        self.install()
        added.change("own-ksa", {"program": "files:other", "arguments": "--fast 'a b'"})
        self.write("games/added/ksa/files/save.dat", b"mine")
        self.tar("KSA-2.tar.gz", {"KSA-2/KSA": elf(), "KSA-2/other": elf(), "KSA-2/data.txt": b"2"})
        self.assertIsNone(self.install("KSA-2.tar.gz", None, "own-ksa").error)
        self.assertEqual(self.read("games/added/ksa/files/data.txt"), b"2")
        self.assertEqual(self.read("games/added/ksa/files/save.dat"), b"mine")
        self.assertEqual(added.read("own-ksa")["program"], "files:other")

    def test_archives_cannot_leave_their_folder(self):
        for files, links in (({"../evil": b"x", "game": elf()}, ()), ({"game": elf()}, [("out", "/etc/passwd")]),
                             ({"game": elf()}, [("out", "../../../../x")])):
            self.tar("bad.tar.gz", files, links)
            job = self.install("bad.tar.gz", "Bad")
            self.assertTrue(job.error)
            self.assertIsNone(self.game("own-bad"))
        self.assertFalse(os.path.exists(self.path("games/added/evil")))
        self.assertEqual(os.listdir(self.path("games/added")), [])

    def test_a_file_without_a_program_is_refused(self):
        self.tar("music.tar.gz", {"a.mp3": b"x"})
        self.assertIn("no program", self.install("music.tar.gz", "Music").error)
        self.assertFalse(os.path.exists(self.path("games/added/music")))

    @unittest.skipUnless(archives.seven_zip(), "needs 7-Zip")
    def test_zip(self):
        with zipfile.ZipFile(self.path("games/downloads/Some Game.zip"), "w") as archive:
            archive.writestr("Some Game/Game.exe", WINDOWS)
        self.assertIsNone(self.install("Some Game.zip", "Some Game").error)
        self.assertEqual(added.read("own-some-game")["program"], "files:Game.exe")

    def test_an_installer_is_run_then_forgotten(self):
        self.write("games/downloads/setup_some_game_1.0.exe", WINDOWS)
        self.assertIsNone(self.install("setup_some_game_1.0.exe", "Some Game").error)
        self.assertTrue(self.game("own-some-game")["setup"])
        self.assertTrue(added.is_setup("own-some-game"))

        def installer(argv, **options):
            self.assertEqual(argv, [added.UMU, self.path("games/downloads/setup_some_game_1.0.exe")])
            self.write("games/added/some-game/prefix/drive_c/Games/Some/SomeGame.exe", WINDOWS)
            return unittest.mock.Mock()
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        with patch.object(subprocess, "Popen", installer), patch.object(added.signal, "signal"):
            self.assertEqual(added.run("own-some-game"), 0)
        self.assertEqual(added.read("own-some-game")["program"], "windows:Games/Some/SomeGame.exe")
        self.assertFalse(self.game("own-some-game")["setup"])
        with patch.object(os, "execve", side_effect=SystemExit) as execute:
            added.change("own-some-game", {"arguments": "-w 'a b'"})
            with self.assertRaises(SystemExit):
                added.run("own-some-game")
            self.assertEqual(execute.call_args[0][1][1:], [self.path("games/added/some-game/prefix/drive_c/Games/Some/SomeGame.exe"), "-w", "a b"])

    def test_a_folder_of_the_server_stays_where_it_is(self):
        self.write("games/ksa/KSA", elf())
        self.write("games/steam/thing", elf())
        self.write("games/pictures/a.png")
        self.assertEqual([f["name"] for f in added.folders()["folders"]], ["ksa"])
        for bad in ("steam", "../home", "pictures"):
            with self.assertRaises(storage.StorageError):
                added.adopt(bad, "Bad")
        self.assertIsNone(self.wait(added.adopt("ksa", "Kitten Space Agency")).error)
        self.assertEqual(added.folders()["folders"], [])
        self.assertTrue(self.game("own-kitten-space-agency")["installed"])
        added.remove("own-kitten-space-agency")
        self.assertIsNone(self.game("own-kitten-space-agency"))
        self.assertTrue(os.path.exists(self.path("games/ksa/KSA")))

    def test_only_its_own_programs(self):
        self.tar("KSA.tar.gz", {"KSA": elf()})
        self.install()
        os.symlink("/bin/sh", self.path("games/added/ksa/files/sh"))
        for bad in ("files:../game.json", "files:/bin/sh", "files:sh", "home:x", "", "files:", None, 3):
            with self.assertRaises(storage.StorageError):
                added.locate("own-ksa", added.read("own-ksa"), bad)
        for bad in ("own-../ksa", "own-", "steam-1", None, "own-KSA"):
            with self.assertRaises(storage.StorageError):
                added.read(bad)
        with self.assertRaises(storage.StorageError):
            added.change("own-ksa", {"arguments": "'"})

    def test_covers(self):
        self.tar("KSA.tar.gz", {"KSA": elf()})
        self.install()
        picture = b"\x89PNG" + bytes(20)
        self.write("games/downloads/a.png", picture)
        added.set_cover("own-ksa", "a.png")
        self.assertFalse(os.path.exists(self.path("games/downloads/a.png")))
        self.game("own-ksa")
        self.assertEqual(library.artwork("own-ksa", "cover"), self.path("games/added/ksa/cover.png"))
        self.write("games/downloads/a.svg", b"<svg/>")
        with self.assertRaises(storage.StorageError):
            added.set_cover("own-ksa", "a.svg")

    def test_downloads(self):
        site = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=site.serve_forever, daemon=True).start()
        self.addCleanup(site.server_close)
        self.addCleanup(site.shutdown)
        address = f"http://127.0.0.1:{site.server_port}"
        for cut, name in ((False, "Some Game.zip"), (True, "Some Game (2).zip")):
            with patch.object(Site, "cut", cut):
                self.assertIsNone(self.wait(added.download(address + "/x")).error)
            self.assertEqual(self.read(f"games/downloads/{name}"), Site.data)
        self.assertIn("page", self.wait(added.download(address + "/page")).error)
        for bad in ("ftp://x/y", "file:///etc/passwd", "", None, "https://", "https://a b"):
            with self.assertRaises(storage.StorageError):
                added.download(bad)
        found = {f["name"]: f for f in added.listing()["downloads"]}
        self.assertEqual(set(found), {"Some Game.zip", "Some Game (2).zip"})
        self.assertTrue(found["Some Game.zip"]["installable"])
        for bad in ("../roms", ".hidden", "none"):
            with self.assertRaises(storage.StorageError):
                added.delete_download(bad)

    def test_uploads_reach_the_downloads(self):
        self.assertEqual(storage.resolve("@downloads/x.zip")[0], self.path("games/downloads/x.zip"))
        with self.assertRaises(storage.StorageError):
            storage.resolve("@downloads/../added")
        with self.assertRaises(storage.StorageError):
            storage.delete("@downloads")

    def test_what_was_interrupted_is_removed(self):
        self.write("games/added/.new-1/files/x")
        self.write("games/added/half/prefix/x")
        self.write("games/added/mine/game.json", '{"name": "Mine"}')
        self.write("games/downloads/.1.kyber-part")
        added.clean()
        self.assertEqual(os.listdir(self.path("games/added")), ["mine"])
        self.assertEqual(os.listdir(self.path("games/downloads")), [])


if __name__ == "__main__":
    unittest.main()
