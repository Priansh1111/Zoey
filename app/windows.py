"""Everything that talks to Windows directly: keys, windows, clipboard, screen."""

import ctypes
import json
import os
import subprocess
import time

import win32api
import win32clipboard
import win32con
import win32gui
import win32process

from .registry import SkillError

ZOEY_TITLE = "Zoey"

# Without this, Windows reports scaled coordinates and clicks land in the wrong place.
try:
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except (AttributeError, OSError):
    pass


def powershell(script, timeout=30, **values):
    """Run a script. Values arrive as $env:ZOEY_NAME, never pasted into the code."""
    env = {**os.environ, **{f"ZOEY_{k.upper()}": str(v) for k, v in values.items()}}
    prefix = "$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; "
    try:
        done = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", prefix + script],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, env=env, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        raise SkillError("Windows took too long to answer.") from None
    if done.returncode:
        print(f"[windows] {done.stderr.strip()[:400]}")
        raise SkillError("Windows wouldn't let me do that.")
    return done.stdout.strip()


# --- Keys and typing ---

KEYS = {
    "ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "windows": 0x5B,
    "enter": 0x0D, "return": 0x0D, "tab": 0x09, "escape": 0x1B, "esc": 0x1B, "space": 0x20,
    "backspace": 0x08, "delete": 0x2E, "home": 0x24, "end": 0x23,
    "page up": 0x21, "page down": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "volume mute": 0xAD, "volume down": 0xAE, "volume up": 0xAF,
    "next track": 0xB0, "previous track": 0xB1, "stop media": 0xB2, "play pause": 0xB3,
    "plus": 0xBB, "minus": 0xBD,
    **{f"f{n}": 0x6F + n for n in range(1, 25)},
}
EXTENDED = {0x5B, 0x2E, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28, *range(0xAD, 0xB4)}


def press(*names):
    """Press keys together, as in press("ctrl", "shift", "t")."""
    codes = []
    for name in names:
        code = KEYS.get(name) or (ord(name.upper()) if len(name) == 1 and name.isalnum() else None)
        if code is None:
            raise SkillError(f"I don't know the {name} key.")
        codes.append(code)
    for code in codes:
        win32api.keybd_event(code, 0, win32con.KEYEVENTF_EXTENDEDKEY if code in EXTENDED else 0, 0)
    for code in reversed(codes):
        flags = win32con.KEYEVENTF_EXTENDEDKEY if code in EXTENDED else 0
        win32api.keybd_event(code, 0, flags | win32con.KEYEVENTF_KEYUP, 0)
    time.sleep(0.03)


def type_text(text):
    """Put text into the focused app by pasting, then give the clipboard back.

    Simulated typing would be simpler, but Windows 11 apps such as Notepad garble it.
    """
    before = get_clipboard()
    set_clipboard(text)
    press("ctrl", "v")
    time.sleep(0.3)  # Apps read the clipboard a moment after the key press.
    if before:
        set_clipboard(before)

# --- Clipboard ---

def get_clipboard():
    for _ in range(10):
        try:
            win32clipboard.OpenClipboard()
            break
        except win32clipboard.error:
            time.sleep(0.05)
    else:
        return ""
    try:
        if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
            return win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
        return ""
    finally:
        win32clipboard.CloseClipboard()


def set_clipboard(text):
    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, text)
    finally:
        win32clipboard.CloseClipboard()


def get_selection():
    """Return the text selected in the current app, leaving the clipboard as it was."""
    focus_app()
    before = get_clipboard()
    sequence = win32clipboard.GetClipboardSequenceNumber()
    press("ctrl", "c")
    for _ in range(20):
        time.sleep(0.05)
        if win32clipboard.GetClipboardSequenceNumber() != sequence:
            selected = get_clipboard()
            if before:
                set_clipboard(before)
            return selected
    return ""


# --- Windows ---

def is_app_window(handle):
    if not win32gui.IsWindowVisible(handle) or not win32gui.GetWindowText(handle):
        return False
    if win32gui.GetWindowLong(handle, win32con.GWL_EXSTYLE) & win32con.WS_EX_TOOLWINDOW:
        return False
    cloaked = ctypes.c_int(0)  # Store apps leave invisible "cloaked" windows behind.
    ctypes.windll.dwmapi.DwmGetWindowAttribute(handle, 14, ctypes.byref(cloaked), 4)
    return not cloaked.value and win32gui.GetClassName(handle) not in ("Progman", "WorkerW")


