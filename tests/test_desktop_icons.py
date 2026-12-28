"""Window identity, physical pixel sizes and lifetime with a fake Windows message sink."""

from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

from tests.support import IsolatedCase

if sys.platform == "win32":
    import desktop_icons as icons
    import win32con as con


@unittest.skipUnless(sys.platform == "win32", "Windows desktop icons")
class NativeIcons(IsolatedCase):
    def test_tray_and_taskbar_sizes(self):
        for scale in range(100, 401, 25):
            with self.subTest(scale=scale):
                dpi = 96 * scale // 100
                self.assertEqual(icons.small_size(dpi), 16 * scale // 100)
                self.assertEqual(icons.taskbar_size(dpi), 24 * scale // 100)
        with (
            patch.object(icons.gui, "FindWindow", return_value=42),
            patch.object(icons, "dpi_for", return_value=192) as get_dpi,
        ):
            self.assertEqual(icons.tray_size(), 32)
            get_dpi.assert_called_once_with(42)

    def test_only_zhanglingo_edge_app_windows_match(self):
        app = "MSEdge.127.0.0.1_/"
        cases = [
            ("清单 Tasks · ZhangLingo", app, True),
            ("Explore · ZhangLingo", app + ".Profile1.Default", True),
            ("词本 · ZhangLingo", app + ".Default", True),
            ("Explore · ZhangLingo - Microsoft Edge", app, False),
            ("Explore · ZhangLingo", "MSEdge", False),
            ("Explore · ZhangLingo", app + "other", False),
            ("Other app", app, False),
            ("Explore · ZhangLingo", "", False),
        ]
        for title, identifier, matches in cases:
            with (
                self.subTest(title=title, identifier=identifier),
                patch.object(icons.gui, "GetClassName", return_value="Chrome_WidgetWin_1"),
                patch.object(icons.gui, "GetWindowText", return_value=title),
                patch.object(icons, "_app_id", return_value=identifier),
            ):
                self.assertEqual(icons._is_app(1), matches)
        with patch.object(icons.gui, "GetClassName", return_value="Notepad"):
            self.assertFalse(icons._is_app(1))

    def test_reapply_after_browser_replacement_restore_only_our_handles(self):
        manager = icons.DesktopIcons(Path("fixture.ico"))
        slot = {con.ICON_SMALL: 4, con.ICON_BIG: 5}
        sent = []

        def message(hwnd, msg, role, icon=0):
            self.assertEqual(hwnd, 7)
            previous = slot[role]
            if msg == con.WM_SETICON:
                slot[role] = icon
                sent.append(icon)
            return previous

        with (
            patch.object(icons, "_is_app", return_value=True),
            patch.object(icons, "dpi_for", return_value=192) as dpi,
            patch.object(icons.win32process, "GetWindowThreadProcessId", return_value=[100, 200]),
            patch.object(icons.gui, "IsWindow", return_value=True),
            patch.object(
                icons.gui, "LoadImage", side_effect=lambda _, path, kind, w, h, flags: 1000 + w
            ) as load,
            patch.object(icons.gui, "DestroyIcon") as destroy,
            patch.object(icons._user, "KillTimer"),
            patch.object(icons, "_message", side_effect=message),
        ):
            manager._apply(7)
            manager._apply(7)
            self.assertEqual(sent, [1048, 1032])
            slot[con.ICON_BIG] = 9
            manager._apply(7)
            self.assertEqual(sent, [1048, 1032, 1048])
            self.assertEqual(load.call_count, 2)
            dpi.return_value = 144
            manager._apply(7)
            self.assertEqual(slot, {con.ICON_SMALL: 1024, con.ICON_BIG: 1036})
            slot[con.ICON_SMALL] = 10  # Browser replaced it again before shutdown.
            manager.close(1)
            self.assertEqual(slot, {con.ICON_SMALL: 10, con.ICON_BIG: 9})
            self.assertEqual(sorted(c.args[0] for c in destroy.call_args_list), [1024, 1032, 1036, 1048])
            self.assertFalse(manager.handles)
            self.assertFalse(manager.originals)

    def test_icon_checks_coalesce_then_stop(self):
        manager = icons.DesktopIcons(Path("fixture.ico"))
        manager.refresh = Mock()
        with patch.object(icons, "_user") as user:
            manager.schedule(7)
            self.assertFalse(manager.timer(7, 0))
            manager.schedule(7)
            timer_id = user.SetTimer.call_args.args[1]
            for _ in icons._DELAYS:
                self.assertTrue(manager.timer(7, timer_id))
            self.assertEqual(manager.refresh.call_count, len(icons._DELAYS))
            self.assertEqual(user.method_calls[-1][0], "KillTimer")
