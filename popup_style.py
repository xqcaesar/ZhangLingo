"""Local light and dark palettes for ZhangLingo native notification cards."""

TAGS_EN = {
    "rest": "Rest break",
    "event": "Schedule",
    "todo": "To-do",
    "goal": "Goal check-in",
    "breaking": "Breaking",
    "info": "ZhangLingo",
}


THEMES = {
    "rest": {
        "tag": "轻时护眼提醒",
        "accent": (14, 165, 233),
        "lip": (2, 132, 199),
        "border": (125, 211, 252),
        "halo": (224, 242, 254),
        "badge_bg": (224, 242, 254),
        "badge_fg": (3, 105, 161),
        "mascot": "mascot-time.png",
    },
    "event": {
        "tag": "课程与会议",
        "accent": (255, 150, 0),
        "lip": (217, 119, 6),
        "border": (253, 205, 130),
        "halo": (255, 244, 225),
        "badge_bg": (255, 237, 213),
        "badge_fg": (194, 65, 12),
        "mascot": "mascot-tasks.png",
    },
    "todo": {
        "tag": "待办截止提醒",
        "accent": (37, 99, 235),
        "lip": (29, 78, 216),
        "border": (147, 197, 253),
        "halo": (239, 246, 255),
        "badge_bg": (219, 234, 254),
        "badge_fg": (29, 78, 216),
        "mascot": "mascot-tasks.png",
    },
    "goal": {
        "tag": "长期目标",
        "accent": (147, 51, 234),
        "lip": (126, 34, 206),
        "border": (216, 180, 254),
        "halo": (245, 236, 255),
        "badge_bg": (243, 232, 255),
        "badge_fg": (126, 34, 206),
        "mascot": "mascot-words.png",
    },
    "breaking": {
        "tag": "全球突发快讯",
        "accent": (255, 90, 95),
        "lip": (225, 29, 72),
        "border": (253, 164, 175),
        "halo": (255, 241, 242),
        "badge_bg": (255, 228, 230),
        "badge_fg": (190, 18, 60),
        "mascot": "mascot-brief.png",
    },
    "info": {
        "tag": "ZhangLingo",
        "accent": (28, 176, 246),
        "lip": (13, 142, 209),
        "border": (154, 222, 252),
        "halo": (232, 247, 255),
        "badge_bg": (224, 242, 254),
        "badge_fg": (3, 105, 161),
        "mascot": "mascot-brand.png",
    },
}


def night_mode(choice="light"):
    """Resolve the setting once, when the notification is created."""
    if choice != "auto":
        return choice == "dark"
    try:
        import winreg

        key = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as colors:
            return winreg.QueryValueEx(colors, "AppsUseLightTheme")[0] == 0
    except (ImportError, OSError):
        return False


def _mix(base, tint, ratio):
    return tuple(round(a + (b - a) * ratio) for a, b in zip(base, tint))


_LIGHT = {
    "paper": (255, 255, 255),
    "title": (19, 37, 61),
    "body": (62, 79, 105),
    "brand": (86, 104, 130),
    "button": (255, 255, 255),
    "button_fg": (47, 64, 89),
    "button_line": (198, 211, 228),
    "hover": (239, 245, 252),
    "close_bg": (254, 226, 226),
    "close_fg": (190, 24, 45),
    "track": (232, 239, 247),
    "primary_fg": (255, 255, 255),
}

_DARK = {
    "paper": (25, 41, 64),
    "title": (245, 249, 255),
    "body": (203, 218, 238),
    "brand": (165, 187, 215),
    "button": (35, 55, 83),
    "button_fg": (224, 236, 251),
    "button_line": (68, 94, 125),
    "hover": (49, 72, 104),
    "close_bg": (87, 47, 67),
    "close_fg": (255, 187, 193),
    "track": (51, 71, 99),
    "primary_fg": (13, 30, 53),
}


def palette(kind, night=False):
    base = THEMES.get(kind, THEMES["info"])
    if not night:
        return {**base, **_LIGHT, "primary": base["badge_fg"]}
    # Retain the six semantic hues. Use light ink on navy tags and deep ink
    # on the filled action. This keeps small labels readable in both states.
    paper = _DARK["paper"]
    accent = base["border"]
    return {
        **base,
        **_DARK,
        "primary": accent,
        "accent": accent,
        "lip": _mix(paper, base["accent"], 0.60),
        "border": _mix(paper, accent, 0.64),
        "halo": _mix(paper, base["accent"], 0.23),
        "badge_bg": _mix(paper, base["accent"], 0.18),
        "badge_fg": _mix(accent, (255, 255, 255), 0.25),
    }
