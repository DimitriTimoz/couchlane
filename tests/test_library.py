import hashlib
import json
import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from helpers import SandboxTest
from kyber_gaming import library


def _manifest(appid, name, state_flags=4, size=1000, last_played=0, to_dl=0, dl=0, installdir=""):
    lines = [
        '"AppState"',
        "{",
        f'\t"appid"\t\t"{appid}"',
        '\t"Universe"\t\t"1"',
        f'\t"name"\t\t"{name}"',
        f'\t"StateFlags"\t\t"{state_flags}"',
        f'\t"installdir"\t\t"{installdir or name}"',
        f'\t"LastPlayed"\t\t"{last_played}"',
        f'\t"SizeOnDisk"\t\t"{size}"',
        f'\t"BytesToDownload"\t\t"{to_dl}"',
        f'\t"BytesDownloaded"\t\t"{dl}"',
        "}",
    ]
    return "\n".join(lines) + "\n"


def _library_folders(paths):
    entries = []
    for idx, path in enumerate(paths):
        entries.append(f'\t"{idx}"\n\t{{\n\t\t"path"\t\t"{path}"\n\t}}')
    return '"libraryfolders"\n{\n' + "\n".join(entries) + "\n}\n"


def _localconfig(apps, user_key="UserLocalConfigStore", software_key="Software",
                 valve_key="Valve", steam_key="Steam", apps_key="apps"):
    body = []
    for appid, info in apps.items():
        fields = "\n".join(f'\t\t\t\t\t\t"{k}"\t\t"{v}"' for k, v in info.items())
        body.append(f'\t\t\t\t\t"{appid}"\n\t\t\t\t\t{{\n{fields}\n\t\t\t\t\t}}')
    return (
        f'"{user_key}"\n{{\n'
        f'\t"{software_key}"\n\t{{\n'
        f'\t\t"{valve_key}"\n\t\t{{\n'
        f'\t\t\t"{steam_key}"\n\t\t\t{{\n'
        f'\t\t\t\t"{apps_key}"\n\t\t\t\t{{\n'
        + "\n".join(body)
        + "\n\t\t\t\t}\n\t\t\t}\n\t\t}\n\t}\n}\n"
    )


def _url_hash(url):
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


class VdfParserTest(unittest.TestCase):
    def test_nested_comments_escapes_and_unquoted(self):
        text = (
            "// header comment\r\n"
            '"AppState"\r\n'
            "{\r\n"
            '\t"name"\t"Line1\\n\\"Quoted\\"\\\\End"\t// inline comment\r\n'
            "\tappid 440\r\n"
            '\t"nested" { "a" "1" }\r\n'
            '\t"nested" { "b" "2" }\r\n'
            "}\r\n"
        )
        parsed = library._parse_vdf(text)
        state = parsed["AppState"]
        self.assertEqual(state["name"], 'Line1\n"Quoted"\\End')
        self.assertEqual(state["appid"], "440")
        self.assertEqual(state["nested"], {"a": "1", "b": "2"})

    def test_malformed_and_deeply_nested(self):
        for bad in (
            '"unterminated',
            '"a" { "b" "1"',
            '"a" "1" }',
            "{ }",
            '"a" { } }',
            '"a" { "b" }',
            '"a" { ' * 100 + '"x" "1"' + " }" * 100,
        ):
            self.assertIsNone(library._parse_vdf(bad), bad)


