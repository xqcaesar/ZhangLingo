"""Personal To-Do, Class/Meeting Schedule & Long-Term Goal Manager for ZhangLingo.
Standard library only. Persists to data/tasks.json with crash-safe atomic fsync
writes, automatic rolling backups (tasks.bak.json + 14-day daily snapshots),
Windows file-lock retries, and zero-data-loss guards.

Adaptive reminder scheduler:
- Events (classes/meetings/exams): 24h -> 2h -> 30m -> 10m -> due (2h sleep-wake catch-up).
- To-Dos: 24h -> 2h -> 30m -> due (24h sleep-wake catch-up).
- Long-term goals: gentle low-frequency check-ins scaled automatically to time
  remaining (7d -> 4d -> 2d -> 1d -> 6h) during awake hours (09:00-23:00 CST).
- Guaranteed snooze re-fire: clicking "30分后再提醒" always re-fires right on time.
"""

from __future__ import annotations

import datetime as dt
import logging
import math
from pathlib import Path
import threading
import uuid

from safe_io import atomic_json, commit_json, load_json

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
TASKS_PATH = DATA / "tasks.json"
BACKUP_PATH = DATA / "tasks.bak.json"
BACKUP_DIR = DATA / "backups"
SH = dt.timezone(dt.timedelta(hours=8))
_LOCK = threading.RLock()
TRASH_PATH = DATA / "tasks_trash.json"
TRASH_DAYS = 7


class TaskNotFound(KeyError):
    """No active task has the requested ID."""


class TaskConflict(ValueError):
    """Another window has already changed this task."""


VALID_KINDS = ("todo", "event", "goal")
VALID_REPEATS = ("none", "daily", "weekly")


def now_cst() -> dt.datetime:
    return dt.datetime.now(SH)


def parse_due(raw: str | None) -> dt.datetime | None:
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip().replace("T", " ")
    if not s:
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            d = dt.datetime.strptime(s, fmt)
            if fmt == "%Y-%m-%d":
                d = d.replace(hour=23, minute=59)
            return d.replace(tzinfo=SH)
        except ValueError:
            continue
    try:
        d = dt.datetime.fromisoformat(raw.strip())
        return d.astimezone(SH) if d.tzinfo else d.replace(tzinfo=SH)
    except ValueError:
        return None


def _normalize_due(raw: str | None) -> str:
    if raw is None or raw == "":
        return ""
    parsed = parse_due(raw)
    if parsed is None or not 1971 <= parsed.year <= 9998:
        raise ValueError("Invalid due date")
    # A date without a time denotes the end of that day. Retain this distinction.
    if len(raw.strip()) == 10:
        return parsed.date().isoformat()
    return parsed.replace(tzinfo=None).isoformat(timespec="minutes")


def _validate_input(body):
    """Accept legacy numeric strings, reject malformed payloads before any write."""
    for key in ("title", "notes", "kind", "repeat", "dueAt"):
        if key in body and body[key] is not None and not isinstance(body[key], str):
            raise ValueError(f"Invalid {key}")
    for key in ("progress", "checkinDays", "snoozeMinutes", "revision"):
        value = body.get(key)
        if value is None and (key != "snoozeMinutes" or key not in body):
            continue
        if type(value) not in (str, int, float) or (isinstance(value, float) and not math.isfinite(value)):
            raise ValueError(f"Invalid {key}")
        if key == "revision" and isinstance(value, float) and not value.is_integer():
            raise ValueError("Invalid revision")
    for key in ("done", "dismissPrompt", "cancelSnooze"):
        if key in body and type(body[key]) is not bool:
            raise ValueError(f"Invalid {key}")


def _checkin(value):
    if value in ("", None, 0, "0"):
        return None
    days = float(value)
    if not math.isfinite(days):
        raise ValueError("Invalid check-in days")
    return max(0.5, min(60.0, days))


def adaptive_checkin_days(task: dict, now: dt.datetime) -> float:
    """Compute gentle check-in cadence (in days) for a long-term goal."""
    custom = task.get("checkinDays")
    if isinstance(custom, (int, float)) and custom >= 0.5:
        return float(custom)
    due = parse_due(task.get("dueAt"))
    if not due:
        return 5.0
    rem_days = (due - now).total_seconds() / 86400.0
    if rem_days > 30:
        return 7.0
    if rem_days > 14:
        return 4.0
    if rem_days > 5:
        return 2.0
    if rem_days > 1:
        return 1.0
    return 0.25  # Within final 24h: check once every 6h


