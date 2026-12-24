#!/usr/bin/python3
"""A small application with one window, used by the container test."""

import signal
import sys
import time

from Xlib import X, display

if "--ignore-term" in sys.argv:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
connection = display.Display()
screen = connection.screen()
window = screen.root.create_window(50, 50, 640, 400, 0, screen.root_depth, background_pixel=0x336699,
                                   event_mask=X.StructureNotifyMask | X.KeyPressMask | X.KeyReleaseMask
                                   | X.ButtonPressMask | X.ButtonReleaseMask)
window.set_wm_name(sys.argv[1])
window.set_wm_class(sys.argv[1], sys.argv[1])
delete = connection.intern_atom("WM_DELETE_WINDOW")
window.set_wm_protocols([delete])
window.map()
kinds = {X.KeyPress: "key+", X.KeyRelease: "key-", X.ButtonPress: "button+", X.ButtonRelease: "button-"}
log = open("/tmp/kyber-test-events", "w", buffering=1)
while True:
    event = connection.next_event()
    if event.type in kinds:
        print(kinds[event.type], event.detail, round(time.monotonic(), 3), file=log)
    if event.type == X.ClientMessage and event.data[1][0] == delete:
        break
