import csv
import datetime as dt
import io
import json
import sys
import unittest
from unittest.mock import Mock, patch

from tests.support import IsolatedCase
from safe_io import InvalidStore

if sys.platform == "win32":
    import screentime as st
    import desktop_popup as popup
    import windows_session


@unittest.skipUnless(sys.platform == "win32", "Windows session APIs")
class Desktop(IsolatedCase):
    def setUp(self):
        super().setUp()
        self.isolate(st)
        st.ST_DIR.mkdir()
        self.idle = self.enterContext(patch("screentime._user_idle_seconds", return_value=0))
        self.locked = self.enterContext(patch("screentime._is_workstation_locked", return_value=False))
        self.enterContext(patch("screentime._get_foreground_app", return_value=("", "code.exe")))
        self.today = dt.date.today()
        self.midnight = dt.datetime.combine(self.today + dt.timedelta(days=1), dt.time.min)

    def test_compatible_win32_bindings(self):
        # The old version threw ctypes.ArgumentError after importing desktop_popup.
        self.assertIsInstance(windows_session.idle_seconds(), int)
        self.assertIsInstance(popup._is_user_away(), bool)
        with patch.object(windows_session, "is_locked", return_value=True):
            self.assertTrue(popup._is_user_away())

    def test_midnight_failure_retries_and_preserves_previous_day(self):
        tracker = st.ScreenTimeTracker()
        tracker._tick_once(5, self.midnight - dt.timedelta(seconds=1))
        tracker._tick_once(2, self.midnight)
        with patch("screentime.atomic_text", side_effect=PermissionError), self.assertLogs(level="ERROR"):
            tracker._save_periodic()
        self.assertTrue(tracker.save_error)
        self.assertEqual(tracker.snapshot(self.today.isoformat())["apps"][0]["sec"], 5)
        tracker._tick_once(2, self.midnight + dt.timedelta(seconds=2))
        tracker._save_periodic()
        self.assertFalse(tracker.save_error)
        self.assertFalse(tracker._pending_days)
        previous = st.ScreenTimeTracker()
        self.assertEqual(previous.today_active, 5)
        self.assertEqual(previous.hourly[23]["sec"], 5)
        self.assertEqual(tracker.hourly[0]["sec"], 4)
        self.assertEqual(previous.snapshot(tracker.today_str)["apps"][0]["sec"], 4)
        self.assertEqual(previous.snapshot(tracker.today_str)["avg7Sec"], 5)
        # Even if the system date moves back, today's prior data remains.
        tracker._tick_once(2, self.midnight - dt.timedelta(seconds=3))
        self.assertEqual(tracker.today_active, 7)
        self.assertEqual(tracker.hourly[23]["sec"], 7)

    def test_pause_lock_idle_and_recovery(self):
        callback = Mock()
        t = st.ScreenTimeTracker(on_remind=callback)
        t.remind_minutes = 30
        t.session_active = 1799
        t._tick_once(1)
        callback.assert_called_once_with(30)
        self.idle.return_value = 305
        t._tick_once(2)
        self.assertTrue(t.is_idle)
        self.assertEqual(t.session_active, 0)
        self.idle.return_value = 0
        self.locked.return_value = True
        t._tick_once(1)
        self.assertTrue(t.is_locked)
        self.assertFalse(t.fg_exe)
        self.locked.return_value = False
        t._tick_once(3)
        self.assertFalse(t.is_idle)
        self.assertEqual((t.today_active, t.today_idle), (4, 3))

    def test_sleep_does_not_count_hibernation_or_kill_sampler(self):
        t = st.ScreenTimeTracker()
        t.session_active = 5000
        with (
            patch.object(t.stop_event, "wait", side_effect=[False, True]),
            patch("screentime.time.monotonic", side_effect=[1, 1, 2001, 2001]),
        ):
            t.run_loop()
        self.assertEqual((t.today_active, t.session_active), (1, 1))

    def test_history_round_trip_preserves_31_days_and_over_128_apps(self):
        dates = [(self.today - dt.timedelta(days=i)).isoformat() for i in range(31)]
        st.HISTORY_PATH.write_text("".join(f"{day}\t500\t10\n" for day in dates), encoding="utf-8-sig")
        path = st.ST_DIR / f"day_{dates[0]}.tsv"
        path.write_text("".join(f"\tapp{i}.exe\t示例程序{i}\t1\n" for i in range(156)), encoding="utf8")
        t = st.ScreenTimeTracker()
        t._tick_once(1)
        t.stop()
        restored = st.ScreenTimeTracker().snapshot()
        self.assertEqual(restored["daysCount"], 31)
        self.assertEqual(restored["totalAllTimeSec"], 31 * 500 + 1)
        self.assertEqual(len(restored["apps"]), 157)
        self.assertEqual(len(restored["days30"]), 31)
        self.assertEqual(len(list(csv.reader(io.StringIO(t.export_csv().decode("utf-8-sig"))))), 32)

    def test_history_has_a_local_trend_and_skips_unrecorded_days(self):
        anchor = self.today - dt.timedelta(days=44)
        st.HISTORY_PATH.write_text(
            f"{anchor.isoformat()}\t3600\t30\n"
            f"{(anchor - dt.timedelta(days=1)).isoformat()}\t7200\t10\n"
            f"{(anchor - dt.timedelta(days=4)).isoformat()}\t3600\t0\n"
            f"{(anchor - dt.timedelta(days=8)).isoformat()}\t900\t0\n",
            encoding="utf-8",
        )
        data = st.ScreenTimeTracker().snapshot(anchor.isoformat())
        self.assertEqual(len(data["days30"]), 31)
        self.assertEqual(len(data["trend14"]), 14)
        self.assertEqual(data["trend14"][-1]["date"], anchor.isoformat())
        self.assertFalse(data["trend14"][-3]["recorded"])
        self.assertEqual(data["avg7Days"], 2)
        self.assertEqual(data["avg7Sec"], 5400)
        self.assertEqual(data["deltaPct"], -33)

    def test_malformed_history_is_not_silently_overwritten(self):
        st.HISTORY_PATH.write_bytes(b"invalid")
        with self.assertRaises(InvalidStore):
            st.ScreenTimeTracker()
        self.assertEqual(st.HISTORY_PATH.read_bytes(), b"invalid")

    def test_config_and_category_atomicity(self):
        st.CONFIG_PATH.write_text("[Settings]\nOldKey=1\n[Other]\nTest=2\n", encoding="utf8")
        t = st.ScreenTimeTracker()
        t.configure({"idleThresholdSec": 180})
        self.assertIn("OldKey=1", st.CONFIG_PATH.read_text())
        self.assertIn("Test=2", st.CONFIG_PATH.read_text())
        with patch("screentime.atomic_text", side_effect=PermissionError), self.assertRaises(OSError):
            t.configure({"remindMinutes": 90})
        self.assertEqual(t.remind_minutes, 60)
        t.set_category("code.exe", "study")
        self.assertEqual(json.loads(st.CATEGORIES_PATH.read_text()), {"code.exe": "study"})
        with patch("screentime.atomic_json", side_effect=PermissionError), self.assertRaises(OSError):
            t.set_category("code.exe", "social")
        self.assertEqual(t.classify_app("Code.exe"), "study")

    def test_primary_action_labels_are_legible_on_colored_faces(self):
        def linear(channel):
            srgb = channel / 255
            return srgb / 12.92 if srgb <= 0.04045 else ((srgb + 0.055) / 1.055) ** 2.4

        for kind, theme in popup.THEMES.items():
            with self.subTest(kind=kind):
                red, green, blue = map(linear, theme["badge_fg"])
                luminance = red * 0.2126 + green * 0.7152 + blue * 0.0722
                self.assertGreaterEqual(1.05 / (luminance + 0.05), 4.5)

    def test_popup_layout_and_cached_animation(self):
        buttons = [
            dict(id="done", label="划掉完成", check=True, primary=True),
            dict(id="later", label="30分后再提醒"),
            dict(id="tasks", label="打开清单"),
        ]
        for scale in (1, 1.25, 1.5, 2):
            item = popup._PopupInstance(
                dict(kind="event", title="日程预告", body="讨论实验进展", buttons=buttons), 1, scale
            )
            item.work_area = (-1920, 0, 0, 1080)
            item.render()
            self.assertEqual(set(item.hits), {"done", "later", "tasks", "__close__"})
            self.assertLess(item.target_x, 0)
            self.assertGreaterEqual(item.target_y, 0)
            for x, y, right, bottom in item.hits.values():
                self.assertTrue(0 <= x < right < item.img_w and 0 <= y < bottom < item.img_h)
            with patch.object(popup, "render_popup_image") as render:
                item.update_progress()
                render.assert_not_called()

    def test_away_timer_pauses_and_resumes(self):
        manager = object.__new__(popup._PopupManager)
        item = popup._PopupInstance({"title": "A"}, 0, 1.25)
        item.created_at = 1
        item.last_tick = 20
        manager._active = {999: item}
        with (
            patch.object(manager, "_user_away", side_effect=[True, False]),
            patch.object(item, "redraw"),
            patch.object(item, "update_progress"),
            patch.object(popup.time, "monotonic", side_effect=[20.1, 20.2]),
        ):
            manager._popup_wndproc(999, popup.win32con.WM_TIMER, 0, 0)
            self.assertEqual(item.elapsed_active, 0)
            manager._popup_wndproc(999, popup.win32con.WM_TIMER, 0, 0)
            self.assertGreater(item.elapsed_active, 0)
