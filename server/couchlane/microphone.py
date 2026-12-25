"""The microphone of the player, in the games.

The web client records it and sends short pieces, one after the other. They are played into a
virtual microphone (config/pipewire/pipewire.conf.d/30-microphone.conf)."""

import fcntl
import os
import subprocess
import threading
import time

DEVICE = "KyberMicrophoneInput"
RATES = range(8000, 96001)
# One second, far more than a piece.
MAX_BYTES = 2 * 96000
IDLE_SECONDS = 5
# Writes up to this size go through completely or not at all, so samples are never cut in half.
STEP = 2048
# Sound that waits here is late. This holds less than a tenth of a second.
PIPE_BYTES = 8192


class Microphone:
    def __init__(self):
        self._lock = threading.Lock()
        self._player = None
        self._rate = None
        self._last = 0.0

    def _start(self, rate):
        self._player = subprocess.Popen(
            ["pacat", "--playback", "--raw", f"--device={DEVICE}", "--format=s16le", f"--rate={rate}", "--channels=1",
             "--latency-msec=40", "--client-name=Couchlane microphone"],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        self._rate = rate
        pipe = self._player.stdin.fileno()
        os.set_blocking(pipe, False)
        fcntl.fcntl(pipe, getattr(fcntl, "F_SETPIPE_SZ", 1031), PIPE_BYTES)
        threading.Thread(target=self._watch, args=(self._player,), daemon=True, name="microphone").start()

    def _stop(self):
        player, self._player = self._player, None
        if player:
            player.stdin.close()
            player.kill()
            player.wait()

    def _watch(self, player):
        """Stop once nothing is sent anymore."""
        while True:
            time.sleep(1)
            with self._lock:
                if self._player is not player:
                    return
                if time.monotonic() - self._last > IDLE_SECONDS:
                    self._stop()
                    return

    def play(self, data, rate):
        """Play a piece. What does not fit is dropped, so that the voice is never late."""
        with self._lock:
            self._last = time.monotonic()
            if self._player and (self._player.poll() is not None or rate != self._rate):
                self._stop()
            if not self._player:
                self._start(rate)
            pipe = self._player.stdin.fileno()
            try:
                for at in range(0, len(data), STEP):
                    os.write(pipe, data[at:at + STEP])
            except BlockingIOError:
                pass
            except BrokenPipeError:
                self._stop()
