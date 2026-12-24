"""Resolution switching."""

import unittest
from unittest.mock import patch

import helpers  # noqa: F401
from kyber_gaming import display


class FakeXrandr:
    """Behaves like an X server with one output."""

    def __init__(self, modes, current, refuse=()):
        self.modes = {name: list(rates) for name, rates in modes.items()}
        self.current, self.refuse, self.calls = current, refuse, []
        self.created = {}

    def run(self, *cmd):
        self.calls.append(cmd)
        if cmd == ("xrandr", "--current"):
            lines = ["Screen 0: minimum 8 x 8", "HDMI-0 connected (normal left)",
                     "DFP-0 connected primary 1920x1080+0+0 (normal left) 600mm x 340mm"]
            for name, rates in self.modes.items():
                lines.append(f"   {name}  " + "  ".join(
                    f"{r:.2f}{'*' if (name, r) == self.current else ' '}+" for r in rates))
            return "\n".join(lines)
        if cmd[1] == "--newmode":
            if "newmode" in self.refuse:
                return None
            values = [float(v) for v in cmd[3:12]]
            self.created[cmd[2]] = values[0] * 1e6 / (values[4] * values[8])
        elif cmd[1] == "--addmode":
            if cmd[3] not in self.created:
                return None
            self.modes[cmd[3]] = [round(self.created[cmd[3]], 2)]
        elif cmd[1] == "--output":
            name = cmd[4]
            rate = float(cmd[6]) if "--rate" in cmd else self.modes.get(name, [None])[0]
            if name not in self.modes or rate not in self.modes[name] or "mode" in self.refuse:
                return None
            self.current = (name, rate)
        else:
            return None
        return ""


class FakeScreen:
    """An X server without outputs, like the headless mode of the NVIDIA driver."""

    size, rate, monitors = "1920 x 1080", None, ()

    def run(self, *cmd):
        if cmd[0] == "xprop":
            if "-set" in cmd:
                self.rate = cmd[-1]
            return f"_KYBER_RATE(CARDINAL) = {self.rate}" if self.rate else "_KYBER_RATE:  not found."
        if cmd[1] == "--current":
            return f"Screen 0: minimum 8 x 8, current {self.size}, maximum 32767 x 32767\n"
        if cmd[1] == "--listmonitors":
            return "".join(f" 0: {name} 1920/520x1080/290+0+0 \n" for name in self.monitors)
        if cmd[1] == "--fb":
            self.size = cmd[2].replace("x", " x ")
        elif cmd[1] == "--delmonitor":
            self.monitors = tuple(m for m in self.monitors if m != cmd[2])
        elif cmd[1] == "--setmonitor":
            assert cmd[2] not in self.monitors
            self.monitors += (cmd[2],)
        return ""


class DisplayTest(unittest.TestCase):
    def test_screen_without_outputs(self):
        server = FakeScreen()
        for size in ((1920, 1080, 60), (2560, 1440, 120), (1280, 720, 120), (1280, 720, 60)):
            result = self.switch(server, *size)
            self.assertEqual((result["status"], result["width"], result["height"], result["rate"]), ("ok", *size))
            self.assertEqual(server.monitors, ("kyber",))

    def switch(self, server, *args):
        with patch.object(display, "run", side_effect=server.run):
            return display.set_resolution(*args)

    def test_timings_match_the_requested_refresh(self):
        for width, height, rate in [(2880, 1800, 60), (1280, 800, 120), (1366, 768, 59)]:
            with self.subTest(width=width, height=height, rate=rate):
                name, fields = display.modeline(width, height, rate)
                hz = float(fields[0]) * 1_000_000 / (int(fields[4]) * int(fields[8]))
                self.assertAlmostEqual(hz, rate, delta=0.001)
                self.assertNotEqual(name, f"{width}x{height}_{rate}.00")

    def test_output_selection(self):
        plain = "HDMI-0 connected (normal)\n   1920x1080  60.00\nDP-1 connected 1920x1080+0+0 (normal)\n"
        self.assertEqual(display.parse_xrandr(plain)[1], "DP-1")
        primary = plain + "DFP-0 connected primary 1920x1080+0+0 (normal)\n"
        self.assertEqual(display.parse_xrandr(primary)[1], "DFP-0")
        self.assertIsNone(display.parse_xrandr("")[1])

    def test_existing_mode_is_used_as_is(self):
        server = FakeXrandr({"1920x1080": [60.0, 120.0], "2560x1440": [60.0]}, ("1920x1080", 60.0))
        result = self.switch(server, 2560, 1440, 60)
        self.assertEqual((result["status"], result["output"], result["width"]), ("ok", "DFP-0", 2560))
        self.assertFalse(any("--newmode" in c for c in server.calls))

    def test_refresh_rate_that_no_mode_has(self):
        server = FakeXrandr({"1920x1080": [60.0]}, ("1920x1080", 60.0))
        result = self.switch(server, 1920, 1080, 144)
        self.assertEqual((result["status"], result["rate"]), ("ok", 144))

    def test_custom_size_keeps_the_rate(self):
        server = FakeXrandr({"1920x1080": [60.0]}, ("1920x1080", 60.0))
        result = self.switch(server, 1513, 981, 120)
        self.assertEqual((result["width"], result["height"], result["rate"]), (1512, 980, 120))

    def test_failure_is_reported(self):
        server = FakeXrandr({"1920x1080": [60.0]}, ("1920x1080", 60.0), refuse=("newmode", "mode"))
        result = self.switch(server, 2560, 1440, 60)
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["current"]["width"], 1920)

    def test_nothing_happens_when_already_right(self):
        server = FakeXrandr({"1920x1080": [60.0]}, ("1920x1080", 60.0))
        self.assertEqual(self.switch(server, 1920, 1080, 60)["status"], "ok")
        self.assertTrue(all(c == ("xrandr", "--current") for c in server.calls))


if __name__ == "__main__":
    unittest.main()
