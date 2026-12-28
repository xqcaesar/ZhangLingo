"""Exercise Win32 shutdown with an isolated process, a stalled feed and an open SSE stream."""

from __future__ import annotations

from http.client import HTTPConnection
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
import unittest

BASE = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == "win32", "Win32 tray integration")
class Lifecycle(unittest.TestCase):
    def test_quit_releases_listener_and_persists_final_tick(self):
        result = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", __file__, "--isolated"],
            capture_output=True,
            timeout=15,
            encoding="utf8",
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        status = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertTrue(status["tray"] and status["tracker"])
        self.assertLess(status["shutdown_seconds"], 5)


def exercise(root):
    for src in (*BASE.glob("*.py"), BASE / "zhanglingo.ico"):
        shutil.copyfile(src, root / src.name)
    sys.path.insert(0, str(root))
    import network
    import screentime
    import server
    import tray

    if any(m.ROOT != root for m in (screentime, server, server.tasks, tray)):
        raise RuntimeError("Expected a disposable application root")
    # Keep the real hidden window and message pump but never create a second visible icon,
    # acquire the user's mutex, read the focused application, or contact a publisher.
    server._acquire_single_instance = lambda: True
    tray.NAME = "ZhangLingoTest" + str(os.getpid())
    tray.gui.Shell_NotifyIcon = lambda *args: None
    tray.desktop_icons.DesktopIcons.refresh = lambda self: None
    tray.is_autostart_enabled = lambda: False
    server.notices._push = lambda *args, **kwargs: True
    screentime._get_foreground_app = lambda: ("", "fixture.exe")
    screentime._lookup_friendly_name = lambda *_: "Fixture"
    screentime._user_idle_seconds = lambda: 0
    screentime._is_workstation_locked = lambda: False
    server.PORT = 0
    status = {}
    failures = []
    active = threading.Event()

    def stalled():
        active.set()
        threading.Event().wait(35)

    def exercise_http():
        try:
            port = server.http_server.server_port
            if port == 17386:
                raise RuntimeError("Refusing production port")
            server.ORIGIN = f"http://127.0.0.1:{port}"

            def request(route, body=None):
                client = HTTPConnection("127.0.0.1", port, timeout=4)
                try:
                    if body is None:
                        client.request("GET", route)
                    else:
                        client.request(
                            "POST",
                            route,
                            json.dumps(body),
                            {"Content-Type": "application/json", "Origin": server.ORIGIN},
                        )
                    result = client.getresponse()
                    if result.status != 200:
                        raise RuntimeError((route, result.status, result.read()))
                    return json.loads(result.read())
                finally:
                    client.close()

            pool = network.FetchPool(1)
            try:
                pool.submit(stalled)
                assert active.wait(2)
                status.update(request("/api/status"))
                assert status["pid"] == os.getpid() and status["tracker"] and status["tray"]
                client = HTTPConnection("127.0.0.1", port, timeout=4)
                client.request("GET", "/api/events")
                events = client.getresponse()
                assert events.status == 200
                assert b"ready" in events.readline() + events.readline()
                row = request("/api/tasks", {"title": "Lifecycle"})
                assert row["activeCount"] == 1
                server.tracker._tick_once(37)
                assert request("/api/screentime")["activeSec"] >= 37
                status["start"] = time.monotonic()
                assert request("/api/shutdown", {})["bye"]
                assert b"event: shutdown" in events.read()
                events.close()
                client.close()
            finally:
                pool.shutdown(wait=False)
        except BaseException as exc:
            failures.append(exc)
            server.initiate_shutdown()
        finally:
            finished.set()

    finished = threading.Event()
    server.background = exercise_http
    server.main()
    assert finished.wait(4), "Client did not observe shutdown"
    if failures:
        raise failures[0]
    status["shutdown_seconds"] = time.monotonic() - status.pop("start")
    assert server.http_server.fileno() == -1
    assert not server.tracker._thread.is_alive()
    assert len(json.loads(server.tasks.TASKS_PATH.read_text("utf8"))) == 1
    assert int(screentime.HISTORY_PATH.read_text("utf8").splitlines()[-1].split("\t")[1]) >= 37
    assert "Fixture" in next(screentime.ST_DIR.glob("day_*.tsv")).read_text("utf8")
    assert not failures
    return status


if __name__ == "__main__" and "--isolated" in sys.argv:
    with TemporaryDirectory(prefix="zhanglingo-quit-") as work:
        try:
            print(json.dumps(exercise(Path(work).resolve())), flush=True)
        finally:
            logging.shutdown()
