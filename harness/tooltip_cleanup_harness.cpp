// Standalone harness for the proposed cleanup helper.
//
// It compiles the exact helper body that would go into
// qtbase/src/plugins/platforms/windows/qwindowswindow.cpp (and the Telegram
// variant in Telegram/SourceFiles/platform/win/main_window_win.cpp), then
// exercises it against windows of a class named "MicrosoftWindowsTooltip".
//
// The class is created on demand by USER32 inside the owning process and is
// not globally registered, so registering the same name here is safe and makes
// the test deterministic.

#include <windows.h>

#include <cstdio>

namespace {

constexpr wchar_t kSystemTooltipClass[] = L"MicrosoftWindowsTooltip";
constexpr wchar_t kOtherClass[] = L"TkmTooltipHarnessOther";

void HideOrphanSystemTooltips(HWND owner)
{
    RECT ownerRect {};
    if (owner && !GetWindowRect(owner, &ownerRect))
        return;

    EnumThreadWindows(GetCurrentThreadId(),
        [](HWND hwnd, LPARAM param) -> BOOL {
            const auto *rect = reinterpret_cast<const RECT *>(param);
            wchar_t className[64] = {};
            if (!GetClassNameW(hwnd, className, 64))
                return TRUE;
            if (wcscmp(className, kSystemTooltipClass) != 0)
                return TRUE;
            if (rect) {
                RECT tooltipRect {};
                if (!GetWindowRect(hwnd, &tooltipRect))
                    return TRUE;
                RECT intersection {};
                if (!IntersectRect(&intersection, rect, &tooltipRect))
                    return TRUE;
            }
            SetWindowPos(hwnd, nullptr, 0, 0, 0, 0,
                SWP_HIDEWINDOW | SWP_NOSIZE | SWP_NOMOVE
                    | SWP_NOZORDER | SWP_NOACTIVATE);
            return TRUE;
        },
        reinterpret_cast<LPARAM>(owner ? &ownerRect : nullptr));
}

LRESULT CALLBACK WndProc(HWND hwnd, UINT msg, WPARAM wparam, LPARAM lparam)
{
    return DefWindowProcW(hwnd, msg, wparam, lparam);
}

bool Register(const wchar_t *name)
{
    WNDCLASSEXW wc {};
    wc.cbSize = sizeof(wc);
    wc.lpfnWndProc = WndProc;
    wc.hInstance = GetModuleHandleW(nullptr);
    wc.lpszClassName = name;
    if (RegisterClassExW(&wc))
        return true;
    return GetLastError() == ERROR_CLASS_ALREADY_EXISTS;
}

HWND Create(const wchar_t *name, int x, int y, int w = 120, int h = 40)
{
    return CreateWindowExW(WS_EX_TOOLWINDOW, name, name,
        WS_POPUP | WS_VISIBLE, x, y, w, h, nullptr, nullptr,
        GetModuleHandleW(nullptr), nullptr);
}

int g_failures = 0;

void Check(const char *name, bool ok)
{
    printf("%s %s\n", ok ? "PASS" : "FAIL", name);
    if (!ok)
        ++g_failures;
}

} // namespace

int main()
{
    Register(kSystemTooltipClass);
    Register(kOtherClass);

    HWND owner = Create(kOtherClass, 100, 100, 400, 300);
    HWND overlapping = Create(kSystemTooltipClass, 120, 120);
    HWND elsewhere = Create(kSystemTooltipClass, 1800, 900);
    HWND unrelated = Create(kOtherClass, 130, 130);
    if (!owner || !overlapping || !elsewhere || !unrelated) {
        printf("FAIL window creation (err=%lu)\n", GetLastError());
        return 2;
    }
    Sleep(100);

    HideOrphanSystemTooltips(owner);
    Sleep(100);

    Check("overlapping tooltip hidden", !IsWindowVisible(overlapping));
    Check("non-overlapping tooltip untouched", !!IsWindowVisible(elsewhere));
    Check("non-tooltip window untouched", !!IsWindowVisible(unrelated));

    DestroyWindow(overlapping);
    DestroyWindow(elsewhere);
    DestroyWindow(unrelated);
    DestroyWindow(owner);

    printf("RESULT %s\n", g_failures ? "FAIL" : "PASS");
    return g_failures ? 1 : 0;
}
