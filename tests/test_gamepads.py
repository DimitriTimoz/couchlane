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
        pressed = [0, 1.5, 1.5, 1.5, 1.5, 1.5, 0, 1.5, 1.5, 1.5]
        with mock.patch.object(combo, "scan"), mock.patch.object(combo, "pressed", side_effect=pressed):
            fired = [combo.triggered(now) for now in range(100, 110)]
        self.assertEqual([i for i, value in enumerate(fired) if value], [3, 9])

    def test_guide_is_quicker_than_two_buttons(self):
        def keys(*codes):
            data = bytearray(gamepads.KEY_BYTES)
            for code in codes:
                data[code // 8] |= 1 << code % 8
            return data
        combo = gamepads.HomeCombo()
        combo.devices = {"event7": 5}
        for down, seconds in ((keys(), 0), (keys(gamepads.BTN_SELECT), 0), (keys(gamepads.BTN_MODE), 0.45),
                              (keys(gamepads.BTN_SELECT, gamepads.BTN_START), 1.2)):
            def ioctl(_fd, _request, data, down=down):
                data[:] = down
            with mock.patch.object(gamepads, "fcntl", mock.Mock(ioctl=ioctl)):
                self.assertEqual(combo.pressed(), seconds)


if __name__ == "__main__":
    unittest.main()
