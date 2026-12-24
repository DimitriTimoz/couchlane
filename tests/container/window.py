#!/usr/bin/python3
"""A small application with one window, used by the container test."""

import os
import signal
import sys
import time

from Xlib import X, Xatom, Xutil, display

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
pid = connection.intern_atom("_NET_WM_PID")
window.change_property(pid, Xatom.CARDINAL, 32, [os.getpid()])
if "--panel" in sys.argv:
    # A game in full screen with a panel in its own window, like the ones of Dear ImGui.
    window.change_property(connection.intern_atom("_NET_WM_STATE"), Xatom.ATOM, 32,
                           [connection.intern_atom("_NET_WM_STATE_FULLSCREEN")])
window.map()
if "--panel" in sys.argv:
    connection.sync()
    time.sleep(2)
    panel = screen.root.create_window(200, 150, 300, 200, 0, screen.root_depth, background_pixel=0x996633)
    panel.set_wm_name("Panel")
    panel.set_wm_class("panel", "panel")
    panel.change_property(pid, Xatom.CARDINAL, 32, [os.getpid()])
    motif = connection.intern_atom("_MOTIF_WM_HINTS")
    panel.change_property(motif, motif, 32, [2, 0, 0, 0, 0])
    panel.set_wm_normal_hints(flags=Xutil.USPosition | Xutil.USSize, x=200, y=150)
    panel.map()
kinds = {X.KeyPress: "key+", X.KeyRelease: "key-", X.ButtonPress: "button+", X.ButtonRelease: "button-"}
log = open("/tmp/kyber-test-events", "w", buffering=1)
while True:
    event = connection.next_event()
    if event.type in kinds:
        print(kinds[event.type], event.detail, round(time.monotonic(), 3), file=log)
    if event.type == X.ClientMessage and event.data[1][0] == delete:
        break
