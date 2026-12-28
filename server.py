"""ZhangLingo's loopback-only Windows tray service and HTTP API."""

from __future__ import annotations

import ctypes
import datetime as dt
import hashlib
import json
import logging
from logging.handlers import RotatingFileHandler
import mimetypes
import os
from pathlib import Path
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

from events import EventBus
import network
import news
from notices import Notices
from safe_io import InvalidStore, atomic_json, load_json
import tasks
import translator
import vocab

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
DATA = ROOT / "data"
PREFS = DATA / "options.json"
PORT = 17386
ORIGIN = f"http://127.0.0.1:{PORT}"
STOP_EVENT = network.stopping
EVENTS = EventBus()
_options_lock = threading.Lock()
_shutdown_lock = threading.Lock()
tray = None
tracker = None
http_server = None


def options():
    return load_json(PREFS, {}, lambda d: isinstance(d, dict))


def set_options(patch):
    allowed = {
        "langMode": ("en", "bi", "zh"),
        "appearance": ("light", "dark", "auto"),
        "sfx": (True, False),
        "alerts": (True, False),
    }
    if not patch or any(
        k not in allowed or value not in allowed[k] or (k in ("sfx", "alerts") and type(value) is not bool)
        for k, value in patch.items()
    ):
        raise ValueError("Invalid setting")
    with _options_lock:
        merged = {**options(), **patch}
        atomic_json(PREFS, merged)
    EVENTS.publish("options", merged)
    return merged


notices = Notices(options, lambda: tray, EVENTS.publish)


def scan():
    if not STOP_EVENT.is_set():
        news.scan(EVENTS.publish, notices.breaking)


def launch(fn):
    threading.Thread(target=fn, name=fn.__name__, daemon=True).start()


def check_tasks():
    triggered = tasks.evaluate_reminders(notify_fn=notices.task)
    if triggered:
        EVENTS.publish("tasks")
    return triggered


def daily_stream():
    if vocab.maybe_auto_stream():
        EVENTS.publish("vocab")


def background():
    """Keep the 15-second reminder check independent from network and model jobs."""
    last_day = ""
    next_scan = next_stream = None
    ticks = 0
    while not STOP_EVENT.is_set():
        now = news.NOW()
        day = now.astimezone(tasks.SH).date().isoformat()
        try:
            check_tasks()
        except Exception:
            logging.exception("Reminder check failed")
        try:
            if last_day != day:
                tasks.maintenance()
                last_day = day
                next_stream = None
                EVENTS.publish("day", day)
            if next_scan is None or now >= next_scan:
                cached = news.read(news.CACHE, {})
                checked = news.date(cached.get("checked"))
                next_scan = checked + dt.timedelta(seconds=news.scan_interval(cached))
                del cached
                if next_scan <= now or checked > now + dt.timedelta(minutes=5):
                    if not news.LOCK.locked():
                        launch(scan)
                    next_scan = now + dt.timedelta(seconds=60)
            if ticks % 4 == 0:
                imported = news.check_inbox()
                generated = news.ensure_digest()
                if imported or generated:
                    EVENTS.publish("news")
                    news.warm_translations(EVENTS.publish, force=True)
            if next_stream is None or now >= next_stream:
                next_stream = now + dt.timedelta(minutes=30)
                launch(daily_stream)
            if ticks and ticks % 8 == 0:
                translator.trim_working_set()
        except Exception:
            logging.exception("Background maintenance failed")
        ticks += 1
        if STOP_EVENT.wait(15):
            break


def snapshot():
    state = news.snapshot()
    if state.get("translationsPending"):
        news.warm_translations(EVENTS.publish)
    try:
        task_summary = tasks.list_tasks()
    except OSError:
        # A damaged task file must not make unrelated pages unreadable.
        logging.exception("Task summary unavailable")
        task_summary = {"activeCount": 0, "urgentCount": 0, "pendingAlerts": [], "unavailable": True}
    state.update(
        app="ZhangLingo",
        tray=tray is not None,
        autostart=tray.is_autostart_enabled() if tray else False,
        screentimeSummary=tracker.summary() if tracker else None,
        tasksSummary={
            k: task_summary[k]
            for k in ("activeCount", "urgentCount", "pendingAlerts", "unavailable")
            if k in task_summary
        },
        restAlert=notices.rest_alert,
        options=options(),
    )
    return state