class SteamLibraryTest(SandboxTest):
    def _steam(self, rel="home/.steam/debian-installation"):
        return rel

    def test_empty_home(self):
        self.assertEqual(library.games(), [])
        self.assertIsNone(library.command("steam-440"))
        self.assertIsNone(library.artwork("steam-440", "cover"))

    def test_games_sorting_and_alt_root(self):
        alt = "home/.local/share/Steam"
        self.write(f"{alt}/steamapps/appmanifest_440.acf",
                   _manifest(440, "Team Fortress 2", size=2000, last_played=100))
        self.write(f"{alt}/steamapps/appmanifest_570.acf",
                   _manifest(570, "Dota 2", size=3000, last_played=500))
        self.write(f"{alt}/steamapps/appmanifest_620.acf",
                   _manifest(620, "alpha game", size=1000, last_played=0))
        self.write(f"{alt}/steamapps/appmanifest_730.acf",
                   _manifest(730, "Beta Game", size=4000, last_played=0))

        items = library.games()
        self.assertEqual([g["id"] for g in items], ["steam-570", "steam-440", "steam-620", "steam-730"])
        dota = items[0]
        self.assertEqual(dota, {
            "id": "steam-570",
            "store": "steam",
            "name": "Dota 2",
            "size": 3000,
            "last_played": 500,
            "seconds": 0,
            "installed": True,
            "progress": None,
            "cover": False,
            "hero": False,
            "launcher": "steam",
        })
        self.assertEqual(
            library.command("steam-570"),
            ["/usr/games/steam", "-silent", "steam://rungameid/570"],
        )

    def test_tools_excluded(self):
        root = self._steam()
        tools = [
            (228980, "Anything Renamed", "Steamworks Shared"),
            (228981, "Steamworks Common Redistributables", "other"),
            (228982, "Steamworks shared", "other"),
            (1391110, "Steam Linux Runtime 2.0 (soldier)", "SteamLinuxRuntime_soldier"),
            (1628350, "Steam Linux Runtime 3.0 (sniper)", "SteamLinuxRuntime_sniper"),
            (1493710, "Proton Experimental", "Proton - Experimental"),
            (2805730, "Proton 9.0 (Beta)", "Proton 9.0"),
            (1826330, "Proton EasyAntiCheat Runtime", "Proton EasyAntiCheat Runtime"),
            (1161040, "Proton BattlEye Runtime", "Proton BattlEye Runtime"),
            (9999991, "GE-Proton9-20", "GE-Proton9-20"),
            (9999992, "Proton-8.0", "Proton-8.0"),
        ]
        for appid, name, installdir in tools:
            self.write(f"{root}/steamapps/appmanifest_{appid}.acf",
                       _manifest(appid, name, installdir=installdir))
        self.write(f"{root}/steamapps/appmanifest_413150.acf", _manifest(413150, "Stardew Valley"))

        self.assertEqual([g["id"] for g in library.games()], ["steam-413150"])

    def test_duplicate_symlinked_roots_and_libraries(self):
        alt = "home/.local/share/Steam"
        extra = "games/steam"
        self.write(f"{alt}/steamapps/appmanifest_440.acf", _manifest(440, "Team Fortress 2"))
        self.write(f"{extra}/steamapps/appmanifest_1086940.acf", _manifest(1086940, "Baldur's Gate 3"))

        # Symlink debian-installation -> .local/share/Steam and games/steam-link -> games/steam
        os.makedirs(self.path("home/.steam"), exist_ok=True)
        os.symlink(self.path(alt), self.path("home/.steam/debian-installation"))
        os.symlink(self.path(extra), self.path("games/steam-link"))

        self.write(f"{alt}/steamapps/libraryfolders.vdf",
                   _library_folders([self.path(alt), self.path(extra), self.path("games/steam-link")]))

        items = library.games()
        self.assertEqual([g["id"] for g in items], ["steam-1086940", "steam-440"])

    def test_legacy_libraryfolders_and_config_location(self):
        root = self._steam()
        extra = "games/steam-legacy"
        self.write(f"{extra}/steamapps/appmanifest_292030.acf", _manifest(292030, "The Witcher 3"))
        self.write(
            f"{root}/config/libraryfolders.vdf",
            f'"LibraryFolders"\n{{\n\t"TimeNextStatsReport"\t"123"\n\t"1"\t"{self.path(extra)}"\n}}\n',
        )
        self.assertEqual([g["id"] for g in library.games()], ["steam-292030"])

    def test_downloads_and_updates_progress(self):
        root = self._steam()
        self.write(f"{root}/steamapps/appmanifest_100.acf",
                   _manifest(100, "Installing", state_flags=1026, to_dl=1000, dl=420))
        self.write(f"{root}/steamapps/appmanifest_101.acf",
                   _manifest(101, "Queued", state_flags=1026, to_dl=0, dl=0))
        self.write(f"{root}/steamapps/appmanifest_102.acf",
                   _manifest(102, "Updating", state_flags=4 | 1024, to_dl=1000, dl=250))
        self.write(f"{root}/steamapps/appmanifest_103.acf",
                   _manifest(103, "Finished Update", state_flags=4, to_dl=1000, dl=1000))
        self.write(f"{root}/steamapps/appmanifest_104.acf",
                   _manifest(104, "Partial Update", state_flags=4, to_dl=1000, dl=500))

        by_id = {g["id"]: g for g in library.games()}
        self.assertFalse(by_id["steam-100"]["installed"])
        self.assertEqual(by_id["steam-100"]["progress"], 42)
        self.assertIsNone(library.command("steam-100"))

        self.assertFalse(by_id["steam-101"]["installed"])
        self.assertEqual(by_id["steam-101"]["progress"], 0)
        self.assertIsNone(library.command("steam-101"))

        self.assertTrue(by_id["steam-102"]["installed"])
        self.assertEqual(by_id["steam-102"]["progress"], 25)
        self.assertIsNotNone(library.command("steam-102"))

        self.assertTrue(by_id["steam-103"]["installed"])
        self.assertIsNone(by_id["steam-103"]["progress"])

        self.assertTrue(by_id["steam-104"]["installed"])
        self.assertEqual(by_id["steam-104"]["progress"], 50)

    def test_playtime_case_insensitive_and_multi_user(self):
        root = self._steam()
        self.write(f"{root}/steamapps/appmanifest_440.acf", _manifest(440, "TF2", last_played=100))
        self.write(
            f"{root}/userdata/12345/config/localconfig.vdf",
            _localconfig(
                {"440": {"lastplayed": 900, "playtime": 35, "Playtime2wks": 5}},
                user_key="userlocalconfigstore",
                software_key="software",
                valve_key="VALVE",
                steam_key="steam",
                apps_key="APPS",
            ),
        )
        self.write(
            f"{root}/userdata/67890/config/localconfig.vdf",
            _localconfig({"440": {"LastPlayed": 400, "Playtime": 120}}),
        )
        game = library.games()[0]
        self.assertEqual(game["last_played"], 900)
        self.assertEqual(game["seconds"], 120 * 60)

    def test_artwork_layouts_fallback_and_custom_art(self):
        root = self._steam()
        # Direct layout
        self.write(f"{root}/steamapps/appmanifest_1.acf", _manifest(1, "Direct"))
        direct_cover = self.write(f"{root}/appcache/librarycache/1/library_600x900.jpg", b"c1")
        direct_hero = self.write(f"{root}/appcache/librarycache/1/library_hero.jpg", b"h1")

        # Hash subfolder layout (one level deep)
        self.write(f"{root}/steamapps/appmanifest_2.acf", _manifest(2, "Hashed"))
        hash_cover = self.write(f"{root}/appcache/librarycache/2/abcdef1234/library_capsule.jpg", b"c2")
        hash_hero = self.write(f"{root}/appcache/librarycache/2/9999/library_hero.jpg", b"h2")

        # Legacy flat layout
        self.write(f"{root}/steamapps/appmanifest_3.acf", _manifest(3, "Legacy"))
        legacy_cover = self.write(f"{root}/appcache/librarycache/3_library_600x900.jpg", b"c3")

        # Header fallback when no portrait exists (must NOT fall back to hero)
        self.write(f"{root}/steamapps/appmanifest_4.acf", _manifest(4, "HeaderOnly"))
        header_cover = self.write(f"{root}/appcache/librarycache/4/header.jpg", b"hdr4")
        hero4 = self.write(f"{root}/appcache/librarycache/4/library_hero.jpg", b"h4")

        # Hero only -> cover stays False/None
        self.write(f"{root}/steamapps/appmanifest_5.acf", _manifest(5, "HeroOnly"))
        hero5 = self.write(f"{root}/appcache/librarycache/5/library_hero.jpg", b"h5")

        # Two levels deep must NOT be matched
        self.write(f"{root}/steamapps/appmanifest_6.acf", _manifest(6, "TooDeep"))
        self.write(f"{root}/appcache/librarycache/6/a/b/library_600x900.jpg", b"deep")

        # Custom art wins over official; png wins over jpg
        self.write(f"{root}/steamapps/appmanifest_7.acf", _manifest(7, "Custom"))
        self.write(f"{root}/appcache/librarycache/7/library_600x900.jpg", b"official-c")
        self.write(f"{root}/appcache/librarycache/7/library_hero.jpg", b"official-h")
        self.write(f"{root}/userdata/42/config/grid/7p.jpg", b"custom-jpg")
        custom_cover = self.write(f"{root}/userdata/42/config/grid/7p.png", b"custom-png")
        custom_hero = self.write(f"{root}/userdata/42/config/grid/7_hero.jpg", b"custom-hero")

        by_id = {g["id"]: g for g in library.games()}
        self.assertEqual(library.artwork("steam-1", "cover"), direct_cover)
        self.assertEqual(library.artwork("steam-1", "hero"), direct_hero)
        self.assertTrue(by_id["steam-1"]["cover"])
        self.assertTrue(by_id["steam-1"]["hero"])

        self.assertEqual(library.artwork("steam-2", "cover"), hash_cover)
        self.assertEqual(library.artwork("steam-2", "hero"), hash_hero)

        self.assertEqual(library.artwork("steam-3", "cover"), legacy_cover)
        self.assertIsNone(library.artwork("steam-3", "hero"))

        self.assertEqual(library.artwork("steam-4", "cover"), header_cover)
        self.assertEqual(library.artwork("steam-4", "hero"), hero4)

        self.assertIsNone(library.artwork("steam-5", "cover"))
        self.assertFalse(by_id["steam-5"]["cover"])
        self.assertEqual(library.artwork("steam-5", "hero"), hero5)

        self.assertIsNone(library.artwork("steam-6", "cover"))

        self.assertEqual(library.artwork("steam-7", "cover"), custom_cover)
        self.assertEqual(library.artwork("steam-7", "hero"), custom_hero)

        # Invalid kind
        self.assertIsNone(library.artwork("steam-1", "banner"))

    def test_steam_symlink_artwork_escape_blocked(self):
        root = self._steam()
        secret = self.write("outside/secret.jpg", b"secret")
        self.write(f"{root}/steamapps/appmanifest_9.acf", _manifest(9, "Escape"))
        official = self.write(f"{root}/appcache/librarycache/9/library_600x900.jpg", b"safe")
        os.makedirs(self.path(f"{root}/userdata/1/config/grid"), exist_ok=True)
        os.symlink(secret, self.path(f"{root}/userdata/1/config/grid/9p.png"))
        os.makedirs(self.path(f"{root}/appcache/librarycache/9/evil"), exist_ok=True)
        os.symlink(secret, self.path(f"{root}/appcache/librarycache/9/evil/library_hero.jpg"))

        # Escaping custom art is ignored, falling back to official safe cover.
        self.assertEqual(library.artwork("steam-9", "cover"), official)
        self.assertIsNone(library.artwork("steam-9", "hero"))

    def test_malformed_and_huge_steam_files(self):
        root = self._steam()
        self.write(f"{root}/steamapps/appmanifest_10.acf", b"\xff\xfe{broken")
        self.write(f"{root}/steamapps/appmanifest_11.acf", _manifest(11, "Truncated")[:-3])
        self.write(f"{root}/steamapps/appmanifest_12.acf", b"")
        self.write(f"{root}/steamapps/appmanifest_13.acf", _manifest(13, "Valid"))
        self.write(f"{root}/userdata/1/config/localconfig.vdf", b'"broken')
        self.write(f"{root}/steamapps/libraryfolders.vdf", b'"libraryfolders" {')

        self.assertEqual([g["id"] for g in library.games()], ["steam-13"])

        with patch.object(library, "MAX_FILE_BYTES", 32):
            library._CACHE.clear()
            self.assertEqual(library.games(), [])


