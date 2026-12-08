"""Find where MicrosoftWindowsTooltip windows come from.

Hovers the caption close button of a real Win32 app (e.g. Firefox) and then
enumerates *all* top-level windows system-wide, reporting the class, owning
process/thread and geometry of any system tooltip that appears.

Read-only: only moves the cursor, never clicks.
"""

import ctypes as c
from ctypes import wintypes as wt
import json
import subprocess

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


def proc_map():
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "Get-CimInstance Win32_Process | Select-Object ProcessId,Name | ConvertTo-Json -Compress"],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        return {int(r["ProcessId"]): r.get("Name") or "" for r in json.loads(out.stdout)}
    except Exception:
        return {}


def all_tooltips():
    found = []
    pm = proc_map()

    def cb(hwnd, _):
        name = _class_name(hwnd)
        if name in TOOLTIP_CLASSES:
            pid = wt.DWORD()
            tid = user32.GetWindowThreadProcessId(hwnd, c.byref(pid))
            r = _rect(hwnd)
            found.append({
                "hwnd": int(hwnd), "class": name, "pid": pid.value,
                "proc": pm.get(pid.value, "?"), "tid": tid,
                "visible": bool(user32.IsWindowVisible(hwnd)),
                "rect": [r.left, r.top, r.right, r.bottom],
            })
        return True

    user32.EnumWindows(ENUMPROC(cb), 0)
    return found


def caption_windows():
    """Visible top-level windows that have a real caption (WS_CAPTION)."""
    res = []

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        style = user32.GetWindowLongW(hwnd, -16) & 0xFFFFFFFF
        if style & 0x00C00000 == 0x00C00000:  # WS_CAPTION
            r = _rect(hwnd)
            res.append((int(hwnd), _class_name(hwnd), r))
        return True

    user32.EnumWindows(ENUMPROC(cb), 0)
    return res


def close_button_point(hwnd, rect):
    for y in range(rect.top, rect.top + 80, 2):
        for x in range(rect.right - 4, rect.right - 260, -2):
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
    cur = POINT()
    user32.GetCursorPos(c.byref(cur))
    print("cursor_before", cur.x, cur.y)
    print("tooltips_before", json.dumps(all_tooltips(), ensure_ascii=False))

    caps = caption_windows()
    print("caption_windows", json.dumps(
        [{"hwnd": h, "class": c_, "rect": [r.left, r.top, r.right, r.bottom]}
         for h, c_, r in caps], ensure_ascii=False))

    for hwnd, cls, r in caps:
        point = close_button_point(hwnd, r)
        if not point:
            continue
        print(f"target hwnd={hwnd} class={cls} close_point={point}")
        move_cursor(*point)
        found = []
        for _ in range(25):
            kernel32.Sleep(100)
            tips = [t for t in all_tooltips() if t["visible"]]
            if tips:
                found = tips
                break
        if found:
            print("TOOLTIP_APPEARED", json.dumps(found, ensure_ascii=False))
            # move away and see whether it survives
            user32.SetCursorPos(point[0] - 300, point[1] + 300)
            kernel32.Sleep(600)
            print("TOOLTIP_AFTER_MOVE_AWAY",
                  json.dumps([t for t in all_tooltips() if t["visible"]],
                             ensure_ascii=False))
            break
    else:
        print("NO_TOOLTIP_FOUND")

    user32.SetCursorPos(cur.x, cur.y)
    print("cursor_restored")


if __name__ == "__main__":
    main()
