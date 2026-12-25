"""The voice goes to a program that plays it, and is never late."""

import time
import unittest
from unittest.mock import patch

from kyber_gaming import microphone


class MicrophoneTest(unittest.TestCase):
    def setUp(self):
        real, self.started = microphone.subprocess.Popen, []

        def start(command, **options):
            self.started.append(command)
            return real(["sleep", "30"], **options)

        for patcher in (patch.object(microphone.subprocess, "Popen", start),
                        patch.object(microphone.fcntl, "fcntl", lambda *_: 0)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.microphone = microphone.Microphone()
        self.addCleanup(self.microphone._stop)

    def test_the_rate_of_the_browser(self):
        for rate in (48000, 48000, 44100):
            self.microphone.play(bytes(960), rate)
        self.assertEqual([next(w for w in c if w.startswith("--rate")) for c in self.started], ["--rate=48000", "--rate=44100"])

    def test_late_sound_is_dropped(self):
        before = time.monotonic()
        for _ in range(20):
            self.microphone.play(bytes(microphone.MAX_BYTES), 48000)
        self.assertLess(time.monotonic() - before, 2, "a player that hangs does not hold the request")

    def test_a_player_that_ended_is_replaced(self):
        self.microphone.play(bytes(960), 48000)
        self.microphone._player.kill()
        self.microphone._player.wait()
        self.microphone.play(bytes(960), 48000)
        self.assertEqual(len(self.started), 2)

    def test_it_ends_when_nobody_speaks(self):
        with patch.object(microphone, "IDLE_SECONDS", 0):
            self.microphone.play(bytes(960), 48000)
            player = self.microphone._player
            for _ in range(40):
                if player.poll() is not None:
                    break
                time.sleep(0.1)
        self.assertIsNotNone(player.returncode)
        self.assertIsNone(self.microphone._player)


if __name__ == "__main__":
    unittest.main()
