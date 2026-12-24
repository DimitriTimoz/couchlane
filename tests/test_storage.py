import io
import os
import subprocess
import shutil
import tarfile
import threading
import unittest
import zipfile
from unittest.mock import patch

from helpers import SandboxTest
from kyber_gaming import archives, config, storage, uploads
from kyber_gaming.storage import StorageError


class PathTest(SandboxTest):
    def test_paths_inside_storage(self):
        roms, bios = config.ROMS_DIR, config.BIOS_DIR
        for given, full, rel in [
            ("", roms, ""), ("/", roms, ""), ("roms", roms, ""),
            ("/ps1/a.bin", f"{roms}/ps1/a.bin", "ps1/a.bin"),
            ("roms/ps1", f"{roms}/ps1", "ps1"),
            (f"{roms}/ps1/a.bin", f"{roms}/ps1/a.bin", "ps1/a.bin"),
            ("bios", bios, "bios"), ("bios/x.bin", f"{bios}/x.bin", "bios/x.bin"),
            (f"{bios}/x.bin", f"{bios}/x.bin", "bios/x.bin"),
            ("ps1/100% %2F.bin", f"{roms}/ps1/100% %2F.bin", "ps1/100% %2F.bin"),
        ]:
            with self.subTest(given):
                self.assertEqual(storage.resolve(given), (full, rel))

    def test_traversal_is_rejected(self):
        for bad in ["../x", "ps1/../../x", "bios/../../x", "....//x", "..\\..\\x", "a\x00b", None]:
            with self.subTest(bad), self.assertRaises(StorageError):
                storage.resolve(bad)

    def test_symlinks_cannot_leave_storage(self):
        self.write("secret/file", b"secret")
        os.symlink(self.path("secret"), self.path("games/roms/out"))
        with self.assertRaises(StorageError):
            storage.resolve("out/file")
        with self.assertRaises(StorageError):
            storage.browse("out")
        storage.delete("out")
        self.assertEqual(self.read("secret/file"), b"secret")

    def test_names_keep_accents_and_brackets(self):
        self.assertEqual(storage.safe_name("Pokémon [v1.0] (Été) & co.nsp"), "Pokémon [v1.0] (Été) & co.nsp")
        self.assertEqual(storage.safe_name("../../etc/passwd"), "passwd")
        self.assertEqual(storage.safe_name(".."), "")
        self.assertLessEqual(len(storage.safe_name("é" * 400).encode()), 240)


class FolderTest(SandboxTest):
    def test_create_browse_delete(self):
        storage.create_folder("", "Jeux [Été]")
        self.write("games/roms/Jeux [Été]/a.nsp", b"12345")
        listing = storage.browse("Jeux [Été]")
        self.assertEqual(listing["files"][0]["size"], 5)
        self.assertEqual(listing["parent_path"], "")
        os.chmod(self.path("games/roms/Jeux [Été]/a.nsp"), 0o400)
        os.chmod(self.path("games/roms/Jeux [Été]"), 0o500)
        storage.delete("Jeux [Été]")
        self.assertEqual(storage.browse("")["folders"], [])

    def test_invalid_folder_names(self):
        for bad in ["../x", "a/b", "", "..", None]:
            with self.subTest(bad), self.assertRaises(StorageError):
                storage.create_folder("", bad)

    def test_roots_cannot_be_deleted(self):
        for root in ["", "/", "roms", "bios", None, config.ROMS_DIR]:
            with self.subTest(root), self.assertRaises(StorageError):
                storage.delete(root)

    def test_broken_link_is_listed_and_deletable(self):
        os.symlink("/nowhere", self.path("games/roms/broken"))
        self.assertEqual(storage.browse("")["files"][0]["size_formatted"], "unreadable")
        storage.delete("broken")
        self.assertFalse(os.path.lexists(self.path("games/roms/broken")))

    def test_only_key_files_are_mirrored(self):
        storage.mirror_key(self.write("games/roms/prod.keys"))
        storage.mirror_key(self.write("games/roms/monkey island.iso"))
        self.assertEqual(os.listdir(config.KEY_DIRS[0]), ["prod.keys"])
        storage.delete("prod.keys")
        self.assertEqual(os.listdir(config.KEY_DIRS[0]), [])