class HeroicLibraryTest(SandboxTest):
    def _heroic(self, rel_path, data):
        return self.write(f"home/.config/heroic/{rel_path}",
                          json.dumps(data) if isinstance(data, (dict, list)) else data)

    def test_all_stores_dlc_uninstalled_playtime_and_commands(self):
        epic_cover_url = "https://cdn.example.com/epic/cover.jpg?w=600"
        epic_bg_url = "https://cdn.example.com/epic/bg.jpg"
        gog_cover_url = "https://images.gog.com/cover.png"
        gog_alt_hero_url = "https://images.gog.com/alt_hero.png"
        amz_cover_url = "https://m.media-amazon.com/cover.jpg"

        epic_cover_file = self.write(f"home/.config/heroic/images-cache/{_url_hash(epic_cover_url)}", b"img")
        epic_bg_file = self.write(f"home/.config/heroic/images-cache/{_url_hash(epic_bg_url)}", b"img")
        gog_alt_hero_file = self.write(f"home/.config/heroic/images-cache/{_url_hash(gog_alt_hero_url)}", b"img")

        # Epic (legendary)
        self._heroic("store_cache/legendary_library.json", {"library": [
            {
                "app_name": "Sugar_1",
                "title": "Epic Game",
                "art_square": epic_cover_url,
                "art_background": epic_bg_url,
                "is_dlc": False,
            },
            {"app_name": "Sugar_DLC", "title": "Epic DLC", "is_dlc": True},
            {"app_name": "NotInstalled", "title": "Owned Only", "is_dlc": False},
            {"app_name": "../traversal", "title": "Evil", "is_dlc": False},
            {"app_name": "bad id spaces", "title": "Bad", "is_dlc": False},
        ]})
        self._heroic("legendaryConfig/legendary/installed.json", {
            "Sugar_1": {"app_name": "Sugar_1", "title": "Epic Game", "install_size": 500000, "is_dlc": False},
            "Sugar_DLC": {"app_name": "Sugar_DLC", "title": "Epic DLC", "install_size": 1000},
            "../traversal": {"app_name": "../traversal", "install_size": 1},
        })

        # GOG
        self._heroic("store_cache/gog_library.json", {"games": [
            {
                "app_name": "1423049311",
                "title": "Cyberpunk 2077",
                "art_square": gog_cover_url,  # not cached
                "art_background": "https://images.gog.com/missing_bg.png",  # not cached
                "art_cover": gog_alt_hero_url,  # fallback hero is cached
                "is_dlc": False,
            },
            {"app_name": "1256837418", "title": "Phantom Liberty", "is_dlc": True},
            {"app_name": "999999", "title": "GOG Uninstalled", "is_dlc": False},
        ]})
        self._heroic("gog_store/installed.json", {"installed": [
            {"appName": "1423049311", "install_path": "/games/heroic/CP2077",
             "install_size": "2.5 GiB", "is_dlc": False},
            {"appName": "1256837418", "install_path": "/games/heroic/PL", "is_dlc": True},
        ]})

        # Amazon (nile)
        self._heroic("store_cache/nile_library.json", {"library": [
            {
                "app_name": "amzn1.adg.product.abc",
                "title": "Amazon Game",
                "art_square": amz_cover_url,  # not cached
                "is_dlc": False,
            },
            {"app_name": "amzn1.adg.product.uninstalled", "title": "Amazon Owned"},
        ]})
        self._heroic("nile_config/nile/installed.json", [
            {"id": "amzn1.adg.product.abc", "version": "1.0", "path": "/games/heroic/Amzn", "size": 123456},
        ])

        # Sideload
        local_cover = self.write("home/.config/heroic/custom_art/side_cover.png", b"side")
        outside_cover = self.write("outside/evil.png", b"evil")
        self._heroic("sideload_apps/library.json", {"games": [
            {
                "runner": "sideload",
                "app_name": "SideGame.1",
                "title": "Sideloaded",
                "art_square": f"file://{local_cover}",
                "art_cover": f"file://{outside_cover}",
                "install": {"executable": "/games/side/run.sh"},
                "is_installed": True,
            },
            {
                "runner": "sideload",
                "app_name": "RemovedSide",
                "title": "Removed",
                "is_installed": False,
            },
        ]})

        # Playtime (minutes -> seconds, ISO 8601 Z timestamp)
        epic_ts = "2026-06-05T14:32:00.000Z"
        expected_epic_last = int(datetime.fromisoformat(epic_ts).replace(tzinfo=timezone.utc).timestamp())
        self._heroic("store/timestamp.json", {
            "Sugar_1": {"firstPlayed": "2026-01-01T00:00:00.000Z", "lastPlayed": epic_ts, "totalPlayed": 90},
            "1423049311": {"lastPlayed": "2026-06-06T10:00:00.000Z", "totalPlayed": 12.5},
            "amzn1.adg.product.abc": {"lastPlayed": "invalid-date", "totalPlayed": "bad"},
        })

        items = library.games()
        self.assertEqual(
            [g["id"] for g in items],
            ["gog-1423049311", "epic-Sugar_1", "amazon-amzn1.adg.product.abc", "sideload-SideGame.1"],
        )
        by_id = {g["id"]: g for g in items}

        self.assertEqual(by_id["epic-Sugar_1"]["store"], "epic")
        self.assertEqual(by_id["epic-Sugar_1"]["launcher"], "heroic")
        self.assertEqual(by_id["epic-Sugar_1"]["size"], 500000)
        self.assertEqual(by_id["epic-Sugar_1"]["last_played"], expected_epic_last)
        self.assertEqual(by_id["epic-Sugar_1"]["seconds"], 5400)
        self.assertTrue(by_id["epic-Sugar_1"]["cover"])
        self.assertTrue(by_id["epic-Sugar_1"]["hero"])
        self.assertEqual(library.artwork("epic-Sugar_1", "cover"), epic_cover_file)
        self.assertEqual(library.artwork("epic-Sugar_1", "hero"), epic_bg_file)
        self.assertEqual(
            library.command("epic-Sugar_1"),
            ["/opt/Heroic/heroic", "--no-gui", "--no-sandbox",
             "heroic://launch?appName=Sugar_1&runner=legendary"],
        )

        self.assertEqual(by_id["gog-1423049311"]["size"], int(2.5 * 1024 ** 3))
        self.assertEqual(by_id["gog-1423049311"]["seconds"], 750)
        self.assertFalse(by_id["gog-1423049311"]["cover"])
        self.assertTrue(by_id["gog-1423049311"]["hero"])
        self.assertEqual(library.artwork("gog-1423049311", "hero"), gog_alt_hero_file)
        self.assertEqual(
            library.command("gog-1423049311"),
            ["/opt/Heroic/heroic", "--no-gui", "--no-sandbox",
             "heroic://launch?appName=1423049311&runner=gog"],
        )

        self.assertEqual(by_id["amazon-amzn1.adg.product.abc"]["size"], 123456)
        self.assertEqual(by_id["amazon-amzn1.adg.product.abc"]["last_played"], 0)
        self.assertEqual(by_id["amazon-amzn1.adg.product.abc"]["seconds"], 0)
        self.assertEqual(
            library.command("amazon-amzn1.adg.product.abc"),
            ["/opt/Heroic/heroic", "--no-gui", "--no-sandbox",
             "heroic://launch?appName=amzn1.adg.product.abc&runner=nile"],
        )

        self.assertEqual(library.artwork("sideload-SideGame.1", "cover"), local_cover)
        self.assertIsNone(library.artwork("sideload-SideGame.1", "hero"))
        self.assertEqual(
            library.command("sideload-SideGame.1"),
            ["/opt/Heroic/heroic", "--no-gui", "--no-sandbox",
             "heroic://launch?appName=SideGame.1&runner=sideload"],
        )

    def test_heroic_artwork_security(self):
        outside = self.write("outside/secret.png", b"secret")
        escaped_link = self.path("home/.config/heroic/custom_art/link.png")
        os.makedirs(os.path.dirname(escaped_link), exist_ok=True)
        os.symlink(outside, escaped_link)

        epic_url = "https://cdn.example.com/linked.png"
        cached_link = self.path(f"home/.config/heroic/images-cache/{_url_hash(epic_url)}")
        os.makedirs(os.path.dirname(cached_link), exist_ok=True)
        os.symlink(outside, cached_link)

        local_inside = self.write("home/.config/heroic/custom_art/ok.png", b"ok")
        self._heroic("store_cache/legendary_library.json", {"library": [
            {"app_name": "EpicFile", "title": "Epic File", "art_square": f"file://{local_inside}"},
            {"app_name": "EpicLink", "title": "Epic Link", "art_square": epic_url},
        ]})
        self._heroic("legendaryConfig/legendary/installed.json", {
            "EpicFile": {"app_name": "EpicFile"},
            "EpicLink": {"app_name": "EpicLink"},
        })
        self._heroic("sideload_apps/library.json", {"games": [
            {"app_name": "SideEscape1", "title": "Escape 1",
             "art_square": f"file://{self.path('home/.config/heroic/../../outside/secret.png')}"},
            {"app_name": "SideEscape2", "title": "Escape 2",
             "art_square": f"file://{escaped_link}"},
            {"app_name": "SideHost", "title": "Remote File",
             "art_square": f"file://evil.example{local_inside}"},
        ]})

        for gid in ("epic-EpicFile", "epic-EpicLink", "sideload-SideEscape1",
                    "sideload-SideEscape2", "sideload-SideHost"):
            self.assertIsNone(library.artwork(gid, "cover"), gid)

    def test_heroic_malformed_json_and_non_finite_values(self):
        self._heroic("store_cache/legendary_library.json", b"{broken")
        self._heroic("legendaryConfig/legendary/installed.json", b"[]")
        self._heroic("store_cache/gog_library.json", b"null")
        self._heroic("gog_store/installed.json", {"installed": ["not-a-dict"]})
        self._heroic("store_cache/nile_library.json", {"library": [123, {"app_name": "ok"}]})
        self._heroic("nile_config/nile/installed.json", [
            {"id": "ok", "size": float("nan")},
        ])
        self._heroic("store/timestamp.json", '{"ok": {"lastPlayed": Infinity, "totalPlayed": NaN}}')
        self._heroic("sideload_apps/library.json", b"truncated")

        items = library.games()
        self.assertEqual([g["id"] for g in items], ["amazon-ok"])
        self.assertEqual(items[0]["size"], 0)
        self.assertEqual(items[0]["last_played"], 0)
        self.assertEqual(items[0]["seconds"], 0)

    def test_invalid_ids(self):
        for bad in (
            "",
            "steam",
            "steam-",
            "steam-../etc/passwd",
            "steam-440\n",
            "epic-..",
            "epic-.",
            "epic-a/b",
            "epic-" + "a" * 129,
            "STEAM-440",
            "unknown-123",
            None,
        ):
            self.assertIsNone(library.command(bad), repr(bad))
            self.assertIsNone(library.artwork(bad, "cover"), repr(bad))


