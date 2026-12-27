"""ZhangLingo Screen-Time Tracker (轻时监控 Engine).
100% compatible with LiteTime TSV format (history.tsv, day_YYYY-MM-DD.tsv, config.ini)
plus hourly breakdown buckets, smart app categorization, and lazy PNG icon caching.
"""

from __future__ import annotations

import configparser
import ctypes
from ctypes import wintypes
import datetime as dt
import hashlib
import io
import json
import logging
from pathlib import Path
import re
import threading
import time

from safe_io import InvalidStore, atomic_bytes, atomic_json, atomic_text, load_json, read_text
from windows_session import idle_seconds as _user_idle_seconds
from windows_session import is_locked as _is_workstation_locked

ROOT = Path(__file__).resolve().parent
ST_DIR = ROOT / "data" / "screentime"
ICON_DIR = ST_DIR / "icons"

HISTORY_PATH = ST_DIR / "history.tsv"
CONFIG_PATH = ST_DIR / "config.ini"
CATEGORIES_PATH = ST_DIR / "categories.json"

# Win32 bindings
_user32 = ctypes.WinDLL("user32")
_kernel32 = ctypes.WinDLL("kernel32")
_version = ctypes.WinDLL("version")
_psapi = ctypes.WinDLL("psapi")

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


_kernel32.GetCurrentProcess.restype = wintypes.HANDLE
_psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
_psapi.GetProcessMemoryInfo.restype = wintypes.BOOL


def get_ram_mb() -> float:
    try:
        pmc = PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(pmc)
        h = _kernel32.GetCurrentProcess()
        if _psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb):
            return round(pmc.WorkingSetSize / (1024 * 1024), 1)
    except Exception:
        pass
    return 0.0


# Smart default app categorization rules
_CAT_RULES: list[tuple[str, re.Pattern]] = [
    (
        "dev",
        re.compile(
            r"antigravity|codex|chatgpt|gemini|claude|workbuddy|code|cursor|pycharm|idea|clion|devenv|"
            r"powershell|windowsterminal|wt\.exe|cmd\.exe|python|node|git|matlab|comsol|origin|latex|"
            r"texstudio|mobaxterm|xshell|putty|wsl|docker|postman|datagrip|rstudio|jupyter|sublime|notepad\+\+|obsidian",
            re.I,
        ),
    ),
    (
        "study",
        re.compile(
            r"msedge|chrome|firefox|brave|arc|opera|zotero|notion|onenote|acrobat|foxit|pdf|cajviewer|"
            r"wps|winword|excel|powerpnt|word|googledrive|onedrive|endnote|anki|youdao|eudic|zhanglingo",
            re.I,
        ),
    ),
    (
        "social",
        re.compile(
            r"weixin|wechat|qq\.exe|tim\.exe|feishu|lark|dingtalk|telegram|discord|slack|teams|outlook|thunderbird|zoom|wemeet|tencentmeeting",
            re.I,
        ),
    ),
    (
        "media",
        re.compile(
            r"bilibili|哔哩哔哩|douyin|抖音|iqiyi|youku|potplayer|vlc|mpv|spotify|cloudmusic|qqmusic|"
            r"steam|epicgames|minecraft|genshin|starrail|valorant|league|wegame|obs64|jianying|premiere|photoshop",
            re.I,
        ),
    ),
]

VALID_CATEGORIES = ("dev", "study", "social", "media", "system")

_FRIENDLY_OVERRIDES = {
    "antigravity.exe": "Antigravity",
    "chatgpt.exe": "Codex",
    "gemini.exe": "Gemini",
    "msedge.exe": "Microsoft Edge",
    "chrome.exe": "Google Chrome",
    "explorer.exe": "Windows Explorer",
    "googledrivefs.exe": "Google Drive",
    "weixin.exe": "WeChat",
    "wechat.exe": "WeChat",
    "code.exe": "VS Code",
    "windowsterminal.exe": "Windows Terminal",
    "powershell.exe": "PowerShell",
    "workbuddy-app.exe": "WorkBuddy",
    "clash for windows.exe": "Clash for Windows",
    "哔哩哔哩.exe": "Bilibili",
    "snippingtool.exe": "Snipping Tool",
}


def _sanitize_tsv(s: str) -> str:
    return (s or "").replace("\t", " ").replace("\r", " ").replace("\n", " ").strip()