def stop_workers():
    """Idempotent across tray close, HTTP shutdown and the main thread's finally block."""
    with _shutdown_lock:
        if STOP_EVENT.is_set():
            return
        logging.info("Shutdown requested")
        STOP_EVENT.set()
        EVENTS.close()
        translator.stop()
        if tracker:
            try:
                tracker.stop()
            except OSError:
                logging.exception("Final screen time checkpoint failed, retrying")
                tracker._save_periodic()
        try:
            tasks.maintenance()
        except OSError:
            logging.exception("Final task checkpoint failed")


def initiate_shutdown():
    stop_workers()
    if tray is not None:
        tray.request_quit()
    elif http_server is not None:
        http_server.shutdown()


def icon_response(exe):
    png = tracker.icon_bytes(exe) if tracker and exe else None
    if png:
        return png, "image/png"
    palette = ["#1582CD", "#379F4F", "#9555C4", "#D27700", "#64748B"]
    clean = Path(exe).stem if exe else "A"
    ch = clean[:1].upper() if clean and clean[0].isalnum() else "A"
    color = palette[sum(ord(c) for c in clean.lower()) % len(palette)]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40">'
        f'<rect width="40" height="40" rx="11" fill="{color}"/>'
        f'<text x="20" y="26" text-anchor="middle" fill="#FFF" '
        f'font-family="Nunito,Segoe UI,sans-serif" font-size="19" font-weight="800">{ch}</text>'
        f"</svg>"
    ).encode(), "image/svg+xml"


class UnknownRoute(LookupError):
    """The client requested an unregistered endpoint."""


class Unavailable(RuntimeError):
    """A supported operation requires an unavailable desktop capability."""


def task_request(path, body):
    task_id = body.get("id")
    if path == "/api/tasks":
        result = tasks.create_task(body)
    elif path == "/api/tasks/update":
        result = tasks.update_task(task_id, body)
    elif path == "/api/tasks/delete":
        result = tasks.delete_task(task_id, body.get("revision"))
    elif path == "/api/tasks/restore":
        result = tasks.restore_last_deleted(task_id)
    elif path == "/api/tasks/check":
        triggered = check_tasks()
        return {**tasks.list_tasks(), "triggered": triggered}
    else:
        raise UnknownRoute(path)
    EVENTS.publish("tasks")
    return result


def vocab_request(path, body):
    if path == "/api/vocab/master":
        term = body.get("term")
        value = body.get("mastered")
        if not isinstance(term, str) or not term.strip() or (value is not None and type(value) is not bool):
            raise ValueError("Invalid vocabulary entry")
        result = vocab.toggle_mastered(term.strip(), value)
    elif path == "/api/vocab/next":
        result = vocab.next_batch()
    elif path == "/api/vocab/refill":
        result = vocab.refill_cleared()
    elif path == "/api/vocab/mode":
        result = vocab.set_mode(body.get("mode", "auto"))
    elif path == "/api/vocab/config":
        result = vocab.update_config(body)
    elif path == "/api/vocab/stream":
        count = body.get("count")
        if count is not None and type(count) not in (int, str):
            raise ValueError("Invalid stream size")
        result = vocab.stream_and_refresh(int(count) if count else None)
    else:
        raise UnknownRoute(path)
    EVENTS.publish("vocab")
    return result


def post_request(path, body):
    if STOP_EVENT.is_set():
        raise Unavailable("Shutting down")
    if path == "/api/tasks" or path.startswith("/api/tasks/"):
        return task_request(path, body)
    if path.startswith("/api/vocab/"):
        return vocab_request(path, body)
    if path == "/api/check":
        age = (news.NOW() - news.date(news.read(news.CACHE, {}).get("checked"))).total_seconds()
        if 0 <= age < 45:
            return {"cooldown": int(46 - age)}
        launch(scan)
    elif path == "/api/import":
        news.import_edition(body)
        EVENTS.publish("news")
        news.warm_translations(EVENTS.publish, force=True)
    elif path == "/api/preferences":
        if not body.keys() <= {"langMode", "sfx", "appearance"}:
            raise ValueError("Invalid option")
        return {"ok": True, "options": set_options(body)}
    elif path == "/api/alerts":
        enabled = body.get("enabled")
        if enabled is True and not notices.preview("breaking"):
            raise Unavailable("Notifications unavailable")
        set_options({"alerts": enabled})
    elif path == "/api/autostart":
        if not tray:
            raise Unavailable("Tray unavailable")
        if type(body.get("enabled")) is not bool:
            raise ValueError("Expected enabled")
        tray.set_autostart(body["enabled"])
        if body["enabled"] != tray.is_autostart_enabled():
            raise Unavailable("Could not change autostart")
        return {"ok": True, "enabled": body["enabled"]}
    elif path in ("/api/screentime/config", "/api/screentime/category"):
        if not tracker:
            raise Unavailable("Tracker unavailable")
        if path.endswith("/config"):
            result = {"config": tracker.configure(body)}
        else:
            if not all(isinstance(body.get(key), str) for key in ("exe", "category")):
                raise ValueError("Invalid application category")
            tracker.set_category(body["exe"], body["category"])
            result = {}
        EVENTS.publish("time")
        return {"ok": True, **result}
    elif path == "/api/rest/dismiss":
        notices.dismiss_rest()
    elif path == "/api/window/icon":
        if body:
            raise ValueError("The window icon is chosen locally")
        if tray:
            tray.request_window_icons()
    elif path == "/api/popup/preview":
        kind = body.get("kind", "rest")
        if not isinstance(kind, str):
            raise ValueError("Invalid sample")
        if not notices.preview(kind):
            raise Unavailable("Native popup unavailable")
        return {"ok": True, "kind": kind}
    elif path == "/api/shutdown":
        threading.Timer(0.2, initiate_shutdown).start()
        return {"ok": True, "bye": True}
    else:
        raise UnknownRoute(path)
    return {"ok": True}


