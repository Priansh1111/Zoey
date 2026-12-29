"""Music and video."""

import re
import webbrowser
from urllib.parse import quote_plus

from .. import windows
from ..registry import SkillError, skill
from .web import fetch

THING = r"(?: (?:the |this )?(?:music|song|video|track|it|playback))?"


@skill("Music and video", rf"(?:pause|resume|unpause|play|stop){THING}")
def play_pause(zoey):
    """Pause or resume whatever is playing."""
    windows.press("play pause")
    return "Done."


@skill("Music and video", r"(?:next|skip)(?: (?:the |this )?(?:song|track|video|one))?", r"play the next (?:song|track|one)")
def next_track(zoey):
    """Skip to the next song or video."""
    windows.press("next track")
    return "Skipped."


@skill("Music and video", r"(?:previous|last) (?:song|track|video)", r"(?:play|go back to) the (?:previous|last) (?:song|track|one)")
def previous_track(zoey):
    """Go back to the previous song or video."""
    windows.press("previous track")
    return "Going back."


@skill("Music and video", r"(?:play|put on) (?!it$|that$)(?:me )?(?:some )?(?:the (?:song|video) )?(?P<query>.+?)(?: (?:on|from) youtube)?")
def play_video(zoey, query):
    """Play music, a song, an artist or a video, by finding it on YouTube."""
    address = f"https://www.youtube.com/results?search_query={quote_plus(query)}"
    try:
        found = re.search(r'"videoId":"([\w-]{11})"', fetch(address))
    except SkillError:
        found = None
    if found:
        webbrowser.open(f"https://www.youtube.com/watch?v={found.group(1)}")
        return f"Playing {query}."
    webbrowser.open(address)
    return f"Here's what YouTube has for {query}."
