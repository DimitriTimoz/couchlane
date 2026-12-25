#!/usr/bin/python3
"""A virtual controller that follows the commands on its standard input."""

import sys
import time

from uinput import EV_ABS, EV_KEY, Device

SOUTH, EAST = 0x130, 0x131
# The buttons and axes of an Xbox controller.
pad = Device("Microsoft X-Box 360 pad", keys=(SOUTH, EAST, 0x133, 0x134, 0x136, 0x137, 0x13A, 0x13B, 0x13C, 0x13D, 0x13E),
             axes=(0, 1, 2, 3, 4, 5, 0x10, 0x11))


def press(kind, code, value, seconds):
    pad.send((kind, code, value))
    time.sleep(seconds)
    pad.send((kind, code, 0))


for line in sys.stdin:
    command = line.strip()
    if command == "click":
        press(EV_KEY, SOUTH, 1, 0.15)
    elif command == "escape":
        press(EV_KEY, EAST, 1, 0.15)
    elif command == "right":
        press(EV_ABS, 0, 32767, 0.3)
    print(command, flush=True)
