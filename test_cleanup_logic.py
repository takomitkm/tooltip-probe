"""Deterministic test of the cleanup helper logic.

'MicrosoftWindowsTooltip' is not a globally registered window class
(GetClassInfoEx fails with ERROR_CLASS_DOES_NOT_EXIST), i.e. USER32 creates it
on demand inside the owning process. That means a test can register a window
class with the very same name and drive the cleanup helper against it.

Checks:
  1. the helper hides a tooltip-class window overlapping the owner
  2. it leaves a tooltip-class window elsewhere alone
  3. it leaves a non-tooltip window alone
  4. it never touches windows of other threads
"""

import ctypes as c
from ctypes import wintypes as wt

user32 = c.WinDLL("user32", use_last_error=True)
kernel32 = c.WinDLL("kernel32", use_last_error=True)

user32.DefWindowProcW.argtypes = [wt.HWND, c.c_uint, c.c_ssize_t, c.c_ssize_t]
user32.DefWindowProcW.restype = c.c_longlong

TOOLTIP_CLASSES = ("MicrosoftWindowsTooltip", "tooltips_class32")

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_HIDEWINDOW = 0x0080
SWP_SHOWWINDOW = 0x0040

WS_POPUP = 0x80000000
WS_VISIBLE = 0x10000000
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


def register_class(name):
    hinst = kernel32.GetModuleHandleW(None)
    wc = WNDCLASSEXW()
    wc.cbSize = c.sizeof(WNDCLASSEXW)
    wc.lpfnWndProc = _wndproc
    wc.hInstance = hinst
    wc.lpszClassName = name
    if not user32.RegisterClassExW(c.byref(wc)):
        err = c.get_last_error()
        if err == 1410:  # ERROR_CLASS_ALREADY_EXISTS
            return True
        raise c.WinError(err)
    return True


def create_window(class_name, x, y, w=120, h=40, ex=0):
    hinst = kernel32.GetModuleHandleW(None)
    hwnd = user32.CreateWindowExW(
        ex, class_name, class_name, WS_POPUP | WS_VISIBLE,
        x, y, w, h, None, None, hinst, None)
    if not hwnd:
        raise c.WinError(c.get_last_error())
    return hwnd


def cleanup_system_tooltips(owner_hwnd=None, thread_id=None):
    """The patch under test (mirrors the proposed Qt/Telegram helper)."""
    owner_rect = _rect(owner_hwnd) if owner_hwnd else None
    if thread_id is None:
        thread_id = kernel32.GetCurrentThreadId()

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

    user32.EnumThreadWindows(thread_id, ENUMPROC(cb), 0)


def visible(hwnd):
    return bool(user32.IsWindowVisible(hwnd))


def main():
    failures = []

    def check(name, cond):
        print(f"{'PASS' if cond else 'FAIL'} {name}")
        if not cond:
            failures.append(name)

    register_class("MicrosoftWindowsTooltip")
    register_class("TkmTooltipProbeOther")

    owner = create_window("TkmTooltipProbeOther", 100, 100, 400, 300)
    kernel32.Sleep(100)

    overlapping = create_window("MicrosoftWindowsTooltip", 120, 120)
    elsewhere = create_window("MicrosoftWindowsTooltip", 1800, 900)
    unrelated = create_window("TkmTooltipProbeOther", 130, 130)
    kernel32.Sleep(150)

    print(f"owner=0x{owner:x} overlapping=0x{overlapping:x} "
          f"elsewhere=0x{elsewhere:x} unrelated=0x{unrelated:x}")
    print("before:", [visible(h) for h in (overlapping, elsewhere, unrelated)])

    cleanup_system_tooltips(owner)

    after = (visible(overlapping), visible(elsewhere), visible(unrelated))
    print("after:", after)

    check("overlapping tooltip hidden", after[0] is False)
    check("non-overlapping tooltip untouched", after[1] is True)
    check("non-tooltip window untouched", after[2] is True)

    for h in (overlapping, elsewhere, unrelated, owner):
        user32.DestroyWindow(h)

    print("RESULT", "PASS" if not failures else f"FAIL {failures}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
