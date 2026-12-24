import json
import os
import subprocess
import tomllib
import unittest
from unittest.mock import patch

from helpers import CREDENTIALS, ROOT, SandboxTest
from kyber_gaming import auth, config, credentials, launchers_setup, migrate, streamconf, tls


class MigrationTest(SandboxTest):
    def run_migration(self):
        return migrate.migrate_and_link(self.path("home/roms"), self.path("games/roms"), self.path("games"))

    def test_files_are_moved_and_linked(self):
        self.write("home/roms/ps1/a.bin", b"a")
        os.symlink("a.bin", self.path("home/roms/ps1/link"))
        self.run_migration()
        self.assertEqual(self.read("games/roms/ps1/a.bin"), b"a")
        self.assertEqual(os.readlink(self.path("games/roms/ps1/link")), "a.bin")
        self.assertEqual(os.readlink(self.path("home/roms")), self.path("games/roms"))
        self.run_migration()
        self.assertEqual(self.read("home/roms/ps1/a.bin"), b"a")

    def test_conflicts_keep_both_versions(self):
        self.write("home/roms/save.srm", b"old")
        self.write("home/roms/same.bin", b"same")
        self.write("games/roms/save.srm", b"new")
        self.write("games/roms/same.bin", b"same")
        self.run_migration()
        self.assertEqual(self.read("games/roms/save.srm"), b"new")
        kept = [os.path.join(r, f) for r, _, fs in os.walk(self.path("games/migration-conflicts")) for f in fs]
        self.assertEqual(len(kept), 1)
        with open(kept[0], "rb") as f:
            self.assertEqual(f.read(), b"old")

    def test_a_failed_copy_loses_nothing_and_is_retried(self):
        self.write("home/roms/big.iso", b"big")
        with patch.object(migrate.os, "rename", side_effect=self.only_directories), \
                patch.object(migrate.shutil, "copy2", side_effect=OSError(28, "No space left on device")):
            self.run_migration()
        self.assertEqual(self.read("home/roms.pending-migration/big.iso"), b"big")
        self.assertFalse(os.path.exists(self.path("games/roms/big.iso")))
        self.run_migration()
        self.assertEqual(self.read("games/roms/big.iso"), b"big")
        self.assertFalse(os.path.exists(self.path("home/roms.pending-migration")))

    _rename = staticmethod(os.rename)

    def only_directories(self, src, dst):
        if not os.path.isdir(src):
            raise OSError(18, "Invalid cross-device link")
        self._rename(src, dst)

    def test_copy_across_filesystems(self):
        self.write("home/roms/a/b.iso", b"content")
        with patch.object(migrate.os, "rename", side_effect=self.only_directories):
            self.run_migration()
        self.assertEqual(self.read("games/roms/a/b.iso"), b"content")
        self.assertFalse(os.path.exists(self.path("home/roms.pending-migration")))


class CredentialsTest(SandboxTest):
    def resolve(self, **env):
        with patch.dict(os.environ, env):
            return credentials.resolve(self.owner)

    def test_known_passwords_are_replaced_by_a_stable_random_one(self):
        first = self.resolve(AUTH_PASSWORD="kybergaming")
        second = self.resolve(AUTH_PASSWORD="")
        self.assertTrue(first["generated"])
        self.assertGreaterEqual(len(first["password"]), 20)
        self.assertEqual(first["password"], second["password"])

    def test_changing_the_password_revokes_tokens(self):
        a, b = self.resolve(AUTH_PASSWORD="first password"), self.resolve(AUTH_PASSWORD="second password")
        self.assertFalse(a["generated"])
        self.assertNotEqual(a["token_key"], b["token_key"])
        self.assertEqual(a["token_key"], self.resolve(AUTH_PASSWORD="first password")["token_key"])


