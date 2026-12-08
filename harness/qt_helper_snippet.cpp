// Compile-only check of the exact helper as it would appear in qtbase.
// Builds against a real Qt 6 (QOperatingSystemVersion) and Win32.

#include <QOperatingSystemVersion>

#include <windows.h>

namespace {

constexpr wchar_t kSystemTooltipClass[] = L"MicrosoftWindowsTooltip";

void DismissOrphanSystemTooltips(HWND owner = nullptr)
{
    if (QOperatingSystemVersion::current()
        < QOperatingSystemVersion::Windows11) {
        return;
    }

    RECT ownerRect = {};
    if (owner && !GetWindowRect(owner, &ownerRect))
        return;

    struct Context {
        RECT ownerRect;
        bool hasOwner;
    } context { ownerRect, owner != nullptr };

    EnumThreadWindows(GetCurrentThreadId(),
        [](HWND hwnd, LPARAM param) -> BOOL {
            const auto *ctx = reinterpret_cast<const Context *>(param);
            wchar_t className[64] = {};
            if (!GetClassNameW(hwnd, className, 64))
                return TRUE;
            if (wcscmp(className, kSystemTooltipClass) != 0)
                return TRUE;
            if (ctx->hasOwner) {
                RECT tooltipRect = {};
                RECT intersection = {};
                if (!GetWindowRect(hwnd, &tooltipRect)
                    || !IntersectRect(&intersection, &ctx->ownerRect,
                                      &tooltipRect)) {
                    return TRUE;
                }
            }
            SetWindowPos(hwnd, nullptr, 0, 0, 0, 0,
                SWP_HIDEWINDOW | SWP_NOSIZE | SWP_NOMOVE
                    | SWP_NOZORDER | SWP_NOACTIVATE);
            return TRUE;
        },
        reinterpret_cast<LPARAM>(&context));
}

} // namespace

int main()
{
    DismissOrphanSystemTooltips(nullptr);
    return 0;
}
