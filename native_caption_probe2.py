"""Does a plain Win32 window with a native caption show MicrosoftWindowsTooltip?

Answering: is the leftover tooltip a Windows (user32) caption tooltip that any
app with a native frame can trigger, or something specific to one framework?

Method:
  * create a WS_OVERLAPPEDWINDOW (native caption, system menu, min/max boxes)
  * maximise it, so the caption buttons are drawn by DWM like the apps that
    show the leftover
  * locate the close button with WM_NCHITTEST, and *validate* the hit point is
    inside our own window and that WindowFromPoint() returns our window
  * hover it and enumerate tooltip windows of our own thread

Read-only: creates one temporary window, restores the cursor afterwards.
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
user32.DefWindowProcW.argtypes = [wt.HWND, c.c_uint, c.c_ssize_t, c.c_ssize_t]
user32.DefWindowProcW.restype = c.c_longlong

WM_NCHITTEST = 0x0084
HTCLOSE = 2
TOOLTIP_CLASSES = ("MicrosoftWindowsTooltip", "tooltips_class32")

ENUMPROC = c.WINFUNCTYPE(c.c_bool, wt.HWND, wt.LPARAM)
WNDPROC = c.WINFUNCTYPE(c.c_longlong, wt.HWND, c.c_uint, c.c_ssize_t, c.c_ssize_t)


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


def _wndproc_impl(hwnd, msg, wp, lp):
    return user32.DefWindowProcW(hwnd, msg, wp, lp)


_wndproc = WNDPROC(_wndproc_impl)


def thread_tooltips(tid):
    found = []

    def cb(hwnd, _):
        name = _class_name(hwnd)
        if name in TOOLTIP_CLASSES:
            r = _rect(hwnd)
            found.append({"hwnd": int(hwnd), "class": name,
                          "visible": bool(user32.IsWindowVisible(hwnd)),
                          "rect": [r.left, r.top, r.right, r.bottom]})
        return True

    user32.EnumThreadWindows(tid, ENUMPROC(cb), 0)
    return found


def find_close_button(hwnd):
    """Return a screen point that really is our window's close button."""
    r = _rect(hwnd)
    for y in range(r.top, r.top + 90, 2):
        for x in range(r.right - 4, r.right - 300, -2):
            lparam = ((y & 0xFFFF) << 16) | (x & 0xFFFF)
            if user32.SendMessageW(hwnd, WM_NCHITTEST, 0, lparam) != HTCLOSE:
                continue
            # validate: the point must be over our own window
            p = POINT(x, y)
            hit = user32.WindowFromPoint(p)
            if hit != hwnd and user32.GetAncestor(hit, 2) != hwnd:  # GA_ROOT=2
                continue
            return x, y
    return None


def move_cursor(x, y, steps=16):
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
    hinst = kernel32.GetModuleHandleW(None)

    wc = WNDCLASSEXW = c.create_string_buffer(0)  # placeholder, replaced below

    class WNDCLASSEXW(c.Structure):
        _fields_ = [("cbSize", c.c_uint), ("style", c.c_uint),
                    ("lpfnWndProc", WNDPROC), ("cbClsExtra", c.c_int),
                    ("cbWndExtra", c.c_int), ("hInstance", wt.HINSTANCE),
                    ("hIcon", wt.HICON), ("hCursor", wt.HANDLE),
                    ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
                    ("lpszClassName", wt.LPCWSTR), ("hIconSm", wt.HICON)]

    cls = WNDCLASSEXW()
    cls.cbSize = c.sizeof(WNDCLASSEXW)
    cls.lpfnWndProc = _wndproc
    cls.hInstance = hinst
    cls.lpszClassName = "TkmNativeCaptionProbe"
    user32.RegisterClassExW(c.byref(cls))

    style = 0x00CF0000  # WS_OVERLAPPEDWINDOW (caption + sysmenu + min/max)
    hwnd = user32.CreateWindowExW(0, "TkmNativeCaptionProbe",
                                  "TkmNativeCaptionProbe", style,
                                  120, 120, 800, 600, None, None, hinst, None)
    user32.ShowWindow(hwnd, 5)
    user32.SetForegroundWindow(hwnd)
    kernel32.Sleep(400)
    user32.SetForegroundWindow(hwnd)
    kernel32.Sleep(600)

    r = _rect(hwnd)
    print(f"window=0x{hwnd:x} rect=[{r.left},{r.top},{r.right},{r.bottom}]")
    print("tooltips_before", json.dumps(thread_tooltips(kernel32.GetCurrentThreadId())))

    point = find_close_button(hwnd)
    print("close_button_point", point)
    if not point:
        print("RESULT close_button_not_found")
        user32.DestroyWindow(hwnd)
        user32.SetCursorPos(cur.x, cur.y)
        return 2

    move_cursor(*point)
    found = []
    for _ in range(30):
        kernel32.Sleep(100)
        found = [t for t in thread_tooltips(kernel32.GetCurrentThreadId()) if t["visible"]]
        if found:
            break
    print("RESULT", "tooltip_found" if found else "no_system_tooltip_on_hover")
    if found:
        print("TOOLTIP", json.dumps(found))
        user32.SetCursorPos(point[0] - 400, point[1] + 250)
        kernel32.Sleep(800)
        print("TOOLTIP_AFTER_MOVE_AWAY",
              json.dumps([t for t in thread_tooltips(kernel32.GetCurrentThreadId())
                          if t["visible"]]))
        # hide the owner while the tooltip is up (the suspected trigger)
        user32.SetCursorPos(point[0], point[1])
        kernel32.Sleep(300)
        again = [t for t in thread_tooltips(kernel32.GetCurrentThreadId()) if t["visible"]]
        if again:
            user32.ShowWindow(hwnd, 0)  # SW_HIDE, no deactivate
            kernel32.Sleep(400)
            print("TOOLTIP_AFTER_OWNER_HIDE",
                  json.dumps([t for t in thread_tooltips(kernel32.GetCurrentThreadId())
                              if t["visible"]]))

    user32.DestroyWindow(hwnd)
    user32.SetCursorPos(cur.x, cur.y)
    print("cursor_restored")


if __name__ == "__main__":
    main()
