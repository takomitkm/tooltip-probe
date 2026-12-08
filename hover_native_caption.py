"""Hover the native caption close button of a real app and identify the tooltip.

Answers: which process owns the MicrosoftWindowsTooltip window, and does it
survive the pointer leaving the button?
"""

import ctypes as c
from ctypes import wintypes as wt
import json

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


def _rect(hwnd):
    r = RECT()
    user32.GetWindowRect(hwnd, c.byref(r))
    return r


def _title(hwnd):
    ln = user32.GetWindowTextLengthW(hwnd)
    buf = c.create_unicode_buffer(ln + 2)
    user32.GetWindowTextW(hwnd, buf, ln + 2)
    return buf.value


def tooltips():
    found = []

    def cb(hwnd, _):
        name = _class_name(hwnd)
        if name in TOOLTIP_CLASSES:
            pid = wt.DWORD()
            tid = user32.GetWindowThreadProcessId(hwnd, c.byref(pid))
            r = _rect(hwnd)
            found.append({"hwnd": int(hwnd), "class": name, "pid": pid.value,
                          "tid": tid, "visible": bool(user32.IsWindowVisible(hwnd)),
                          "rect": [r.left, r.top, r.right, r.bottom]})
        return True

    user32.EnumWindows(ENUMPROC(cb), 0)
    return found


def windows_of_class(match):
    res = []

    def cb(hwnd, _):
        if match.lower() in _class_name(hwnd).lower() and user32.IsWindowVisible(hwnd):
            r = _rect(hwnd)
            res.append((int(hwnd), _class_name(hwnd), _title(hwnd), r))
        return True

    user32.EnumWindows(ENUMPROC(cb), 0)
    return res


def close_button_point(hwnd, rect):
    for y in range(rect.top, rect.top + 90, 2):
        for x in range(rect.right - 4, rect.right - 300, -2):
            lparam = ((y & 0xFFFF) << 16) | (x & 0xFFFF)
            if user32.SendMessageW(hwnd, WM_NCHITTEST, 0, lparam) == HTCLOSE:
                return x, y
    return None


def move_cursor(x, y, steps=14):
    cur = POINT()
    user32.GetCursorPos(c.byref(cur))
    sx, sy = cur.x, cur.y
    for i in range(1, steps + 1):
        user32.SetCursorPos(int(sx + (x - sx) * i / steps),
                            int(sy + (y - sy) * i / steps))
    user32.SetCursorPos(int(x), int(y))


def main():
    cur = POINT()
    user32.GetCursorPos(c.byref(cur))
    print("cursor_before", cur.x, cur.y)
    print("tooltips_before", json.dumps(tooltips(), ensure_ascii=False))

    targets = windows_of_class("MozillaWindowClass")
    print("firefox_windows", json.dumps(
        [{"hwnd": h, "class": c_, "title": t, "rect": [r.left, r.top, r.right, r.bottom]}
         for h, c_, t, r in targets], ensure_ascii=False))

    for hwnd, cls, title, r in targets:
        point = close_button_point(hwnd, r)
        if not point:
            continue
        print(f"hover target hwnd={hwnd} title={title!r} close_point={point}")
        move_cursor(*point)
        found = []
        for _ in range(30):
            kernel32.Sleep(100)
            found = [t for t in tooltips() if t["visible"]]
            if found:
                break
        if not found:
            print("NO_TOOLTIP_ON_HOVER")
            continue
        print("TOOLTIP_ON_HOVER", json.dumps(found, ensure_ascii=False))
        # move away and re-check
        user32.SetCursorPos(point[0] - 400, point[1] + 250)
        kernel32.Sleep(800)
        print("TOOLTIP_AFTER_MOVE_AWAY",
              json.dumps([t for t in tooltips() if t["visible"]], ensure_ascii=False))
        break

    user32.SetCursorPos(cur.x, cur.y)
    print("cursor_restored")


if __name__ == "__main__":
    main()
