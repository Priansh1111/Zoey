"""Record the screen."""

import subprocess
from datetime import datetime

from ..recorder import FOLDER, LONGEST, recorder
from ..registry import SkillError, skill
from .planner import NUMBER, parse_when

NAME = r"(?:the |a |my )?(?:screen )?record(?:ing|er)(?: (?:of )?(?:the |my )?screen)?"
LENGTH = rf"(?: for (?P<duration>{NUMBER} (?:second|minute|hour)s?))?"


def say_length(seconds):
    minutes, seconds = divmod(round(seconds), 60)
    parts = [f"{n} {name}{'' if n == 1 else 's'}" for n, name in ((minutes, "minute"), (seconds, "second")) if n]
    return " and ".join(parts) or "0 seconds"


@skill(
    "Screen",
    rf"(?:start|begin|turn on|switch on) {NAME}{LENGTH}",
    rf"(?:turn|switch) {NAME} on",
    rf"(?:start to |start )?(?:screen )?record (?:the |my )?(?:screen|laptop screen){LENGTH}",
    r"screen record",
)
def start_recording(zoey, duration=""):
    """Start recording the screen as a video, without sound, optionally for a length such as 30 seconds."""
    if recorder.running:
        return f"I'm already recording. It's been {say_length(recorder.seconds)}."
    limit = LONGEST
    if duration:
        now = datetime.now()
        found = parse_when(f"in {duration}", now)
        if not found:
            raise SkillError("How long should I record for? Try: record my screen for 30 seconds.")
        limit = (found[0] - now).total_seconds()
    recorder.start(limit, lambda: zoey.ui.show("notice", text="The screen recording is finished and saved in Videos, Captures."))
    ending = f"I'll stop after {say_length(limit)}." if duration else "Say stop recording when you're done."
    return f"I'm recording your screen now, without sound. {ending}"


@skill("Screen", rf"(?:stop|end|finish|turn off|switch off) {NAME}", rf"(?:turn|switch) {NAME} off")
def stop_recording(zoey):
    """Stop recording the screen and save the video."""
    if not recorder.running:
        raise SkillError("I'm not recording at the moment.")
    path = recorder.stop()
    return f"Stopped. I saved {say_length(recorder.seconds)} of video in Videos, Captures. It's called {path.stem}."


@skill(
    "Screen",
    r"(?:show|open|find|play|let me see)(?: me)? (?:the |my )?(?:last |latest )?(?:screen )?recordings?",
    r"where(?:'s| is| are) (?:the |my )?(?:last |latest )?(?:screen )?recordings?(?: saved)?",
)
def show_recording(zoey):
    """Show the latest screen recording in File Explorer."""
    if recorder.running:
        return "I'm still recording. Say stop recording first."
    videos = sorted(FOLDER.glob("*.mp4"), key=lambda p: p.stat().st_mtime)
    if not videos:
        raise SkillError("There are no screen recordings yet.")
    subprocess.Popen(f'explorer.exe /select,"{videos[-1]}"')
    return f"Your latest recording is {videos[-1].stem}, in Videos, Captures."
