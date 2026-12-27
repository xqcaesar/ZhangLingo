"""Native HiDPI Duolingo-Style Floating Desktop Popup for ZhangLingo (Windows).

Replaces Windows' dull Shell_NotifyIcon system balloons with a crisp,
per-pixel-alpha layered floating card rendered at native DPI using Pillow +
Win32 UpdateLayeredWindow:
- Crisp Duolingo Owl mascot per category (Rest / Task / Goal / Breaking / Brand)
- Signature 3D tactile bottom lip & interactive Duolingo 3D buttons
- Never steals keyboard focus (WS_EX_NOACTIVATE | WS_EX_TOPMOST | WS_EX_TOOLWINDOW)
- Smooth 60fps spring slide-in, hover-pause countdown bar, and gentle chime
- Zero idle bitmap overhead: GDI surfaces are created only while visible.
"""

from __future__ import annotations

from collections import deque
import ctypes
from ctypes import wintypes
import io
import logging
import math
from pathlib import Path
import queue
import struct
import threading
import time
import wave

from PIL import Image, ImageDraw, ImageFilter, ImageFont
import win32api
import win32con
import win32gui

import windows_session

ROOT = Path(__file__).resolve().parent
PNG_DIR = ROOT / "static" / "art" / "png"

# Win32 layered-window constants & structures
WS_EX_LAYERED = 0x00080000
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_POPUP = 0x80000000
ULW_ALPHA = 0x00000002
AC_SRC_OVER = 0x00
AC_SRC_ALPHA = 0x01
SPI_GETWORKAREA = 0x0030
WM_USER_SHOW = win32con.WM_APP + 41
WM_MOUSELEAVE = 0x02A3
TME_LEAVE = 0x00000002

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
_user32.GetDC.argtypes = [wintypes.HWND]
_user32.GetDC.restype = wintypes.HDC
_user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
_gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
_gdi32.CreateCompatibleDC.restype = wintypes.HDC
_gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HANDLE]
_gdi32.SelectObject.restype = wintypes.HANDLE
_gdi32.DeleteObject.argtypes = [wintypes.HANDLE]
_gdi32.DeleteDC.argtypes = [wintypes.HDC]
_user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
_user32.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class SIZE(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp", ctypes.c_byte),
        ("BlendFlags", ctypes.c_byte),
        ("SourceConstantAlpha", ctypes.c_byte),
        ("AlphaFormat", ctypes.c_byte),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class TRACKMOUSEEVENT(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("hwndTrack", wintypes.HWND),
        ("dwHoverTime", wintypes.DWORD),
    ]


_user32.UpdateLayeredWindow.argtypes = [
    wintypes.HWND,
    wintypes.HDC,
    ctypes.POINTER(POINT),
    ctypes.POINTER(SIZE),
    wintypes.HDC,
    ctypes.POINTER(POINT),
    wintypes.COLORREF,
    ctypes.POINTER(BLENDFUNCTION),
    wintypes.DWORD,
]
_user32.UpdateLayeredWindow.restype = wintypes.BOOL
_gdi32.CreateDIBSection.argtypes = [
    wintypes.HDC,
    ctypes.c_void_p,
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_void_p),
    wintypes.HANDLE,
    wintypes.DWORD,
]
_gdi32.CreateDIBSection.restype = wintypes.HBITMAP


def _is_user_away(idle_sec: float = 30.0) -> bool:
    return windows_session.is_locked() or windows_session.idle_seconds() >= idle_sec


_TAGS_EN = {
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

_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}
_MASCOT_CACHE: dict[tuple[str, int], Image.Image] = {}
_CHIME_WAV: bytes | None = None


def _get_dpi_scale(hwnd=0) -> float:
    try:
        dpi = _user32.GetDpiForWindow(wintypes.HWND(hwnd)) if hwnd else _user32.GetDpiForSystem()
        if dpi:
            return max(1.0, dpi / 96.0)
    except (OSError, AttributeError):
        pass
    return 1.0


def _load_font(bold: bool, px: int) -> ImageFont.FreeTypeFont:
    key = ("b" if bold else "r", px)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    candidates = (
        ["C:/Windows/Fonts/msyhbd.ttc", "C:/Windows/Fonts/seguisb.ttf", "C:/Windows/Fonts/msyh.ttc"]
        if bold
        else ["C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/segoeui.ttf"]
    )
    for p in candidates:
        if Path(p).exists():
            try:
                f = ImageFont.truetype(p, px)
                _FONT_CACHE[key] = f
                return f
            except Exception:
                continue
    f = ImageFont.load_default()
    _FONT_CACHE[key] = f
    return f


