"""Volume, brightness, radios, power, screenshots and laptop health."""

import ctypes
import json
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import win32api

from .. import windows
from ..finder import free_path
from ..matching import number
from ..registry import SkillError, skill

AMOUNT = r"(?: by (?P<amount>[\w\s%-]+?)(?: percent)?)?"
CHANGE = r"(?:(?:set|turn|change|put|bring|increase|raise|decrease|lower|reduce)(?: up| down)? )?(?:the |my )?"
LEVEL = r"(?: up| down)?(?: level)? (?:to|at) (?:around |about )?(?P<level>[\w\s%-]+?)(?: percent)?"
OF_LAPTOP = r"(?: (?:of|on) (?:the |my )?(?:laptop|computer|screen|pc))?"


def percent(value):
    found = number(value)
    if found is None:
        raise SkillError("What percentage would you like?")
    return max(0, min(100, found))


@skill(
    "Laptop",
    CHANGE + r"(?:volume|sound)" + OF_LAPTOP + LEVEL,
)
def set_volume(zoey, level):
    """Set the volume to a percentage."""
    level = percent(level)
    # Each key press moves the volume by 2 percent, so start from zero.
    for _ in range(50):
        windows.press("volume down")
    for _ in range(level // 2):
        windows.press("volume up")
    return f"Volume is at {level // 2 * 2} percent."


@skill(
    "Laptop",
    r"(?:turn (?:the )?(?:volume|sound) up|turn up (?:the )?(?:volume|sound)|(?:increase|raise) (?:the )?volume|volume up|louder|make it louder|turn it up)" + AMOUNT,
)
def volume_up(zoey, amount="10"):
    """Make the sound louder."""
    for _ in range(max(1, percent(amount) // 2)):
        windows.press("volume up")
    return "Louder."


@skill(
    "Laptop",
    r"(?:turn (?:the )?(?:volume|sound) down|turn down (?:the )?(?:volume|sound)|(?:decrease|lower|reduce) (?:the )?volume|volume down|quieter|make it quieter|turn it down)" + AMOUNT,
)
def volume_down(zoey, amount="10"):
    """Make the sound quieter."""
    for _ in range(max(1, percent(amount) // 2)):
        windows.press("volume down")
    return "Quieter."


@skill("Laptop", r"(?:un)?mute(?: (?:the )?(?:sound|volume|laptop|it))?")
def mute(zoey):
    """Mute the sound, or turn it back on."""
    windows.press("volume mute")
    return "Done."


def brightness():
    return int(windows.powershell(
        "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness).CurrentBrightness"
    ).split()[0])


def change_brightness(level):
    windows.powershell(
        "$m = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods;"
        "Invoke-CimMethod -InputObject $m -MethodName WmiSetBrightness "
        "-Arguments @{Timeout=[uint32]1; Brightness=[byte]$env:ZOEY_LEVEL} | Out-Null",
        level=level,
    )
    return f"Brightness is at {level} percent."


@skill(
    "Laptop",
    CHANGE + r"(?:screen )?brightness" + OF_LAPTOP + LEVEL,
)
def set_brightness(zoey, level):
    """Set the screen brightness to a percentage."""
    if number(level) is None and re.search(r"low|down|dim|dark|less|decrease|reduce", level, re.I):
        return brightness_down(zoey)
    if number(level) is None and re.search(r"high|up|bright|more|increase|raise", level, re.I):
        return brightness_up(zoey)
    return change_brightness(percent(level))


@skill(
    "Laptop",
    r"(?:turn (?:the )?brightness up|turn up (?:the )?brightness|(?:increase|raise) (?:the )?brightness|brightness up|brighter|make (?:the screen|it) brighter)" + OF_LAPTOP,
)
def brightness_up(zoey):
    """Make the screen brighter."""
    return change_brightness(min(100, brightness() + 20))


@skill(
    "Laptop",
    r"(?:turn (?:the )?brightness down|turn down (?:the )?brightness|(?:decrease|lower|reduce) (?:the )?brightness|brightness down|dimmer|dim (?:the |my )?screen|make (?:the screen|it) (?:dimmer|darker))" + OF_LAPTOP,
)
def brightness_down(zoey):
    """Make the screen dimmer."""
    return change_brightness(max(5, brightness() - 20))


def on_or_off(state):
    if state.lower() not in ("on", "off"):
        raise SkillError("Should that be on or off?")
    return state.lower()


def switch_radio(kind, state):
    windows.powershell(
        windows.WINRT + r"""
[void][Windows.Devices.Radios.Radio, Windows.System.Devices, ContentType=WindowsRuntime]
$access = Wait-For ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus])
if ($access -ne 'Allowed') { throw "Radio access: $access" }
$radios = Wait-For ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
$radio = $radios | Where-Object { $_.Kind -eq $env:ZOEY_KIND } | Select-Object -First 1
if (-not $radio) { throw 'No such radio' }
[void](Wait-For ($radio.SetStateAsync($env:ZOEY_STATE)) ([Windows.Devices.Radios.RadioAccessStatus]))
""",
        kind=kind, state=state.capitalize(),
    )


@skill("Laptop", r"(?:turn|switch) (?P<state>on|off) (?:the |my )?wi-?fi", r"(?:turn|switch) (?:the |my )?wi-?fi (?P<state>on|off)")
def wifi(zoey, state):
    """Turn Wi-Fi on or off."""
    switch_radio("WiFi", on_or_off(state))
    return f"Wi-Fi is {state.lower()}."


@skill("Laptop", r"(?:turn|switch) (?P<state>on|off) (?:the |my )?bluetooth", r"(?:turn|switch) (?:the |my )?bluetooth (?P<state>on|off)")
def bluetooth(zoey, state):
    """Turn Bluetooth on or off."""
    switch_radio("Bluetooth", on_or_off(state))
    return f"Bluetooth is {state.lower()}."


@skill("Laptop", r"(?:turn|switch) (?P<state>on|off) dark mode", r"(?:turn|switch) dark mode (?P<state>on|off)", r"(?:use|enable) dark mode")
def dark_mode(zoey, state="on"):
    """Turn Windows dark mode on or off."""
    windows.powershell(
        r"$p = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize';"
        "foreach ($n in 'AppsUseLightTheme','SystemUsesLightTheme') {"
        " Set-ItemProperty $p $n ([int]$env:ZOEY_LIGHT) }",
        light=int(on_or_off(state) == "off"),
    )
    return f"Dark mode is {state.lower()}."


@skill("Laptop", r"take a (?:screenshot|screen shot|picture of (?:the|my) screen)", r"(?:a |the )?screenshot")
def take_screenshot(zoey):
    """Save a picture of the screen."""
    folder = Path.home() / "Pictures" / "Screenshots"
    folder.mkdir(parents=True, exist_ok=True)
    path = free_path(folder / f"Zoey {datetime.now():%Y-%m-%d %H.%M.%S}.png")
    windows.screenshot(path)
    return "Screenshot saved in Pictures, Screenshots."


@skill("Laptop", r"(?:how much |what(?:'s| is) (?:the |my )?)?battery(?: (?:level|life|percentage|do i have|is left|have i got))*(?: left)?")
def battery(zoey):
    """Say how much battery the laptop has left. Not for headphones or other devices."""
    class Status(ctypes.Structure):
        _fields_ = [
            ("plugged", ctypes.c_byte), ("flag", ctypes.c_byte), ("percent", ctypes.c_byte),
            ("saver", ctypes.c_byte), ("left", ctypes.c_uint32), ("full", ctypes.c_uint32),
        ]

    status = Status()
    ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status))
    if status.percent < 0:
        return "I can't read the battery."
    state = "and it's plugged in" if status.plugged == 1 else "and it's not charging"
    if status.plugged != 1 and status.left != 0xFFFFFFFF:
        state = f"with about {status.left // 3600} hours {status.left % 3600 // 60} minutes left"
    return f"The battery is at {status.percent} percent, {state}."


@skill("Laptop", r"how much (?:storage|space|disk space)(?: (?:do i have|is|have i got))*(?: left| free)?", r"(?:storage|disk space)")
def storage(zoey):
    """Say how much disk space is free."""
    total, _, free = shutil.disk_usage(Path.home().anchor)
    return f"You have {free // 10**9} gigabytes free out of {total // 10**9}."


@skill("Laptop", r"why is (?:my|the) (?:laptop|computer|pc) (?:so )?slow", r"(?:check|how is) (?:my |the )?(?:laptop|computer|pc|performance)(?: doing)?")
def check_performance(zoey):
    """Explain what is using the processor and memory, for a slow laptop."""
    data = json.loads(windows.powershell(r"""
$os = Get-CimInstance Win32_OperatingSystem
$cpu = (Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average).Average
$top = Get-Process | Group-Object ProcessName | ForEach-Object {
  [pscustomobject]@{ name = $_.Name; mb = [int](($_.Group | Measure-Object WorkingSet64 -Sum).Sum / 1MB) } } |
  Sort-Object mb -Descending | Select-Object -First 3
@{ cpu = [int]$cpu; memory = [int](100 - 100 * $os.FreePhysicalMemory / $os.TotalVisibleMemorySize); top = @($top) } |
  ConvertTo-Json -Compress
"""))
    top = ", ".join(f"{p['name']} with {p['mb'] / 1024:.1f} gigabytes" for p in data["top"])
    verdict = "It looks healthy." if data["cpu"] < 70 and data["memory"] < 85 else "It's under heavy load."
    return (
        f"{verdict} The processor is at {data['cpu']} percent and memory at {data['memory']} percent. "
        f"The biggest memory users are {top}."
    )


@skill("Laptop", r"lock (?:the |my )?(?:laptop|computer|screen|pc)", r"lock it")
def lock(zoey):
    """Lock the laptop."""
    win32api.keybd_event(0, 0, 0, 0)
    ctypes.windll.user32.LockWorkStation()
    return "Locking."


@skill("Laptop", r"(?:put (?:the |my )?(?:laptop|computer|pc) to sleep|go to sleep|sleep)", asks_first=True)
def sleep(zoey):
    """Put the laptop to sleep."""
    zoey.confirm("Put the laptop to sleep?")
    ctypes.windll.powrprof.SetSuspendState(False, False, False)
    return "Good night."


def power(*arguments):
    subprocess.run(["shutdown", *arguments], creationflags=subprocess.CREATE_NO_WINDOW, check=False)


@skill("Laptop", r"(?:shut ?down|turn off|power off)(?: (?:the |my )?(?:laptop|computer|pc))?", asks_first=True)
def shut_down(zoey):
    """Shut the laptop down."""
    zoey.confirm("Shut down the laptop? Unsaved work could be lost.")
    power("/s", "/t", "20")
    return "Shutting down in 20 seconds. Say cancel shutdown to stop it."


@skill("Laptop", r"(?:restart|reboot)(?: (?:the |my )?(?:laptop|computer|pc))?", asks_first=True)
def restart(zoey):
    """Restart the laptop."""
    zoey.confirm("Restart the laptop? Unsaved work could be lost.")
    power("/r", "/t", "20")
    return "Restarting in 20 seconds. Say cancel shutdown to stop it."


@skill("Laptop", r"(?:cancel|stop|abort) (?:the )?(?:shut ?down|restart)")
def cancel_shutdown(zoey):
    """Stop a shutdown or restart that is counting down."""
    power("/a")
    return "Cancelled."


@skill("Laptop", r"what(?:'s| is) the time", r"what time is it(?: now)?", r"(?:tell me )?the time")
def tell_time(zoey):
    """Say the current time."""
    return f"It's {datetime.now():%I:%M %p}.".replace(" 0", " ")


@skill("Laptop", r"what(?:'s| is) (?:the date|today's date)(?: today)?", r"what (?:day|date) is it(?: today)?")
def tell_date(zoey):
    """Say today's date."""
    return f"It's {datetime.now():%A, %B} {datetime.now().day}."


@skill("Laptop", r"(?:start|open|launch|run) (?:yourself |zoey )?(?:with windows|(?:at|on) startup|when (?:windows|my laptop) starts)")
def start_with_windows(zoey, state="on"):
    """Turn starting Zoey together with Windows on or off."""
    from ..config import ROOT

    windows.powershell(
        r"""
$link = Join-Path ([Environment]::GetFolderPath('Startup')) 'Zoey.lnk'
if ($env:ZOEY_STATE -eq 'off') { Remove-Item $link -ErrorAction SilentlyContinue; exit 0 }
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
$s.TargetPath = "$env:ZOEY_ROOT\Zoey.bat"; $s.WorkingDirectory = $env:ZOEY_ROOT; $s.WindowStyle = 7; $s.Save()
""",
        state=on_or_off(state), root=ROOT,
    )
    return "I'll start with Windows." if state == "on" else "I won't start with Windows any more."
