"""Short-lived, bounded network work for the tray service. No disk writes in pool workers."""

from __future__ import annotations

from concurrent.futures import Future
from email.utils import parsedate_to_datetime
import gzip
import io
from queue import Empty, Queue
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

stopping = threading.Event()


class FetchPool:
    """Bound public feed requests without waiting on remote sites during Windows exit.

    Non-daemon ThreadPoolExecutor workers keep Python alive on shutdown. These daemon
    workers run only independent, read-only network calls. The caller owns all commits.
    """

    def __init__(self, max_workers, thread_name_prefix="fetch"):
        self._limit = max_workers
        self._name = thread_name_prefix
        self._jobs = Queue()
        self._threads = []
        self._closed = False

    def submit(self, fn, *args, **kwargs):
        if self._closed or stopping.is_set():
            raise RuntimeError("Service is stopping")
        result = Future()
        self._jobs.put((result, fn, args, kwargs))
        if len(self._threads) < self._limit:
            worker = threading.Thread(target=self._run, name=self._name, daemon=True)
            self._threads.append(worker)
            worker.start()
        return result

    def _run(self):
        while not stopping.is_set():
            job = self._jobs.get()
            if job is None:
                return
            result, fn, args, kwargs = job
            if not result.set_running_or_notify_cancel():
                continue
            try:
                result.set_result(fn(*args, **kwargs))
            except Exception as exc:
                result.set_exception(exc)

    def shutdown(self, wait=True, cancel_futures=False):
        if not self._closed:
            self._closed = True
            if cancel_futures:
                while True:
                    try:
                        job = self._jobs.get_nowait()
                    except Empty:
                        break
                    if job:
                        job[0].cancel()
            for _ in self._threads:
                self._jobs.put(None)
        if wait:
            for worker in self._threads:
                worker.join()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.shutdown(cancel_futures=True)


class Paused(OSError):
    """Previous errors or publisher Retry-After temporarily suppressed this source."""


class Backoff:
    """Per-source failures. Never override an explicit publisher cooldown on manual refresh."""

    def __init__(self):
        self._lock = threading.Lock()
        self._failures = {}

    def call(self, key, fn, *args, group=None):
        with self._lock:
            failures, until = self._failures.get(key, (0, 0))
            if group:
                until = max(until, self._failures.get(group, (0, 0))[1])
            remaining = until - time.monotonic()
            if remaining > 0:
                raise Paused(f"Retry in {int(remaining) + 1}s")
        try:
            value = fn(*args)
        except (OSError, ValueError, TimeoutError) as exc:
            delay = min(6 * 3600, 120 * (2 ** min(failures, 8)))
            if isinstance(exc, HTTPError) and exc.code in (403, 429, 503):
                retry = (exc.headers or {}).get("Retry-After", "").strip()
                delay = max(delay, 3600 if exc.code in (403, 429) else 300)
                try:
                    secs = (
                        int(retry) if retry.isdecimal() else parsedate_to_datetime(retry).timestamp() - time.time()
                    )
                    delay = max(delay, secs)
                except (ValueError, TypeError, OverflowError):
                    pass
            # HTTPError owns the response body even if urlopen never reached "with".
            # Do not leave its connection retained until exception collection.
            if isinstance(exc, HTTPError):
                exc.close()
            with self._lock:
                self._failures[key] = (failures + 1, time.monotonic() + delay)
                if group and isinstance(exc, HTTPError) and exc.code in (403, 429):
                    self._failures[group] = self._failures[key]
            raise
        with self._lock:
            self._failures.pop(key, None)
        return value


backoff = Backoff()


def error_label(exc):
    if isinstance(exc, Paused):
        return str(exc)
    if isinstance(exc, HTTPError):
        return f"HTTP {exc.code}"
    if isinstance(exc, TimeoutError) or (isinstance(exc, URLError) and isinstance(exc.reason, TimeoutError)):
        return "Timeout"
    if isinstance(exc, URLError):
        return "Network or TLS error"
    if isinstance(exc, ValueError) and str(exc) in {"No dated entries", "Insecure redirect", "Response too large"}:
        return str(exc)
    return "Unreadable feed"


def read_limited(response, limit=2_000_000, seconds=10):
    if urlsplit(response.geturl()).scheme != "https":
        raise ValueError("Insecure redirect")
    deadline = time.monotonic() + seconds
    data = bytearray()
    while len(data) <= limit:
        if stopping.is_set() or time.monotonic() >= deadline:
            raise TimeoutError()
        block = response.read1(min(65536, limit + 1 - len(data)))
        if not block:
            if data.startswith(b"\x1f\x8b"):
                # Some publishers return gzip even with Accept-Encoding: identity.
                with gzip.GzipFile(fileobj=io.BytesIO(data)) as compressed:
                    expanded = compressed.read(limit + 1)
                if len(expanded) > limit:
                    raise ValueError("Response too large")
                return expanded
            return bytes(data)
        data.extend(block)
    raise ValueError("Response too large")
