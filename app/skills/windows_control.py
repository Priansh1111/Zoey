"""Close, switch, resize and arrange windows."""

import re

import win32api
import win32con
import win32gui

from .. import windows
from ..matching import compare, pick, words
from ..registry import SkillError, skill

THIS = {"", "it", "this", "that", "window", "this window", "the window", "app", "this app"}
OPTIONAL_NAME = r"(?: (?:the |my )?(?P<name>.+?))?(?: window| app)?"


def find_window(name=""):
    """Return the open window that fits the name, or the one in use."""
    if name.lower() in THIS:
        return windows.focus_app()
    wanted = words(name)
    open_windows = windows.app_windows()
    matches, _ = pick(
        [(*compare(wanted, words(f"{title} {program}")), (handle, title, program))
         for handle, title, program in open_windows]
    )
    # Programs often have names like "msedge", so also accept a plain part of the title.
    if not matches:
        matches = [w for w in open_windows if name.lower() in f"{w[1]} {w[2]}".lower()]
    if not matches:
        raise SkillError(f"I can't see {name} open.")
    return matches[0]


def short_title(window):
    return re.split(r" [-–—|] ", window[1])[-1][:60]


@skill("Apps", rf"(?:close|quit|exit){OPTIONAL_NAME}")
def close_app(zoey, name=""):
    """Close an app or window. Apps still ask you about unsaved work."""
    if re.search(r"\btab\b", name, re.I):
        windows.focus_app()
        windows.press("ctrl", "w")
        return "Closed the tab."
    window = find_window(name)
    win32gui.PostMessage(window[0], win32con.WM_CLOSE, 0, 0)
    return f"Closing {short_title(window)}."


@skill("Apps", r"(?:switch|go back|change|move) to (?:the |my )?(?P<name>.+?)(?: window| app)?")
def switch_to(zoey, name):
    """Bring an app that is already open to the front."""
    window = find_window(name)
    windows.focus(window[0])
    return f"Here's {short_title(window)}."


@skill("Apps", rf"minimi[sz]e(?! every| all){OPTIONAL_NAME}")
def minimise(zoey, name=""):
    """Minimise a window."""
    win32gui.ShowWindow(find_window(name)[0], win32con.SW_MINIMIZE)
    return "Minimised."


@skill("Apps", rf"(?:maximi[sz]e|make (?:it )?full ?screen){OPTIONAL_NAME}")
def maximise(zoey, name=""):
    """Make a window fill the screen."""
    window = find_window(name)
    windows.focus(window[0])
    win32gui.ShowWindow(window[0], win32con.SW_MAXIMIZE)
    return "Maximised."


@skill(
    "Apps",
    r"(?:snap|move|put) (?:the |my )?(?P<name>.*?)(?: window| app)? ?(?:to|on) the (?P<side>left|right)(?: side| half)?",
)
def snap(zoey, side, name=""):
    """Put a window on the left or right half of the screen."""
    window = find_window(name)
    windows.focus(window[0])
    left, top, right, bottom = win32api.GetMonitorInfo(
        win32api.MonitorFromWindow(window[0], win32con.MONITOR_DEFAULTTONEAREST)
    )["Work"]
    half = (right - left) // 2
    win32gui.ShowWindow(window[0], win32con.SW_RESTORE)
    x = left if side.lower() == "left" else left + half
    win32gui.MoveWindow(window[0], x, top, half, bottom - top, True)
    return f"It's on the {side.lower()}."


@skill("Apps", r"(?:show (?:me )?(?:the |my )?desktop|minimi[sz]e (?:everything|all(?: windows)?))")
def show_desktop(zoey):
    """Minimise every window to show the desktop."""
    windows.press("win", "d")
    return "Here's your desktop."


@skill("Apps", r"(?:what(?:'s| is)|which apps are|what apps are) (?:open|running)(?: right now)?")
def list_open_apps(zoey):
    """Say which apps are open."""
    names = list(dict.fromkeys(short_title(w) for w in windows.app_windows()))
    return f"You have {', '.join(names[:8])} open." if names else "Nothing is open."
