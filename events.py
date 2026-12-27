"""A bounded, in-process event stream. Keep one update per topic, never a per-tab backlog."""

from __future__ import annotations

import json
import select
import threading


class EventBus:
    def __init__(self, max_clients=4):
        self._changed = threading.Condition()
        self._latest = {}
        self._sequence = 0
        self.slots = threading.BoundedSemaphore(max_clients)
        self._closed = False

    def publish(self, topic, payload=None):
        with self._changed:
            if self._closed:
                return
            self._sequence += 1
            self._latest[topic] = (self._sequence, payload)
            self._changed.notify_all()

    def close(self):
        with self._changed:
            self._closed = True
            self._changed.notify_all()

    def wait(self, cursor, timeout=20):
        with self._changed:
            self._changed.wait_for(lambda: self._closed or self._sequence > cursor, timeout)
            return (
                self._sequence,
                {k: data for k, (seq, data) in self._latest.items() if seq > cursor},
                self._closed,
            )

    def stream(self, handler):
        if not self.slots.acquire(blocking=False):
            # Recently hidden tabs may still be asleep in wait(). Wake those once on
            # contention, so a closed socket does not reserve a slot for 20 seconds.
            with self._changed:
                self._sequence += 1
                self._changed.notify_all()
            if not self.slots.acquire(timeout=0.25):
                return handler.reply({"error": "events_busy"}, 503)
        try:
            with self._changed:
                cursor = self._sequence
            handler.connection.settimeout(5)
            handler.send_response(200)
            handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
            handler.send_header("Cache-Control", "no-store")
            handler.send_header("X-Content-Type-Options", "nosniff")
            handler.send_header("Connection", "close")
            handler.end_headers()
            handler.close_connection = True
            out = handler.wfile
            out.write(b"retry: 4000\nevent: ready\ndata: {}\n\n")
            out.flush()
            while True:
                cursor, updates, closed = self.wait(cursor)
                if closed:
                    out.write(b"event: shutdown\ndata: {}\n\n")
                    return
                # SSE is write-only. A readable client socket here usually means EOF.
                if select.select([handler.connection], [], [], 0)[0]:
                    return
                if updates:
                    data = json.dumps(updates, ensure_ascii=False, separators=(",", ":"))
                    out.write(f"id: {cursor}\ndata: {data}\n\n".encode())
                else:
                    out.write(b": keep-alive\n\n")
                out.flush()
        except (OSError, TimeoutError):
            # Tab hidden, navigated away, or client stopped reading.
            return
        finally:
            self.slots.release()