def _valid_rows(rows) -> bool:
    return (
        isinstance(rows, list)
        and all(
            isinstance(row, dict)
            and isinstance(row.get("id"), str)
            and row["id"]
            and isinstance(row.get("title"), str)
            and row["title"].strip()
            and row.get("kind", "todo") in VALID_KINDS
            for row in rows
        )
        and len({r["id"] for r in rows}) == len(rows)
    )


def _load_unlocked() -> list[dict]:
    return load_json(TASKS_PATH, [], _valid_rows, backup=BACKUP_PATH)


def _snapshot(rows):
    day = now_cst().date().isoformat()
    atomic_json(BACKUP_DIR / f"tasks_{day}.json", rows, indent=2)
    # Manual snapshots are intentionally not part of automatic retention.
    for stale in sorted(BACKUP_DIR.glob("tasks_????-??-??.json"))[:-14]:
        stale.unlink(missing_ok=True)


def _save_unlocked(rows: list[dict]):
    commit_json(TASKS_PATH, rows, _valid_rows, backup=BACKUP_PATH, indent=2)
    try:
        _snapshot(rows)
    except OSError:
        # The primary commit succeeded. A retry of the API request could create duplicates.
        logging.exception("Daily task snapshot failed")


def _valid_trash(records):
    return _valid_rows(records) and all(parse_due(r.get("deletedAt")) for r in records)


def _trash_unlocked(rows, *, clean=False):
    records = load_json(TRASH_PATH, [], _valid_trash)
    cutoff = now_cst() - dt.timedelta(days=TRASH_DAYS)
    live = {r["id"] for r in rows}
    # If the previous process exited between two file replacements, live tasks win.
    active = [r for r in records if r["id"] not in live and parse_due(r["deletedAt"]) > cutoff]
    if clean and len(records) != len(active):
        atomic_json(TRASH_PATH, active)
    return active


def maintenance():
    """Startup, day boundary and shutdown checkpoint, even on days without edits."""
    with _LOCK:
        rows = _load_unlocked()
        if rows or TASKS_PATH.is_file():
            _snapshot(rows)
        _trash_unlocked(rows, clean=True)


def _check_revision(row, expected):
    if expected is not None and int(expected) != row.get("revision", 0):
        raise TaskConflict("Task changed")


def _touch(row):
    row["revision"] = int(row.get("revision", 0)) + 1


def _enrich(task: dict, now: dt.datetime) -> dict:
    row = dict(task)
    row.setdefault("revision", 0)
    due = parse_due(row.get("dueAt"))
    row["dueEpoch"] = int(due.timestamp()) if due else None
    if due and not row.get("done"):
        diff_sec = int((due - now).total_seconds())
        row["remainingSec"] = diff_sec
        row["overdue"] = diff_sec < 0
        row["dueSoon"] = 0 <= diff_sec <= (24 * 3600)
    else:
        row["remainingSec"] = None
        row["overdue"] = False
        row["dueSoon"] = False
    if row.get("kind") == "goal":
        row["effectiveCheckinDays"] = adaptive_checkin_days(row, now)
    else:
        row["effectiveCheckinDays"] = None
    return row


def list_tasks() -> dict:
    now = now_cst()
    with _LOCK:
        rows = _load_unlocked()
        try:
            trash = _trash_unlocked(rows)
        except OSError:
            logging.exception("Task trash temporarily unavailable")
            trash = []
    enriched = [_enrich(r, now) for r in rows]

    def _sort_key(x):
        done = 1 if x.get("done") else 0
        rem = x.get("remainingSec")
        has_due = 0 if rem is not None else 1
        rem_key = rem if rem is not None else 10**12
        return (done, has_due, rem_key, -(x.get("createdEpoch") or 0))

    enriched.sort(key=_sort_key)

    active = [x for x in enriched if not x.get("done")]
    urgent = [x for x in active if x.get("overdue") or x.get("dueSoon")]
    pending_alerts = [x for x in active if x.get("pendingPrompt")]
    return {
        "tasks": enriched,
        "activeCount": len(active),
        "urgentCount": len(urgent),
        "doneCount": len(enriched) - len(active),
        "pendingAlerts": pending_alerts,
        "canUndoDelete": bool(trash),
        "deletedTasks": [
            {k: entry.get(k) for k in ("id", "title", "kind", "dueAt", "deletedAt")} for entry in reversed(trash)
        ],
        "trashDays": TRASH_DAYS,
        "now": now.isoformat(timespec="seconds"),
    }


