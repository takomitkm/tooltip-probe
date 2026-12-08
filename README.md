# Windows caption-tooltip orphan probe

Evidence and tests for the "Close tooltip stays on screen" bug in Windows 11
desktop apps (Telegram Desktop 7.5.1, and by report Chrome portable /
Firefox / XShell 8 under some conditions).

## What the leftovers actually are

Not a DOM element of the app, and not an app-drawn tooltip:

* window class `MicrosoftWindowsTooltip`
* ex-style `WS_EX_TOPMOST | WS_EX_TOOLWINDOW`, owner = `NULL`
* its WndProc resolves into `C:\WINDOWS\System32\USER32.dll`, i.e. the class
  is created on demand by USER32 inside the owning process
* it lives on the owning app's GUI thread
* it is *not* a globally registered class (`GetClassInfoEx` fails with
  `ERROR_CLASS_DOES_NOT_EXIST`), so a test can register a class with the same
  name and drive the cleanup helper deterministically.

Because the tooltip is an orphan top-level window, it survives Alt-Tab, an
RDP reconnect and the app being hidden — the classic Electron issue
electron/electron#9943 / #10195 (root cause crbug.com/724538) has the same
shape for Chromium's own tooltip.

## Files

* `probe/test_cleanup_logic.py` — deterministic red/green test of the cleanup
  helper used by the proposed fix: registers a window class named
  `MicrosoftWindowsTooltip`, creates one tooltip window overlapping the owner,
  one elsewhere and one unrelated window, then asserts the helper hides only
  the overlapping tooltip. This runs on any Windows host.
* `probe/tooltip_probe.py` — best-effort probe that creates a native window
  with a real caption, hovers its close button and reports whether a system
  tooltip appears, then measures three dismissal mechanisms
  (`WM_CANCELMODE` to the owner, hiding the owner, the cleanup helper).

## CI

`.github/workflows/tooltip-probe.yml` runs both scripts on
`windows-latest` (Windows Server) and `windows-11-arm` (a real Windows 11
client, where the caption tooltip behaviour can actually be observed).

## Licensing of upstream references

Telegram Desktop: https://github.com/telegramdesktop/tdesktop (issue #30465,
closed as "system bug")
Electron: https://github.com/electron/electron/issues/9943,
https://github.com/electron/electron/issues/10195
Chromium: https://bugs.chromium.org/p/chromium/issues/detail?id=724538
