"""Windows caption-tooltip orphan probe (v3).

Creates a native window with a real caption (WS_OVERLAPPEDWINDOW), raises it
above other windows (HWND_TOPMOST, temporarily), hovers its caption close
button and checks whether Windows shows a system tooltip for it.

Then it exercises three dismissal mechanisms:

  A  WM_CANCELMODE to the owner window
  B  hide the owner with SetWindowPos(SWP_HIDEWINDOW | SWP_NOACTIVATE)
  C  the cleanup helper used by the proposed Qt/Telegram patch
     (EnumThreadWindows + class match + SetWindowPos(SWP_HIDEWINDOW))

Output is machine-readable (RESULT ... lines) so CI can assert on it.
Dependency-free (ctypes only).
"""

import ctypes as c
from ctypes import wintypes as wt

user32 = c.WinDLL("user32", use_last_error=True)
kernel32 = c.WinDLL("kernel32", use_last_error=True)

# Physical coordinates are required: SetCursorPos() never virtualises.
try:
    user32.SetProcessDPIAware()
except Exception:
    pass

user32.DefWindowProcW.argtypes = [wt.HWND, c.c_uint, c.c_ssize_t, c.c_ssize_t]
user32.DefWindowProcW.restype = c.c_longlong
user32.SendMessageW.argtypes = [wt.HWND, c.c_uint, c.c_ssize_t, c.c_ssize_t]
user32.SendMessageW.restype = c.c_ssize_t

TOOLTIP_CLASSES = ("MicrosoftWindowsTooltip", "tooltips_class32")

WM_CANCELMODE = 0x001F
WM_NCHITTEST = 0x0084
HTCLOSE = 2

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
SWP_HIDEWINDOW = 0x0080

HWND_TOPMOST = -1
WS_OVERLAPPEDWINDOW = 0x00CF0000
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080

WNDPROC = c.WINFUNCTYPE(c.c_longlong, wt.HWND, c.c_uint, c.c_ssize_t, c.c_ssize_t)
ENUMPROC = c.WINFUNCTYPE(c.c_bool, wt.HWND, wt.LPARAM)


class WNDCLASSEXW(c.Structure):
    _fields_ = [
        ("cbSize", c.c_uint),
        ("style", c.c_uint),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", c.c_int),
        ("cbWndExtra", c.c_int),
        ("hInstance", wt.HINSTANCE),
        ("hIcon", wt.HICON),
        ("hCursor", wt.HANDLE),
        ("hbrBackground", wt.HBRUSH),
        ("lpszMenuName", wt.LPCWSTR),
        ("lpszClassName", wt.LPCWSTR),
        ("hIconSm", wt.HICON),
    ]


class RECT(c.Structure):
    _fields_ = [("left", c.c_long), ("top", c.c_long),
                ("right", c.c_long), ("bottom", c.c_long)]


class POINT(c.Structure):
    _fields_ = [("x", c.c_long), ("y", c.c_long)]


def _wndproc_impl(hwnd, msg, wp, lp):
    return user32.DefWindowProcW(hwnd, msg, wp, lp)


_wndproc = WNDPROC(_wndproc_impl)


def _class_name(hwnd):
    buf = c.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _rect(hwnd):
    r = RECT()
    user32.GetWindowRect(hwnd, c.byref(r))
    return r


def _thread_tooltips(thread_id):
    found = []

    def cb(hwnd, _):
        name = _class_name(hwnd)
        if name in TOOLTIP_CLASSES:
            found.append((int(hwnd), name, bool(user32.IsWindowVisible(hwnd))))
        return True

    user32.EnumThreadWindows(thread_id, ENUMPROC(cb), 0)
    return found


def _visible_tooltips(thread_id):
    return [t for t in _thread_tooltips(thread_id) if t[2]]


def create_window():
    hinst = kernel32.GetModuleHandleW(None)
    wndclass = WNDCLASSEXW()
    wndclass.cbSize = c.sizeof(WNDCLASSEXW)
    wndclass.lpfnWndProc = _wndproc
    wndclass.hInstance = hinst
    wndclass.lpszClassName = "TkmTooltipProbeWindow"
    if not user32.RegisterClassExW(c.byref(wndclass)):
        raise c.WinError(c.get_last_error())
    hwnd = user32.CreateWindowExW(
        WS_EX_TOPMOST, "TkmTooltipProbeWindow", "TkmTooltipProbe",
        WS_OVERLAPPEDWINDOW, 200, 120, 640, 420, None, None, hinst, None)
    if not hwnd:
        raise c.WinError(c.get_last_error())
    return hwnd


