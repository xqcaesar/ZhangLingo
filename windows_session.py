"""Shared, pointer-width-safe Win32 session probes for the tracker and popups."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

# WinDLL creates a private binding table. Do not mutate ctypes.windll.user32
# globally, as independently declared structures with identical fields still
# have different ctypes identities.
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_DESKTOP_READOBJECTS = 1
_UOI_NAME = 2


class _LastInputInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


_user32.GetLastInputInfo.argtypes = (ctypes.POINTER(_LastInputInfo),)
_user32.GetLastInputInfo.restype = wintypes.BOOL
_user32.OpenInputDesktop.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_user32.OpenInputDesktop.restype = wintypes.HANDLE
_user32.GetUserObjectInformationW.argtypes = (
    wintypes.HANDLE,
    ctypes.c_int,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
)
_user32.GetUserObjectInformationW.restype = wintypes.BOOL
_user32.CloseDesktop.argtypes = (wintypes.HANDLE,)
_user32.CloseDesktop.restype = wintypes.BOOL
_kernel32.GetTickCount.restype = wintypes.DWORD


def is_locked() -> bool:
    handle = _user32.OpenInputDesktop(0, False, _DESKTOP_READOBJECTS)
    if not handle:
        return True
    try:
        name = ctypes.create_unicode_buffer(128)
        size = wintypes.DWORD()
        if not _user32.GetUserObjectInformationW(handle, _UOI_NAME, name, ctypes.sizeof(name), ctypes.byref(size)):
            return True
        return name.value.casefold() not in ("default", "")
    finally:
        _user32.CloseDesktop(handle)


def idle_seconds() -> int:
    info = _LastInputInfo()
    info.cbSize = ctypes.sizeof(info)
    if not _user32.GetLastInputInfo(ctypes.byref(info)):
        return 0
    # Both counters wrap after approximately 49.7 days.
    return ((_kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) // 1000
