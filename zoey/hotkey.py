"""Hold Ctrl + Space, in any app, to talk.

Windows hands the key press to Zoey alone, so no space is typed into your document.
This is a registered shortcut, not a keyboard logger: Zoey sees no other keys.
"""

import ctypes
import threading
import time
from ctypes import wintypes

MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x1, 0x2, 0x4000
VK_CONTROL, VK_SPACE = 0x11, 0x20
WM_HOTKEY = 0x0312

CHOICES = [
    ("Ctrl + Space", MOD_CONTROL),
    ("Ctrl + Alt + Space", MOD_CONTROL | MOD_ALT),  # If another app owns the first one.
]


def is_down(key):
    return bool(ctypes.windll.user32.GetAsyncKeyState(key) & 0x8000)


class HoldToTalk:
    def __init__(self, on_press, on_release):
        self.on_press = on_press
        self.on_release = on_release
        self.name = None
        self.ready = threading.Event()

    def start(self):
        """Register the shortcut. Returns its name, or None if both are taken."""
        threading.Thread(target=self._run, daemon=True, name="hotkey").start()
        self.ready.wait(5)
        return self.name

    def _run(self):
        user32 = ctypes.windll.user32
        for name, modifiers in CHOICES:
            if user32.RegisterHotKey(None, 1, modifiers | MOD_NOREPEAT, VK_SPACE):
                self.name = name
                break
        self.ready.set()
        if not self.name:
            return
        message = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == WM_HOTKEY:
                self.on_press()
                while is_down(VK_SPACE) and is_down(VK_CONTROL):
                    time.sleep(0.01)
                self.on_release()
