"""Apply the C-scheme patch to Telegram Desktop's Windows main window source.

Inserts:
  * a helper that hides orphaned system tooltip windows of the GUI thread
  * calls to it on WM_ACTIVATE(WA_INACTIVE), WM_SIZE(SIZE_MINIMIZED) and
    WM_SHOWWINDOW(hidden)

Usage: python patch_tdesktop_win.py <source.cpp> <out.cpp>
"""
import sys


HELPER = '''
// Windows 11 shows a system tooltip ("Close") for the caption buttons of a
// window. The tooltip lives in a separate top-level window
// (class 'MicrosoftWindowsTooltip', created by USER32 inside this process)
// and is not destroyed when the owning window is hidden without being
// deactivated. The leftover then stays on screen, on top of every other
// window, until the process exits.
//
// See telegramdesktop/tdesktop#30465 and electron/electron#9943
// (crbug.com/724538). Hide such orphans whenever our window goes away.
void HideOrphanSystemTooltips(HWND owner) {
	auto ownerRect = RECT{};
	if (owner && !GetWindowRect(owner, &ownerRect)) {
		return;
	}
	EnumThreadWindows(
		GetCurrentThreadId(),
		[](HWND hwnd, LPARAM param) -> BOOL {
			const auto ownerRect = reinterpret_cast<const RECT*>(param);
			wchar_t className[64] = {};
			if (!GetClassNameW(hwnd, className, 64)) {
				return TRUE;
			}
			if (lstrcmpW(className, L"MicrosoftWindowsTooltip") != 0) {
				return TRUE;
			}
			if (ownerRect) {
				RECT tooltipRect = {};
				RECT intersection = {};
				if (!GetWindowRect(hwnd, &tooltipRect)
					|| !IntersectRect(&intersection, ownerRect, &tooltipRect)) {
					return TRUE;
				}
			}
			SetWindowPos(
				hwnd,
				nullptr,
				0,
				0,
				0,
				0,
				SWP_HIDEWINDOW | SWP_NOSIZE | SWP_NOMOVE
					| SWP_NOZORDER | SWP_NOACTIVATE);
			return TRUE;
		},
		reinterpret_cast<LPARAM>(owner ? &ownerRect : nullptr));
}

'''


def patch(text: str) -> str:
    # 1) helper, right before the EventFilter class.
    anchor = "class EventFilter final : public QAbstractNativeEventFilter {"
    if anchor not in text:
        raise SystemExit("anchor for helper not found")
    text = text.replace(anchor, HELPER.lstrip("\n") + anchor, 1)

    # 2) WM_ACTIVATE: hide orphans when we get deactivated.
    old = """	case WM_ACTIVATE: {
		if (LOWORD(wParam) != WA_INACTIVE) {
			_window->shadowsActivate();
		} else {
			_window->shadowsDeactivate();
		}
	} return false;"""
    new = """	case WM_ACTIVATE: {
		if (LOWORD(wParam) != WA_INACTIVE) {
			_window->shadowsActivate();
		} else {
			_window->shadowsDeactivate();
			HideOrphanSystemTooltips(hWnd);
		}
	} return false;"""
    if old not in text:
        raise SystemExit("WM_ACTIVATE block not found")
    text = text.replace(old, new, 1)

    # 3) WM_SIZE: minimize also orphans tooltips.
    old = """	case WM_SIZE: {
		if (wParam == SIZE_MAXIMIZED || wParam == SIZE_RESTORED || wParam == SIZE_MINIMIZED) {
			if (wParam == SIZE_RESTORED && _window->windowState() == Qt::WindowNoState) {
				_window->positionUpdated();
			}
		}
	} return false;"""
    new = """	case WM_SIZE: {
		if (wParam == SIZE_MAXIMIZED || wParam == SIZE_RESTORED || wParam == SIZE_MINIMIZED) {
			if (wParam == SIZE_RESTORED && _window->windowState() == Qt::WindowNoState) {
				_window->positionUpdated();
			}
			if (wParam == SIZE_MINIMIZED) {
				HideOrphanSystemTooltips(hWnd);
			}
		}
	} return false;"""
    if old not in text:
        raise SystemExit("WM_SIZE block not found")
    text = text.replace(old, new, 1)

    # 4) WM_SHOWWINDOW: hiding the window (close-to-tray) is the main trigger.
    old = """	case WM_MOVE: {
		_window->positionUpdated();
	} return false;"""
    new = """	case WM_SHOWWINDOW: {
		if (!wParam) {
			HideOrphanSystemTooltips(hWnd);
		}
	} return false;

	case WM_MOVE: {
		_window->positionUpdated();
	} return false;"""
    if old not in text:
        raise SystemExit("WM_MOVE block not found")
    text = text.replace(old, new, 1)

    return text


def main():
    src, dst = sys.argv[1], sys.argv[2]
    with open(src, encoding="utf-8") as f:
        text = f.read()
    patched = patch(text)
    with open(dst, "w", encoding="utf-8", newline="") as f:
        f.write(patched)
    print(f"patched {src} -> {dst} ({len(text)} -> {len(patched)} bytes)")


if __name__ == "__main__":
    main()
