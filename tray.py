"""ZhangLingo Windows Notification Area (System Tray) & Single-Instance Lifecycle."""

from __future__ import annotations

import logging
from pathlib import Path
import subprocess
import sys
import winreg

import win32api as api
import win32con as con
import win32gui as gui
from win32com.shell import shell, shellcon

import desktop_icons

ROOT = Path(__file__).resolve().parent
APP = ROOT / "open.pyw"
PYTHON = Path(sys.executable).with_name("pythonw.exe")
ICON = ROOT / "zhanglingo.ico"
NAME = "ZhangLingoUnifiedTray17386"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VAL = "ZhangLingo"
TRAY = con.WM_APP + 17
REFRESH_ICONS = con.WM_APP + 18
READY = gui.RegisterWindowMessage("TaskbarCreated")

desktop_lnk = Path(shell.SHGetFolderPath(0, shellcon.CSIDL_DESKTOP, 0, 0)) / "ZhangLingo.lnk"
old_dispatch_startup = Path(shell.SHGetFolderPath(0, shellcon.CSIDL_STARTUP, 0, 0)) / "Dispatch Monitor.lnk"
old_dispatch_desktop = Path(shell.SHGetFolderPath(0, shellcon.CSIDL_DESKTOP, 0, 0)) / "Dispatch.lnk"

handle = None
_on_refresh = None
_on_quit = None


def is_autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as k:
            val, _ = winreg.QueryValueEx(k, RUN_VAL)
            return str(APP).lower() in str(val).lower()
    except OSError:
        return False


def set_autostart(enable: bool):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if enable:
                cmd = f'"{PYTHON}" "{APP}" --monitor'
                winreg.SetValueEx(k, RUN_VAL, 0, winreg.REG_SZ, cmd)
                # Remove old separate LiteTimeMonitor auto-start so only unified ZhangLingo starts
                for legacy in ("LiteTimeMonitor",):
                    try:
                        winreg.DeleteValue(k, legacy)
                    except OSError:
                        pass
            else:
                try:
                    winreg.DeleteValue(k, RUN_VAL)
                except OSError:
                    pass
    except OSError:
        logging.exception("Failed updating autostart registry")
    if enable and old_dispatch_startup.exists():
        try:
            old_dispatch_startup.unlink()
        except OSError:
            pass


def create_desktop_shortcut():
    from win32com.client import Dispatch

    shortcut = Dispatch("WScript.Shell").CreateShortcut(str(desktop_lnk))
    shortcut.TargetPath = str(PYTHON)
    shortcut.Arguments = f'"{APP}"'
    shortcut.Description = "ZhangLingo · Global Breaking News English & Screen Time"
    shortcut.WorkingDirectory = str(ROOT)
    shortcut.IconLocation = f"{ICON},0"
    shortcut.Save()
    return desktop_lnk


def open_app(tab: str = ""):
    args = [str(PYTHON), str(APP)]
    if tab:
        args.append(f"--tab={tab}")
    subprocess.Popen(args, cwd=ROOT, creationflags=subprocess.CREATE_NO_WINDOW)


def notify(
    title: str,
    body: str,
    kind: str = "info",
    buttons: list[dict] | None = None,
    on_action=None,
    duration: float = 11.0,
    sound: bool = True,
    lang: str = "zh",
    appearance: str = "light",
):
    try:
        import desktop_popup

        return desktop_popup.show_popup(
            title=title,
            body=body,
            kind=kind,
            buttons=buttons,
            on_action=on_action,
            duration=duration,
            sound=sound,
            lang=lang,
            appearance=appearance,
        )
    except Exception:
        logging.exception("Native desktop card unavailable")
        return False


def request_window_icons():
    """Queue a refresh on the tray thread. Do not hold up a browser request."""
    if handle:
        try:
            gui.PostMessage(handle, REFRESH_ICONS, 0, 0)
        except gui.error:
            logging.debug("Tray window unavailable", exc_info=True)


def request_quit():
    """Programmatically trigger a clean Win32 tray shutdown (called by /api/shutdown)."""
    if handle:
        try:
            gui.PostMessage(handle, con.WM_CLOSE, 0, 0)
        except Exception:
            pass


