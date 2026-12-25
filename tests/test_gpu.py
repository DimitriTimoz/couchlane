"""GPU detection on simulated machines."""

import os
import unittest
from unittest.mock import patch

from helpers import SandboxTest
from kyber_gaming import gpu, telemetry

NVIDIA = {"vendor": "nvidia", "index": "0", "name": "NVIDIA GeForce RTX 4060", "pci": "0000:01:00.0",
          "driver": "570.86", "has_encoder": True}
VAINFO = "      VAProfileH264{}            :\t{}\n"


class MachineTest(SandboxTest):
    def add_gpu(self, number, vendor, driver, pci, connected=False, vram=0, node=True):
        device = f"sys/devices/pci/{pci}"
        self.write(f"{device}/vendor", vendor + "\n")
        self.write(f"{device}/device", "0x1234\n")
        if vram:
            self.write(f"{device}/mem_info_vram_total", str(vram))
        os.makedirs(self.path(f"sys/drivers/{driver}"), exist_ok=True)
        os.symlink(self.path(f"sys/drivers/{driver}"), self.path(device, "driver"))
        self.write(f"{device}/drm/card{number}/card{number}-HDMI-A-1/status",
                   "connected\n" if connected else "disconnected\n")
        render = self.path(f"sys/class/drm/renderD{128 + number}")
        os.makedirs(render)
        os.symlink(self.path(device), os.path.join(render, "device"))
        if node:
            self.write(f"dev/dri/renderD{128 + number}")

    def drm(self):
        return gpu.list_drm_gpus(self.path("sys"), self.path("dev"))

    def test_detection_only_lists_gpus_given_to_the_container(self):
        self.add_gpu(0, "0x8086", "i915", "0000:00:02.0", connected=True)
        self.add_gpu(1, "0x1002", "amdgpu", "0000:03:00.0", vram=16 * 1024 ** 3, node=False)
        found = self.drm()
        self.assertEqual([g["vendor"] for g in found], ["intel"])
        self.assertTrue(found[0]["connected"])

    def test_choice(self):
        self.add_gpu(0, "0x8086", "i915", "0000:00:02.0")
        self.add_gpu(1, "0x1002", "amdgpu", "0000:0b:00.0", vram=512 * 1024 ** 2)
        self.add_gpu(2, "0x1002", "amdgpu", "0000:03:00.0", vram=16 * 1024 ** 3)
        self.add_gpu(3, "0x10de", "nouveau", "0000:04:00.0")
        drm = self.drm()
        self.assertEqual(gpu.choose_gpu([], drm)["pci"], "0000:03:00.0")
        self.assertEqual(gpu.choose_gpu([NVIDIA], drm)["vendor"], "nvidia")
        self.assertEqual(gpu.choose_gpu([NVIDIA], drm, "intel")["vendor"], "intel")
        self.assertEqual(gpu.choose_gpu([], drm, "0000:0B:00.0")["pci"], "0000:0b:00.0")
        self.assertEqual(gpu.choose_gpu([], drm, "nonsense")["pci"], "0000:03:00.0")
        self.assertIsNone(gpu.choose_gpu([NVIDIA], drm, "software"))
        self.assertIsNone(gpu.choose_gpu([], []))

    def test_nvidia_drm_node_is_not_a_second_gpu(self):
        self.add_gpu(0, "0x10de", "nvidia", "0000:01:00.0")
        self.assertEqual(gpu.choose_gpu([NVIDIA], self.drm()), NVIDIA)
        self.assertIsNone(gpu.choose_gpu([], self.drm()))

    def test_vulkan_manifests_use_the_names_that_exist(self):
        for name in ("radeon_icd.json", "intel_icd.json", "intel_hasvk_icd.json", "lvp_icd.json"):
            self.write(f"icd/{name}")
        self.write("icd2/radeon_icd.x86_64.json")
        self.write("icd2/radeon_icd.i686.json")
        names = [os.path.basename(p) for p in gpu.find_icds("amd", [self.path("icd")])]
        self.assertEqual(names, ["radeon_icd.json"])
        names = [os.path.basename(p) for p in gpu.find_icds("amd", [self.path("icd2")])]
        self.assertEqual(names, ["radeon_icd.i686.json", "radeon_icd.x86_64.json"])
        self.assertEqual(gpu.find_icds("nvidia", [self.path("icd")]), [])

    def test_session_environment(self):
        self.write("icd/radeon_icd.json")
        self.write("icd/lvp_icd.json")
        self.add_gpu(0, "0x1002", "amdgpu", "0000:03:00.0")
        drm = self.drm()
        report = {"gpu": drm[0], "available": drm, "encoder_env": {"KYBER_VAAPI_LOW_POWER": "1"}}
        icd = [self.path("icd")]
        self.assertEqual(gpu.session_env(report, "xvnc", icd), {"VK_DRIVER_FILES": self.path("icd/radeon_icd.json")})
        self.assertIn("LIBGL_ALWAYS_SOFTWARE", gpu.session_env(report, "dummy", icd))
        self.assertEqual(gpu.session_env({"gpu": None}, "dummy", icd)["VK_DRIVER_FILES"], self.path("icd/lvp_icd.json"))
        # Never point at a driver that is not there: it would disable Vulkan.
        self.assertNotIn("VK_DRIVER_FILES", gpu.session_env(report, "xvnc", [self.path("empty")]))
        nvidia = {"gpu": NVIDIA, "available": [NVIDIA]}
        self.assertEqual(gpu.session_env(nvidia, "nvidia", icd)["__GLX_VENDOR_LIBRARY_NAME"], "nvidia")
        self.assertEqual(gpu.session_env(nvidia, "dummy", icd)["__GLX_VENDOR_LIBRARY_NAME"], "mesa")

    def test_second_gpu_is_selected_explicitly(self):
        self.add_gpu(0, "0x8086", "i915", "0000:00:02.0")
        self.add_gpu(1, "0x1002", "amdgpu", "0000:03:00.0", vram=1)
        drm = self.drm()
        env = gpu.session_env({"gpu": drm[1], "available": drm}, "xvnc", [])
        self.assertEqual(env["DRI_PRIME"], "pci-0000_03_00_0")
        self.assertEqual(env["MESA_VK_DEVICE_SELECT"], "1002:1234")

    def test_network_card(self):
        self.assertIsNone(telemetry.network_card(self.path("")))
        for path, text in (
            ("proc/net/route", "Iface\tDestination\tGateway\ndocker0\t000011AC\t0\neth0\t00000000\t0101A8C0\n"),
            ("sys/class/net/eth0/address", "02:00:5e:10:00:ff\n"),
        ):
            os.makedirs(os.path.dirname(self.path(path)), exist_ok=True)
            with open(self.path(path), "w", encoding="ascii") as f:
                f.write(text)
        self.assertEqual(telemetry.network_card(self.path("")), "02:00:5e:10:00:ff")

    def test_amd_telemetry(self):
        device = "sys/bus/pci/devices/0000:03:00.0"
        self.write(f"{device}/gpu_busy_percent", "42\n")
        self.write(f"{device}/mem_info_vram_used", str(2048 * 1024 ** 2))
        self.write(f"{device}/hwmon/hwmon3/temp1_input", "61000\n")
        self.write(f"{device}/hwmon/hwmon3/power1_average", "120500000\n")
        usage = telemetry._sysfs({"pci": "0000:03:00.0"}, self.path("sys"))
        self.assertEqual((usage["gpu_load"], usage["gpu_temp"], usage["vram_used"]), (42, 61, 2048))
        self.assertEqual(usage["power_draw"], 120)
        self.assertIsNone(usage["fan_speed"])


