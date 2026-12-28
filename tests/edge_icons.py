"""Opt-in Windows integration check for Edge --app and the hidden tray window.

Run python -I -X utf8 tests/edge_icons.py. Use a disposable server, Edge profile,
and private tray message pump. Never replace icons in the user's Edge session.
"""

from pathlib import Path
import os
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch

import win32con as con
import win32gui as gui
import win32process


def pixels(icon):
    if not icon:
        return 0
    _, _, _, mask, color = gui.GetIconInfo(icon)
    try:
        bitmap = gui.GetObject(color)
        assert bitmap.bmHeight == bitmap.bmWidth and bitmap.bmBitsPixel == 32
        return bitmap.bmWidth
    finally:
        gui.DeleteObject(mask)
        gui.DeleteObject(color)


def exercise(server):
    import tray
    import desktop_icons as icons

    assert tray.ROOT == server.ROOT and server.PORT != 17386
    server.tray = tray
    # Exercise the same page transitions as the desktop UI with dummy content.
    respond = server.Handler.reply

    def reply(handler, body, *args, **kwargs):
        if handler.path.startswith("/static/app.js?") and isinstance(body, bytes):
            body += b"\nsetTimeout(() => location.hash = 'words', 1800);"
            body += b"\nsetTimeout(() => location.hash = 'brief', 3600);"
        return respond(handler, body, *args, **kwargs)

    server.Handler.reply = reply
    edge = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft/Edge/Application/msedge.exe"
    profile = server.ROOT / "test-browser"
    assert not profile.exists()
    cmd = [
        str(edge),
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--disable-sync",
        "--disable-component-update",
        "--disable-background-networking",
        "--mute-audio",
        "--window-size=1080,740",
        "--window-position=5200,4000",
        "--disable-backgrounding-occluded-windows",
        "--disable-background-timer-throttling",
        "--app=" + server.ORIGIN + "/#tasks",
    ]
    shell_sizes = []
    received = []
    errors = []
    assigned = {}
    proc = None
    apply_icon = icons.DesktopIcons._apply
    request = tray.request_window_icons

    def own(hwnd):
        return (
            proc is not None
            and proc.poll() is None
            and win32process.GetWindowThreadProcessId(hwnd)[1] == proc.pid
        )

    def only_test_process(manager, hwnd):
        if not own(hwnd):
            return
        apply_icon(manager, hwnd)
        if gui.GetWindowText(hwnd).endswith(" · ZhangLingo"):
            assigned.update(manager.handles)

    def capture(operation, note):
        if operation in (gui.NIM_ADD, gui.NIM_MODIFY):
            shell_sizes.append(pixels(note[4]))

    def refresh():
        received.append(time.monotonic())
        request()

    def run():
        nonlocal proc
        hwnd = None
        try:
            startup = subprocess.STARTUPINFO()
            startup.dwFlags = subprocess.STARTF_USESHOWWINDOW
            startup.wShowWindow = con.SW_SHOWNOACTIVATE
            proc = subprocess.Popen(cmd, startupinfo=startup, creationflags=subprocess.CREATE_NO_WINDOW)
            deadline = time.monotonic() + 18
            matched = set()
            stable = None
            last = None
            while time.monotonic() < deadline:
                time.sleep(0.1)
                assert proc.poll() is None, "Temporary Edge process exited"
                if not hwnd:
                    windows = []

                    def find(window, _, matches=windows):
                        if own(window) and gui.GetClassName(window) == "Chrome_WidgetWin_1":
                            if gui.GetWindowText(window).endswith(" · ZhangLingo"):
                                matches.append(window)
                        return True

                    gui.EnumWindows(find, None)
                    if len(windows) != 1:
                        continue
                    hwnd = windows[0]
                assert own(hwnd)
                name = gui.GetWindowText(hwnd)
                dpi = icons.dpi_for(hwnd)
                small, large = icons.small_size(dpi), icons.taskbar_size(dpi)
                pair = tuple(icons._message(hwnd, con.WM_GETICON, k) for k in (con.ICON_SMALL, con.ICON_BIG))
                # Edge can destroy its temporary favicon immediately after WM_GETICON.
                # Inspect only the stable handles owned by our live tray thread.
                if not assigned or pair != (assigned.get(small), assigned.get(large)):
                    stable = last = None
                    continue
                if last != (pair, name):
                    actual = tuple(map(pixels, pair))
                    print("Edge", name, "DPI", dpi, "pixels", actual, flush=True)
                    assert actual == (small, large)
                    last = (pair, name)
                matched.add(name)
                if "Brief" in name and len(matched) >= 3:
                    stable = stable or time.monotonic()
                    if time.monotonic() - stable > 5:
                        break
            else:
                raise AssertionError(f"Missing native icons: {matched}, refreshes={len(received)}")
            assert 3 <= len(received) <= 6, received
            assert shell_sizes == [icons.tray_size()], shell_sizes
            gui.PostMessage(tray.handle, tray.READY, 0, 0)
            for _ in range(40):
                if len(shell_sizes) == 2:
                    break
                time.sleep(0.05)
            assert shell_sizes == [icons.tray_size()] * 2, shell_sizes
            print("Taskbar icons stable on three views. Simulated Explorer restart, tray sizes", shell_sizes)
        except BaseException as exc:
            errors.append(exc)
        finally:
            try:
                if proc is not None and proc.poll() is None:
                    if hwnd and gui.IsWindow(hwnd) and own(hwnd):
                        gui.PostMessage(hwnd, con.WM_CLOSE, 0, 0)
                    try:
                        proc.wait(5)
                    except subprocess.TimeoutExpired:
                        # Only the browser just created with this private profile.
                        proc.terminate()
                        proc.wait(5)
            finally:
                tray.request_quit()

    with (
        patch.object(tray, "NAME", "ZhangLingoIconTest" + str(os.getpid())),
        patch.object(tray, "is_autostart_enabled", return_value=False),
        patch.object(tray, "request_window_icons", refresh),
        patch.object(gui, "Shell_NotifyIcon", capture),
        patch.object(icons.DesktopIcons, "_apply", only_test_process),
    ):
        pump = tray.install()
        worker = threading.Thread(target=run)
        worker.start()
        pump()
        worker.join(8)
        assert not worker.is_alive()
    if errors:
        raise errors[0]


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from ui_fixture import serve

    with tempfile.TemporaryDirectory(prefix="zhanglingo-edge-ico-") as folder:
        serve(Path(folder).resolve(), exercise)
