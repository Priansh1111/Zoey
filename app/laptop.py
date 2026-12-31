"""Reads what is true about the laptop right now. Nothing here changes a setting."""

import ctypes
import re
import socket
import subprocess
import time
import winreg
from concurrent.futures import ThreadPoolExecutor
from ctypes import POINTER, byref, c_float, c_int, c_void_p, c_wchar_p
from datetime import datetime
from uuid import UUID

import pythoncom
import win32api
import win32com.client
import win32con

from . import windows


def query(space, text):
    return win32com.client.GetObject(f"winmgmts:root/{space}").ExecQuery(text)


def registry(root, path, name):
    with winreg.OpenKey(root, path) as key:
        return winreg.QueryValueEx(key, name)[0]


def netsh(*arguments):
    """Return the "Name : value" lines from Windows' Wi-Fi tool."""
    done = subprocess.run(
        ["netsh", "wlan", "show", *arguments], capture_output=True, text=True, errors="replace",
        timeout=10, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return [tuple(p.strip() for p in line.split(" : ", 1)) for line in done.stdout.splitlines() if " : " in line]


def wifi():
    # Windows can hide the first list when location is off, but still names the connection.
    details = dict(netsh("interfaces"))
    network = details.get("SSID")
    for profile in query("StandardCimv2", "select * from MSFT_NetConnectionProfile"):
        internet = "with internet access" if 4 in (profile.IPv4Connectivity, profile.IPv6Connectivity) else "without internet access"
        yield f"Connected to the network {profile.Name} through {profile.InterfaceAlias}, {internet}."
        if "wi-fi" in profile.InterfaceAlias.lower():
            network = network or profile.Name
    if not network:
        yield "Not connected to any Wi-Fi network."
        return
    yield f"The name of the Wi-Fi network in use is {network}."
    if "Signal" in details:
        yield (
            f"Wi-Fi signal: {details['Signal']}, {details.get('Band', '')}, security {details.get('Authentication')}. "
            f"Link speed to the router: {details.get('Receive rate (Mbps)')} megabits per second. "
            "The real internet speed isn't measured."
        )
    nearby = {value for name, value in netsh("networks") if name.startswith("SSID") and value}
    if nearby:
        yield f"Wi-Fi networks nearby: {', '.join(sorted(nearby)[:12])}."


def radios():
    lines = windows.powershell(windows.WINRT + r"""
[void][Windows.Devices.Radios.Radio, Windows.System.Devices, ContentType=WindowsRuntime]
[void][Windows.Devices.Bluetooth.BluetoothDevice, Windows.Devices.Bluetooth, ContentType=WindowsRuntime]
[void][Windows.Devices.Enumeration.DeviceInformation, Windows.Devices.Enumeration, ContentType=WindowsRuntime]
$radios = Wait-For ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
$radios | ForEach-Object { "$($_.Kind) is $($_.State)." }
$query = [Windows.Devices.Bluetooth.BluetoothDevice]::GetDeviceSelectorFromConnectionStatus('Connected')
$found = Wait-For ([Windows.Devices.Enumeration.DeviceInformation]::FindAllAsync($query)) ([Windows.Devices.Enumeration.DeviceInformationCollection])
$names = @($found | ForEach-Object Name | Where-Object { $_ }) -join ', '
if (-not $names) { $names = 'none' }
"Bluetooth devices connected now: $names."
""", timeout=8).splitlines()
    return [line.replace("WiFi is", "Wi-Fi is") for line in lines]


def paired():
    # Asking Windows for devices that are off takes half a minute, so read its list instead.
    names, path = set(), r"SYSTEM\CurrentControlSet\Services\BTHPORT\Parameters\Devices"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as devices:
        for index in range(winreg.QueryInfoKey(devices)[0]):
            try:
                name = registry(devices, winreg.EnumKey(devices, index), "Name")
                names.add(bytes(name).decode("utf-8", "replace").strip("\0"))
            except OSError:
                pass  # Some devices have no name.
    yield f"Bluetooth devices this laptop knows, connected or not: {', '.join(sorted(names - {''})) or 'none'}."


def speakers():
    """Return (volume in percent, muted, whether sound is playing, name) of the sound output."""

    def guid(text):
        return byref((ctypes.c_byte * 16).from_buffer_copy(UUID(text).bytes_le))

    def call(thing, index, *arguments):
        # pywin32 has no wrapper for this part of Windows, so call it by position.
        table = ctypes.cast(thing, POINTER(POINTER(c_void_p))).contents
        kinds = [a if isinstance(a, type) else type(a) for a in (c_void_p, *arguments)]
        kinds = [c_void_p if k is type(byref(c_int())) else k for k in kinds]
        ctypes.WINFUNCTYPE(ctypes.HRESULT, *kinds)(table[index])(thing, *arguments)

    devices, device, volume, meter = c_void_p(), c_void_p(), c_void_p(), c_void_p()
    ctypes.oledll.ole32.CoCreateInstance(
        guid("BCDE0395-E52F-467C-8E3D-C4579291692E"), None, 1,
        guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), byref(devices),
    )
    call(devices, 4, c_int(0), c_int(1), byref(device))  # The default output.
    identity, level, muted = c_wchar_p(), c_float(), c_int()
    call(device, 5, byref(identity))
    call(device, 3, guid("5CDF2C82-841E-4546-9722-0CF74078229A"), c_int(23), c_void_p(), byref(volume))
    call(volume, 9, byref(level))
    call(volume, 15, byref(muted))
    call(device, 3, guid("C02216F6-8C67-4B5B-9D00-D008E73E0064"), c_int(23), c_void_p(), byref(meter))
    loudest, peak = 0, c_float()
    for _ in range(8):  # Music has short gaps, so listen for a moment.
        call(meter, 3, byref(peak))
        loudest = max(loudest, peak.value)
        time.sleep(0.05)
    path = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render\{identity.value.split('.')[-1]}\Properties"
    name = " ".join(registry(winreg.HKEY_LOCAL_MACHINE, path, key) for key in (
        "{a45c254e-df1c-4efd-8020-67d146a850e0},2", "{b3f8fa53-0004-438e-9003-51a46e139bfc},6",
    ))
    return round(level.value * 100), bool(muted.value), loudest > 0.0001, name


