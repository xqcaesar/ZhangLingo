import datetime as dt
import json
import os
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import safe_io
import tasks
from tests.support import IsolatedCase


class SafeWrites(IsolatedCase):
    def test_retry_unique_temporary_files_and_no_lock_debris(self):
        path = self.data / "target.json"
        safe_io.atomic_json(path, {"a": 1})
        replace = os.replace
        with patch("safe_io.time.sleep"), patch("safe_io.os.replace", side_effect=PermissionError()) as failed:
            with self.assertRaises(PermissionError):
                safe_io.atomic_json(path, {"a": 2})
        self.assertEqual(json.loads(path.read_text()), {"a": 1})
        self.assertEqual(failed.call_count, 6)
        tries = []

        def move(src, dest):
            tries.append(src)
            if len(tries) == 1:
                raise PermissionError()
            replace(src, dest)

        with patch("safe_io.os.replace", side_effect=move):
            safe_io.atomic_json(path, {"a": 3})
        self.assertEqual(json.loads(path.read_text()), {"a": 3})
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda v: safe_io.atomic_json(path, [v] * 12), range(24)))
        self.assertEqual(len(set(json.loads(path.read_text()))), 1)
        self.assertEqual(list(self.data.glob("*.tmp")), [])

    def test_fsync_error_keeps_original(self):
        path = self.data / "target.json"
        path.write_bytes(b"old")
        with patch("safe_io.os.fsync", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                safe_io.atomic_bytes(path, b"new")
        self.assertEqual(path.read_bytes(), b"old")
        self.assertEqual(list(self.data.glob("*.tmp")), [])


class Tasks(IsolatedCase):
    def setUp(self):
        super().setUp()
        self.isolate(tasks)
        self.now = dt.datetime(2026, 12, 29, 14, tzinfo=tasks.SH)
        self.enterContext(patch.object(tasks, "now_cst", lambda: self.now))

    def create(self, title="Draft", **kw):
        result = tasks.create_task({"title": title, **kw})
        return result["createdId"]

    def test_create_update_and_calendar_validation(self):
        tid = self.create("实验记录", kind="event", dueAt="2026-12-29T07:30:00Z", notes=" 201 ")
        r = tasks.list_tasks()["tasks"][0]
        self.assertEqual(r["dueAt"], "2026-12-29T15:30")
        self.assertTrue(r["dueSoon"])
        with self.assertRaises(ValueError):
            tasks.update_task(tid, {"dueAt": "2026-02-29"})
        tasks.update_task(tid, {"kind": "goal", "progress": 43, "checkinDays": 2})
        tasks.update_task(tid, {"done": True})
        out = tasks.update_task(tid, {"done": False})
        self.assertEqual(out["tasks"][0]["progress"], 43)
        self.assertEqual(out["tasks"][0]["notes"], "201")
        with self.assertRaises(tasks.TaskConflict):
            tasks.update_task(tid, {"revision": r["revision"], "done": True})

    def test_durable_multiple_undo_by_id_and_expiration(self):
        one, two, three = self.create("one"), self.create("two"), self.create("three")
        tasks.delete_task(one)
        tasks.delete_task(two)
        state = tasks.delete_task(three)
        self.assertEqual(state["activeCount"], 0)
        self.assertEqual(len(json.loads(tasks.TRASH_PATH.read_text())), 3)
        self.assertEqual(tasks.restore_last_deleted(two)["restoredTitle"], "two")
        self.assertEqual(tasks.restore_last_deleted()["restoredTitle"], "three")
        self.now += dt.timedelta(days=7)
        tasks.maintenance()
        self.assertFalse(tasks.list_tasks()["canUndoDelete"])
        self.assertEqual(json.loads(tasks.TRASH_PATH.read_text()), [])
        with self.assertRaises(tasks.TaskConflict):
            tasks.restore_last_deleted(one)

    def test_partial_delete_never_loses_or_duplicates_live_rows(self):
        tid = self.create()
        with patch("tasks._save_unlocked", side_effect=PermissionError()):
            with self.assertRaises(PermissionError):
                tasks.delete_task(tid)
        self.assertFalse(tasks.list_tasks()["canUndoDelete"])
        self.assertEqual(tasks.list_tasks()["activeCount"], 1)
        tasks.delete_task(tid)
        self.assertEqual(tasks.restore_last_deleted()["activeCount"], 1)

    def test_valid_backup_and_invalid_primary(self):
        tid = self.create()
        tasks.update_task(tid, {"notes": "A"})
        previous = tasks.BACKUP_PATH.read_bytes()
        tasks.TASKS_PATH.write_bytes(b"{")
        with self.assertLogs(level="WARNING"):
            self.create("B")
        self.assertEqual(tasks.BACKUP_PATH.read_bytes(), previous)
        self.assertEqual(tasks.list_tasks()["activeCount"], 2)
        tasks.TASKS_PATH.write_bytes(b"[{}]")
        tasks.BACKUP_PATH.write_bytes(b"{}")
        with self.assertLogs(level="WARNING"), self.assertRaises(safe_io.InvalidStore):
            self.create()
        self.assertEqual(tasks.TASKS_PATH.read_bytes(), b"[{}]")

    def test_daily_retention_preserves_manual_snapshots(self):
        self.create()
        manual = tasks.BACKUP_DIR / "tasks_2026-12-27_safe_snapshot.json"
        manual.write_bytes(b"manual")
        for _ in range(18):
            self.now += dt.timedelta(days=1)
            tasks.maintenance()
        self.assertEqual(len(list(tasks.BACKUP_DIR.glob("tasks_????-??-??.json"))), 14)
        self.assertEqual(manual.read_bytes(), b"manual")

    def test_prompt_layout_keeps_urgent_details_before_long_notes(self):
        tid = self.create("Lab meeting", kind="event", dueAt="2026-12-29T14:10", notes="A" * 500)
        (prompt,) = tasks.evaluate_reminders()
        self.assertEqual(prompt["subject"], "Lab meeting")
        self.assertTrue(prompt["detail"].startswith("还有 10 分钟 · 12-29 14:10"))
        self.assertTrue(prompt["messageEn"].startswith("Lab meeting · in 10m"))
        tasks.update_task(tid, {"title": "New title"})
        self.assertEqual(tasks.list_tasks()["pendingAlerts"][0]["pendingPrompt"]["subject"], "New title")
        self.now += dt.timedelta(minutes=10)
        (due,) = tasks.evaluate_reminders()
        self.assertTrue(due["detail"].startswith("现在开始"))

    def test_snooze_across_reminder_stages_only_fires_once(self):
        tid = self.create(kind="event", dueAt="2026-12-29T14:35")
        (event,) = tasks.evaluate_reminders()
        self.assertEqual(event["stage"], "2h")
        tasks.update_task(tid, {"snoozeMinutes": 30})
        self.now += dt.timedelta(minutes=29)
        self.assertFalse(tasks.evaluate_reminders())
        self.now += dt.timedelta(minutes=1)
        (event,) = tasks.evaluate_reminders()
        self.assertEqual(event["stage"], "snooze")
        self.assertFalse(tasks.evaluate_reminders())
        self.now += dt.timedelta(minutes=5)
        self.assertEqual(tasks.evaluate_reminders()[0]["stage"], "due")
        self.assertFalse(tasks.evaluate_reminders())

    def test_sleep_recurrence_and_stale_popup(self):
        tid = self.create(kind="event", dueAt="2026-12-15T09:00", repeat="weekly")
        self.assertFalse(tasks.evaluate_reminders())
        self.assertTrue(tasks.list_tasks()["tasks"][0]["overdue"])
        new = tasks.update_task(tid, {"done": True, "revision": 1})["tasks"][0]
        self.assertEqual(new["dueAt"], "2027-01-05T09:00")
        self.assertFalse(new["done"])
        with self.assertRaises(tasks.TaskConflict):
            tasks.update_task(tid, {"done": True, "revision": 1})

    def test_night_hours_and_adaptive_checkin(self):
        self.create("Paper", kind="goal")
        self.now += dt.timedelta(days=5, hours=10)
        self.assertFalse(tasks.evaluate_reminders())
        self.now += dt.timedelta(hours=9)
        self.assertEqual(tasks.evaluate_reminders()[0]["stage"], "checkin")
        self.assertFalse(tasks.evaluate_reminders())

    def test_concurrent_adds(self):
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(self.create, map(str, range(16))))
        self.assertEqual(tasks.list_tasks()["activeCount"], 16)