def raise_and_activate(hwnd):
    user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                        SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)
    user32.ShowWindow(hwnd, 5)
    fg = user32.GetForegroundWindow()
    fg_tid = user32.GetWindowThreadProcessId(fg, None)
    my_tid = kernel32.GetCurrentThreadId()
    attached = False
    if fg_tid and fg_tid != my_tid:
        attached = bool(user32.AttachThreadInput(my_tid, fg_tid, True))
    try:
        user32.SetForegroundWindow(hwnd)
        user32.SetActiveWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(my_tid, fg_tid, False)
    return int(user32.GetForegroundWindow()) == int(hwnd)


def find_close_button(hwnd):
    """Screen coordinates of the caption close button (via WM_NCHITTEST)."""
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


def find_tooltip_by_hover(thread_id, point, hold_ms=2500):
    move_cursor(point[0], point[1])
    waited = 0
    while waited < hold_ms:
        kernel32.Sleep(100)
        waited += 100
        tips = _visible_tooltips(thread_id)
        if tips:
            return tips[0]
    return None


def hide_owner(hwnd):
    user32.SetWindowPos(hwnd, None, 0, 0, 0, 0,
                        SWP_HIDEWINDOW | SWP_NOSIZE | SWP_NOMOVE
                        | SWP_NOZORDER | SWP_NOACTIVATE)


def cleanup_system_tooltips(owner_hwnd=None):
    """The patch under test: hide orphaned system tooltips of this thread."""
    owner_rect = _rect(owner_hwnd) if owner_hwnd else None

    def cb(hwnd, _):
        if _class_name(hwnd) not in TOOLTIP_CLASSES:
            return True
        if owner_rect is not None:
            tr = _rect(hwnd)
            overlap = (tr.left < owner_rect.right and tr.right > owner_rect.left
                       and tr.top < owner_rect.bottom and tr.bottom > owner_rect.top)
            if not overlap:
                return True
        user32.SetWindowPos(hwnd, None, 0, 0, 0, 0,
                            SWP_HIDEWINDOW | SWP_NOSIZE | SWP_NOMOVE
                            | SWP_NOZORDER | SWP_NOACTIVATE)
        return True

    user32.EnumThreadWindows(kernel32.GetCurrentThreadId(), ENUMPROC(cb), 0)


def main():
    thread_id = kernel32.GetCurrentThreadId()
    cur = POINT()
    user32.GetCursorPos(c.byref(cur))
    hwnd = create_window()
    focused = raise_and_activate(hwnd)
    user32.UpdateWindow(hwnd)
    kernel32.Sleep(600)

    print(f"PROBE window=0x{hwnd:x} thread={thread_id} focused={focused}")
    point = find_close_button(hwnd)
    print(f"PROBE close_button_point={point}")
    if point is None:
        print("RESULT no_close_button_found")
        user32.DestroyWindow(hwnd)
        user32.SetCursorPos(cur.x, cur.y)
        return 2

    tooltip = find_tooltip_by_hover(thread_id, point)
    if not tooltip:
        print("RESULT no_system_tooltip_on_hover")
        print("ALL_TOOLTIP_WINDOWS", _thread_tooltips(thread_id))
        user32.DestroyWindow(hwnd)
        user32.SetCursorPos(cur.x, cur.y)
        return 1

    tip_hwnd, tip_class, _ = tooltip
    print(f"RESULT tooltip_found class={tip_class} hwnd=0x{tip_hwnd:x}")

    # A: WM_CANCELMODE to the owner window
    user32.SendMessageW(hwnd, WM_CANCELMODE, 0, 0)
    kernel32.Sleep(300)
    a_alive = bool(user32.IsWindowVisible(tip_hwnd))
    print(f"RESULT A_wm_cancelmode_still_visible={a_alive}")

    # B: hide the owner (the suspected trigger)
    raise_and_activate(hwnd)
    kernel32.Sleep(300)
    tooltip2 = find_tooltip_by_hover(thread_id, point)
    if tooltip2:
        tip_hwnd2 = tooltip2[0]
        hide_owner(hwnd)
        kernel32.Sleep(400)
        b_alive = bool(user32.IsWindowVisible(tip_hwnd2))
        print(f"RESULT B_hide_owner_still_visible={b_alive}")
        print(f"RESULT B_tooltip_class={tooltip2[1]}")
    else:
        print("RESULT B_no_tooltip_to_test")

    # C: the cleanup helper
    raise_and_activate(hwnd)
    kernel32.Sleep(300)
    tooltip3 = find_tooltip_by_hover(thread_id, point)
    if tooltip3:
        tip_hwnd3 = tooltip3[0]
        cleanup_system_tooltips(hwnd)
        kernel32.Sleep(200)
        c_alive = bool(user32.IsWindowVisible(tip_hwnd3))
        print(f"RESULT C_cleanup_still_visible={c_alive}")
    else:
        print("RESULT C_no_tooltip_to_test")

    print("ALL_TOOLTIP_WINDOWS", _thread_tooltips(thread_id))
    user32.DestroyWindow(hwnd)
    user32.SetCursorPos(cur.x, cur.y)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
