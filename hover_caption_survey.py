"""Which apps produce a 'MicrosoftWindowsTooltip' when the caption close is hovered?

For each visible top-level window of the given class, hover the top-right
caption area and report any tooltip window that appears (class + owner).

Usage: python hover_caption_survey.py [class-filter ...]
"""

import ctypes as c
from ctypes import wintypes as wt
import json
import sys

user32 = c.WinDLL("user32", use_last_error=True)
kernel32 = c.WinDLL("kernel32", use_last_error=True)
try:
    user32.SetProcessDPIAware()
except Exception:
    pass

user32.SendMessageW.argtypes = [wt.HWND, c.c_uint, c.c_ssize_t, c.c_ssize_t]
user32.SendMessageW.restype = c.c_ssize_t

WM_NCHITTEST = 0x0084
HTCLOSE = 2
TOOLTIP_CLASSES = ("MicrosoftWindowsTooltip", "tooltips_class32")

ENUMPROC = c.WINFUNCTYPE(c.c_bool, wt.HWND, wt.LPARAM)


class RECT(c.Structure):
    _fields_ = [("left", c.c_long), ("top", c.c_long),
                ("right", c.c_long), ("bottom", c.c_long)]


class POINT(c.Structure):
    _fields_ = [("x", c.c_long), ("y", c.c_long)]


def _class_name(hwnd):
    buf = c.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _title(hwnd):
    ln = user32.GetWindowTextLengthW(hwnd)
    buf = c.create_unicode_buffer(ln + 2)
    user32.GetWindowTextW(hwnd, buf, ln + 2)
    return buf.value


def _rect(hwnd):
    r = RECT()
    user32.GetWindowRect(hwnd, c.byref(r))
    return r


def tooltips():
    out = []

    def cb(hwnd, _):
        name = _class_name(hwnd)
        if name in TOOLTIP_CLASSES:
            pid = wt.DWORD()
            tid = user32.GetWindowThreadProcessId(hwnd, c.byref(pid))
            r = _rect(hwnd)
            out.append({"hwnd": int(hwnd), "class": name, "pid": pid.value, "tid": tid,
                         "visible": bool(user32.IsWindowVisible(hwnd)),
                         "rect": [r.left, r.top, r.right, r.bottom]})
        return True

    user32.EnumWindows(ENUMPROC(cb), 0)
    return out


def visible_windows(filters):
    res = []

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        cls = _class_name(hwnd)
        r = _rect(hwnd)
        if r.right - r.left < 120 or r.bottom - r.top < 80:
            return True
        if filters and not any(f.lower() in cls.lower() for f in filters):
            return True
        res.append((int(hwnd), cls, _title(hwnd), r))
        return True

    user32.EnumWindows(ENUMPROC(cb), 0)
    return res


def close_points(hwnd, rect):
    """Candidate caption close-button points (screen coords)."""
    pts = []
    for dx in (20, 30, 40, 50, 60, 70):
        for dy in (12, 16, 20, 24):
            pts.append((rect.right - dx, rect.top + dy))
    return pts


def move_cursor(x, y, steps=10):
    cur = POINT()
    user32.GetCursorPos(c.byref(cur))
    sx, sy = cur.x, cur.y
    for i in range(1, steps + 1):
        user32.SetCursorPos(int(sx + (x - sx) * i / steps),
                            int(sy + (y - sy) * i / steps))
    user32.SetCursorPos(int(x), int(y))


def main():
    filters = sys.argv[1:] or []
    cur = POINT()
    user32.GetCursorPos(c.byref(cur))
    wins = visible_windows(filters)
    print(f"targets: {len(wins)}")
    for hwnd, cls, title, r in wins:
        print(f"  0x{hwnd:x} {cls} {title[:40]!r} rect=[{r.left},{r.top},{r.right},{r.bottom}]")

    for hwnd, cls, title, r in wins:
        if r.top < 0 or r.left < 0:
            continue
        before = {t["hwnd"] for t in tooltips() if t["visible"]}
        found = None
        for pt in close_points(hwnd, r):
            move_cursor(*pt)
            for _ in range(8):
                kernel32.Sleep(100)
                now = [t for t in tooltips() if t["visible"] and t["hwnd"] not in before]
                if now:
                    found = (pt, now)
                    break
            if found:
                break
        if found:
            pt, now = found
            print(f"TOOLTIP_ON {cls} {title[:30]!r} at {pt} -> {json.dumps(now)}")
        else:
            print(f"NO_TOOLTIP {cls} {title[:30]!r}")

    user32.SetCursorPos(cur.x, cur.y)
    print("cursor_restored")


if __name__ == "__main__":
    main()
