import datetime as dt
import gzip
from http.client import HTTPConnection
from io import BytesIO
import json
import threading
from urllib.error import HTTPError
from unittest.mock import Mock, patch

from events import EventBus
import network
import news
import server
import tasks
import translator
from tests.support import IsolatedCase
import vocab


class News(IsolatedCase):
    def setUp(self):
        super().setUp()
        for module in (news, translator, tasks):
            self.isolate(module)
        self.enterContext(patch.object(translator, "_CACHE", {}))
        self.now = dt.datetime(2026, 12, 30, 4, tzinfo=dt.timezone.utc)
        self.enterContext(patch("news.NOW", lambda: self.now))
        self.stories = [
            {
                "title": f"话题 {i}",
                "source": f"Source {i}",
                "id": f"story{i}",
                "url": f"https://example.org/search?q={i}",
                "lang": "zh",
                "published": self.now.isoformat(),
                "level": "watch",
                "sourceType": "social",
            }
            for i in range(6)
        ]
        news.CACHE.write_text(json.dumps({"items": [], "china": self.stories}), encoding="utf8")

    def test_dedup_retains_query_identity_fast_snapshot(self):
        rows = self.stories + [{**self.stories[0], "url": self.stories[0]["url"] + "&utm_source=tracking"}]
        news.CACHE.write_text(json.dumps({"china": rows}), encoding="utf8")
        with patch("translator._run_worker") as worker:
            state = news.snapshot()
            worker.assert_not_called()
        self.assertEqual(state["socialCount"], 6)
        self.assertEqual(state["translationsPending"], 6)
        self.assertEqual(
            news.story_key("https://site/topic?topic_id=2&amp;name=a"),
            news.story_key("https://site/topic?name=a&topic_id=2"),
        )

    def test_new_feed_during_inference_gets_one_followup_pass(self):
        first = threading.Event()
        release = threading.Event()
        complete = threading.Event()
        snapshots, updates = [], []
        self.enterContext(patch.object(news, "_next_warm", 0.0))

        def enrich(items, domestic, editions):
            snapshots.append(len(domestic))
            if len(snapshots) == 1:
                first.set()
                release.wait(3)

        def updated(topic):
            updates.append(topic)
            if len(updates) == 2:
                complete.set()

        with patch.object(translator, "enrich_snapshot", side_effect=enrich):
            news.warm_translations(updated, force=True)
            try:
                self.assertTrue(first.wait(2))
                news.CACHE.write_text(json.dumps({"china": self.stories[:1]}), encoding="utf8")
                for _ in range(3):
                    news.warm_translations(updated, force=True)
            finally:
                release.set()
            self.assertTrue(complete.wait(3))
            self.assertEqual(snapshots, [6, 1])
            self.assertEqual(updates, ["news", "news"])
            self.assertFalse(news._warming)

    def test_trend_uses_title_url_and_publisher_from_same_english_article(self):
        import social

        feed = """<rss xmlns:ht="https://trends.google.com/trending/rss"><channel><item>
            <title>खबर</title><ht:approx_traffic>400+</ht:approx_traffic>
            <ht:news_item>
              <ht:news_item_title>खबर की रिपोर्ट</ht:news_item_title>
              <ht:news_item_source>First</ht:news_item_source>
              <ht:news_item_url>https://example.org/1</ht:news_item_url>
            </ht:news_item>
            <ht:news_item>
              <ht:news_item_title>A new research observatory opens</ht:news_item_title>
              <ht:news_item_source>Second</ht:news_item_source>
              <ht:news_item_url>https://example.org/2</ht:news_item_url>
            </ht:news_item></item></channel></rss>"""
        with patch.object(social, "_get", return_value=feed.encode()):
            items = social._fetch_google_trends("IN", "India Trends", ("India", 20, 77), self.now)
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual(item["title"], "A new research observatory opens")
        self.assertEqual(item["url"], "https://example.org/2")
        self.assertIn("Second", item["summary"])
        self.assertIn("印度热搜", item["summaryZh"])
        self.assertNotIn("खबर", item["summary"])
        news.CACHE.write_text(
            json.dumps({"items": [item, {**item, "title": "खबर की रिपोर्ट", "id": "old"}]}), encoding="utf8"
        )
        self.assertEqual(len(news.snapshot()["items"]), 1)

    def test_manual_edition_wins_over_local_daily_digest(self):
        self.assertTrue(news.ensure_digest())
        self.assertFalse(news.ensure_digest())
        local = news.archive()[0]
        self.assertTrue(local["generated"])
        news.import_edition({**local, "title": "Edited issue"})
        self.assertEqual(len(news.archive()), 1)
        self.assertEqual(news.archive()[0]["title"], "Edited issue")
        self.assertFalse(news.ensure_digest())
        with self.assertRaises(ValueError):
            news.import_edition({**local, "stories": [{"url": "javascript:bad()"}]})
        self.assertEqual(news.archive()[0]["title"], "Edited issue")

    def test_import_round_trip_keeps_supplied_translation_and_previous_edition(self):
        edition = {
            "date": self.now.date().isoformat(),
            "asOf": self.now.isoformat(),
            "title": "当地动态",
            "titleEn": "Local updates",
            "overview": "导读",
            "overviewEn": "Read this",
            "stories": [
                {
                    **self.stories[0],
                    "titleEn": "Edited headline",
                    "summary": "一段话",
                    "summaryEn": "Curated summary",
                    "sources": None,
                }
            ]
            * 2,
            "quiz": [{"question": "何时？", "questionEn": "When?", "answer": "今天", "answerEn": "Today"}],
            "words": [{"term": "flux", "zh": "通量", "example": "A flux.", "meaning": "Flow", "meaningZh": "流量"}],
        }
        news.import_edition(edition)
        original = news.archive()[0]
        self.assertEqual(len(original["stories"]), 1)
        self.assertNotIn("quizKey", original)
        view = news.snapshot()
        saved = view["editions"][0]
        self.assertEqual(saved["titleEn"], "Local updates")
        self.assertEqual(saved["quiz"][0]["answerEn"], "Today")
        self.assertEqual(saved["words"][0]["zh"], "通量")
        self.assertEqual(saved["stories"][0]["summaryEn"], "Curated summary")
        self.assertEqual(view["chinaItems"][0]["titleEn"], "Edited headline")
        edition["quiz"][0]["question"] = "时间？"
        news.import_edition(edition)
        self.assertTrue(news.archive()[0]["quizKey"])
        backup = news.DATA / "backups" / f"brief-{edition['date']}.previous.json"
        self.assertEqual(json.loads(backup.read_text("utf8")), original)

    def test_feed_retry_cadence_recovers_after_network_outage(self):
        health = [{"ok": i == 1} for i in range(10)]
        for n, expected in enumerate([300, 600, 1200, 1800], 1):
            self.assertEqual(news.scan_interval({"health": health, "failedRounds": n}), expected)
        self.assertEqual(news.scan_interval({"health": [{"ok": True}] * 9 + [{"ok": False}]}), news.INTERVAL)

    def test_limited_gzip(self):
        body = b"a" * 4096

        def compressed():
            r = BytesIO(gzip.compress(body))
            r.geturl = lambda: "https://example.org/rss"
            return r

        self.assertEqual(network.read_limited(compressed()), body)
        with self.assertRaises(ValueError):
            network.read_limited(compressed(), 1024)

    def test_backoff_and_recovery(self):
        backoff = network.Backoff()
        fail = HTTPError("https://example.org", 429, "limited", {"Retry-After": "4200"}, None)
        self.addCleanup(fail.close)
        with patch("network.time.monotonic", return_value=10) as now:
            with self.assertRaises(HTTPError):
                backoff.call("one", Mock(side_effect=fail), group="publisher")
            self.assertTrue(fail.closed)
            now.return_value = 4000
            with self.assertRaises(network.Paused):
                backoff.call("two", lambda: True, group="publisher")
            self.assertTrue(backoff.call("other", lambda: True))
            now.return_value = 4500
            self.assertTrue(backoff.call("one", lambda: True, group="publisher"))