def install(on_refresh=None, on_quit=None):
    global handle, _on_refresh, _on_quit
    _on_refresh = on_refresh
    _on_quit = on_quit

    instance = api.GetModuleHandle(None)
    icons = desktop_icons.DesktopIcons(ICON)
    current_size = None

    def update(hwnd, add=False):
        nonlocal current_size
        size = desktop_icons.tray_size()
        if not add and current_size == size:
            return
        icon = icons.load(size)
        flags = gui.NIF_ICON | gui.NIF_MESSAGE | gui.NIF_TIP
        gui.Shell_NotifyIcon(
            gui.NIM_ADD if add else gui.NIM_MODIFY,
            (hwnd, 1, flags, TRAY, icon, "ZhangLingo · 英语突发与轻时监控"),
        )
        current_size = size

    def dispatch(hwnd, msg, wp, lp):
        global handle
        if msg == READY or msg in desktop_icons.DISPLAY_MESSAGES:
            try:
                update(hwnd, add=msg == READY)
            except (OSError, gui.error):
                logging.debug("Tray icon update deferred", exc_info=True)
            if msg != con.WM_SETTINGCHANGE:
                icons.schedule(hwnd)
        elif msg == REFRESH_ICONS:
            icons.schedule(hwnd)
        elif msg == con.WM_TIMER and icons.timer(hwnd, wp):
            return 0
        elif msg == TRAY:
            if lp in (con.WM_LBUTTONUP, con.WM_USER + 5):
                open_app()
            elif lp == con.WM_RBUTTONUP:
                menu = gui.CreatePopupMenu()
                gui.AppendMenu(menu, con.MF_STRING, 1, "打开 ZhangLingo")
                gui.AppendMenu(menu, con.MF_STRING, 7, "每日简报")
                gui.AppendMenu(menu, con.MF_STRING, 8, "科研词本")
                gui.AppendMenu(menu, con.MF_STRING, 6, "清单与日程")
                gui.AppendMenu(menu, con.MF_STRING, 9, "收藏夹")
                gui.AppendMenu(menu, con.MF_STRING, 2, "查看今日轻时统计")
                gui.AppendMenu(menu, con.MF_STRING, 3, "立即刷新新闻热点")
                gui.AppendMenu(menu, con.MF_SEPARATOR, 0, None)
                gui.AppendMenu(
                    menu, con.MF_STRING | (con.MF_CHECKED if is_autostart_enabled() else 0), 4, "开机自动启动"
                )
                gui.AppendMenu(menu, con.MF_SEPARATOR, 0, None)
                gui.AppendMenu(menu, con.MF_STRING, 5, "彻底退出 ZhangLingo")
                x, y = gui.GetCursorPos()
                gui.SetForegroundWindow(hwnd)
                gui.TrackPopupMenu(menu, con.TPM_LEFTALIGN | con.TPM_RIGHTBUTTON, x, y, 0, hwnd, None)
                gui.PostMessage(hwnd, con.WM_NULL, 0, 0)
                gui.DestroyMenu(menu)
        elif msg == con.WM_COMMAND:
            if wp == 1:
                open_app()
            elif wp in (2, 6, 7, 8, 9):
                open_app({2: "time", 6: "tasks", 7: "brief", 8: "words", 9: "saved"}[wp])
            elif wp == 3 and _on_refresh:
                _on_refresh()
            elif wp == 4:
                set_autostart(not is_autostart_enabled())
            elif wp == 5:
                gui.DestroyWindow(hwnd)
        elif msg == con.WM_QUERYENDSESSION:
            return 1
        elif msg == con.WM_ENDSESSION and wp or msg == con.WM_CLOSE:
            gui.DestroyWindow(hwnd)
        elif msg == con.WM_DESTROY:
            handle = None
            try:
                gui.Shell_NotifyIcon(gui.NIM_DELETE, (hwnd, 1))
            except Exception:
                pass
            try:
                icons.close(hwnd)
            except Exception:
                logging.exception("Could not release desktop icons")
            if _on_quit:
                try:
                    _on_quit()
                except Exception:
                    logging.exception("Tray shutdown callback failed")
            gui.PostQuitMessage(0)
        else:
            return gui.DefWindowProc(hwnd, msg, wp, lp)
        return 0

    wc = gui.WNDCLASS()
    wc.hInstance = instance
    wc.lpszClassName = NAME
    wc.lpfnWndProc = dispatch
    try:
        gui.RegisterClass(wc)
    except Exception:
        pass
    with desktop_icons.aware():
        handle = gui.CreateWindow(NAME, "ZhangLingo Monitor", 0, 0, 0, 0, 0, 0, 0, instance, None)
        update(handle, add=True)
        icons.schedule(handle)
    return gui.PumpMessages


if __name__ == "__main__":
    p = create_desktop_shortcut()
    set_autostart(True)
    print("Shortcut:", p)
    print("Autostart:", is_autostart_enabled())
