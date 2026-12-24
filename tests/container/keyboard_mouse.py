#!/usr/bin/python3
"""The keyboard and mouse that Kyber creates for a client."""

import time

from uinput import EV_KEY, EV_REL, Device

A, B, SHIFT, LEFT, RIGHT = 30, 48, 42, 0x110, 0x111

keyboard = Device("Kyber keyboard", keys=range(1, 120))
mouse = Device("Kyber mouse", keys=range(0x110, 0x115), rels=(0, 1, 6, 8))
time.sleep(2)
for code, down in ((SHIFT, 1), (A, 1), (A, 0), (SHIFT, 0)):
    keyboard.send((EV_KEY, code, down))
time.sleep(0.2)
for code in (LEFT, RIGHT):
    mouse.send((EV_KEY, code, 1))
    mouse.send((EV_KEY, code, 0))
mouse.send((EV_REL, 8, 1))
mouse.send((EV_REL, 8, -1))
for _ in range(10):
    mouse.send((EV_REL, 0, -12), (EV_REL, 1, -7))
keyboard.send((EV_KEY, B, 1))
print("done", flush=True)
time.sleep(60)