class StreamConfigTest(SandboxTest):
    REPORT = {"encoder": "vaapi", "grab_backend": "xcb"}

    def render(self, creds=None, **kwargs):
        with open(os.path.join(ROOT, "config/kyber/kyber_config.toml"), encoding="utf-8") as f:
            return tomllib.loads(streamconf.render(f.read(), {**CREDENTIALS, **(creds or {})}, self.REPORT, **kwargs))

    def test_every_login_method_is_explicit(self):
        """Kyber enables a missing method, with a public default key for tokens."""
        login = self.render()["kycontroller"]["auth"]
        self.assertEqual(login["jwt"]["key"], {"plain": CREDENTIALS["token_key"]})
        self.assertFalse(login["oidc"]["enabled"])
        self.assertEqual(len(login["basic"]["logins"]), 1)
        self.assertFalse(self.render(basic_auth=False)["kycontroller"]["auth"]["basic"]["enabled"])

    def test_special_characters(self):
        name = 'a"b\\c\n[kycontroller]\x7f'
        self.assertEqual(self.render({"user": name})["kycontroller"]["auth"]["basic"]["logins"][0]["username"], name)

    def test_values(self):
        with patch.dict(os.environ, {"KYBER_MINIMUM_BITRATE": "8000000"}):
            result = self.render()
        self.assertEqual(result["kyavserver"]["encoder"], "vaapi")
        self.assertEqual(result["kyavserver"]["minimum_bitrate"], 8000000)
        self.assertEqual(result["kycontroller"]["port"], config.STREAM_PORT)
        self.assertTrue(result["kynputserver"]["clipboard_allow_copy"])


class TlsTest(SandboxTest):
    def test_create_keep_and_renew(self):
        tls.ensure_certificate(self.owner)
        first, key = self.read("etc/tls/cert.pem"), self.read("etc/tls/key.pem")
        text = subprocess.run(["openssl", "x509", "-in", config.TLS_CERT, "-noout", "-text"],
                              capture_output=True, text=True).stdout
        self.assertIn("DNS:localhost", text)
        self.assertIn("IP Address:127.0.0.1", text)
        tls.ensure_certificate(self.owner)
        self.assertEqual(self.read("etc/tls/cert.pem"), first)
        # What earlier versions created: valid for 14 days only.
        subprocess.run(["openssl", "req", "-x509", "-key", config.TLS_KEY, "-out", config.TLS_CERT, "-days", "14",
                        "-subj", "/C=FR/ST=Cloud/L=Gaming/O=Kyber/CN=kyber.local"], check=True, capture_output=True)
        old = tls.fingerprint()
        tls.ensure_certificate(self.owner)
        self.assertNotEqual(tls.fingerprint(), old)
        self.assertEqual(self.read("etc/tls/key.pem"), key)

    def test_a_certificate_from_the_user_is_never_replaced(self):
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", config.TLS_KEY,
                        "-out", config.TLS_CERT, "-days", "5", "-subj", "/O=My company/CN=play.example.com"],
                       check=True, capture_output=True)
        before = self.read("etc/tls/cert.pem")
        tls.ensure_certificate(self.owner)
        self.assertEqual(self.read("etc/tls/cert.pem"), before)