class CacheTest(SandboxTest):
    def test_cache_reused_invalidated_and_isolated(self):
        root = "home/.steam/debian-installation"
        manifest = self.write(f"{root}/steamapps/appmanifest_440.acf", _manifest(440, "TF2"))

        real_scan = library._scan_steam
        with patch.object(library, "_scan_steam", wraps=real_scan) as spy:
            first = library.games()
            second = library.games()
            self.assertEqual(spy.call_count, 1)
            first[0]["name"] = "Mutated"
            self.assertEqual(second[0]["name"], "TF2")
            self.assertEqual(library.games()[0]["name"], "TF2")

            # Modify manifest with a strictly newer mtime to force invalidation.
            new_content = _manifest(440, "Team Fortress 2")
            with open(manifest, "w", encoding="utf-8") as f:
                f.write(new_content)
            st = os.stat(manifest)
            os.utime(manifest, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))

            updated = library.games()
            self.assertEqual(spy.call_count, 2)
            self.assertEqual(updated[0]["name"], "Team Fortress 2")

            # Advance monotonic clock past TTL.
            with patch.object(library.time, "monotonic", return_value=library.time.monotonic() + library.CACHE_TTL + 1):
                library.games()
            self.assertEqual(spy.call_count, 3)


if __name__ == "__main__":
    unittest.main()
