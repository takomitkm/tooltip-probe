"""Hover the caption close button of a Qt app and report any system tooltip.

Usage: python qt_caption_probe.py <window-title-substring> <exe> [args...]

Runs the given executable, waits for its top-level window, hovers the caption
close button (located via WM_NCHITTEST) and reports whether a system tooltip
window appears, plus which process/thread owns it.

Read-only with respect to the app: the process is terminated afterwards.
"""

import ctypes as c
from ctypes import wintypes as wt
import json
import subprocess
import sys
import time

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


def find_window(substr):
    hit = []

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd) and substr.lower() in _title(hwnd).lower():
            hit.append(int(hwnd))
        return True

    user32.EnumWindows(ENUMPROC(cb), 0)
    return hit[0] if hit else None


def find_close_button(hwnd):
    r = _rect(hwnd)
    for y in range(r.top, r.top + 80, 2):
        for x in range(r.right - 4, r.right - 260, -2):
            lparam = ((y & 0xFFFF) << 16) | (x & 0xFFFF)
            if user32.SendMessageW(hwnd, WM_NCHITTEST, 0, lparam) == HTCLOSE:
                return x, y
    return None


def move_cursor(x, y, steps=12):
    cur = POINT()
    user32.GetCursorPos(c.byref(cur))
    sx, sy = cur.x, cur.y
    for i in range(1, steps + 1):
        user32.SetCursorPos(int(sx + (x - sx) * i / steps),
                            int(sy + (y - sy) * i / steps))
    user32.SetCursorPos(int(x), int(y))


def main():
    substr, exe = sys.argv[1], sys.argv[2]
    args = sys.argv[3:]
    cur = POINT()
    user32.GetCursorPos(c.byref(cur))

    proc = subprocess.Popen([exe] + args)
    hwnd = None
    for _ in range(60):
        kernel32.Sleep(250)
        hwnd = find_window(substr)
        if hwnd:
            break
    if not hwnd:
        print("RESULT window_not_found")
        proc.terminate()
        return 2

    r = _rect(hwnd)
    print(f"APP window=0x{hwnd:x} class={_class_name(hwnd)} rect=[{r.left},{r.top},{r.right},{r.bottom}]")
    before = {t["hwnd"] for t in tooltips()}

    point = find_close_button(hwnd)
    print("CLOSE_BUTTON", point)
    if not point:
        print("RESULT close_button_not_found")
        proc.terminate()
        user32.SetCursorPos(cur.x, cur.y)
        return 2

    move_cursor(*point)
    found = []
    for _ in range(30):
        kernel32.Sleep(100)
        found = [t for t in tooltips() if t["visible"] and t["hwnd"] not in before]
        if found:
            break
    print("RESULT", "tooltip_found" if found else "no_system_tooltip_on_hover")
    if found:
        print("TOOLTIP", json.dumps(found))

    proc.terminate()
    try:
        proc.wait(timeout=10)
    except Exception:
        proc.kill()
    user32.SetCursorPos(cur.x, cur.y)
    print("cursor_restored")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
