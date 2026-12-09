"""Which system DLL owns the 'MicrosoftWindowsTooltip' window class?

Scans candidate system binaries for the class name (UTF-16LE and ASCII).
Read-only file scan.
"""
import glob
import os
import sys

NEEDLE_UTF16 = "MicrosoftWindowsTooltip".encode("utf-16-le")
NEEDLE_ASCII = b"MicrosoftWindowsTooltip"

CANDIDATES = [
    r"C:\Windows\System32\user32.dll",
    r"C:\Windows\System32\uxtheme.dll",
    r"C:\Windows\System32\dwmapi.dll",
    r"C:\Windows\System32\gdi32.dll",
    r"C:\Windows\System32\comctl32.dll",
    r"C:\Windows\System32\CoreUIComponents.dll",
    r"C:\Windows\System32\windowsudk.shellcommon.dll",
    r"C:\Windows\System32\ShellCommonCommonProxyStub.dll",
    r"C:\Windows\System32\TaskHost.exe",
    r"C:\Windows\System32\ShellExperienceHost.exe",
    r"C:\Windows\System32\StartMenuExperienceHost.exe",
    r"C:\Windows\System32\SearchHost.exe",
    r"C:\Windows\System32\ApplicationFrameHost.exe",
    r"C:\Windows\System32\RuntimeBroker.exe",
]

EXTRA_GLOBS = [
    r"C:\Windows\System32\Windows.UI.Xaml.dll",
    r"C:\Windows\System32\**\Windows.UI.Xaml.dll",
    r"C:\Windows\System32\**\Microsoft.UI.Xaml*.dll",
]


def scan(path):
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        return None, str(e)
    hits = []
    if NEEDLE_UTF16 in data:
        hits.append("utf16")
    if NEEDLE_ASCII in data:
        hits.append("ascii")
    return hits, None


def main():
    paths = list(CANDIDATES)
    for g in EXTRA_GLOBS:
        paths.extend(glob.glob(g, recursive=True))
    seen = set()
    print(f"{'binary':<70} {'contains class name'}")
    print("-" * 100)
    for p in paths:
        if not os.path.isfile(p) or p.lower() in seen:
            continue
        seen.add(p.lower())
        hits, err = scan(p)
        if err:
            print(f"{os.path.basename(p):<70} ERROR {err[:30]}")
            continue
        mark = ",".join(hits) if hits else "-"
        print(f"{p:<70} {mark}")


if __name__ == "__main__":
    main()
