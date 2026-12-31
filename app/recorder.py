"""Records the whole screen to a video, without needing the Windows Game Bar."""

import atexit
import threading
import time
from datetime import datetime
from fractions import Fraction
from pathlib import Path

from .finder import free_path
from .registry import SkillError

FOLDER = Path.home() / "Videos" / "Captures"
FRAMES = 20  # A second.
LONGEST = 2 * 60 * 60  # Seconds, so a forgotten recording can't fill the disk.


class ScreenRecorder:
    def __init__(self):
        self.thread = None
        self.path = None  # The latest recording.
        self.started = 0
        self.seconds = 0
        self.error = None
        self.stopping = threading.Event()
        self.first_frame = threading.Event()

    @property
    def running(self):
        return bool(self.thread and self.thread.is_alive())

    def start(self, limit=LONGEST, on_limit=lambda: None):
        """Start, and return only once the video is really being written."""
        FOLDER.mkdir(parents=True, exist_ok=True)
        self.path = free_path(FOLDER / f"Zoey {datetime.now():%Y-%m-%d %H.%M.%S}.mp4")
        self.error, self.seconds = None, 0
        self.stopping.clear()
        self.first_frame.clear()
        self.thread = threading.Thread(
            target=self._run, args=(min(limit, LONGEST), on_limit), daemon=True, name="screen recorder"
        )
        self.thread.start()
        self.first_frame.wait(10)
        if self.error or not self.first_frame.is_set():
            self.stopping.set()
            raise SkillError("I couldn't record the screen, so nothing is being saved.")

    def stop(self):
        """Finish the video and return its path."""
        self.stopping.set()
        if self.thread:
            self.thread.join(20)
        if self.error or not self.path or not self.path.exists():
            raise SkillError("Something went wrong with the recording, so it may be incomplete.")
        return self.path

    def _run(self, limit, on_limit):
        try:
            self._record(limit)
        except Exception as error:  # Such as a full disk, or the screen being locked.
            print(f"[recorder] {type(error).__name__}: {error}")
            self.error = error
            self.first_frame.set()
        else:
            if not self.stopping.is_set():
                on_limit()

    def _record(self, limit):
        import av

        # This file format stays playable even if Zoey is closed halfway through.
        options = {"movflags": "hybrid_fragmented"}
        with (
            av.open("desktop", format="gdigrab", options={"framerate": str(FRAMES)}) as screen,
            av.open(str(self.path), "w", options=options) as video,
        ):
            size = screen.streams.video[0].codec_context
            stream = video.add_stream("libx264", rate=FRAMES, options={"preset": "veryfast", "crf": "26"})
            coder = stream.codec_context
            coder.width, coder.height = size.width // 2 * 2, size.height // 2 * 2
            coder.pix_fmt, coder.time_base = "yuv420p", Fraction(1, 1000)
            latest = -1
            for frame in screen.decode(video=0):
                if latest < 0:
                    self.started = time.monotonic()
                # Real time, so a busy laptop drops frames instead of speeding the video up.
                self.seconds = time.monotonic() - self.started
                frame = frame.reformat(coder.width, coder.height, "yuv420p")
                latest = max(latest + 1, int(self.seconds * 1000))
                frame.pts, frame.time_base = latest, Fraction(1, 1000)
                frame.pict_type = 0  # Save only what changed. Whole pictures take 30 times the space.
                video.mux(stream.encode(frame))
                self.first_frame.set()
                if self.stopping.is_set() or self.seconds >= limit:
                    break
            video.mux(stream.encode())


recorder = ScreenRecorder()


@atexit.register
def finish():
    if recorder.running:
        recorder.stopping.set()
        recorder.thread.join(10)
