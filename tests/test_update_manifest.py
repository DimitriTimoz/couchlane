"""The file that tells the desktop client about a new version."""

import importlib.util
import os
import unittest

from helpers import ROOT, SandboxTest

spec = importlib.util.spec_from_file_location("update_manifest", os.path.join(ROOT, "scripts/update_manifest.py"))
update_manifest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(update_manifest)

PACKAGES = ("Couchlane.app.tar.gz", "Couchlane_2.1.0_amd64.AppImage", "Couchlane_2.1.0_amd64.deb", "Couchlane-2.1.0-1.x86_64.rpm",
            "Couchlane_2.1.0_x64-setup.exe", "Couchlane_2.1.0_x64_en-US.msi")


class ManifestTest(SandboxTest):
    def make(self):
        return update_manifest.manifest("2.1.0", "https://example.com/v2.1.0", self.path("packages"))

    def test_every_system_has_a_signed_package(self):
        for name in (*PACKAGES, "Couchlane_2.1.0_universal.dmg"):
            self.write(f"packages/{name}")
            self.write(f"packages/{name}.sig", f"signature of {name}\n")
        found = self.make()
        self.assertEqual(found["version"], "2.1.0")
        self.assertEqual(len(found["platforms"]), 9)
        self.assertEqual(found["platforms"]["windows-x86_64-msi"], {
            "signature": "signature of Couchlane_2.1.0_x64_en-US.msi",
            "url": "https://example.com/v2.1.0/Couchlane_2.1.0_x64_en-US.msi"})
        os.unlink(self.path("packages/Couchlane_2.1.0_amd64.deb.sig"))
        with self.assertRaises(FileNotFoundError):
            self.make()
        os.unlink(self.path("packages/Couchlane_2.1.0_amd64.deb"))
        with self.assertRaises(SystemExit):
            self.make()


if __name__ == "__main__":
    unittest.main()