def program_name(handle):
    try:
        _, process = win32process.GetWindowThreadProcessId(handle)
        access = win32api.OpenProcess(0x1000, False, process)
        path = win32process.GetModuleFileNameEx(access, 0)
        return os.path.splitext(os.path.basename(path))[0]
    except Exception:  # pywin32 raises its own error type for protected programs.
        return ""


def app_windows():
    """Return [(handle, title, program)] from front to back, without Zoey's own."""
    found = []

    def visit(handle, _):
        if is_app_window(handle) and win32gui.GetWindowText(handle) != ZOEY_TITLE:
            found.append((handle, win32gui.GetWindowText(handle), program_name(handle)))
        return True

    win32gui.EnumWindows(visit, None)
    return found


def is_front(handle, wait=0.4):
    deadline = time.time() + wait
    while win32gui.GetForegroundWindow() != handle:
        if time.time() > deadline:
            return False
        time.sleep(0.02)
    return True


def focus(handle):
    """Bring a window to the front, or stop. Typing into the wrong app is never okay."""
    if win32gui.IsIconic(handle):
        win32gui.ShowWindow(handle, win32con.SW_RESTORE)
    if is_front(handle, wait=0):
        return
    # Windows stops background programs from taking focus, unless they share input
    # with the window that has it now.
    ours = win32api.GetCurrentThreadId()
    for attempt in range(3):
        front, _ = win32process.GetWindowThreadProcessId(win32gui.GetForegroundWindow())
        shared = front not in (0, ours) and ctypes.windll.user32.AttachThreadInput(ours, front, True)
        try:
            if attempt:
                press("f24")  # A key nothing uses. A real key press also unlocks focus.
            win32gui.BringWindowToTop(handle)
            win32gui.SetForegroundWindow(handle)
        except win32gui.error:
            pass
        finally:
            if shared:
                ctypes.windll.user32.AttachThreadInput(ours, front, False)
        if is_front(handle):
            time.sleep(0.1)
            return
    raise SkillError("Windows wouldn't let me switch to that window, so I stopped.")

def focus_app():
    """Focus the app you were using, even if Zoey's own window is in front."""
    open_windows = [w for w in app_windows() if not win32gui.IsIconic(w[0])]
    if not open_windows:
        raise SkillError("I can't see an open window to use.")
    focus(open_windows[0][0])
    return open_windows[0]


# --- Screen ---

CAPTURE = r"""
Add-Type -AssemblyName System.Drawing
Add-Type -Name Dpi -Namespace Zoey -MemberDefinition '
[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
[DllImport("user32.dll")] public static extern int GetSystemMetrics(int i);'
[void][Zoey.Dpi]::SetProcessDPIAware()
$w = [Zoey.Dpi]::GetSystemMetrics(0); $h = [Zoey.Dpi]::GetSystemMetrics(1)
$image = New-Object Drawing.Bitmap $w, $h
$canvas = [Drawing.Graphics]::FromImage($image)
$canvas.CopyFromScreen(0, 0, 0, 0, $image.Size)
$image.Save($env:ZOEY_FILE); $canvas.Dispose(); $image.Dispose()
"""

# Windows has text recognition built in, so nothing leaves the laptop.
WINRT = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
  $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Wait-For($operation, $type) {
  $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation)); [void]$task.Wait(20000); $task.Result
}
"""

READ_IMAGE = WINRT + r"""
[void][Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
[void][Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
[void][Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType=WindowsRuntime]
$file = Wait-For ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:ZOEY_FILE)) ([Windows.Storage.StorageFile])
$stream = Wait-For ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Wait-For ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Wait-For ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
$result = Wait-For ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
$lines = foreach ($line in $result.Lines) {
  ,@($line.Words | ForEach-Object { $b = $_.BoundingRect
    @{ text = $_.Text; x = $b.X; y = $b.Y; w = $b.Width; h = $b.Height } })
}
ConvertTo-Json @($lines) -Depth 4 -Compress
"""


def screenshot(path):
    powershell(CAPTURE, file=path)


def read_image(path):
    """Return the lines of text in an image, each a list of words with positions."""
    output = powershell(READ_IMAGE, timeout=60, file=path)
    lines = json.loads(output) if output else []
    return [line if isinstance(line, list) else [line] for line in lines if line]


def click(x, y):
    win32api.SetCursorPos((int(x), int(y)))
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0)
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0)