def _query_process_path(pid: int) -> str:
    if not pid:
        return ""
    h = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(520)
        sz = wintypes.DWORD(len(buf))
        if _kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(sz)):
            return buf.value
    finally:
        _kernel32.CloseHandle(h)
    return ""


_ENUM_CHILD_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32.EnumChildWindows.argtypes = [wintypes.HWND, _ENUM_CHILD_PROC, wintypes.LPARAM]


def _resolve_uwp_pid(hwnd: int, host_pid: int) -> int:
    found = [0]

    def cb(child_hwnd, _lparam):
        cpid = wintypes.DWORD(0)
        _user32.GetWindowThreadProcessId(child_hwnd, ctypes.byref(cpid))
        if cpid.value and cpid.value != host_pid:
            found[0] = cpid.value
            return False
        return True

    _user32.EnumChildWindows(hwnd, _ENUM_CHILD_PROC(cb), 0)
    return found[0]


def _get_foreground_app() -> tuple[str, str]:
    """Return (full_exe_path, exe_name) for the current foreground window."""
    hwnd = _user32.GetForegroundWindow()
    if not hwnd:
        return "", ""
    pid = wintypes.DWORD(0)
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return "", ""
    path = _query_process_path(pid.value)
    exe = Path(path).name if path else ""
    if exe.lower() == "applicationframehost.exe":
        real_pid = _resolve_uwp_pid(hwnd, pid.value)
        if real_pid:
            uwp_path = _query_process_path(real_pid)
            if uwp_path:
                path = uwp_path
                exe = Path(uwp_path).name
    return path, exe


def _lookup_friendly_name(exe_path: str, exe_name: str) -> str:
    low = (exe_name or "").lower()
    if low in _FRIENDLY_OVERRIDES:
        return _FRIENDLY_OVERRIDES[low]
    # Try Windows FileDescription via GetFileVersionInfoW
    if exe_path and Path(exe_path).exists():
        try:
            dummy = wintypes.DWORD(0)
            sz = _version.GetFileVersionInfoSizeW(exe_path, ctypes.byref(dummy))
            if sz:
                buf = ctypes.create_string_buffer(sz)
                if _version.GetFileVersionInfoW(exe_path, 0, sz, buf):
                    ptr = ctypes.c_void_p()
                    ln = wintypes.UINT(0)
                    if (
                        _version.VerQueryValueW(
                            buf, r"\VarFileInfo\Translation", ctypes.byref(ptr), ctypes.byref(ln)
                        )
                        and ln.value >= 4
                    ):
                        lang, codepage = ctypes.cast(ptr, ctypes.POINTER(wintypes.WORD * 2)).contents
                        for field in ("FileDescription", "ProductName"):
                            sub = f"\\StringFileInfo\\{lang:04x}{codepage:04x}\\{field}"
                            if (
                                _version.VerQueryValueW(buf, sub, ctypes.byref(ptr), ctypes.byref(ln))
                                and ln.value > 1
                            ):
                                desc = ctypes.wstring_at(ptr.value).strip()
                                if desc and len(desc) <= 80:
                                    return _sanitize_tsv(desc)
        except Exception:
            pass
    stem = Path(exe_name).stem if exe_name else "App"
    return stem[:1].upper() + stem[1:] if stem else "App"


