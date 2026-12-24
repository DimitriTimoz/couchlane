import unittest
from unittest import mock

import helpers  # noqa: F401
from kyber_gaming import inputs

DEVICES = """I: Bus=0003 Vendor=0000 Product=0000 Version=0000
N: Name="Kyber keyboard"
S: Sysfs=/devices/virtual/input/input13
H: Handlers=sysrq kbd event5

I: Bus=0003 Vendor=046d Product=c52b Version=0111
N: Name="Logitech Receiver"
S: Sysfs=/devices/pci0000:00/usb1/1-1/input/input3
H: Handlers=sysrq kbd event2 js0
"""


class ParseTest(unittest.TestCase):
    def test_reads_names_origin_and_nodes(self):
        self.assertEqual(list(inputs.parse(DEVICES)), [
            ("Kyber keyboard", True, ["event5"]), ("Logitech Receiver", False, ["event2", "js0"])])


class PointerTest(unittest.TestCase):
    def setUp(self):
        self.pointer = inputs.Pointer.__new__(inputs.Pointer)
        self.pointer.display, self.pointer.down, self.sent = mock.Mock(), set(), []
        self.pointer.send = lambda kind, detail, x=0, y=0: self.sent.append((kind, detail, x, y))

    def feed(self, *events):
        self.pointer.handle(b"".join(inputs.EVENT.pack(0, 0, *event) for event in events))

    def test_moves_are_joined_but_stay_before_a_click(self):
        self.feed((2, 0, 3), (2, 1, 4), (0, 0, 0), (2, 0, 1), (1, 0x110, 1), (0, 0, 0), (2, 0, 9))
        self.assertEqual(self.sent, [(6, 1, 4, 4), (4, 1, 0, 0), (6, 1, 9, 0)])

    def test_everything_is_released_when_the_client_leaves(self):
        self.feed((1, 30, 1), (1, 30, 2), (1, 0x111, 1))
        self.sent.clear()
        self.pointer.release()
        self.assertEqual(sorted(self.sent), [(3, 38, 0, 0), (5, 3, 0, 0)])


if __name__ == "__main__":
    unittest.main()