def device_batteries():
    """Say how charged Bluetooth devices are, for those that tell Windows."""
    key = (ctypes.c_byte * 20).from_buffer_copy(
        UUID("104EA319-6EE2-4701-BD47-8DDBF425BBE5").bytes_le + (2).to_bytes(4, "little")
    )
    manager, root = ctypes.windll.cfgmgr32, r"SYSTEM\CurrentControlSet\Enum\BTHENUM"

    def folders(path):
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as parent:
            return [winreg.EnumKey(parent, i) for i in range(winreg.QueryInfoKey(parent)[0])]

    for service in folders(root):
        for device in folders(rf"{root}\{service}"):
            node, kind, level, size = c_int(), c_int(), ctypes.c_ubyte(), c_int(1)
            if manager.CM_Locate_DevNodeW(byref(node), rf"BTHENUM\{service}\{device}", 0):
                continue  # Not connected.
            if not manager.CM_Get_DevNode_PropertyW(node, byref(key), byref(kind), byref(level), byref(size), 0):
                name = registry(winreg.HKEY_LOCAL_MACHINE, rf"{root}\{service}\{device}", "FriendlyName")
                inner = re.search(r"\(([^()]+)\)\W*$", name)  # As in "@driver.sys,#2;%1 Hands-Free;(My headphones)".
                name = inner.group(1) if inner else name.split(" Hands-Free")[0]
                yield f"The battery of the Bluetooth device {name} is at {level.value} percent."


def sound():
    level, muted, playing, name = speakers()
    yield f"Volume is {level} percent{' and muted' if muted else ', not muted'}. Sound plays through: {name}."
    yield f"Is any sound or music playing now: {'yes' if playing else 'no'}."


def screen():
    for monitor in query("wmi", "select CurrentBrightness from WmiMonitorBrightness"):
        yield f"Screen brightness is {monitor.CurrentBrightness} percent."
    mode = win32api.EnumDisplaySettings(None, win32con.ENUM_CURRENT_SETTINGS)
    yield f"Screen resolution is {mode.PelsWidth} by {mode.PelsHeight}, at {mode.DisplayFrequency} hertz."
    path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    light = registry(winreg.HKEY_CURRENT_USER, path, "AppsUseLightTheme")
    yield f"Dark mode is {'off' if light else 'on'}."


def machine():
    for item in query("cimv2", "select Manufacturer, Model, SystemFamily from Win32_ComputerSystem"):
        yield f"This laptop is a {item.Manufacturer.title()} {item.SystemFamily or item.Model}, called {win32api.GetComputerName()}."
    for item in query("cimv2", "select Caption, LastBootUpTime, TotalVisibleMemorySize, FreePhysicalMemory from Win32_OperatingSystem"):
        started = datetime.strptime(item.LastBootUpTime[:14], "%Y%m%d%H%M%S")
        total, free = int(item.TotalVisibleMemorySize) / 1024**2, int(item.FreePhysicalMemory) / 1024**2
        path = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
        yield f"It runs {item.Caption}, version {registry(winreg.HKEY_LOCAL_MACHINE, path, 'DisplayVersion')}."
        yield f"Windows last started on {started:%A %d %B at %I:%M %p}."
        yield f"Memory, also called RAM: {round(total)} gigabytes, with {free:.1f} free now."
    path = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
    yield f"Processor: {registry(winreg.HKEY_LOCAL_MACHINE, path, 'ProcessorNameString').strip()}."
    cards = [c.Name for c in query("cimv2", "select Name from Win32_VideoController")]
    yield f"Graphics: {' and '.join(cards)}."


def connections():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as link:
        link.connect(("192.0.2.1", 9))  # Sends nothing. It only picks the address in use.
        yield f"IP address on this network: {link.getsockname()[0]}."
    path = r"Software\Microsoft\Windows NT\CurrentVersion\Windows"
    yield f"Default printer: {registry(winreg.HKEY_CURRENT_USER, path, 'Device').split(',')[0]}."


def apps():
    titles = [f"{re.sub(r'\s+', ' ', title)[:80]} ({program})" for _, title, program in windows.app_windows()]
    yield f"Open windows, front one first: {'; '.join(titles[:12]) or 'none'}."


READERS = (wifi, radios, paired, device_batteries, sound, screen, machine, connections, apps)


def read(reader):
    pythoncom.CoInitialize()
    try:
        return list(reader())
    except Exception as error:  # One missing detail shouldn't hide the others.
        print(f"[laptop] {reader.__name__}: {error}")
        return [f"The {reader.__name__} details can't be read right now."]
    finally:
        pythoncom.CoUninitialize()


def facts():
    """Return everything as short sentences. Reading in parallel takes about a second."""
    with ThreadPoolExecutor(len(READERS)) as pool:
        return [line for lines in pool.map(read, READERS) for line in lines]