def _load_mascot(filename: str, size_px: int) -> Image.Image | None:
    key = (filename, size_px)
    if key in _MASCOT_CACHE:
        return _MASCOT_CACHE[key]
    p = PNG_DIR / filename
    if not p.exists():
        p = PNG_DIR / "mascot-brand.png"
    if not p.exists():
        return None
    try:
        im = Image.open(p).convert("RGBA")
        bbox = im.getbbox()
        if bbox:
            im = im.crop(bbox)
        im.thumbnail((size_px, size_px), Image.Resampling.LANCZOS)
        _MASCOT_CACHE[key] = im
        return im
    except Exception:
        return None


def _play_gentle_chime():
    """Synthesize a tiny soft Duolingo-inspired two-note marimba chime (no harsh system beep)."""
    global _CHIME_WAV
    try:
        import winsound

        if _CHIME_WAV is None:
            sr = 22050
            dur = 0.24
            n = int(sr * dur)
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                frames = bytearray()
                for i in range(n):
                    t = i / sr
                    # Gentle D5 (587Hz) -> A5 (880Hz) bell envelope
                    val = 0.0
                    if t < 0.14:
                        env = math.sin(min(1.0, t / 0.012) * math.pi / 2) * math.exp(-t * 22.0)
                        val += 0.22 * env * math.sin(2 * math.pi * 587.33 * t)
                    if t >= 0.075:
                        t2 = t - 0.075
                        env2 = math.sin(min(1.0, t2 / 0.012) * math.pi / 2) * math.exp(-t2 * 18.0)
                        val += 0.24 * env2 * math.sin(2 * math.pi * 880.0 * t2)
                    sample = max(-32767, min(32767, int(val * 32767)))
                    frames += struct.pack("<h", sample)
                wf.writeframes(bytes(frames))
            _CHIME_WAV = buf.getvalue()
        # Windows does not support SND_ASYNC combined with SND_MEMORY.
        winsound.PlaySound(_CHIME_WAV, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
    except (RuntimeError, OSError):
        logging.debug("Popup sound unavailable", exc_info=True)


def _wrap_text(
    draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int, max_lines: int = 2
) -> list[str]:
    text = " ".join(str(text or "").split())
    if not text:
        return []
    lines: list[str] = []
    cur = ""
    for ch in text:
        cand = cur + ch
        if draw.textlength(cand, font=font) <= max_w:
            cur = cand
        else:
            if cur:
                lines.append(cur)
                if len(lines) >= max_lines:
                    # Trim last line with ellipsis
                    last = lines[-1]
                    while last and draw.textlength(last + "…", font=font) > max_w:
                        last = last[:-1]
                    lines[-1] = last + "…"
                    return lines
            cur = ch.lstrip()
    if cur and len(lines) < max_lines:
        lines.append(cur)
    return lines


def _truncate(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int) -> str:
    text = " ".join(str(text or "").split())
    if draw.textlength(text, font=font) <= max_w:
        return text
    out = text
    while out and draw.textlength(out + "…", font=font) > max_w:
        out = out[:-1]
    return out + "…"


def _sanitize_label(text: str) -> str:
    """Strip Unicode symbols missing from Microsoft YaHei (e.g. ✓/✔) so no tofu boxes ever render."""
    return str(text or "").replace("✓", "").replace("✔", "").replace("→", "").strip()


def render_popup_image(
    title: str,
    body: str,
    kind: str = "info",
    buttons: list[dict] | None = None,
    scale: float = 2.0,
    hover_id: str | None = None,
    progress: float = 1.0,
    lang: str = "zh",
) -> tuple[Image.Image, dict[str, tuple[int, int, int, int]]]:
    """Render a crisp 2x-supersampled HiDPI Duolingo floating card PNG + clickable hit boxes."""
    th = THEMES.get(kind, THEMES["info"])
    # Render at 2x supersampling for silky anti-aliased rounded corners, circles, and vector icons
    ss = 2
    s = max(1.0, float(scale)) * ss
    S = lambda v: int(round(v * s))

    card_w, card_h = S(426), S(152)
    margin = S(18)
    W, H = card_w + margin * 2, card_h + margin * 2
    cx0, cy0 = margin, margin
    cx1, cy1 = cx0 + card_w, cy0 + card_h
    rad = S(22)
    lip_h = S(5.5)

    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))

    # 1. Soft translucent ambient drop shadow
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle([cx0 + S(1), cy0 + S(7), cx1 - S(1), cy1 + S(5)], radius=rad, fill=(15, 23, 42, 46))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=max(3, S(8))))
    canvas.alpha_composite(shadow)

    draw = ImageDraw.Draw(canvas)

    # 2. Duolingo Signature 3D Bottom Lip
    draw.rounded_rectangle([cx0, cy0 + lip_h, cx1, cy1], radius=rad, fill=th["lip"] + (255,))
    # 3. Crisp White Card Body + 2px Tinted Border
    body_y1 = cy1 - lip_h
    draw.rounded_rectangle(
        [cx0, cy0, cx1, body_y1],
        radius=rad,
        fill=(255, 255, 255, 255),
        outline=th["border"] + (255,),
        width=max(2, S(2)),
    )

    # Soft pastel circular stage behind mascot
    halo_cx = cx0 + S(55)
    halo_cy = cy0 + S(72)
    halo_r = S(40)
    draw.ellipse(
        [halo_cx - halo_r, halo_cy - halo_r, halo_cx + halo_r, halo_cy + halo_r],
        fill=th["halo"] + (255,),
        outline=th["border"] + (210,),
        width=max(2, S(1.8)),
    )

    # 4. Crisp HD Duolingo Owl Mascot
    mascot = _load_mascot(th["mascot"], S(70))
    if mascot is not None:
        mx = halo_cx - mascot.width // 2
        my = halo_cy - mascot.height // 2
        canvas.alpha_composite(mascot, (mx, my))

    draw = ImageDraw.Draw(canvas)
    hits_ss: dict[str, tuple[int, int, int, int]] = {}

    # 5. Top Badge Row (Duolingo Pill + Close Circle Button)
    tx0 = cx0 + S(108)
    ty0 = cy0 + S(14)

    f_badge = _load_font(True, S(11))
    f_brand = _load_font(True, S(10.5))
    f_title = _load_font(True, S(14.5))
    f_body = _load_font(False, S(12.2))
    f_btn = _load_font(True, S(12))

    tag_text = _TAGS_EN.get(kind, "ZhangLingo") if lang == "en" else th["tag"]
    tag_w = int(draw.textlength(tag_text, font=f_badge)) + S(18)
    tag_h = S(22)
    draw.rounded_rectangle([tx0, ty0, tx0 + tag_w, ty0 + tag_h], radius=S(11), fill=th["badge_bg"] + (255,))
    draw.text((tx0 + S(9), ty0 + S(3.5)), tag_text, font=f_badge, fill=th["badge_fg"] + (255,))

    if kind != "info":
        draw.text((tx0 + tag_w + S(8), ty0 + S(4)), "ZhangLingo", font=f_brand, fill=(148, 163, 184, 255))

    # Close button (top-right circle)
    close_r = S(13)
    close_cx = cx1 - S(22)
    close_cy = cy0 + S(23)
    close_box = (close_cx - close_r, close_cy - close_r, close_cx + close_r, close_cy + close_r)
    hits_ss["__close__"] = close_box
    close_bg = (254, 226, 226, 255) if hover_id == "__close__" else (241, 245, 249, 255)
    close_fg = (220, 38, 38, 255) if hover_id == "__close__" else (100, 116, 139, 255)
    draw.ellipse(close_box, fill=close_bg)
    xr = S(4.5)
    draw.line([close_cx - xr, close_cy - xr, close_cx + xr, close_cy + xr], fill=close_fg, width=max(2, S(2)))
    draw.line([close_cx + xr, close_cy - xr, close_cx - xr, close_cy + xr], fill=close_fg, width=max(2, S(2)))

    # 6. Title & Wrapped Body Text
    text_max_w = (cx1 - S(18)) - tx0
    clean_title = _truncate(draw, _sanitize_label(title or "ZhangLingo"), f_title, text_max_w - S(18))
    draw.text((tx0, ty0 + S(27)), clean_title, font=f_title, fill=(15, 23, 42, 255))

    lines = _wrap_text(draw, _sanitize_label(body or ""), f_body, text_max_w, max_lines=2)
    by = ty0 + S(51)
    for ln in lines:
        draw.text((tx0, by), ln, font=f_body, fill=(71, 85, 105, 255))
        by += S(18.5)

    # 7. Duolingo Chunky 3D Action Buttons (with crisp vector check icon!)
    btn_list = buttons or [{"id": "open", "label": "去看看", "primary": True}, {"id": "dismiss", "label": "知道了"}]
    bx = tx0
    btn_y = body_y1 - S(40)
    btn_h = S(31)
    btn_lip = S(3.5)
    btn_rad = S(10.5)

    # Leave room for all three actions, including the longer English labels.
    btn_list = btn_list[:3]
    available = cx1 - S(14) - bx - S(8) * (len(btn_list) - 1)
    for index, b in enumerate(btn_list):
        bid = str(b.get("id", "ok"))
        has_check = bool(b.get("check")) or ("✓" in str(b.get("label", "")))
        blbl = _sanitize_label(b.get("label", "OK"))
        is_prim = bool(b.get("primary"))
        ico_w = S(15) if has_check else 0
        tw = draw.textlength(blbl, font=f_btn)
        bw = min(available - S(68) * (len(btn_list) - index - 1), max(S(68), int(tw + ico_w) + S(20)))
        available -= bw
        blbl = _truncate(draw, blbl, f_btn, bw - ico_w - S(10))
        tw = draw.textlength(blbl, font=f_btn)
        rect = (bx, btn_y, bx + bw, btn_y + btn_h)
        hits_ss[bid] = rect
        is_hov = hover_id == bid
        dy = S(1.2) if is_hov else 0

        if is_prim:
            # The vivid decorative colors are too light behind small white text.
            # Use the deeper ink of the same theme for an accessible button face.
            ink = th["badge_fg"]
            lip_col = tuple(round(c * 0.70) for c in ink)
            face_col = tuple(round(c * 0.92) for c in ink) if is_hov else ink
            draw.rounded_rectangle(
                [bx, btn_y + btn_lip, bx + bw, btn_y + btn_h], radius=btn_rad, fill=lip_col + (255,)
            )
            draw.rounded_rectangle(
                [bx, btn_y + dy, bx + bw, btn_y + btn_h - btn_lip + dy], radius=btn_rad, fill=face_col + (255,)
            )
            fg = (255, 255, 255, 255)
        else:
            lip_col = (203, 213, 225)
            face_col = (241, 245, 249) if is_hov else (255, 255, 255)
            draw.rounded_rectangle(
                [bx, btn_y + btn_lip, bx + bw, btn_y + btn_h], radius=btn_rad, fill=lip_col + (255,)
            )
            draw.rounded_rectangle(
                [bx, btn_y + dy, bx + bw, btn_y + btn_h - btn_lip + dy],
                radius=btn_rad,
                fill=face_col + (255,),
                outline=(203, 213, 225, 255),
                width=max(2, S(1.5)),
            )
            fg = (51, 65, 85, 255)

        content_x = bx + (bw - (tw + ico_w)) / 2
        if has_check:
            # Draw crisp anti-aliased vector checkmark
            ck_x = content_x + S(1)
            ck_y = btn_y + S(13.5) + dy
            draw.line(
                [(ck_x, ck_y), (ck_x + S(3.8), ck_y + S(3.8)), (ck_x + S(10.2), ck_y - S(3.8))],
                fill=fg,
                width=max(2, S(2.2)),
                joint="curve",
            )
            content_x += ico_w
        draw.text((content_x, btn_y + S(5.5) + dy), blbl, font=f_btn, fill=fg)
        bx += bw + S(8)

    # 8. Slim Bottom Countdown Bar
    p = max(0.0, min(1.0, float(progress)))
    bar_x0 = cx0 + S(24)
    bar_x1 = cx1 - S(24)
    bar_y0 = body_y1 - S(5)
    bar_y1 = body_y1 - S(2)
    draw.rounded_rectangle([bar_x0, bar_y0, bar_x1, bar_y1], radius=S(2), fill=(238, 243, 248, 255))
    if p > 0.01:
        fill_x1 = bar_x0 + int((bar_x1 - bar_x0) * p)
        draw.rounded_rectangle(
            [bar_x0, bar_y0, max(bar_x0 + S(4), fill_x1), bar_y1], radius=S(2), fill=th["accent"] + (215,)
        )

    # Downsample 2x -> 1x physical DPI for ultra-smooth edges
    out_w, out_h = W // ss, H // ss
    final_img = canvas.resize((out_w, out_h), Image.Resampling.LANCZOS)
    hits = {k: (r[0] // ss, r[1] // ss, r[2] // ss, r[3] // ss) for k, r in hits_ss.items()}
    return final_img, hits


def _apply_layered_image(hwnd: int, img: Image.Image, x: int, y: int, global_alpha: int = 255):
    """Push an RGBA PIL image to a Win32 layered window using pre-multiplied BGRA DIBSection."""
    try:
        w, h = img.size
        # Pillow 'RGBa' pre-multiplies R,G,B by A natively in C; pack as BGRA bytes
        pm = img.convert("RGBa")
        r, g, b, a = pm.split()
        bgra_bytes = Image.merge("RGBA", (b, g, r, a)).tobytes()

        hdc_screen = _user32.GetDC(0)
        if not hdc_screen:
            return
        hdc_mem = _gdi32.CreateCompatibleDC(hdc_screen)
        if not hdc_mem:
            _user32.ReleaseDC(0, hdc_screen)
            return
        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth = w
        bmi.biHeight = -h  # top-down DIB
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0  # BI_RGB

        bits_ptr = ctypes.c_void_p()
        hbmp = _gdi32.CreateDIBSection(hdc_mem, ctypes.byref(bmi), 0, ctypes.byref(bits_ptr), None, 0)
        if not hbmp or not bits_ptr.value:
            _gdi32.DeleteDC(hdc_mem)
            _user32.ReleaseDC(0, hdc_screen)
            return

        try:
            ctypes.memmove(bits_ptr.value, bgra_bytes, len(bgra_bytes))
            old_bmp = _gdi32.SelectObject(hdc_mem, hbmp)
            pt_dst = POINT(int(x), int(y))
            pt_src = POINT(0, 0)
            sz = SIZE(w, h)
            blend = BLENDFUNCTION(AC_SRC_OVER, 0, max(0, min(255, int(global_alpha))), AC_SRC_ALPHA)
            _user32.UpdateLayeredWindow(
                hwnd,
                hdc_screen,
                ctypes.byref(pt_dst),
                ctypes.byref(sz),
                hdc_mem,
                ctypes.byref(pt_src),
                0,
                ctypes.byref(blend),
                ULW_ALPHA,
            )
            _gdi32.SelectObject(hdc_mem, old_bmp)
        finally:
            _gdi32.DeleteObject(hbmp)
            _gdi32.DeleteDC(hdc_mem)
            _user32.ReleaseDC(0, hdc_screen)
    except Exception:
        logging.debug("UpdateLayeredWindow skipped on non-interactive desktop", exc_info=True)


def _get_work_area(hwnd=0) -> tuple[int, int, int, int]:
    try:
        target = hwnd or win32gui.GetForegroundWindow()
        monitor = (
            win32api.MonitorFromWindow(target, win32con.MONITOR_DEFAULTTONEAREST)
            if target
            else win32api.MonitorFromPoint(win32gui.GetCursorPos(), win32con.MONITOR_DEFAULTTONEAREST)
        )
        return tuple(win32api.GetMonitorInfo(monitor)["Work"])
    except (win32api.error, AttributeError):
        rect = wintypes.RECT()
        if _user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
            return rect.left, rect.top, rect.right, rect.bottom
        return 0, 0, _user32.GetSystemMetrics(0), _user32.GetSystemMetrics(1) - 48


class _PopupInstance:
    def __init__(self, spec: dict, slot: int, scale: float):
        self.spec = spec
        self.slot = slot
        self.scale = scale
        self.title = spec.get("title", "ZhangLingo")
        self.body = spec.get("body", "")
        self.kind = spec.get("kind", "info")
        self.buttons = spec.get("buttons") or []
        self.on_action = spec.get("on_action")
        self.duration = float(spec.get("duration", 11.0))
        self.created_at = time.monotonic()
        self.elapsed_active = 0.0
        self.last_tick = self.created_at
        self.hovered = False
        self.hover_id: str | None = None
        self.closing = False
        self.close_start = 0.0
        self.hwnd: int = 0
        self.hits: dict[str, tuple[int, int, int, int]] = {}
        self.img_w = 0
        self.img_h = 0
        self.target_x = 0
        self.target_y = 0
        self.last_progress_step = -1
        self._cached_img = None
        self._base_img = None
        self.work_area = None
        self.away = False

    def compute_position(self):
        wa_l, wa_t, wa_r, wa_b = self.work_area or _get_work_area(self.hwnd)
        pad = int(round(6 * self.scale))
        gap = int(round(6 * self.scale))
        self.target_x = max(wa_l, wa_r - self.img_w - pad)
        self.target_y = max(wa_t, wa_b - self.img_h - pad - self.slot * (self.img_h - gap))

    def render(self):
        self._base_img, self.hits = render_popup_image(
            self.title,
            self.body,
            self.kind,
            self.buttons,
            scale=self.scale,
            hover_id=self.hover_id,
            progress=0,
            lang=self.spec.get("lang", "zh"),
        )
        self.img_w, self.img_h = self._base_img.size
        self.compute_position()
        self.update_progress()

    def update_progress(self):
        # Repaint just the countdown on a cached supersampled card. Avoid rerasterizing
        # fonts, shadows and the mascot for every timer tick.
        self._cached_img = self._base_img.copy()
        fraction = max(0.0, 1.0 - self.elapsed_active / max(1.0, self.duration))
        s = self.scale
        left = round(42 * s)
        right = left + round(378 * s * fraction)
        if right > left:
            ImageDraw.Draw(self._cached_img).rounded_rectangle(
                [left, round(159.5 * s), right, round(162.5 * s)],
                radius=max(1, round(1.5 * s)),
                fill=THEMES.get(self.kind, THEMES["info"])["accent"] + (255,),
            )

    def redraw(self, x: int, y: int, alpha: int = 255, force_render: bool = True):
        if force_render or self._base_img is None:
            self.render()
        _apply_layered_image(self.hwnd, self._cached_img, x, y, alpha)


class _PopupManager:
    CLASS_NAME = "ZhangLingoDuoPopupClass"
    CTRL_CLASS = "ZhangLingoDuoPopupCtrl"

    def __init__(self):
        self._q: queue.Queue[dict] = queue.Queue()
        self._pending_specs: deque[dict] = deque()
        self._ready = threading.Event()
        self._ctrl_hwnd: int = 0
        self._active: dict[int, _PopupInstance] = {}
        self._away_cached: bool = False
        self._away_checked_at: float = 0.0
        self._thread = threading.Thread(target=self._run, name="zhanglingo-popup-ui", daemon=True)
        self._thread.start()

    def _user_away(self, now: float) -> bool:
        if now - self._away_checked_at >= 0.8:
            self._away_cached = _is_user_away(30.0)
            self._away_checked_at = now
        return self._away_cached

    def show(self, spec: dict) -> bool:
        self._q.put(spec)
        if self._ready.wait(timeout=2.0) and self._ctrl_hwnd:
            try:
                win32gui.PostMessage(self._ctrl_hwnd, WM_USER_SHOW, 0, 0)
                return True
            except Exception:
                return False
        return False

    def _run(self):
        try:
            # PER_MONITOR_AWARE_V2 scoped to this UI thread only.
            _user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        except (OSError, AttributeError):
            pass
        inst = win32api.GetModuleHandle(None)

        wc_ctrl = win32gui.WNDCLASS()
        wc_ctrl.hInstance = inst
        wc_ctrl.lpszClassName = self.CTRL_CLASS
        wc_ctrl.lpfnWndProc = self._ctrl_wndproc
        try:
            win32gui.RegisterClass(wc_ctrl)
        except Exception:
            pass

        wc_pop = win32gui.WNDCLASS()
        wc_pop.hInstance = inst
        wc_pop.lpszClassName = self.CLASS_NAME
        wc_pop.hCursor = win32gui.LoadCursor(0, win32con.IDC_ARROW)
        wc_pop.lpfnWndProc = self._popup_wndproc
        try:
            win32gui.RegisterClass(wc_pop)
        except Exception:
            pass

        self._ctrl_hwnd = win32gui.CreateWindow(
            self.CTRL_CLASS, "ZhangLingoPopupCtrl", 0, 0, 0, 0, 0, 0, 0, inst, None
        )
        self._ready.set()
        win32gui.PumpMessages()

    def _ctrl_wndproc(self, hwnd, msg, wp, lp):
        if msg == WM_USER_SHOW:
            while True:
                try:
                    spec = self._q.get_nowait()
                except queue.Empty:
                    break
                self._spawn_popup(spec)
            return 0
        return win32gui.DefWindowProc(hwnd, msg, wp, lp)

    def _spawn_popup(self, spec: dict):
        # Never drop simultaneous alerts: allow 2 visible slots and queue extras cleanly
        if len(self._active) >= 2:
            if len(self._pending_specs) >= 12:
                self._pending_specs.popleft()
            self._pending_specs.append(spec)
            return

        try:
            used_slots = {p.slot for p in self._active.values()}
            slot = 0 if 0 not in used_slots else 1
            work = next(iter(self._active.values())).work_area if self._active else _get_work_area()
            left, top, right, bottom = work

            inst = win32api.GetModuleHandle(None)
            ex_style = WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
            hwnd = win32gui.CreateWindowEx(
                ex_style,
                self.CLASS_NAME,
                "ZhangLingo Notification",
                WS_POPUP,
                (left + right) // 2,
                (top + bottom) // 2,
                10,
                10,
                0,
                0,
                inst,
                None,
            )
            scale = _get_dpi_scale(hwnd)
            pop = _PopupInstance(spec, slot=slot, scale=scale)
            pop.work_area = work
            pop.hwnd = hwnd
            self._active[hwnd] = pop

            # Initial off-screen frame then spring slide-in
            pop.render()
            start_y = pop.target_y + int(round(36 * scale))
            pop.redraw(pop.target_x, start_y, alpha=10, force_render=False)
            win32gui.ShowWindow(hwnd, win32con.SW_SHOWNOACTIVATE)
            _user32.SetTimer(hwnd, 1, 16, None)
            if spec.get("sound", True):
                threading.Thread(target=_play_gentle_chime, daemon=True).start()
        except Exception:
            logging.exception("Failed spawning Duolingo popup window")

    def _close_popup(self, hwnd: int):
        pop = self._active.pop(hwnd, None)
        if not pop:
            return
        try:
            _user32.KillTimer(hwnd, 1)
            win32gui.DestroyWindow(hwnd)
        except Exception:
            pass
        # Drain next queued simultaneous reminder as soon as a slot opens
        while self._pending_specs and len(self._active) < 2:
            next_spec = self._pending_specs.popleft()
            self._spawn_popup(next_spec)

    def _popup_wndproc(self, hwnd, msg, wp, lp):
        pop = self._active.get(hwnd)
        if not pop:
            return win32gui.DefWindowProc(hwnd, msg, wp, lp)

        if msg in (0x02E0, win32con.WM_DISPLAYCHANGE, win32con.WM_SETTINGCHANGE):
            # WM_DPICHANGED carries a suggested physical screen rect.
            if msg == 0x02E0 and lp:
                rect = ctypes.cast(lp, ctypes.POINTER(wintypes.RECT)).contents
                mon = win32api.MonitorFromPoint((rect.left, rect.top), win32con.MONITOR_DEFAULTTONEAREST)
                pop.work_area = tuple(win32api.GetMonitorInfo(mon)["Work"])
                pop.scale = max(1.0, win32api.LOWORD(wp) / 96.0)
            else:
                pop.work_area = _get_work_area(hwnd)
                pop.scale = _get_dpi_scale(hwnd)
            pop.render()
            pop.redraw(pop.target_x, pop.target_y, force_render=False)
            return 0

        if msg == win32con.WM_TIMER:
            now = time.monotonic()
            dt_s = min(0.1, now - pop.last_tick)
            pop.last_tick = now

            if pop.closing:
                t = (now - pop.close_start) / 0.18
                if t >= 1.0:
                    self._close_popup(hwnd)
                    return 0
                alpha = int(255 * (1.0 - t))
                y = pop.target_y + int(round(20 * pop.scale * t))
                pop.redraw(pop.target_x, y, alpha=alpha, force_render=False)
                return 0

            # Smooth spring slide-in during first 0.28s
            age = now - pop.created_at
            if age < 0.28:
                u = age / 0.28
                # Overshoot spring ease-out
                ease = 1.0 - ((1.0 - u) ** 3) * math.cos(u * math.pi * 0.45)
                y = pop.target_y + int(round(36 * pop.scale * (1.0 - ease)))
                alpha = min(255, int(255 * min(1.0, u * 1.4)))
                pop.redraw(pop.target_x, y, alpha=alpha, force_render=False)
                return 0

            # Pause auto-dismiss while user hovers, locks PC, or steps away (>30s idle),
            # with a 2-hour max safety cap so an overnight alert never hangs forever.
            if age >= 7200.0:
                pop.closing = True
                pop.close_start = now
                return 0
            away = self._user_away(now)
            if pop.away and not away:
                pop.last_progress_step = -1
            pop.away = away
            if not pop.hovered and not away:
                pop.elapsed_active += dt_s
                if pop.elapsed_active >= pop.duration:
                    pop.closing = True
                    pop.close_start = now
                    return 0

            # Update countdown bar smoothly (~8 fps when active)
            step = int((pop.elapsed_active / max(1.0, pop.duration)) * 80)
            if step != pop.last_progress_step:
                pop.last_progress_step = step
                pop.update_progress()
                pop.redraw(pop.target_x, pop.target_y, alpha=255, force_render=False)
            return 0

        if msg == win32con.WM_MOUSEMOVE:
            x = win32api.LOWORD(lp)
            y = win32api.HIWORD(lp)
            if not pop.hovered:
                pop.hovered = True
                tme = TRACKMOUSEEVENT(ctypes.sizeof(TRACKMOUSEEVENT), TME_LEAVE, hwnd, 0)
                _user32.TrackMouseEvent(ctypes.byref(tme))
            hit = None
            for bid, (x0, y0, x1, y1) in pop.hits.items():
                if x0 <= x <= x1 and y0 <= y <= y1:
                    hit = bid
                    break
            if hit != pop.hover_id:
                pop.hover_id = hit
                pop.redraw(pop.target_x, pop.target_y, alpha=255, force_render=True)
            cur = win32con.IDC_HAND if hit else win32con.IDC_ARROW
            win32gui.SetCursor(win32gui.LoadCursor(0, cur))
            return 0

        if msg == WM_MOUSELEAVE:
            pop.hovered = False
            if pop.hover_id is not None:
                pop.hover_id = None
                pop.redraw(pop.target_x, pop.target_y, alpha=255, force_render=True)
            return 0

        if msg == win32con.WM_LBUTTONUP:
            if pop.closing:
                return 0
            x = win32api.LOWORD(lp)
            y = win32api.HIWORD(lp)
            clicked = None
            for bid, (x0, y0, x1, y1) in pop.hits.items():
                if x0 <= x <= x1 and y0 <= y <= y1:
                    clicked = bid
                    break
            if clicked == "__close__":
                pop.closing = True
                pop.close_start = time.monotonic()
                return 0
            action_id = clicked or "open"
            cb = pop.on_action
            pop.closing = True
            pop.close_start = time.monotonic()
            if cb:
                threading.Thread(target=cb, args=(action_id,), daemon=True).start()
            return 0

        if msg == win32con.WM_RBUTTONUP:
            pop.closing = True
            pop.close_start = time.monotonic()
            return 0

        return win32gui.DefWindowProc(hwnd, msg, wp, lp)


_MANAGER: _PopupManager | None = None
_LOCK = threading.Lock()


def show_popup(
    title: str,
    body: str,
    kind: str = "info",
    buttons: list[dict] | None = None,
    on_action=None,
    duration: float = 11.0,
    sound: bool = True,
    lang: str = "zh",
) -> bool:
    """Show a crisp native Duolingo-style floating card on the Windows desktop."""
    global _MANAGER
    try:
        with _LOCK:
            if _MANAGER is None:
                _MANAGER = _PopupManager()
        return _MANAGER.show(
            {
                "title": title,
                "body": body,
                "kind": kind,
                "buttons": buttons,
                "on_action": on_action,
                "duration": duration,
                "sound": sound,
                "lang": lang,
            }
        )
    except Exception:
        logging.exception("Failed showing Duolingo desktop popup")
        return False