def _extract_icon_png(exe_path: str, exe_name: str) -> Path | None:
    """Lazily extract a 32x32 PNG icon from a Windows executable and cache it on disk."""
    key = hashlib.sha1((exe_name or "").lower().encode("utf-8")).hexdigest()[:12]
    out_path = ICON_DIR / f"{key}.png"
    if out_path.exists():
        return out_path
    if not exe_path or not Path(exe_path).is_file():
        return None
    try:
        import win32gui
        import win32ui
        import win32con
        from PIL import Image

        large, small = win32gui.ExtractIconEx(exe_path, 0, 1)
        hicon = (large[0] if large else None) or (small[0] if small else None)
        for h in (large[1:] if large else []) + (small if (large and small) else (small[1:] if small else [])):
            try:
                win32gui.DestroyIcon(h)
            except Exception:
                pass
        if not hicon:
            return None
        try:
            ico_x = 32
            desktop = win32gui.GetDC(0)
            memdc = hbmp = original = None
            try:
                hdc = win32ui.CreateDCFromHandle(desktop)
                hbmp = win32ui.CreateBitmap()
                hbmp.CreateCompatibleBitmap(hdc, ico_x, ico_x)
                memdc = hdc.CreateCompatibleDC()
                original = memdc.SelectObject(hbmp)

                def pixels(mode, encoding):
                    win32gui.DrawIconEx(
                        memdc.GetHandleOutput(), 0, 0, hicon, ico_x, ico_x, 0, None, win32con.DI_NORMAL
                    )
                    return Image.frombuffer(mode, (ico_x, ico_x), hbmp.GetBitmapBits(True), "raw", encoding, 0, 1)

                img = pixels("RGBA", "BGRA")
                if img.getchannel("A").getextrema() == (0, 0):
                    brush = win32gui.GetStockObject(win32con.WHITE_BRUSH)
                    win32gui.FillRect(memdc.GetHandleOutput(), (0, 0, ico_x, ico_x), brush)
                    img = pixels("RGB", "BGRX")
                buf = io.BytesIO()
                img.save(buf, "PNG", optimize=True)
                atomic_bytes(out_path, buf.getvalue())
                return out_path
            finally:
                if memdc:
                    if original:
                        memdc.SelectObject(original)
                    memdc.DeleteDC()
                if hbmp:
                    win32gui.DeleteObject(hbmp.GetHandle())
                win32gui.ReleaseDC(0, desktop)
        finally:
            try:
                win32gui.DestroyIcon(hicon)
            except Exception:
                pass
    except Exception:
        return None