class EncoderTest(unittest.TestCase):
    INTEL = {"vendor": "intel", "render_node": "/dev/dri/renderD128"}

    def test_vainfo(self):
        self.assertEqual(gpu.parse_vainfo(VAINFO.format("High", "VAEntrypointEncSlice")), "full")
        self.assertEqual(gpu.parse_vainfo(VAINFO.format("High", "VAEntrypointEncSliceLP")), "lp")
        self.assertIsNone(gpu.parse_vainfo(VAINFO.format("High", "VAEntrypointVLD")))
        self.assertIsNone(gpu.parse_vainfo(VAINFO.format("ConstrainedBaseline", "VAEntrypointEncSlice")))

    def choose(self, outputs, **kwargs):
        def run(cmd, env=None, **_):
            return 0, outputs.get((env or {}).get("LIBVA_DRIVER_NAME"), "vaInitialize failed")
        with patch.object(gpu, "_run", side_effect=run):
            return gpu.choose_encoder(self.INTEL, **kwargs)

    def test_intel_generations(self):
        full, lp = VAINFO.format("High", "VAEntrypointEncSlice"), VAINFO.format("High", "VAEntrypointEncSliceLP")
        self.assertEqual(self.choose({"iHD": full})[:2], ("vaapi", {"LIBVA_DRIVER_NAME": "iHD"}))
        self.assertEqual(self.choose({"i965": full})[:2], ("vaapi", {"LIBVA_DRIVER_NAME": "i965"}))
        self.assertEqual(self.choose({"iHD": lp})[1], {"LIBVA_DRIVER_NAME": "iHD", "KYBER_VAAPI_LOW_POWER": "1"})
        encoder, _, note = self.choose({})
        self.assertEqual(encoder, "x264")
        self.assertIn("vaInitialize failed", note)
        self.assertEqual(self.choose({"iHD": full}, override="x264")[0], "x264")

    def test_nvidia(self):
        with patch.object(gpu, "has_library", return_value=True):
            self.assertEqual(gpu.choose_encoder(NVIDIA)[0], "nvenc")
            self.assertEqual(gpu.choose_encoder({**NVIDIA, "has_encoder": False}, "nvenc")[0], "x264")
        with patch.object(gpu, "has_library", return_value=False):
            self.assertEqual(gpu.choose_encoder(NVIDIA)[0], "x264")
        self.assertEqual(gpu.choose_encoder(None)[0], "x264")

    def test_nvidia_listing(self):
        text = ("0, NVIDIA GeForce RTX 4060, 00000000:01:00.0, 570.86.16, 0\n"
                "1, NVIDIA GeForce GT 1030, 00000000:0A:00.0, 570.86.16, [N/A]\n")
        with patch.object(gpu.os.path, "exists", return_value=True), patch.object(gpu, "_run", return_value=(0, text)):
            found = gpu.list_nvidia_gpus()
        self.assertEqual([g["has_encoder"] for g in found], [True, False])
        self.assertEqual(found[1]["pci"], "0000:0a:00.0")
        self.assertEqual(gpu.xorg_bus_id(found[1]["pci"]), "PCI:10@0:0:0")


