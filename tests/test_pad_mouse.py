import unittest

import helpers  # noqa: F401
from kyber_gaming import pad_mouse
from kyber_gaming.pad_mouse import BUTTON_PRESS, BUTTON_RELEASE, HAT_Y, KEY_PRESS, KEY_RELEASE, LEFT_X, RIGHT_Y

A, B, LB, GUIDE = 0x130, 0x131, 0x136, 0x13C


class ActionsTest(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.actions = pad_mouse.Actions(lambda *event: self.sent.append(event))

    def test_buttons(self):
        for code, down in ((A, True), (A, False), (B, True), (B, False)):
            self.assertTrue(self.actions.button(code, down))
        self.assertEqual(self.sent, [(BUTTON_PRESS, 1), (BUTTON_RELEASE, 1),
                                     (KEY_PRESS, pad_mouse.ESCAPE), (KEY_RELEASE, pad_mouse.ESCAPE)])
        self.assertFalse(self.actions.button(GUIDE, True))

    def test_a_release_without_a_press_does_nothing(self):
        self.actions.button(A, False)
        self.assertEqual(self.sent, [])

    def test_keys_are_released_in_the_opposite_order(self):
        self.actions.button(LB, True)
        self.actions.release()
        self.assertEqual(self.sent, [(KEY_PRESS, pad_mouse.SHIFT), (KEY_PRESS, pad_mouse.TAB),
                                     (KEY_RELEASE, pad_mouse.TAB), (KEY_RELEASE, pad_mouse.SHIFT)])

    def test_directions(self):
        for value in (-1.0, 1.0, 0.0):
            self.actions.axis(HAT_Y, value)
        self.assertEqual(self.sent, [(KEY_PRESS, pad_mouse.UP), (KEY_RELEASE, pad_mouse.UP),
                                     (KEY_PRESS, pad_mouse.DOWN), (KEY_RELEASE, pad_mouse.DOWN)])

    def distance(self, value, steps=120):
        self.actions.axis(LEFT_X, value)
        return sum(self.actions.step(1 / 120, 1080)[0] for _ in range(steps))

    def test_the_stick_is_precise_and_fast(self):
        self.assertEqual(self.distance(0.1), 0)
        self.assertFalse(self.actions.moving)
        self.assertTrue(5 < self.distance(0.3) < 60)
        self.assertTrue(1300 < self.distance(1.0) < 1500)
        self.assertAlmostEqual(self.distance(-1.0), -1404, delta=2)

    def test_the_wheel(self):
        self.actions.axis(RIGHT_Y, 1.0)
        for _ in range(120):
            self.assertEqual(self.actions.step(1 / 120, 1080), (0, 0))
        self.assertIn(self.sent.count((BUTTON_PRESS, 5)), (13, 14))


if __name__ == "__main__":
    unittest.main()