_MIME = {
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".woff2": "font/woff2",
    ".webp": "image/webp",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".svg": "image/svg+xml",
}


class AppServer(ThreadingHTTPServer):
    # Edge requests module graphs, fonts and styles in parallel. The Python
    # 3.14 default backlog of five can refuse even a single cold desktop launch.
    request_queue_size = 64


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 12

    def log_message(self, *args):
        pass

    def reply(self, obj, code=200, mime="application/json; charset=utf-8", extra_headers=None):
        body = (
            obj
            if isinstance(obj, bytes)
            else json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
        )
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        if self.close_connection or code != 200:
            self.send_header("Connection", "close")
        no_cache = any(k in mime for k in ("json", "html", "csv", "javascript", "css"))
        self.send_header("Cache-Control", "no-store" if no_cache else "private, max-age=3600")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        # Reuse connections for ordinary static files only. Never leave an
        # unread request body in front of the next request on this socket.
        if "Content-Length" in self.headers or "Transfer-Encoding" in self.headers:
            self.close_connection = True
        self._serve(False)

    def do_POST(self):
        self.close_connection = True
        self._serve(True)

    def _reject(self, error):
        # Returning while the client is still sending its body can reset the
        # socket on Windows and discard the 403. Reply first, then discard only
        # a bounded, declared body. Never parse or dispatch a rejected request.
        self.close_connection = True
        self.reply({"error": error}, 403)
        if self.command != "POST":
            return
        try:
            remaining = int(self.headers.get("Content-Length", "0"))
            deadline = time.monotonic() + 0.2
            while 0 < remaining <= 1_000_000:
                timeout = deadline - time.monotonic()
                if timeout <= 0:
                    break
                self.connection.settimeout(timeout)
                chunk = self.rfile.read1(min(remaining, 16384))
                if not chunk:
                    break
                remaining -= len(chunk)
        except (ValueError, OSError):
            pass

    def _serve(self, post):
        path = ""
        try:
            if self.headers.get("Host") != ORIGIN[7:] or self.headers.get("Origin", ORIGIN) != ORIGIN:
                return self._reject("forbidden")
            parsed = urlsplit(self.path)
            path = unquote(parsed.path)
            if not post:
                return self._get(path, parse_qs(parsed.query, max_num_fields=16))
            if self.headers.get_content_type() != "application/json":
                return self._reject("json_required")
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 1_000_000:
                raise ValueError("Invalid length")
            body = json.loads(self.rfile.read(length), parse_constant=_invalid_number)
            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object")
            result = post_request(path, body)
            if path.startswith("/api/vocab/"):
                return self._reply_vocab(result)
            return self.reply(result)
        except (ConnectionError, TimeoutError):
            return
        except tasks.TaskConflict:
            return self.reply({"error": "task_changed"}, 409)
        except Unavailable:
            return self.reply({"error": "unavailable"}, 409)
        except (UnknownRoute, tasks.TaskNotFound):
            return self.reply({"error": "not_found"}, 404)
        except (ValueError, OverflowError, RecursionError) as exc:
            logging.info("Rejected %s %s (%s)", self.command, path[:100], type(exc).__name__)
            return self.reply({"error": "invalid_data"}, 400)
        except (InvalidStore, PermissionError):
            logging.exception("Storage unavailable for %s %s", self.command, path[:100])
            return self.reply({"error": "storage_unavailable"}, 503)
        except Exception:
            logging.exception("Request failed %s %s", self.command, path[:100])
            return self.reply({"error": "server_error"}, 500)

    def _reply_vocab(self, result):
        # Vocabulary entries usually stay identical across many small progress edits.
        # Match the exact snapshot being sent, even after imports or multi-window changes.
        lists = [result["all"], [w["term"] for w in result["daily"]]]
        encoded = json.dumps(lists, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
        version = hashlib.sha256(encoded).hexdigest()
        result["lexiconVersion"] = version
        if self.headers.get("X-Lexicon-Version") == version:
            del result["all"], result["daily"]
        return self.reply(result)

    def _get(self, path, qs):
        if path.startswith("/api/"):
            self.close_connection = True
        if path == "/api/events":
            return EVENTS.stream(self)
        if path == "/api/state":
            return self.reply(snapshot())
        if path == "/api/status":
            from screentime import get_ram_mb

            return self.reply(
                {
                    "service": "zhanglingo",
                    "pid": os.getpid(),
                    "ramMB": get_ram_mb(),
                    "tracker": bool(tracker),
                    "tray": bool(tray),
                    "version": 16,
                    "build": "16.1",
                }
            )
        if path == "/api/screentime":
            if not tracker:
                raise Unavailable("Tracker unavailable")
            return self.reply(tracker.snapshot((qs.get("date") or [None])[0]))
        if path == "/api/vocab":
            return self._reply_vocab(vocab.get_vocab_state())
        if path == "/api/tasks":
            return self.reply(tasks.list_tasks())
        if path == "/api/screentime/export.csv":
            if not tracker:
                raise Unavailable("Tracker unavailable")
            return self.reply(
                tracker.export_csv(),
                200,
                "text/csv; charset=utf-8",
                {
                    "Content-Disposition": f'attachment; filename="ZhangLingo-ScreenTime-{dt.date.today().isoformat()}.csv"'
                },
            )
        if path == "/api/app-icon":
            data, mime = icon_response((qs.get("exe") or [""])[0])
            return self.reply(data, 200, mime)
        if path == "/favicon.ico":
            ico = ROOT / "zhanglingo.ico"
            if ico.is_file():
                return self.reply(ico.read_bytes(), 200, "image/x-icon")
        if path == "/":
            path = "/static/index.html"
        if path.startswith("/static/"):
            target = (STATIC / path[8:]).resolve()
            if target.is_relative_to(STATIC) and target.is_file():
                mime = (
                    _MIME.get(target.suffix) or mimetypes.guess_type(str(target))[0] or "application/octet-stream"
                )
                return self.reply(target.read_bytes(), 200, mime)
        self.reply({"error": "not_found"}, 404)


def _invalid_number(value):
    raise ValueError("Non-finite JSON number")


def _acquire_single_instance():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    mutex = kernel.CreateMutexW(None, False, "Local\\ZhangLingo_SingleInstance_v1")
    if not mutex:
        raise ctypes.WinError(ctypes.get_last_error())
    if ctypes.get_last_error() == 183:
        kernel.CloseHandle(ctypes.c_void_p(mutex))
        return None
    return mutex


def main():
    global tracker, tray, http_server
    mutex = _acquire_single_instance()
    if mutex is None:
        return
    news.INBOX.mkdir(exist_ok=True, parents=True)
    logging.basicConfig(
        handlers=[RotatingFileHandler(DATA / "service.log", maxBytes=500_000, backupCount=1, encoding="utf8")],
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    import screentime

    http_server = AppServer(("127.0.0.1", PORT), Handler)
    try:
        tracker = screentime.ScreenTimeTracker(
            on_remind=notices.rest, on_status=lambda summary: EVENTS.publish("summary", summary)
        )
        tracker.start()
    except Exception:
        logging.exception("Could not start tracker. Existing data has been preserved.")
        tracker = None
    pump = None
    try:
        import tray as tray_mod

        pump = tray_mod.install(on_refresh=lambda: launch(scan), on_quit=stop_workers)
        tray = tray_mod
    except Exception:
        logging.exception("Notification area unavailable")
    launch(background)
    translator.trim_working_set()
    try:
        if pump:
            launch(http_server.serve_forever)
            pump()
        else:
            http_server.serve_forever()
    finally:
        stop_workers()
        if pump:
            http_server.shutdown()
        http_server.server_close()


if __name__ == "__main__":
    main()