class ScreenTimeTracker:
    def __init__(self, on_remind=None, on_status=None):
        self.lock = threading.Lock()
        self._save_lock = threading.Lock()
        self._pending_days = {}
        self._thread = None
        self.save_error = False
        self.stop_event = threading.Event()
        self.on_remind = on_remind
        self.on_status = on_status
        self.today_str = dt.date.today().isoformat()
        self.today_active = 0
        self.today_idle = 0
        self.session_active = 0
        self.idle_streak = 0
        self.last_reminded_min = 0
        self.is_idle = False
        self.is_locked = False
        self.fg_exe = ""
        self.fg_friendly = ""

        # Today's apps keyed by lowercase exe_path or exe_name
        self.apps: dict[str, dict] = {}
        # All days history: date_str -> {active_sec, idle_sec}
        self.history: dict[str, dict] = {}
        # Hourly active seconds for today: list of 24 dicts {sec, apps: {friendly: sec}}
        self.hourly: list[dict] = [{"sec": 0, "apps": {}} for _ in range(24)]
        # User custom category overrides: exe_name_lower -> category
        self.cat_overrides: dict[str, str] = {}
        # Known exe_name -> exe_path lookup across history (for icons)
        self.exe_paths: dict[str, str] = {}

        # Config (compatible with LiteTime config.ini)
        self.idle_threshold_sec = 300
        self.remind_minutes = 60

        self._load_config()
        self._load_categories()
        self._load_history()
        self._set_day_apps(self._parse_day_tsv(self.today_str))
        self._load_hourly(self.today_str)
        self._sync_today()

    def _load_config(self):
        cp = configparser.ConfigParser(interpolation=None)
        try:
            cp.read_string(read_text(CONFIG_PATH))
        except FileNotFoundError:
            return
        if cp.has_section("Settings"):
            self.idle_threshold_sec = cp.getint("Settings", "IdleThresholdSec", fallback=300)
            self.remind_minutes = cp.getint("Settings", "RemindMinutes", fallback=60)

    def save_config(self):
        cp = configparser.ConfigParser(interpolation=None)
        cp.optionxform = str
        try:
            cp.read_string(read_text(CONFIG_PATH))
        except FileNotFoundError:
            pass
        if not cp.has_section("Settings"):
            cp.add_section("Settings")
        cp.set("Settings", "IdleThresholdSec", str(int(self.idle_threshold_sec)))
        cp.set("Settings", "RemindMinutes", str(int(self.remind_minutes)))
        buf = io.StringIO()
        cp.write(buf, space_around_delimiters=False)
        atomic_text(CONFIG_PATH, buf.getvalue())

    def configure(self, body):
        allowed = {"idleThresholdSec": (0, 180, 300, 600), "remindMinutes": (0, 30, 45, 60, 90)}
        if not body or any(k not in allowed or type(v) is not int or v not in allowed[k] for k, v in body.items()):
            raise ValueError("Invalid tracker setting")
        with self.lock:
            old = self.idle_threshold_sec, self.remind_minutes
            self.idle_threshold_sec = body.get("idleThresholdSec", old[0])
            self.remind_minutes = body.get("remindMinutes", old[1])
            try:
                self.save_config()
            except Exception:
                self.idle_threshold_sec, self.remind_minutes = old
                raise
            return {"idleThresholdSec": self.idle_threshold_sec, "remindMinutes": self.remind_minutes}

    def _load_categories(self):
        data = load_json(CATEGORIES_PATH, {}, lambda d: isinstance(d, dict))
        self.cat_overrides = {str(k).lower(): str(v) for k, v in data.items() if v in VALID_CATEGORIES}

    def classify_app(self, exe_name: str, friendly_name: str = "") -> str:
        low = (exe_name or "").lower()
        if low in self.cat_overrides:
            return self.cat_overrides[low]
        probe = f"{exe_name} {friendly_name}"
        for cat, pat in _CAT_RULES:
            if pat.search(probe):
                return cat
        return "system"

    def set_category(self, exe_name: str, category: str):
        if category not in VALID_CATEGORIES or not exe_name:
            raise ValueError("Invalid category")
        with self.lock:
            updated = {**self.cat_overrides, exe_name.lower(): category}
            atomic_json(CATEGORIES_PATH, updated)
            self.cat_overrides = updated

    def _load_history(self):
        self.history = {}
        try:
            content = read_text(HISTORY_PATH)
        except FileNotFoundError:
            content = ""
        for line in content.splitlines():
            if not line.strip() or line.startswith("#"):
                continue
            try:
                d, active, idle, *_ = line.split("\t")
                if dt.date.fromisoformat(d).isoformat() != d or min(int(active), int(idle)) < 0:
                    raise ValueError
                self.history[d] = {"active_sec": int(active), "idle_sec": int(idle)}
            except ValueError as exc:
                raise InvalidStore("Malformed history.tsv. Refusing a partial rewrite.") from exc
        self._load_totals(self.today_str)

    def _load_totals(self, day: str):
        record = self.history.get(day, {})
        self.today_active = record.get("active_sec", 0)
        self.today_idle = record.get("idle_sec", 0)

    def _parse_day_tsv(self, date_str: str) -> list[dict]:
        p = ST_DIR / f"day_{date_str}.tsv"
        if date_str in self._pending_days:
            content = self._pending_days[date_str][0]
        else:
            try:
                content = read_text(p)
            except FileNotFoundError:
                return []
        rows = []
        for line in content.splitlines():
            if not line.strip() or line.startswith("#"):
                continue
            # Preserve an empty first column when Windows does not expose a path.
            parts = line.split("\t")
            if len(parts) < 4 or not parts[3].strip().isdigit():
                raise InvalidStore(f"Malformed {p.name}")
            exe_path, exe_name, friendly = (part.strip() for part in parts[:3])
            if exe_name and exe_path:
                self.exe_paths.setdefault(exe_name.lower(), exe_path)
            rows.append(
                {
                    "exe_path": exe_path,
                    "exe_name": exe_name,
                    "friendly_name": friendly or exe_name,
                    "active_sec": int(parts[3]),
                }
            )
        return rows

    def _set_day_apps(self, rows):
        self.apps = {}
        for r in rows:
            k = (r["exe_path"] or r["exe_name"]).lower()
            if k in self.apps:
                self.apps[k]["active_sec"] += r["active_sec"]
            else:
                self.apps[k] = dict(r)
        # Ensure today_active is at least the sum of today's apps
        app_sum = sum(a["active_sec"] for a in self.apps.values())
        self.today_active = max(self.today_active, app_sum)
        return rows

    def _hourly_path(self, date_str: str) -> Path:
        return ST_DIR / f"hourly_{date_str}.json"

    def _load_hourly(self, date_str: str) -> list[dict]:
        def valid(hours):
            return (
                isinstance(hours, list)
                and len(hours) == 24
                and all(
                    isinstance(h, dict)
                    and isinstance(h.get("sec"), int)
                    and h["sec"] >= 0
                    and isinstance(h.get("apps"), dict)
                    and all(isinstance(t, int) and t >= 0 for t in h["apps"].values())
                    for h in hours
                )
            )

        if date_str in self._pending_days:
            base = json.loads(self._pending_days[date_str][1])
        else:
            base = load_json(self._hourly_path(date_str), [{"sec": 0, "apps": {}} for _ in range(24)], valid)
        if date_str == self.today_str:
            self.hourly = base
        return base

    def _sync_today(self):
        self.history[self.today_str] = {"active_sec": self.today_active, "idle_sec": self.today_idle}

    def _stage_day(self):
        self._sync_today()
        apps = sorted(self.apps.values(), key=lambda x: (-x["active_sec"], x["friendly_name"].lower()))
        lines = [
            f"{_sanitize_tsv(a['exe_path'])}\t{_sanitize_tsv(a['exe_name'])}\t{_sanitize_tsv(a['friendly_name'])}\t{a['active_sec']}\n"
            for a in apps
        ]
        self._pending_days[self.today_str] = ("".join(lines), json.dumps(self.hourly, ensure_ascii=False))

    def save_all(self):
        # Do not hold the sampling lock during fsync or a sharing-violation retry.
        with self._save_lock:
            with self.lock:
                self._stage_day()
                pending = self._pending_days.copy()
                history = "".join(
                    f"{d}\t{v['active_sec']}\t{v['idle_sec']}\n" for d, v in sorted(self.history.items())
                )
            for day, payload in pending.items():
                atomic_text(ST_DIR / f"day_{day}.tsv", payload[0])
                atomic_text(self._hourly_path(day), payload[1])
            atomic_text(HISTORY_PATH, history)
            with self.lock:
                for day, payload in pending.items():
                    if self._pending_days.get(day) is payload:
                        self._pending_days.pop(day)
                self.save_error = False

    def _save_periodic(self):
        try:
            self.save_all()
        except OSError:
            self.save_error = True
            logging.exception("Screen time checkpoint deferred. Retaining in-memory changes.")

    def _tick_once(self, dt_sec: int, now_local=None):
        now_local = now_local or dt.datetime.now()
        cur_day = now_local.date().isoformat()
        remind_trigger = 0

        with self.lock:
            if cur_day != self.today_str:
                old_day = self.today_str
                self._stage_day()
                # Load any existing data if the clock moves back or the day was seen before.
                new_hours = self._load_hourly(cur_day)
                new_apps = self._parse_day_tsv(cur_day)
                self.today_str = cur_day
                self._load_totals(cur_day)
                self._set_day_apps(new_apps)
                self.hourly = new_hours
                logging.info("ScreenTime rollover %s -> %s", old_day, cur_day)

            idle_sec = _user_idle_seconds()
            locked = _is_workstation_locked()
            idle_by_input = self.idle_threshold_sec > 0 and idle_sec >= self.idle_threshold_sec

            exe_path, exe_name = ("", "")
            is_lock_app = False
            if not locked and not idle_by_input:
                exe_path, exe_name = _get_foreground_app()
                if exe_name.lower() in ("lockapp.exe", "logonui.exe"):
                    is_lock_app = True

            if locked or is_lock_app or idle_by_input:
                self.fg_exe = self.fg_friendly = ""
                self.is_idle = True
                self.is_locked = locked or is_lock_app
                self.today_idle += dt_sec
                self.idle_streak += dt_sec
                reset_sec = self.idle_threshold_sec if 0 < self.idle_threshold_sec < 300 else 300
                if idle_sec >= reset_sec or self.idle_streak >= 180:
                    self.session_active = 0
                    self.last_reminded_min = 0
            else:
                self.is_idle = False
                self.is_locked = False
                self.idle_streak = 0
                self.today_active += dt_sec
                self.session_active += dt_sec

                hr = now_local.hour
                self.hourly[hr]["sec"] += dt_sec
                self.fg_exe = exe_name
                self.fg_friendly = ""
                if exe_name:
                    if exe_path:
                        self.exe_paths[exe_name.lower()] = exe_path
                    key = (exe_path or exe_name).lower()
                    if key in self.apps:
                        self.apps[key]["active_sec"] += dt_sec
                        friendly = self.apps[key]["friendly_name"]
                    else:
                        friendly = _lookup_friendly_name(exe_path, exe_name)
                        self.apps[key] = {
                            "exe_path": _sanitize_tsv(exe_path),
                            "exe_name": _sanitize_tsv(exe_name),
                            "friendly_name": friendly,
                            "active_sec": dt_sec,
                        }
                    self.fg_friendly = friendly

                    self.hourly[hr]["apps"][friendly] = self.hourly[hr]["apps"].get(friendly, 0) + dt_sec

            self._sync_today()

            if not self.is_idle and self.remind_minutes > 0:
                smin = self.session_active // 60
                interval = self.remind_minutes
                if smin >= interval and (smin // interval) > (self.last_reminded_min // interval):
                    self.last_reminded_min = smin
                    remind_trigger = smin

        if remind_trigger and self.on_remind:
            try:
                self.on_remind(remind_trigger)
            except Exception:
                logging.exception("Rest reminder callback failed")

    def run_loop(self):
        last = time.monotonic()
        last_status = None
        next_status = last
        since_save = 0
        first_saved = False
        while not self.stop_event.wait(max(0.05, last + 1.0 - time.monotonic())):
            now = time.monotonic()
            elapsed = now - last
            if elapsed > 15.0:
                # Sleep / hibernation gap
                with self.lock:
                    self.session_active = 0
                    self.last_reminded_min = 0
                    self.idle_streak = 0
                dt_sec = 1
                last = now
            else:
                dt_sec = max(1, int(elapsed))
                last += dt_sec
            try:
                self._tick_once(dt_sec)
                status = (self.today_str, self.is_idle, self.is_locked, self.save_error)
                if self.on_status and (now >= next_status or status != last_status):
                    self.on_status(self.summary())
                    last_status = status
                    next_status = now + 15
            except Exception:
                logging.exception("ScreenTime tick error")
            since_save += dt_sec
            crossed_day = bool(self._pending_days) and not self.save_error
            if crossed_day or (not first_saved and since_save >= 4) or since_save >= 60:
                first_saved = True
                since_save = 0
                self._save_periodic()

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self.stop_event.clear()
        self._thread = threading.Thread(target=self.run_loop, name="zhanglingo-screentime", daemon=True)
        self._thread.start()

    def stop(self):
        self.stop_event.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join()
        self.save_all()

    def icon_bytes(self, exe_name: str) -> bytes | None:
        low = (exe_name or "").lower()
        with self.lock:
            path = self.exe_paths.get(low, "")
            if not path:
                for a in self.apps.values():
                    if a["exe_name"].lower() == low and a["exe_path"]:
                        path = a["exe_path"]
                        break
        png = _extract_icon_png(path, exe_name)
        if png and png.exists():
            try:
                return png.read_bytes()
            except OSError:
                return None
        return None

    def summary(self) -> dict:
        with self.lock:
            return {
                "today": self.today_str,
                "activeSec": self.today_active,
                "idleSec": self.today_idle,
                "sessionSec": self.session_active,
                "isIdle": self.is_idle,
                "isLocked": self.is_locked,
                "fgApp": self.fg_friendly or self.fg_exe or "",
                "ramMB": get_ram_mb(),
                "saveError": self.save_error,
            }

    def _recent_days(self, end: dt.date, count: int) -> list[dict]:
        """Return contiguous calendar days. Distinguish gaps from recorded zero usage."""
        days = []
        for offset in range(count - 1, -1, -1):
            day = (end - dt.timedelta(days=offset)).isoformat()
            rec = self.history.get(day)
            days.append(
                {
                    "date": day,
                    "activeSec": rec["active_sec"] if rec else 0,
                    "idleSec": rec["idle_sec"] if rec else 0,
                    "recorded": rec is not None,
                }
            )
        return days

    def snapshot(self, selected_date: str | None = None) -> dict:
        with self.lock:
            today = self.today_str
            target = (
                selected_date if (selected_date and re.fullmatch(r"\d{4}-\d{2}-\d{2}", selected_date)) else today
            )
            today_d = dt.date.fromisoformat(today)
            reference = dt.date.fromisoformat(target)
            if reference.toordinal() < 14:
                raise ValueError("Invalid tracker date")
            is_today = target == today

            if is_today:
                raw_apps = [dict(a) for a in self.apps.values()]
                day_active = self.today_active
                day_idle = self.today_idle
                hourly = [
                    {
                        "hour": i,
                        "sec": self.hourly[i]["sec"],
                        "topApp": max(self.hourly[i]["apps"].items(), key=lambda kv: kv[1])[0]
                        if self.hourly[i]["apps"]
                        else "",
                    }
                    for i in range(24)
                ]
            else:
                raw_apps = self._parse_day_tsv(target)
                hrec = self.history.get(
                    target, {"active_sec": sum(a["active_sec"] for a in raw_apps), "idle_sec": 0}
                )
                day_active = hrec["active_sec"]
                day_idle = hrec["idle_sec"]
                hr_raw = self._load_hourly(target)
                hourly = [
                    {
                        "hour": i,
                        "sec": hr_raw[i]["sec"],
                        "topApp": max(hr_raw[i]["apps"].items(), key=lambda kv: kv[1])[0]
                        if hr_raw[i]["apps"]
                        else "",
                    }
                    for i in range(24)
                ]

            raw_apps.sort(key=lambda x: (-x["active_sec"], x["friendly_name"].lower()))
            total_app_sec = max(1, sum(a["active_sec"] for a in raw_apps))
            cat_totals = {c: 0 for c in VALID_CATEGORIES}
            apps_out = []
            for a in raw_apps:
                cat = self.classify_app(a["exe_name"], a["friendly_name"])
                cat_totals[cat] = cat_totals.get(cat, 0) + a["active_sec"]
                apps_out.append(
                    {
                        "exe": a["exe_name"],
                        "name": a["friendly_name"],
                        "sec": a["active_sec"],
                        "pct": round(a["active_sec"] * 100.0 / total_app_sec, 1),
                        "category": cat,
                        "hasIcon": bool(a.get("exe_path")),
                    }
                )

            # Include a historic trend when the selected date lies outside the current week.
            days_30 = self._recent_days(today_d, 31)
            trend = self._recent_days(reference, 14) if not days_30[-7]["date"] <= target <= today else []
            # Compare with the seven calendar days *before* the selected day.
            prev7 = [
                rec["active_sec"]
                for ago in range(1, 8)
                if (rec := self.history.get((reference - dt.timedelta(days=ago)).isoformat()))
                and rec["active_sec"] > 0
            ]
            avg7 = int(sum(prev7) / len(prev7)) if prev7 else day_active
            delta_pct = round((day_active - avg7) * 100 / avg7) if avg7 > 0 else 0

            all_dates = sorted(self.history.keys(), reverse=True)
            total_recorded_sec = sum(v["active_sec"] for v in self.history.values())

            return {
                "today": today,
                "selectedDate": target,
                "isToday": is_today,
                "activeSec": day_active,
                "idleSec": day_idle,
                "sessionSec": self.session_active,
                "isIdle": self.is_idle,
                "isLocked": self.is_locked,
                "fgApp": self.fg_friendly or self.fg_exe or "",
                "avg7Sec": avg7,
                "avg7Days": len(prev7),
                "trend14": trend,
                "deltaPct": delta_pct,
                "daysCount": len(all_dates),
                "totalAllTimeSec": total_recorded_sec,
                "availableDates": all_dates,
                "apps": apps_out,
                "categories": cat_totals,
                "hourly": hourly,
                "days30": days_30,
                "config": {
                    "idleThresholdSec": self.idle_threshold_sec,
                    "remindMinutes": self.remind_minutes,
                },
                "ramMB": get_ram_mb(),
                "saveError": self.save_error,
            }

    def export_csv(self) -> bytes:
        with self.lock:
            buf = io.StringIO()
            buf.write("Date,ActiveSeconds,ActiveHours,IdleSeconds,TopApp,TopAppSeconds\n")
            for d in sorted(self.history.keys()):
                rec = self.history[d]
                apps = list(self.apps.values()) if d == self.today_str else self._parse_day_tsv(d)
                top = max(apps, key=lambda x: x["active_sec"]) if apps else None
                top_name = top["friendly_name"].replace('"', '""') if top else ""
                if top_name.lstrip().startswith(("=", "+", "-", "@")):
                    top_name = "'" + top_name
                top_sec = top["active_sec"] if top else 0
                buf.write(
                    f'{d},{rec["active_sec"]},{rec["active_sec"] / 3600:.2f},{rec["idle_sec"]},"{top_name}",{top_sec}\n'
                )
            return ("\ufeff" + buf.getvalue()).encode("utf-8")
