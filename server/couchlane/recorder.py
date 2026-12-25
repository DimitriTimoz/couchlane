"""Record the game as a video: from a moment on, or the last minute that was just played.

The hub is never part of a video. A recording is cut while the quick menu is open, and the
pieces are joined at the end without encoding them again. Runs in the session manager, where
nothing may wait: joining happens in a thread."""

import os
import shutil
import signal
import subprocess
import threading
import time

from . import captures, config, display, gpu

FFMPEG = "/opt/kyber/bin/ffmpeg"
LIBRARIES = "/opt/kyber/lib:/opt/kyber/lib/x86_64-linux-gnu:/opt/kyber/lib64"
REPLAY_SECONDS = 60
PIECE_SECONDS = 2
# The sound starts to be collected this long before the first picture is taken.
SOUND_AHEAD = 0.07
KEEP_FREE = 3_000_000_000
# An encoder that works does not stop by itself.
START_SECONDS = 4
MAX_FAILURES = 3


def encoders(report):
    """Options of ffmpeg, from the preferred encoder to the one that always works."""
    chosen, node = report.get("encoder"), ((report.get("gpu") or {}).get("render_node") or "/dev/dri/renderD128")
    found = []
    if chosen == "nvenc":
        found.append(([], ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "21", "-b:v", "0",
                           "-maxrate", "40M", "-bufsize", "80M"], 60))
    elif chosen and chosen != "x264":
        found.append((["-vaapi_device", node], ["-vf", "format=nv12,hwupload", "-c:v", "h264_vaapi", "-qp", "22"], 60))
    found.append(([], ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p"], 30))
    return found


def command(encoder, rate, output):
    before, video, highest = encoder
    rate = max(1, min(rate, highest))
    return [
        FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *before,
        "-thread_queue_size", "64", "-f", "x11grab", "-framerate", str(rate), "-draw_mouse", "1", "-i", config.DISPLAY,
        "-itsoffset", str(-SOUND_AHEAD), "-thread_queue_size", "1024", "-f", "s16le", "-ar", "48000", "-ac", "2", "-i", "pipe:0",
        "-map", "0:v", "-map", "1:a", *video, "-g", str(rate * PIECE_SECONDS), "-c:a", "aac", "-b:a", "192k",
        "-f", "segment", "-segment_time", str(PIECE_SECONDS), "-segment_format", "mpegts", output]


def environment():
    # The driver that was chosen for VA-API at startup belongs to this too.
    return {**os.environ, **(gpu.load_report().get("encoder_env") or {}), "LD_LIBRARY_PATH": LIBRARIES}


class Run:
    """One uninterrupted piece of video: a process for the sound, and one that encodes."""

    def __init__(self, folder, encoder, rate):
        os.makedirs(folder)
        self.folder, self.started = folder, time.monotonic()
        self.sound = subprocess.Popen(
            ["parec", "--device=@DEFAULT_MONITOR@", "--format=s16le", "--rate=48000", "--channels=2", "--latency-msec=30"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
        try:
            with open("/tmp/couchlane-logs/recorder.log", "ab") as log:
                if log.tell() > 1_000_000:
                    log.truncate(0)
                self.video = subprocess.Popen(command(encoder, rate, os.path.join(folder, "%06d.ts")), stdin=self.sound.stdout,
                                              stdout=subprocess.DEVNULL, stderr=log, env=environment(), start_new_session=True)
        except OSError:
            self.sound.kill()
            raise
        finally:
            self.sound.stdout.close()

    @property
    def alive(self):
        return self.video.poll() is None and self.sound.poll() is None

    def stop(self):
        """Ask for the end. ``wait`` returns once the last piece is written."""
        for process in (self.video, self.sound):
            if process.poll() is None:
                process.send_signal(signal.SIGINT)

    def wait(self):
        for process in (self.video, self.sound):
            end = time.monotonic() + 8
            while process.poll() is None and time.monotonic() < end:
                time.sleep(0.05)
            if process.poll() is None:
                process.kill()

    def pieces(self):
        try:
            return [os.path.join(self.folder, name) for name in sorted(os.listdir(self.folder))]
        except OSError:
            return []


def light(source, target):
    """A smaller copy, for a friend on the other side of the internet."""
    for before, video, _ in encoders(gpu.load_report()):
        scale = r"scale=-2:min(720\,ih)"
        video = list(video)
        if "-vf" in video:
            video[video.index("-vf") + 1] = f"{scale},{video[video.index('-vf') + 1]}"
        else:
            video = ["-vf", scale, *video]
        if "-maxrate" in video:
            video[video.index("-maxrate") + 1] = "6M"
            video[video.index("-bufsize") + 1] = "12M"
        elif "-crf" in video:
            video += ["-maxrate", "6M", "-bufsize", "12M"]
        try:
            run_ffmpeg([*before, "-i", source, *video, "-c:a", "copy", "-movflags", "+faststart", "-f", "mp4", target])
            return True
        except OSError as e:
            print(f"[recorder] No smaller copy: {e}")
            if os.path.exists(target):
                os.unlink(target)
    return False


def join(runs, target, seconds=None, poster=True):
    """Make one video of the pieces of several runs. ``seconds`` keeps only the end. Without a
    ``poster`` it belongs to a moment, and is made small enough to be sent."""
    pieces = [run.pieces() for run in runs]
    if seconds:
        left = -(-seconds // PIECE_SECONDS) + 1
        for i in range(len(pieces) - 1, -1, -1):
            pieces[i] = pieces[i][-left:] if left > 0 else []
            left -= len(pieces[i])
    part = os.path.join(os.path.dirname(target), f".{os.path.basename(target)}.part")
    lists = os.path.join(runs[0].folder, "list.txt")
    joined = []
    try:
        for run, names in zip(runs, pieces):
            # Pieces of one run continue each other, byte after byte.
            if not any(os.path.getsize(name) for name in names):
                continue
            whole = os.path.join(run.folder, "whole")
            with open(whole, "wb") as out:
                for name in names:
                    with open(name, "rb") as f:
                        shutil.copyfileobj(f, out, 1024 * 1024)
                    os.unlink(name)
            joined.append(whole)
        if not joined:
            raise OSError("nothing was recorded")
        with open(lists, "w", encoding="utf-8") as f:
            f.writelines(f"file '{name}'\n" for name in joined)
        run_ffmpeg(["-f", "concat", "-safe", "0", "-i", lists, "-c", "copy", "-bsf:a", "aac_adtstoasc",
                    "-movflags", "+faststart", "-f", "mp4", part])
        if poster:
            picture = captures.poster(os.path.basename(target))
            os.makedirs(os.path.dirname(picture), exist_ok=True)
            try:
                run_ffmpeg(["-sseof", "-1", "-i", part, "-frames:v", "1", "-vf", "scale=960:-2", "-f", "image2", picture])
            except OSError as e:
                print(f"[recorder] No picture for the video: {e}")
        elif light(part, part + ".small"):
            os.replace(part + ".small", part)
        os.replace(part, target)
    finally:
        if os.path.exists(part):
            os.unlink(part)


def run_ffmpeg(options):
    # The game that is played meanwhile comes first.
    done = subprocess.run(["nice", "-n", "15", FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *options],
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, env=environment(), check=False)
    # The session manager collects every child, so the status can be lost. The file tells.
    if not os.path.isfile(options[-1]) or not os.path.getsize(options[-1]):
        raise OSError((done.stderr.strip().splitlines() or ["ffmpeg failed"])[-1][:200])


class Recorder:
    def __init__(self):
        self.recording = False
        self.saving = 0
        self.error = None
        self.app = None
        self.size = None
        self.runs = []
        self.current = None
        self.seconds = 0.0
        self.encoder = 0
        self.failures = 0
        self.count = 0
        # What an earlier process left.
        for folder in (self._folder(True), self._folder(False)):
            shutil.rmtree(folder, ignore_errors=True)

    @staticmethod
    def _folder(recording):
        # A long recording needs the disk. The last minute stays in memory and never wears it out.
        return os.path.join(captures.folder(), ".recording") if recording else "/dev/shm/kyber-replay"

    def status(self):
        length = self.seconds + (time.monotonic() - self.current.started if self.current else 0)
        return {"recording": self.recording, "recorded": round(length) if self.recording else 0,
                "replay": 0 if self.recording else min(REPLAY_SECONDS, round(length)),
                "saving": self.saving > 0, "error": self.error}

    # --- Requests ---------------------------------------------------------------

    def start(self, app):
        if not self.recording:
            self._discard()
            self.recording, self.app, self.error, self.failures = True, app, None, 0

    def finish(self):
        """End the recording and keep it."""
        if self.recording:
            self.recording = False
            self._save(None)

    def save_replay(self):
        if self.recording or not (self.runs or self.current):
            return False
        self._save(REPLAY_SECONDS)
        return True

    def save_clip(self, target, ready):
        """Keep the last minute as a file of its own. ``ready`` is set when there is nothing left to wait for."""
        if self.recording or not (self.runs or self.current) or shutil.disk_usage(config.GAMES_DIR).free < KEEP_FREE:
            ready.set()
        else:
            self._save(REPLAY_SECONDS, target, ready)

    # --- Called regularly -----------------------------------------------------------

    def update(self, app, playing, replay, size):
        """``app`` is the running application or None, ``playing`` whether it is on the screen."""
        if self.app != app or self.size != size and (self.runs or self.current):
            # Pieces of another size cannot be joined to these.
            if self.recording:
                self.finish()
                self.recording = app is not None and app == self.app
            else:
                self._discard()
            self.app = app
        self.size = size
        if self.current and not self.current.alive:
            self._failed()
        wanted = playing and app is not None and (self.recording or replay) and self.failures < MAX_FAILURES
        if wanted and not self.current:
            self._begin()
        elif self.current and not wanted:
            self.cut()
        if self.recording:
            if shutil.disk_usage(config.GAMES_DIR).free < KEEP_FREE:
                self.error = "The recording has ended: the games disk is almost full"
                self.finish()
        elif self.runs or self.current:
            if replay:
                self._forget()
            else:
                self._discard()

    def _begin(self):
        found = encoders(gpu.load_report())
        rate = (display.current_mode() or {}).get("rate") or 60
        self.count += 1
        folder = os.path.join(self._folder(self.recording), f"{self.count:04}")
        try:
            self.current = Run(folder, found[min(self.encoder, len(found) - 1)], rate)
        except OSError as e:
            print(f"[recorder] {type(e).__name__}: {e}")
            self._failed()

    def _failed(self):
        run, self.current = self.current, None
        early = not run or time.monotonic() - run.started < START_SECONDS
        if run:
            run.stop()
            self.seconds += time.monotonic() - run.started
            self.runs.append(run)
        if early:
            self.failures += 1
            self.encoder += 1
            print("[recorder] The encoder does not start. Details are in /tmp/couchlane-logs/recorder.log")
            if self.failures >= MAX_FAILURES and self.recording:
                self.error = "The game cannot be recorded on this server"
                self.recording = False
                self._discard()

    def cut(self):
        """Stop here for now, before something else than the game is shown."""
        if self.current:
            self.current.stop()
            self.seconds += time.monotonic() - self.current.started
            self.runs.append(self.current)
            self.current = None

    def _forget(self):
        """Drop what is older than the last minute."""
        left = REPLAY_SECONDS // PIECE_SECONDS + 2
        for run in [*([self.current] if self.current else []), *reversed(self.runs)]:
            pieces = run.pieces()
            for old in pieces[:max(0, len(pieces) - left)] if left > 0 else pieces:
                try:
                    os.unlink(old)
                except OSError:
                    pass
            left -= len(pieces)
        for run in [r for r in self.runs if not r.alive and not r.pieces()]:
            shutil.rmtree(run.folder, ignore_errors=True)
            self.runs.remove(run)

    def _take(self):
        self.cut()
        runs, self.runs, self.seconds = self.runs, [], 0.0
        return runs

    def _discard(self):
        runs = self._take()
        if runs:
            threading.Thread(target=self._clean, args=(runs,), daemon=True).start()

    @staticmethod
    def _clean(runs):
        for run in runs:
            run.wait()
            shutil.rmtree(run.folder, ignore_errors=True)

    def _save(self, seconds, target=None, ready=None):
        runs, app = self._take(), self.app
        if runs:
            self.saving += 1
            threading.Thread(target=self._write, args=(runs, app, seconds, target, ready), daemon=True).start()
        elif ready:
            ready.set()

    def _write(self, runs, app, seconds, target=None, ready=None):
        try:
            for run in runs:
                run.wait()
            if target:
                join(runs, target, seconds, poster=False)
            else:
                target = captures.new_path(app, "mp4")
                join(runs, target, seconds)
            print(f"[recorder] Saved {os.path.basename(target)}.")
        except Exception as e:
            print(f"[recorder] {type(e).__name__}: {e}")
            self.error = f"The video was not saved: {e}"
        finally:
            self._clean(runs)
            self.saving -= 1
            if ready:
                ready.set()

    def close(self):
        """Keep what is being recorded when the container stops."""
        self.finish()
        self._discard()
        end = time.monotonic() + 10
        while self.saving and time.monotonic() < end:
            time.sleep(0.1)
