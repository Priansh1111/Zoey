"""Open anything by name: an app, a folder, a website or a file."""

import json
import os
import re
import subprocess
import time
from functools import lru_cache

import win32gui

from .. import finder, windows
from ..matching import best_name, words
from ..registry import SkillError, skill
from .web import SITES, go_to

NICKNAMES = {
    "explorer": "File Explorer", "files": "File Explorer", "browser": "Microsoft Edge",
    "edge": "Microsoft Edge", "opera": "Opera GX Browser", "calc": "Calculator",
    "command prompt": "Command Prompt", "powershell": "Windows PowerShell",
    "teams": "Microsoft Teams", "store": "Microsoft Store", "paint": "Paint",
    "recorder": "Sound Recorder", "terminal": "Terminal",
}


@lru_cache(maxsize=1)
def installed_apps():
    """Return {name: launch id} for everything in the Start menu."""
    output = windows.powershell("Get-StartApps | ConvertTo-Json -Compress")
    apps = json.loads(output) if output else []
    apps = apps if isinstance(apps, list) else [apps]
    return {a["Name"]: a["AppID"] for a in apps if "uninstall" not in a["Name"].lower()}


def find_app(name):
    apps = installed_apps()
    wanted = NICKNAMES.get(" ".join(words(name)), name)
    return best_name(wanted, apps)


def launch(app):
    front, known = win32gui.GetForegroundWindow(), {w[0] for w in windows.app_windows()}
    subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{installed_apps()[app]}"])
    # Wait for its window, so a following step such as typing lands in the new app.
    for _ in range(40):
        time.sleep(0.15)
        new = [w[0] for w in windows.app_windows() if w[0] not in known]
        if new:
            time.sleep(0.4)
            windows.focus(new[0])
            break
        current = win32gui.GetForegroundWindow()
        if current != front and current in known:  # It was already open.
            break
    return f"Opening {app}."


@skill("Apps", r"(?:open|launch|start|run) (?:the )?(?P<name>.+?) (?:app|application|program)")
def open_app(zoey, name):
    """Open an app installed on the laptop, such as Notepad or Calculator. Not for websites."""
    app = find_app(name)
    if " ".join(words(name)) in SITES and (not app or words(app) != words(name)):
        return go_to(name)
    if not app:
        raise SkillError(f"I couldn't find an app called {name}.")
    return launch(app)


@skill(
    "Files",
    r"(?:open|show|go to) (?:me )?(?:the |my )?(?P<name>.+?) folder",
    r"(?:open|show|go to) (?:me )?(?:the |my )?folder (?:called |named )?(?P<name>.+)",
    r"(?:open|show|go to) (?:me )?(?:the |my )?(?P<name>desktop|documents|downloads|pictures|music|videos)",
)
def open_folder(zoey, name):
    """Open a folder in File Explorer."""
    folder = finder.find_folder(name)
    if not folder:
        raise SkillError(f"I couldn't find a folder called {name}.")
    os.startfile(folder)
    return f"Opening {folder.name}."


@skill("Files", r"(?:h?open|oh pen|show)(?: up)? (?:me )?(?:the |my )?file (?:called |named )?(?P<name>.+)")
def open_file(zoey, name):
    """Open a document, picture, song or video from its name."""
    path = zoey.pick_file(name)
    try:
        finder.open_path(path)
    except OSError:
        raise SkillError(f"I found {path.name}, but Windows couldn't open it.") from None
    return f"Opening {path.name}."


# "open edge and fly to the moon" isn't one name, so leave it to the planner.
@skill("Apps", r"(?:h?open|oh pen|launch|start)(?: up)? (?P<name>(?:(?!\band\b|\bthen\b).)+)")
def open_anything(zoey, name):
    """Open something when it isn't clear if it is an app, website, folder or file."""
    plain = re.sub(r"^(?:the|my|a) | in (?:any|a|my|the) browser$", "", name, flags=re.I)
    if re.fullmatch(r"\S+\.(?:com|org|net|in|io|dev|co|edu|gov)(?:/\S*)?", plain, re.I):
        return go_to(plain)
    exact = " ".join(words(plain))
    app = find_app(plain)
    if app and (exact in NICKNAMES or words(app) == words(plain)):
        return launch(app)
    if exact in SITES:
        return go_to(plain)

    _, sure = finder.find_files(name)
    # "My budget" sounds like a file, while "Spotify" sounds like an app.
    if app and not sure and set(words(plain)) & set(words(app)):
        return launch(app)
    if not sure:
        folder = finder.find_folder(plain)
        if folder:
            os.startfile(folder)
            return f"Opening {folder.name}."
        if app:
            return launch(app)
    return open_file(zoey, name)
