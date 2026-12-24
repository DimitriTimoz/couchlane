import unittest
from unittest import mock

import helpers  # noqa: F401
from kyber_gaming import gamepads

DEVICES = """I: Bus=0003 Vendor=045e Product=028e Version=0110
N: Name="Microsoft X-Box 360 pad"
H: Handlers=event7 js0
B: KEY=7cdb000000000000 0 0 0 0

I: Bus=0003 Vendor=1234 Product=0001 Version=0001
N: Name="Kyber keyboard js1"
H: Handlers=sysrq kbd event5 leds
B: KEY=1000000000007 ff9f207ac14057ff febeffdfffefffff fffffffffffffffe
"""


class HomeComboTest(unittest.TestCase):
    def test_finds_only_controllers(self):
        self.assertEqual(gamepads.find(DEVICES), ["event7"])

    def test_triggers_once_per_hold(self):
        combo = gamepads.HomeCombo()
        pressed = [False, True, True, True, True, True, False, True, True, True]
        with mock.patch.object(combo, "scan"), mock.patch.object(combo, "pressed", side_effect=pressed):
            fired = [combo.triggered(now) for now in range(100, 110)]
        self.assertEqual([i for i, value in enumerate(fired) if value], [3, 9])


if __name__ == "__main__":
    unittest.main()
