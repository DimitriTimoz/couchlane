#!/usr/bin/python3
"""A virtual controller that holds Select and Start."""

import time

from uinput import EV_KEY, Device

BTN_SOUTH, BTN_SELECT, BTN_START = 0x130, 0x13A, 0x13B

pad = Device("Test pad", keys=(BTN_SOUTH, BTN_SELECT, BTN_START), axes=(0, 1))
time.sleep(4)
pad.send((EV_KEY, BTN_SELECT, 1), (EV_KEY, BTN_START, 1))
time.sleep(60)
