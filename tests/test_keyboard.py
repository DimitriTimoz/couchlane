"""Text and shortcuts, and the detection of connected clients, without an X server."""

import unittest

import helpers  # noqa: F401
from kyber_gaming import clients, keyboard

TCP = """  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid
   0: 00000000:1F90 00000000:0000 0A 00000000:00000000 00:00000000 00000000  1000
   1: 0100007F:1F90 0100007F:C001 01 00000000:00000000 00:00000000 00000000  1000
   2: 0100007F:C001 0100007F:1F90 01 00000000:00000000 00:00000000 00000000  1000
   3: 0100007F:1F90 0100007F:C002 06 00000000:00000000 00:00000000 00000000  1000
"""


class KeyboardTest(unittest.TestCase):
    def test_text(self):
        self.assertEqual(keyboard.parse_text("aé\r\n\u20ac\x07"), [0x61, 0xE9, 0xFF0D, 0x010020AC])
        for wrong in ("", None, 5, "x" * (keyboard.MAX_TEXT + 1)):
            with self.assertRaises(keyboard.KeyboardError):
                keyboard.parse_text(wrong)

    def test_shortcuts(self):
        self.assertEqual(keyboard.parse_shortcut(["alt", "enter"]), [0xFFE9, 0xFF0D])
        self.assertEqual(keyboard.parse_shortcut(["f12"]), [0xFFC9])
        for wrong in ([], "f1", ["nope"], ["ctrl", "alt", "backspace"], ["alt", "ctrl", "f2"], [["a"]], ["a"] * 5):
            with self.assertRaises((keyboard.KeyboardError, TypeError)):
                keyboard.parse_shortcut(wrong)


class ClientsTest(unittest.TestCase):
    def test_only_established_connections_to_the_stream(self):
        self.assertEqual(clients.count_in(TCP, 8080), 1)
        self.assertEqual(clients.count_in(TCP, 9000), 0)
        self.assertEqual(clients.count_in("", 8080), 0)


if __name__ == "__main__":
    unittest.main()
