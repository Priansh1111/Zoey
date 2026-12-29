"""Type text and press shortcuts in whichever app is in use."""

import re

from .. import windows
from ..registry import skill

SHORTCUTS = {
    "copy": ("ctrl", "c"), "paste": ("ctrl", "v"), "cut": ("ctrl", "x"),
    "undo": ("ctrl", "z"), "redo": ("ctrl", "y"), "select all": ("ctrl", "a"),
    "save": ("ctrl", "s"), "print": ("ctrl", "p"), "find": ("ctrl", "f"),
    "new tab": ("ctrl", "t"), "close tab": ("ctrl", "w"), "reopen tab": ("ctrl", "shift", "t"),
    "next tab": ("ctrl", "tab"), "previous tab": ("ctrl", "shift", "tab"),
    "refresh": ("f5",), "go back": ("alt", "left"), "go forward": ("alt", "right"),
    "zoom in": ("ctrl", "plus"), "zoom out": ("ctrl", "minus"),
    "scroll down": ("page down",), "scroll up": ("page up",),
    "enter": ("enter",), "escape": ("escape",), "bold": ("ctrl", "b"), "italic": ("ctrl", "i"),
    "new window": ("ctrl", "n"), "full screen": ("f11",),
}
NAMES = "|".join(sorted(map(re.escape, SHORTCUTS), key=len, reverse=True))


@skill("Typing", r"(?:type|dictate|write down)(?: this| in)?[:,]? (?P<text>.+)")
def type_text(zoey, text):
    """Type the given words, exactly as said, into the app in use."""
    windows.focus_app()
    windows.type_text(text)
    return "Typed."


@skill(
    "Typing",
    rf"(?:press |do |hit )?(?:a |the )?(?P<action>{NAMES})(?: (?:it|that|this|the page|the file|this file|page|the text))?",
    r"open a (?P<action>new tab|new window)",
    r"close (?:the |this )?(?P<action>tab)",
)
def shortcut(zoey, action):
    """Use a shortcut: copy, paste, cut, undo, redo, select all, save, print, find, new tab,
    close tab, reopen tab, next tab, previous tab, refresh, go back, zoom in, scroll down, enter."""
    name = {"tab": "close tab"}.get(action.lower(), action.lower())
    if name not in SHORTCUTS:
        return press_keys(zoey, action)
    windows.focus_app()
    windows.press(*SHORTCUTS[name])
    return "Done."


@skill("Typing", r"press (?P<keys>.+)")
def press_keys(zoey, keys):
    """Press a key combination, such as control shift escape."""
    text = re.sub(r"\s*(?:\+|\band\b|\bplus\b)\s*", " ", keys.lower())
    names = re.findall(r"page up|page down|f\d{1,2}|\w+", text)
    windows.focus_app()
    windows.press(*names)
    return "Done."