class Service(IsolatedCase):
    def setUp(self):
        super().setUp()
        for module in (server, news, tasks, translator, vocab):
            self.isolate(module, allow=("STATIC",))
        self.bus = EventBus()
        self.enterContext(patch.object(server, "EVENTS", self.bus))
        self.enterContext(patch.object(server.notices, "publish", self.bus.publish))
        self.enterContext(patch.object(server.notices, "_push", return_value=True))
        self.enterContext(patch.object(news, "warm_translations"))
        self.enterContext(patch.object(translator, "_CACHE", {}))
        self.http = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.origin = f"http://127.0.0.1:{self.http.server_port}"
        self.enterContext(patch.object(server, "ORIGIN", self.origin))
        self.thread = threading.Thread(target=lambda: self.http.serve_forever(poll_interval=0.01))
        self.thread.start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        self.addCleanup(self.bus.close)

    def connection(self):
        c = HTTPConnection("127.0.0.1", self.http.server_port, timeout=3)
        self.addCleanup(c.close)
        return c

    def request(self, route, body=None, code=200, headers=None):
        c = self.connection()
        if body is None:
            c.request("GET", route, headers=headers or {})
        else:
            c.request(
                "POST",
                route,
                json.dumps(body),
                {
                    "Content-Type": "application/json; charset=utf-8",
                    "Origin": self.origin,
                    **(headers or {}),
                },
            )
        response = c.getresponse()
        content = response.read()
        self.assertEqual(response.status, code, content[:140])
        if "application/json" in response.getheader("Content-Type", ""):
            return json.loads(content)
        return content

    def test_loopback_contract(self):
        self.request("/api/state", headers={"Host": "example.org"}, code=403)
        self.request("/api/tasks", {}, 403, {"Origin": "https://example.org"})
        self.request("/api/tasks", {}, 403, {"Content-Type": "text/plain"})
        self.request("/api/tasks", [], 400)
        self.request("/api/tasks", {"title": ""}, 400)
        self.request("/api/tasks/update", {"id": "bad"}, 404)
        self.request("/api/import", {}, 400)
        self.request("/no-route", code=404)
        build = self.request("/api/status")["build"]
        html = self.request("/")
        self.assertIn(b"ZhangLingo", html)
        self.assertIn(f"app.js?v={build}".encode(), html)
        self.assertIn(f"desk.css?v={build}".encode(), html)
        self.assertNotIn("ctranslate2", __import__("sys").modules)
        with patch("tasks.create_task", side_effect=PermissionError()), self.assertLogs(level="ERROR"):
            self.request("/api/tasks", {"title": "locked"}, 503)
        with patch("tasks.create_task", side_effect=RuntimeError("server failed")), self.assertLogs(level="ERROR"):
            result = self.request("/api/tasks", {"title": "ignored"}, 500)
            self.assertEqual(result["error"], "server_error")

    def test_validation_and_internal_errors_are_distinct(self):
        for field, value in (
            ("title", ["broken"]),
            ("checkinDays", {}),
            ("revision", 1.5),
            ("progress", True),
            ("snoozeMinutes", None),
            ("done", "yes"),
        ):
            with self.subTest(field=field):
                self.request("/api/tasks", {"title": "No write", field: value}, 400)
        self.assertFalse(self.request("/api/tasks")["tasks"])
        self.request("/api/tasks/no-route", {}, 404)
        self.request("/api/vocab/stream", {"count": []}, 400)
        self.request("/api/popup/preview", {"kind": {}}, 400)
        for error in (TypeError("broken call"), KeyError("missing field")):
            with patch("tasks.create_task", side_effect=error), self.assertLogs(level="ERROR"):
                self.assertEqual(self.request("/api/tasks", {"title": "A"}, 500)["error"], "server_error")

    def test_stream_reclaims_closed_tab_before_next_heartbeat(self):
        bus = EventBus(max_clients=1)
        self.addCleanup(bus.close)
        with patch.object(server, "EVENTS", bus):
            for attempt in range(4):
                with self.subTest(attempt=attempt):
                    client = self.connection()
                    client.request("GET", "/api/events")
                    response = client.getresponse()
                    self.assertEqual(response.status, 200)
                    for line in (b"retry: 4000\n", b"event: ready\n", b"data: {}\n", b"\n"):
                        self.assertEqual(response.readline(), line)
                    response.close()
                    client.close()

    def test_event_stream_create_complete_undo(self):
        c = self.connection()
        c.request("GET", "/api/events")
        stream = c.getresponse()
        self.assertEqual(stream.getheader("Content-Type").split(";")[0], "text/event-stream")
        self.assertEqual(stream.readline(), b"retry: 4000\n")
        self.assertEqual(stream.readline(), b"event: ready\n")
        self.assertEqual(stream.readline(), b"data: {}\n")
        self.assertEqual(stream.readline(), b"\n")
        task = self.request(
            "/api/tasks",
            {
                "title": "A",
                "kind": "goal",
                "progress": 20,
                "notes": "B",
                "checkinDays": 1,
                "repeat": "none",
                "dueAt": "2027-03-01",
            },
        )["tasks"][0]
        self.assertTrue(stream.readline().startswith(b"id: "))
        self.assertEqual(json.loads(stream.readline()[6:]), {"tasks": None})
        state = self.request("/api/tasks/update", {"id": task["id"], "done": True})
        self.assertEqual(state["doneCount"], 1)
        self.request("/api/tasks/delete", {"id": task["id"], "revision": task["revision"]}, 409)
        self.assertTrue(self.request("/api/tasks/delete", {"id": task["id"]})["canUndoDelete"])
        self.assertEqual(self.request("/api/tasks/restore", {})["restoredTitle"], "A")
        self.assertEqual(self.request("/api/state")["tasksSummary"]["activeCount"], 0)
        stream.close()

    def test_desktop_action_notifies_and_cannot_advance_twice(self):
        task = self.request("/api/tasks", {"title": "Meeting", "dueAt": "2026-01-05T15:00", "repeat": "weekly"})[
            "tasks"
        ][0]
        server.notices.task({**task, "message": "M", "titleEn": "T", "messageEn": "M"})
        action = server.notices._push.call_args.args[4]
        action("done")
        next_due = tasks.list_tasks()["tasks"][0]["dueAt"]
        action("done")
        self.assertEqual(tasks.list_tasks()["tasks"][0]["dueAt"], next_due)
        self.assertIn("tasks", self.bus.wait(1, 0)[1])

    def test_desktop_links_target_the_specific_item(self):
        with patch.object(server.notices, "_open") as open_tab:
            server.notices.task({"kind": "goal", "id": "g-1", "title": "Goal", "message": "Progress"})
            server.notices._push.call_args.args[4]("tasks")
            open_tab.assert_called_with("tasks?edit=g-1")
            server.set_options({"alerts": True})
            server.notices.breaking([{"id": "n 1", "title": "Update"}])
            server.notices._push.call_args.args[4]("map")
            open_tab.assert_called_with("map?story=n%201")

    def test_preferences_do_not_erase_alert_selection(self):
        self.request("/api/alerts", {"enabled": True})
        self.request("/api/preferences", {"langMode": "en", "sfx": False})
        self.assertEqual(self.request("/api/state")["options"], {"alerts": True, "langMode": "en", "sfx": False})
        self.request("/api/preferences", {"alerts": False}, 400)
        self.assertTrue(server.options()["alerts"])