def create_task(body: dict) -> dict:
    _validate_input(body)
    title = " ".join(str(body.get("title") or "").split())[:180]
    if not title:
        raise ValueError("Task title is required")
    kind = str(body.get("kind") or "todo").strip().lower()
    if kind not in VALID_KINDS:
        kind = "todo"
    repeat = str(body.get("repeat") or "none").strip().lower()
    if repeat not in VALID_REPEATS:
        repeat = "none"
    due_at = _normalize_due(body.get("dueAt"))
    notes = " ".join(str(body.get("notes") or "").split())[:500]
    progress = max(0, min(100, int(body.get("progress") or 0))) if kind == "goal" else 0
    checkin_days = _checkin(body.get("checkinDays"))

    now = now_cst()
    item = {
        "id": "tsk-" + uuid.uuid4().hex[:12],
        "revision": 1,
        "title": title,
        "kind": kind,
        "dueAt": due_at,
        "repeat": repeat,
        "notes": notes,
        "progress": progress,
        "checkinDays": checkin_days,
        "done": False,
        "doneAt": "",
        "createdAt": now.isoformat(timespec="seconds"),
        "createdEpoch": int(now.timestamp()),
        "lastCheckinAt": now.isoformat(timespec="seconds"),
        "remindedStages": [],
        "snoozeUntil": "",
        "snoozeFire": False,
        "pendingPrompt": None,
    }
    with _LOCK:
        rows = _load_unlocked()
        rows.append(item)
        _save_unlocked(rows)
        return {**list_tasks(), "createdId": item["id"]}


