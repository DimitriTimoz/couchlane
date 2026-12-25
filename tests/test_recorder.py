import os
import unittest
from unittest.mock import patch

import helpers
from kyber_gaming import captures, recorder

SIZE = (1920, 1080)


class FakeRun:
    """Writes one piece of 2 seconds each time ``record`` is called."""
    made = []

    def __init__(self, folder, encoder, rate):
        os.makedirs(folder)
        self.folder, self.encoder, self.started, self.alive = folder, encoder, recorder.time.monotonic(), True
        FakeRun.made.append(self)

    def record(self, count):
        for _ in range(count):
            with open(os.path.join(self.folder, f"{len(os.listdir(self.folder)):06}-{id(self)}.ts"), "wb") as f:
                f.write(b"x")

    def stop(self):
        self.alive = False

    def wait(self):
        pass

    pieces = recorder.Run.pieces


class Now:
    """Runs a thread at once."""
    def __init__(self, target, args=(), daemon=None):
        self.start = lambda: target(*args)


class RecorderTest(helpers.SandboxTest):
    def setUp(self):
        super().setUp()
        FakeRun.made, self.saved, self.now = [], [], 100.0

        def join(runs, target, seconds=None):
            self.saved.append((os.path.basename(target).partition("_")[0], [len(r.pieces()) for r in runs], seconds))
        memory = lambda recording: os.path.join(self.root, "recording" if recording else "replay")  # noqa: E731
        for patcher in (patch.multiple(recorder, Run=FakeRun, join=join), patch.object(recorder.threading, "Thread", Now),
                        patch.object(recorder.time, "monotonic", lambda: self.now),
                        patch.object(recorder.Recorder, "_folder", staticmethod(memory)),
                        patch.object(recorder.display, "current_mode", return_value={"rate": 120}),
                        patch.object(recorder, "KEEP_FREE", 0)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.recorder = recorder.Recorder()

    def play(self, seconds, playing=True, replay=False, app="game", size=SIZE):
        self.recorder.update(app, playing, replay, size)
        if self.recorder.current:
            self.recorder.current.record(seconds // 2)
        self.now += seconds
        self.recorder.update(app, playing, replay, size)

    def test_nothing_is_recorded_without_being_asked(self):
        self.play(30)
        self.assertEqual(FakeRun.made, [])
        self.assertFalse(self.recorder.save_replay())

    def test_a_recording_skips_the_menu(self):
        self.recorder.start("game")
        self.play(10)
        self.play(20, playing=False)
        self.play(6)
        self.assertEqual(self.recorder.status()["recorded"], 16)
        self.recorder.finish()
        self.assertEqual(self.saved, [("game", [5, 3], None)])
        self.assertFalse(self.recorder.status()["recording"])

    def test_the_game_ends_during_a_recording(self):
        self.recorder.start("game")
        self.play(10)
        self.recorder.update(None, False, False, SIZE)
        self.assertEqual((len(self.saved), self.recorder.recording), (1, False))

    def test_another_size_starts_another_video(self):
        self.recorder.start("game")
        self.play(10)
        self.play(10, size=(1280, 720))
        self.assertTrue(self.recorder.recording)
        self.recorder.finish()
        self.assertEqual(len(self.saved), 2)

    def test_only_the_last_minute_is_kept(self):
        self.play(50, replay=True)
        self.recorder.cut()
        self.play(40, replay=True)
        self.assertEqual([len(r.pieces()) for r in FakeRun.made], [12, 20])
        self.assertEqual(self.recorder.status()["replay"], 60)
        self.assertTrue(self.recorder.save_replay())
        self.assertEqual(self.saved, [("game", [12, 20], 60)])
        self.play(4, replay=True)
        self.recorder.update("other", True, True, SIZE)
        self.assertEqual(len(self.saved), 1, "The last minute of another game is not kept")

    def test_an_encoder_that_fails_is_replaced(self):
        with patch.object(recorder.gpu, "load_report", return_value={"encoder": "nvenc"}):
            self.recorder.start("game")
            for _ in range(5):
                self.play(0)
                if self.recorder.current:
                    self.recorder.current.alive = False
        names = [run.encoder[1][1] for run in FakeRun.made]
        self.assertEqual(names, ["h264_nvenc", "libx264", "libx264"])
        self.assertIn("cannot be recorded", self.recorder.status()["error"])
        self.assertFalse(self.recorder.recording)


class JoinTest(helpers.SandboxTest):
    def test_the_end_is_kept_across_runs(self):
        runs, seen = [], []
        for i in range(2):
            run = type("Run", (), {"folder": os.path.join(self.root, str(i)), "pieces": recorder.Run.pieces})()
            os.makedirs(run.folder)
            for piece in range(20):
                with open(os.path.join(run.folder, f"{piece:06}.ts"), "wb") as f:
                    f.write(bytes([i * 20 + piece]))
            runs.append(run)

        def ffmpeg(options):
            if "concat" in options:
                for run in runs:
                    with open(os.path.join(run.folder, "whole"), "rb") as f:
                        seen.append(list(f.read()))
            with open(options[-1], "wb") as f:
                f.write(b"video")
        target = captures.new_path("game", "mp4")
        with patch.object(recorder, "run_ffmpeg", ffmpeg):
            recorder.join(runs, target, 60)
        self.assertEqual(seen, [list(range(9, 20)), list(range(20, 40))])
        self.assertTrue(os.path.isfile(target) and os.path.isfile(captures.poster(os.path.basename(target))))
        self.assertEqual([c["video"] for c in captures.listing()["captures"]], [True])


if __name__ == "__main__":
    unittest.main()