class UploadTest(SandboxTest):
    def setUp(self):
        super().setUp()
        uploads._sessions.clear()

    def send(self, data, index=0, chunks=1, size=None, offset=0, upload="u1", name="game.iso", folder="ps2", length=None):
        return uploads.save_chunk(upload, name, folder, index, chunks, len(data) if size is None else size,
                                  offset, io.BytesIO(data), len(data) if length is None else length)

    def test_parallel_chunks_out_of_order(self):
        parts = [os.urandom(5000) for _ in range(8)]
        results = []
        threads = [threading.Thread(target=lambda i=i: results.append(
            self.send(parts[i], i, 8, 40000, i * 5000))) for i in reversed(range(8))]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual([r["status"] for r in results].count("completed"), 1)
        self.assertEqual(self.read("games/roms/ps2/game.iso"), b"".join(parts))
        self.assertEqual(os.listdir(config.UPLOAD_DIR), [])

    def test_truncated_chunk_keeps_the_existing_file(self):
        self.write("games/roms/ps2/game.iso", b"original")
        with self.assertRaises(StorageError):
            self.send(b"abc", size=1000, length=1000)
        self.assertEqual(self.read("games/roms/ps2/game.iso"), b"original")
        # The same chunk can be sent again.
        self.assertEqual(self.send(b"x" * 1000)["status"], "completed")
        self.assertEqual(self.read("games/roms/ps2/game.iso"), b"x" * 1000)

    def test_missing_bytes_are_never_reported_as_complete(self):
        with self.assertRaises(StorageError):
            self.send(b"0123456789", size=1000)
        self.assertFalse(os.path.exists(self.path("games/roms/ps2/game.iso")))

    def test_invalid_metadata(self):
        for values in [dict(chunks=0), dict(index=2), dict(size=0), dict(offset=10 ** 12), dict(upload="../x"),
                       dict(offset=-1)]:
            with self.subTest(values), self.assertRaises(StorageError):
                self.send(b"abcd", **{"size": 4, **values})

    def test_an_identifier_cannot_be_reused_for_another_file(self):
        self.send(b"ab", 0, 2, 4)
        with self.assertRaises(StorageError):
            self.send(b"cd", 1, 2, 4, 2, name="other.iso")

    def test_disk_space_is_checked_first(self):
        with patch("kyber_gaming.uploads.shutil.disk_usage") as usage:
            usage.return_value.free = 1000
            with self.assertRaisesRegex(StorageError, "disk space"):
                self.send(b"abcd")

    def test_leftovers_of_a_previous_run_are_removed(self):
        self.write("games/.uploads/old/data.part")
        self.send(b"ab", 0, 2, 4)
        uploads.clean_stale()
        self.assertEqual(os.listdir(config.UPLOAD_DIR), ["u1"])

    def test_cancel(self):
        self.send(b"ab", 0, 2, 4)
        uploads.cancel("u1")
        self.assertEqual(os.listdir(config.UPLOAD_DIR), [])


@unittest.skipUnless(shutil.which("7z") or shutil.which("7zz"), "7-Zip is not installed")
class ArchiveTest(SandboxTest):
    def zip(self, name, files):
        path = self.path("games/roms", name)
        with zipfile.ZipFile(path, "w") as z:
            for key, value in files.items():
                z.writestr(key, value)
        return path

    def test_formats(self):
        self.zip("a.zip", {"dir/é.txt": "zip"})
        with tarfile.open(self.path("games/roms/b.tar.gz"), "w:gz") as t:
            info = tarfile.TarInfo("tar.txt")
            info.size = 3
            t.addfile(info, io.BytesIO(b"tar"))
        self.write("games/roms/plain.bin", b"plain")
        subprocess.run(["gzip", self.path("games/roms/plain.bin")], check=True)
        for name in ("a.zip", "b.tar.gz", "plain.bin.gz"):
            self.assertEqual(archives.extract(name)["status"], "ok", name)
        self.assertEqual(self.read("games/roms/dir/é.txt"), b"zip")
        self.assertEqual(self.read("games/roms/tar.txt"), b"tar")
        self.assertEqual(self.read("games/roms/plain.bin"), b"plain")
        self.assertFalse([f for f in os.listdir(config.ROMS_DIR) if f.startswith(".kyber")])

    def test_archives_cannot_write_elsewhere(self):
        self.zip("evil.zip", {"../../escaped.txt": "x"})
        try:
            archives.extract("evil.zip")
        except StorageError:
            pass
        self.assertFalse(os.path.exists(self.path("escaped.txt")))
        self.assertFalse(os.path.exists(self.path("games/escaped.txt")))

    def test_links_are_rejected(self):
        with tarfile.open(self.path("games/roms/link.tar"), "w") as t:
            info = tarfile.TarInfo("link")
            info.type, info.linkname = tarfile.SYMTYPE, "/etc/passwd"
            t.addfile(info)
        with self.assertRaises(StorageError):
            archives.extract("link.tar")
        self.assertFalse(os.path.lexists(self.path("games/roms/link")))

    def test_damaged_archive_leaves_nothing_behind(self):
        self.write("games/roms/bad.zip", b"not an archive")
        with self.assertRaises(StorageError):
            archives.extract("bad.zip", delete_archive=True)
        self.assertEqual(os.listdir(config.ROMS_DIR), ["bad.zip"])


if __name__ == "__main__":
    unittest.main()
