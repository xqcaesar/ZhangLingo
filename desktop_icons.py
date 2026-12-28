"""High-DPI notification area and Edge app icons, owned by the tray message thread."""

from __future__ import annotations

from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import logging

import pywintypes
import win32con as con
import win32gui as gui
import win32process
from win32com.propsys import propsys, pscon

_user = ctypes.WinDLL("user32", use_last_error=True)
_TIMER = 0x5A4C
_DPICHANGED = 0x02E0
DISPLAY_MESSAGES = (con.WM_DISPLAYCHANGE, con.WM_SETTINGCHANGE, _DPICHANGED)
# Edge can overwrite WM_SETICON again after creating a window or changing its title.
# Check in short, bounded steps, then stop completely until the next notification.
_DELAYS = (120, 480, 1250, 2400)
_APP_ID = "MSEdge.127.0.0.1_/"

_user.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
_user.SetTimer.restype = ctypes.c_size_t
_user.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
if hasattr(_user, "SetThreadDpiAwarenessContext"):
    _user.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    _user.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p


@contextmanager
def aware():
    """Create the hidden message window in physical pixels, leaving other threads alone."""
    change = getattr(_user, "SetThreadDpiAwarenessContext", None)
    previous = (change(-4) or change(-3)) if change else None
    try:
        yield
    finally:
        if previous:
            change(previous)


def dpi_for(hwnd=0):
    if hwnd and hasattr(_user, "GetDpiForWindow"):
        dpi = _user.GetDpiForWindow(wintypes.HWND(hwnd))
        if dpi:
            return dpi
    with aware():
        if hasattr(_user, "GetDpiForSystem"):
            return _user.GetDpiForSystem() or 96
    return 96


def small_size(dpi):
    if hasattr(_user, "GetSystemMetricsForDpi"):
        size = _user.GetSystemMetricsForDpi(con.SM_CXSMICON, dpi)
        if size:
            return size
    return max(16, round(dpi / 6))


def tray_size():
    # Python normally sees a virtual 96 DPI. Ask Explorer for the actual
    # notification area's DPI, including after the primary monitor changes.
    return small_size(dpi_for(gui.FindWindow("Shell_TrayWnd", None)))


def taskbar_size(dpi):
    # Windows 11's taskbar uses 24 logical pixels, the caption uses 16.
    return max(24, round(24 * dpi / 96))


def _app_id(hwnd):
    store = propsys.SHGetPropertyStoreForWindow(hwnd, propsys.IID_IPropertyStore)
    return store.GetValue(pscon.PKEY_AppUserModel_ID).GetValue() or ""


def _is_app(hwnd):
    # Chrome_WidgetWin_1 is shared with other apps. Ordinary browser tabs do
    # not carry this loopback app ID. Never accept an HWND from a web request.
    if gui.GetClassName(hwnd) != "Chrome_WidgetWin_1":
        return False
    title = gui.GetWindowText(hwnd)
    if title != "ZhangLingo" and not title.endswith(" · ZhangLingo"):
        return False
    app_id = _app_id(hwnd)
    return app_id == _APP_ID or app_id.startswith(_APP_ID + ".")


def _message(hwnd, msg, role, icon=0):
    ok, result = gui.SendMessageTimeout(hwnd, msg, role, icon, con.SMTO_ABORTIFHUNG | con.SMTO_BLOCK, 100)
    if not ok:
        raise TimeoutError("Edge did not respond to an icon message")
    return result


class DesktopIcons:
    """Reuse application-owned HICONs. Edge owns every handle it supplies."""

    def __init__(self, path):
        self.path = str(path)
        self.handles = {}
        self.originals = {}
        self.step = 0

    def load(self, pixels):
        if pixels not in self.handles:
            icon = gui.LoadImage(0, self.path, con.IMAGE_ICON, pixels, pixels, con.LR_LOADFROMFILE)
            if not icon:
                raise OSError("Could not load the application icon")
            self.handles[pixels] = icon
        return self.handles[pixels]

    def _apply(self, hwnd):
        if not _is_app(hwnd):
            return
        owner = tuple(win32process.GetWindowThreadProcessId(hwnd))
        dpi = dpi_for(hwnd)
        for role, size in ((con.ICON_BIG, taskbar_size(dpi)), (con.ICON_SMALL, small_size(dpi))):
            target = self.load(size)
            if _message(hwnd, con.WM_GETICON, role) == target:
                continue
            if tuple(win32process.GetWindowThreadProcessId(hwnd)) != owner:
                return
            previous = _message(hwnd, con.WM_SETICON, role, target)
            if previous not in self.handles.values():
                self.originals[hwnd, owner, role] = previous

    def refresh(self):
        def visit(hwnd, _):
            try:
                self._apply(hwnd)
            except (OSError, pywintypes.error, pywintypes.com_error):
                # A window may close between enumeration and WM_GETICON.
                logging.debug("Window icon unavailable", exc_info=True)
            return True

        gui.EnumWindows(visit, None)
        self.originals = {key: old for key, old in self.originals.items() if gui.IsWindow(key[0])}

    def schedule(self, hwnd):
        self.step = 0
        if not _user.SetTimer(hwnd, _TIMER, _DELAYS[0], None):
            self.refresh()

    def timer(self, hwnd, timer_id):
        if timer_id != _TIMER:
            return False
        _user.KillTimer(hwnd, _TIMER)
        self.refresh()
        self.step += 1
        if self.step < len(_DELAYS):
            _user.SetTimer(hwnd, _TIMER, _DELAYS[self.step], None)
        return True

    def close(self, hwnd):
        _user.KillTimer(hwnd, _TIMER)
        for (window, owner, role), original in self.originals.items():
            try:
                if (
                    gui.IsWindow(window)
                    and tuple(win32process.GetWindowThreadProcessId(window)) == owner
                    and _is_app(window)
                ):
                    if _message(window, con.WM_GETICON, role) in self.handles.values():
                        _message(window, con.WM_SETICON, role, original)
            except (OSError, pywintypes.error, pywintypes.com_error):
                logging.debug("Window closed while releasing its icon", exc_info=True)
        self.originals.clear()
        for handle in self.handles.values():
            try:
                gui.DestroyIcon(handle)
            except gui.error:
                logging.debug("Icon already released", exc_info=True)
        self.handles.clear()
