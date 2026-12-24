"""Create virtual input devices, like Kyber does."""

import fcntl
import os
import struct

UI_SET_EVBIT, UI_SET_KEYBIT, UI_SET_RELBIT, UI_SET_ABSBIT = 0x40045564, 0x40045565, 0x40045566, 0x40045567
UI_DEV_CREATE = 0x5501
EV_SYN, EV_KEY, EV_REL, EV_ABS = 0, 1, 2, 3


class Device:
    def __init__(self, name, keys=(), rels=(), axes=()):
        self.fd = os.open("/dev/uinput", os.O_WRONLY)
        for kind, request, codes in ((EV_KEY, UI_SET_KEYBIT, keys), (EV_REL, UI_SET_RELBIT, rels),
                                     (EV_ABS, UI_SET_ABSBIT, axes)):
            if codes:
                fcntl.ioctl(self.fd, UI_SET_EVBIT, kind)
            for code in codes:
                fcntl.ioctl(self.fd, request, code)
        limits = struct.pack("64i", *[32767] * 64) + struct.pack("64i", *[-32768] * 64) + bytes(512)
        os.write(self.fd, struct.pack("80sHHHHI", name.encode(), 3, 0x045E, 0x028E, 1, 0) + limits)
        fcntl.ioctl(self.fd, UI_DEV_CREATE)

    def send(self, *events):
        for kind, code, value in (*events, (EV_SYN, 0, 0)):
            os.write(self.fd, struct.pack("llHHi", 0, 0, kind, code, value))
