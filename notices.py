"""Desktop reminder content and actions. The native renderer is loaded on first use."""

from __future__ import annotations

import datetime as dt
import logging
from urllib.parse import quote

import tasks


def _button(action, label, primary=False, check=False):
    return {"id": action, "label": label, "primary": primary, "check": check}


class Notices:
    def __init__(self, options, tray, publish):
        self.options = options
        self.tray = tray
        self.publish = publish
        self.rest_alert = None

    def _english(self):
        return self.options().get("langMode") == "en"

    def _push(self, title, message, kind, buttons, callback=None, duration=14):
        prefs = self.options()
        args = {
            "kind": kind,
            "buttons": buttons,
            "on_action": callback,
            "duration": duration,
            "sound": prefs.get("sfx", True),
            "lang": prefs.get("langMode", "bi"),
            "appearance": prefs.get("appearance", "light"),
        }
        try:
            tray = self.tray()
            if tray:
                return tray.notify(title[:80], message[:220], **args)
            from desktop_popup import show_popup

            return show_popup(title[:80], message[:220], **args)
        except Exception:
            logging.exception("Could not show native reminder")
            return False

    def _open(self, page):
        tray = self.tray()
        if tray:
            tray.open_app(page)

    def _buttons(self, kind):
        en = self._english()
        if kind == "rest":
            return [
                _button("dismiss", "Take a break" if en else "去休息一下", True, True),
                _button("time", "Screen time" if en else "查看轻时"),
            ]
        if kind == "breaking":
            return [
                _button("map", "Read" if en else "查看详情", True),
                _button("dismiss", "Dismiss" if en else "知道了"),
            ]
        later = _button("snooze", "Snooze 30 min" if en else "30 分钟后提醒")
        if kind == "goal":
            return [_button("tasks", "Update progress" if en else "更新进展", True), later]
        return [
            _button("done", "Done" if en else "划掉完成", True, True),
            later,
            _button("tasks", "Tasks" if en else "打开清单"),
        ]

    def task(self, event):
        kind = event["kind"]
        en = self._english()

        def handle(action):
            if action in ("tasks", "open"):
                self._open("tasks?edit=" + quote(str(event["id"]), safe=""))
                return
            if action not in ("done", "snooze"):
                return
            change = {"done": True} if action == "done" else {"snoozeMinutes": 30}
            try:
                tasks.update_task(event["id"], {**change, "revision": event.get("revision")})
            except (tasks.TaskNotFound, tasks.TaskConflict):
                logging.info("Ignored an action on an outdated reminder")
            except (ValueError, OSError):
                logging.exception("Task action could not be saved")
                self._open("tasks")
            finally:
                self.publish("tasks")

        return self._push(
            event.get("subject") or (event.get("titleEn") if en else None) or event["title"],
            (event.get("detailEn") or event.get("messageEn") or event["message"])
            if en
            else event.get("detail") or event["message"],
            kind,
            self._buttons(kind),
            handle,
        )

    def dismiss_rest(self):
        self.rest_alert = None
        self.publish("rest", None)

    def rest(self, minutes):
        alert = {
            "minutes": minutes,
            "at": dt.datetime.now(tasks.SH).isoformat(timespec="seconds"),
            "title": f"已连续专注 {minutes} 分钟",
            "message": "起身喝口水，看看远处，让眼睛休息一下。",
            "titleEn": f"{minutes} minutes of focus",
            "messageEn": "Stretch, get some water and look into the distance.",
        }
        self.rest_alert = alert
        self.publish("rest", alert)

        def handle(action):
            if self.rest_alert is alert:
                self.dismiss_rest()
            if action in ("time", "open"):
                self._open("time")

        suffix = "En" if self._english() else ""
        return self._push(alert["title" + suffix], alert["message" + suffix], "rest", self._buttons("rest"), handle)

    def breaking(self, stories):
        if not self.options().get("alerts"):
            return None
        en = self._english()
        count = len(stories)
        title = f"Breaking updates · {count}" if en else f"{count} 条突发动态"
        item = stories[0]
        message = item.get("titleEn" if en else "titleZh") or item["title"]
        target = "map?story=" + quote(str(item.get("id") or ""), safe="")
        return self._push(
            title,
            message,
            "breaking",
            self._buttons("breaking"),
            lambda action: self._open(target) if action in ("map", "open") else None,
            11,
        )

    def preview(self, kind):
        en = self._english()
        samples = {
            "rest": (
                ("Time to rest", "Stretch and look away from the screen."),
                ("休息一下", "起身喝口水，看看远处，让眼睛休息一下。"),
            ),
            "event": (
                ("Research group meeting", "In 10 min · 15:00 · Room 201"),
                ("课题组讨论", "还有 10 分钟 · 15:00 · 201 会议室"),
            ),
            "goal": (
                ("Research paper draft", "60% complete · How is the first draft coming along?"),
                ("完成论文初稿", "进度 60% · 最近进展如何？"),
            ),
            "breaking": (
                ("Breaking alert preview", "Open Explore to read the latest stories."),
                ("突发提醒预览", "打开探索查看最新热点和来源。"),
            ),
        }
        if kind not in samples:
            raise ValueError("Unknown preview")
        title, message = samples[kind][0 if en else 1]
        # A preview must never complete or snooze a real task.
        return self._push(title, message, kind, self._buttons(kind), duration=9)