class LaunchersSetupTest(SandboxTest):
    def test_heroic_keeps_the_choices_of_the_user(self):
        self.write("home/.config/heroic/config.json", json.dumps({"defaultSettings": {"defaultInstallPath": "/mnt/x"}}))
        launchers_setup.configure_heroic(self.owner)
        data = json.loads(self.read("home/.config/heroic/config.json"))
        self.assertEqual(data["defaultSettings"]["defaultInstallPath"], "/mnt/x")
        self.assertFalse(data["exitToTray"])
        self.write("home/.config/heroic/config.json", b"{broken")
        launchers_setup.configure_heroic(self.owner)
        self.assertEqual(self.read("home/.config/heroic/config.json"), b"{broken")

    def test_retroarch_keeps_the_video_driver(self):
        self.write("games/retroarch/config/retroarch.cfg", 'video_driver = "vulkan"\nassets_directory = "/gone"\n')
        launchers_setup.configure_retroarch(self.owner)
        text = self.read("games/retroarch/config/retroarch.cfg").decode()
        self.assertIn('video_driver = "vulkan"', text)
        self.assertEqual(text.count("assets_directory"), 1)
        self.assertNotIn("/gone", text)

    def test_switch_emulator_keeps_the_data_of_earlier_versions(self):
        self.write("home/.config/eden/qt-config.ini", b"old settings")
        self.write("games/bios/prod.keys", b"k")
        os.makedirs(self.path("home/.local/share/eglantine/keys"))
        os.symlink("/gone", self.path("home/.local/share/eglantine/keys/prod.keys"))
        for _ in range(2):
            launchers_setup.configure_switch(self.owner)
            self.assertEqual(self.read("home/.config/eglantine/qt-config.ini"), b"old settings")
            for base in (".config", ".local/share", ".cache"):
                self.assertEqual(os.readlink(self.path("home", base, "eglantine")), "eden")
        self.write("home2/.config/eglantine/mine", b"x")
        with patch.object(config, "HOME", self.path("home2")):
            launchers_setup.configure_switch(self.owner)
        self.assertEqual(self.read("home2/.config/eglantine/mine"), b"x")

    def test_locks_of_an_earlier_container_are_removed(self):
        self.write("home/.config/google-chrome/Preferences", b"{}")
        os.symlink("old-host-12", self.path("home/.config/google-chrome/SingletonLock"))
        launchers_setup.clean_profile_locks()
        self.assertEqual(os.listdir(self.path("home/.config/google-chrome")), ["Preferences"])

    def test_steam_web_views(self):
        new = '"Registry"\n{\n"Steam"\n{\n}\n}'
        chosen = '"Steam"\n{\n"GPUAccelWebViews"\t"1"\n"GPUAccelWebViewsV3"\t"1"\n}'
        self.assertIn('"GPUAccelWebViewsV3"\t\t"0"', launchers_setup.steam_web_gpu(new, "auto"))
        self.assertEqual(launchers_setup.steam_web_gpu(chosen, "auto"), chosen)
        self.assertNotIn('"1"', launchers_setup.steam_web_gpu(chosen, "off"))
        self.assertIn('"1"', launchers_setup.steam_web_gpu(new, "on"))


class AuthTest(unittest.TestCase):
    def test_rate_limit_is_per_client(self):
        limiter = auth.RateLimiter(limit=3)
        for _ in range(3):
            self.assertEqual(limiter.retry_after("a"), 0)
            limiter.fail("a")
        self.assertGreater(limiter.retry_after("a"), 0)
        self.assertEqual(limiter.retry_after("b"), 0)

    def test_client_address(self):
        forged = {"X-Forwarded-For": "1.1.1.1, 203.0.113.9"}
        self.assertEqual(auth.client_key("127.0.0.1", forged), "203.0.113.9")
        self.assertEqual(auth.client_key("198.51.100.7", forged), "198.51.100.7")
        self.assertEqual(auth.client_key("::ffff:198.51.100.7", {}), "198.51.100.7")
        self.assertEqual(auth.client_key("2001:db8::1", {}), auth.client_key("2001:db8::2", {}))

    def test_tokens(self):
        a = auth.Authenticator(CREDENTIALS)
        token, _ = a.issue_token()
        ok = {"Authorization": f"Bearer {token}"}
        self.assertEqual(a.authenticate("203.0.113.9", ok), (True, False))
        other = auth.Authenticator({**CREDENTIALS, "token_key": "cd" * 32})
        self.assertFalse(other.authenticate("203.0.113.9", ok)[0])
        self.assertFalse(a.authenticate("203.0.113.9", {"Authorization": f"Bearer {a.issue_download('x')}"})[0])
        for bad in ("", "a.b", "a.b.c", token[:-2], token + "é"):
            self.assertFalse(a.authenticate("203.0.113.9", {"Authorization": f"Bearer {bad}"})[0])
        with patch("kyber_gaming.auth.time.time", return_value=9e9):
            self.assertFalse(a.authenticate("203.0.113.9", ok)[0])


if __name__ == "__main__":
    unittest.main()