def update_task(task_id: str, body: dict) -> dict:
    _validate_input(body)
    now = now_cst()
    with _LOCK:
        rows = _load_unlocked()
        target = next((r for r in rows if r.get("id") == task_id), None)
        if target is None:
            raise TaskNotFound("Task not found")

        _check_revision(target, body.get("revision"))
        previous_kind = target.get("kind")
        if "title" in body:
            t = " ".join(str(body["title"] or "").split())[:180]
            if not t:
                raise ValueError("Task title is required")
            target["title"] = t
        if "kind" in body and body["kind"] in VALID_KINDS:
            target["kind"] = body["kind"]
        if "repeat" in body and body["repeat"] in VALID_REPEATS:
            target["repeat"] = body["repeat"]
        if "dueAt" in body:
            new_due = _normalize_due(body["dueAt"])
            if new_due != target.get("dueAt"):
                target["dueAt"] = new_due
                target["remindedStages"] = []
                target["snoozeUntil"] = ""
                target["snoozeFire"] = False
                target["pendingPrompt"] = None
        if target.get("kind") != previous_kind:
            target.update(remindedStages=[], snoozeUntil="", snoozeFire=False, pendingPrompt=None)
            target["lastCheckinAt"] = now.isoformat(timespec="seconds")
        if "notes" in body:
            target["notes"] = " ".join(str(body["notes"] or "").split())[:500]
        if "progress" in body:
            target["progress"] = max(0, min(100, int(body["progress"] or 0)))
            target["lastCheckinAt"] = now.isoformat(timespec="seconds")
            target["pendingPrompt"] = None
        if "checkinDays" in body:
            v = body["checkinDays"]
            target["checkinDays"] = _checkin(v)
        if "done" in body:
            done_flag = body["done"]
            if done_flag and target.get("repeat") in ("daily", "weekly") and target.get("dueAt"):
                due = parse_due(target["dueAt"])
                if due:
                    delta = dt.timedelta(days=1 if target["repeat"] == "daily" else 7)
                    nxt = due + delta * max(1, (now - due) // delta + 1)
                    target["doneAt"] = ""
                    target["dueAt"] = (
                        nxt.strftime("%Y-%m-%dT%H:%M") if "T" in target["dueAt"] else nxt.strftime("%Y-%m-%d")
                    )
                    target["remindedStages"] = []
                    target["snoozeUntil"] = ""
                    target["snoozeFire"] = False
                    target["pendingPrompt"] = None
                    target["done"] = False
                    target["lastCompletedAt"] = now.isoformat(timespec="seconds")
                else:
                    target["done"] = True
                    target["doneAt"] = now.isoformat(timespec="seconds")
            else:
                target["done"] = done_flag
                target["doneAt"] = now.isoformat(timespec="seconds") if done_flag else ""
                if done_flag:
                    target["pendingPrompt"] = None
                    target["snoozeUntil"] = ""
                    target["snoozeFire"] = False
                    if target.get("kind") == "goal":
                        if target.get("progress", 0) < 100:
                            target["previousProgress"] = target.get("progress", 0)
                        target["progress"] = 100
                elif target.get("kind") == "goal" and "previousProgress" in target:
                    target["progress"] = target.pop("previousProgress")
        if "snoozeMinutes" in body:
            mins = max(5, min(10080, int(body["snoozeMinutes"])))
            target["snoozeUntil"] = (now + dt.timedelta(minutes=mins)).isoformat(timespec="seconds")
            target["snoozeFire"] = True
            target["pendingPrompt"] = None
            target["lastCheckinAt"] = now.isoformat(timespec="seconds")
        if body.get("dismissPrompt") and "snoozeMinutes" not in body:
            target["pendingPrompt"] = None
            if body.get("cancelSnooze"):
                target["snoozeFire"] = False
                target["snoozeUntil"] = ""
            target["lastCheckinAt"] = now.isoformat(timespec="seconds")

        pending = target.get("pendingPrompt")
        if pending and ("title" in body or "notes" in body):
            target["pendingPrompt"] = _prompt(target, pending.get("stage"), now)
        _touch(target)
        _save_unlocked(rows)
        return list_tasks()


def delete_task(task_id: str, revision=None) -> dict:
    _validate_input({"revision": revision})
    with _LOCK:
        rows = _load_unlocked()
        removed = next((r for r in rows if r["id"] == task_id), None)
        if removed is None:
            raise TaskNotFound("Task not found")
        _check_revision(removed, revision)
        trash = _trash_unlocked(rows)
        trash.append({**removed, "deletedAt": now_cst().isoformat(timespec="seconds")})
        # Copy first. If this fails, nothing was removed. If the second step fails,
        # _trash_unlocked suppresses the redundant copy on the next read.
        atomic_json(TRASH_PATH, trash)
        _save_unlocked([r for r in rows if r["id"] != task_id])
        return list_tasks()


def restore_last_deleted(task_id: str | None = None) -> dict:
    """Without an ID, preserve the original most-recent undo API."""
    with _LOCK:
        rows = _load_unlocked()
        trash = _trash_unlocked(rows)
        restored = next((t for t in reversed(trash) if not task_id or t["id"] == task_id), None)
        if restored is None:
            raise TaskConflict("No deleted task to restore")
        trash.remove(restored)
        restored.pop("deletedAt", None)
        _touch(restored)
        rows.append(restored)
        _save_unlocked(rows)
        try:
            atomic_json(TRASH_PATH, trash)
        except OSError:
            logging.exception("Restored task is safe. Trash cleanup deferred.")
        return {**list_tasks(), "restoredTitle": restored["title"]}


# (seconds before due, persisted stage key). The first eligible window wins.
_STAGES = {
    "event": ((60, "due"), (600, "10m"), (1800, "30m"), (7200, "2h"), (86400, "24h")),
    "todo": ((0, "due"), (1800, "30m"), (7200, "2h"), (86400, "24h")),
    "goal": ((0, "due"), (21600, "6h")),
}


def _due_stage(kind, seconds, awake):
    if seconds is None or seconds < (-7200 if kind == "event" else -86400):
        return None
    for limit, stage in _STAGES[kind]:
        if seconds <= limit:
            return stage if stage != "24h" or awake else None
    return None


def _prompt(row, stage, now):
    kind = row["kind"]
    due = parse_due(row.get("dueAt"))
    labels = {
        "snooze": ("延后提醒到点了", "Snoozed reminder"),
        "checkin": ("长期任务进度回访", "Goal check-in"),
        "event": ("日程即将开始", "Upcoming event"),
        "todo": ("待办临期提醒", "Due soon"),
        "goal": ("长期任务收尾提醒", "Goal due soon"),
    }
    title, title_en = labels.get(stage, labels[kind])
    if stage == "due":
        title, title_en = {
            "event": ("日程开始提醒", "Event reminder"),
            "goal": ("长期任务截止", "Goal deadline"),
            "todo": ("待办到期提醒", "Task due"),
        }[kind]
    elif stage == "24h":
        title, title_en = ("日程预告", "Upcoming event") if kind == "event" else ("待办预告", "Upcoming task")
    # Put the time-sensitive detail before optional notes. Native popups have
    # room for two lines. Older API clients still receive a complete message.
    zh_parts, en_parts = [], []
    if stage == "snooze":
        zh_parts.append("延后提醒")
        en_parts.append("Snoozed")
    if kind == "goal":
        progress = f"{row.get('progress', 0)}%"
        zh_parts.append("进度 " + progress)
        en_parts.append(progress + " complete")
    if due:
        seconds = (due - now).total_seconds()
        minutes = max(1, round(abs(seconds) / 60))
        if stage != "checkin":
            if seconds > 60:
                h, m = divmod(minutes, 60)
                zh_parts.append("还有 " + (f"{h} 小时" if h else "") + (f"{m} 分钟" if m else ""))
                en_parts.append(("in " + (f"{h}h " if h else "") + (f"{m}m" if m else "")).strip())
            elif kind == "event":
                zh_parts.append(
                    "即将开始" if seconds > 0 else "现在开始" if seconds > -60 else f"已开始 {minutes} 分钟"
                )
                en_parts.append("starting now" if seconds > -60 else f"started {minutes}m ago")
            elif seconds > 0:
                zh_parts.append("即将截止")
                en_parts.append("due shortly")
            else:
                zh_parts.append("已到截止时间")
                en_parts.append("due now")
        stamp = due.strftime("%m-%d %H:%M")
        zh_parts.append(stamp)
        en_parts.append(stamp)
    if stage == "checkin":
        zh_parts.append("最近进展如何？")
        en_parts.append("How is it going?")
    if row.get("notes"):
        zh_parts.append(row["notes"])
        en_parts.append(row["notes"])
    detail = " · ".join(zh_parts) or title
    detail_en = " · ".join(en_parts) or title_en
    return {
        "subject": row["title"],
        "detail": detail,
        "detailEn": detail_en,
        "title": title,
        "message": row["title"] + " · " + detail,
        "titleEn": title_en,
        "messageEn": row["title"] + " · " + detail_en,
        "kind": kind,
        "stage": stage,
        "at": now.isoformat(timespec="seconds"),
    }


def evaluate_reminders(notify_fn=None) -> list[dict]:
    """Record first, notify outside the lock. A snooze consumes its current window."""
    now = now_cst()
    awake = 9 <= now.hour < 23
    triggered = []
    with _LOCK:
        rows = _load_unlocked()
        for row in rows:
            if row.get("done"):
                continue
            snooze = parse_due(row.get("snoozeUntil"))
            if snooze and now < snooze:
                continue
            due = parse_due(row.get("dueAt"))
            seconds = (due - now).total_seconds() if due else None
            kind = row.get("kind", "todo")
            stages = set(row.get("remindedStages") or [])
            window = _due_stage(kind, seconds, awake)
            stage = None
            if snooze and row.get("snoozeFire"):
                stage = "snooze"
                row.update(snoozeUntil="", snoozeFire=False)
            elif window and window not in stages:
                stage = window
            elif kind == "goal" and awake and not row.get("pendingPrompt"):
                last = parse_due(row.get("lastCheckinAt")) or parse_due(row.get("createdAt")) or now
                if now - last >= dt.timedelta(days=adaptive_checkin_days(row, now)):
                    stage = "checkin"
                    row["lastCheckinAt"] = now.isoformat(timespec="seconds")
            if stage is None:
                continue
            if window:
                stages.add(window)
            row["remindedStages"] = sorted(stages)
            _touch(row)
            row["pendingPrompt"] = _prompt(row, stage, now)
            triggered.append({"id": row["id"], "revision": row["revision"], **row["pendingPrompt"]})
        if triggered:
            _save_unlocked(rows)

    if notify_fn:
        for ev in triggered:
            try:
                notify_fn(ev)
            except Exception:
                logging.exception("Task notification failed")
    return triggered