class DisplayChoiceTest(unittest.TestCase):
    AMD = {"vendor": "amd", "connected": False, "card_node": "/dev/dri/card0"}

    def test_order(self):
        order = gpu.display_candidates
        self.assertEqual(order(self.AMD), ["xvnc", "dummy"])
        self.assertEqual(order({**self.AMD, "connected": True}), ["modesetting", "xvnc", "dummy"])
        self.assertEqual(order(self.AMD, "xorg"), ["modesetting", "dummy"])
        self.assertEqual(order(NVIDIA, nvidia_ready=True), ["nvidia", "nvidia-headless", "dummy"])
        self.assertEqual(order(NVIDIA, nvidia_ready=False), ["dummy"])
        self.assertEqual(order(None), ["dummy"])
        self.assertEqual(order(None, "xvnc"), ["xvnc", "dummy"])

    def test_chrome(self):
        amd, nvidia = {"gpu": self.AMD}, {"gpu": NVIDIA}
        self.assertIn("--ignore-gpu-blocklist", gpu.chrome_flags(amd, "xvnc"))
        self.assertTrue(any("VideoDecode" in f for f in gpu.chrome_flags(amd, "xvnc")))
        self.assertFalse(any("VideoDecode" in f for f in gpu.chrome_flags(nvidia, "nvidia")))
        for report, backend in ((nvidia, "dummy"), ({"gpu": None}, "dummy"), (amd, None)):
            self.assertEqual(gpu.chrome_flags(report, backend), ["--disable-gpu"])


if __name__ == "__main__":
    unittest.main()
