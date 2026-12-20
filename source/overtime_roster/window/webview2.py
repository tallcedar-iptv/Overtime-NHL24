"""Is Microsoft's WebView2 Runtime there (it draws the window)? Windows 11 and an updated Windows 10 have it; an old
Windows 10 may not, and then the app runs in the browser instead. Also the app's plain message box. Standard library
only."""
import os
import platform

DOWNLOAD = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"      # the Evergreen Bootstrapper
# pywebview 6.2.1's own check (platforms/winforms.py, _is_chromium): any of WebView2's four channels, per user or per
# machine (32-bit Windows: no WOW6432Node), and .NET Framework 4.6.2 (Release 394802) or newer. Its version floor reads
# "86.0.622.0", but its _is_new_version compares the first number only, so 86.0.100.0 passes; and a version whose first
# number is not a number stops its whole look with "no", even when a later channel is fine. Ours asks the same: had
# pywebview said no where we said yes, it would draw the page with Internet Explorer.
CHANNELS = (('{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'Runtime'), ('{2CD8A007-E189-409D-A2C8-9AF4EF3C72AA}', 'Beta'),
            ('{0D50BFEC-CD6A-4F9A-964C-C7416E3ACB10}', 'Dev'), ('{65C35B14-6C1D-4122-AC46-7148CC9D6497}', 'Canary'))
OLDEST = 86
NET_KEY, NET_462 = r"SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full", 394802


def _read(root, key, value):
    """A registry value, or None."""
    import winreg
    try:
        with winreg.OpenKey(getattr(winreg, root), key) as k:
            return winreg.QueryValueEx(k, value)[0]
    except OSError:
        return None


def _major(text):
    """The version's first number the way pywebview reads it (a missing value is its '0'), or None where its int()
    fails."""
    try:
        return int(('0' if text is None else str(text)).split('.')[0])
    except ValueError:
        return None


def why_not(read=None, machine=platform.machine):
    """None when the window can be drawn here (and on Linux and macOS: the question does not arise), else why not, in
    words: main.py writes it to start.log and shows it in the browser's box (1.01, S2: the windowed exe had no console
    for it). OT24_NO_WEBVIEW2=1 says no (to try the browser on a PC that has the runtime)."""
    if os.environ.get('OT24_NO_WEBVIEW2') == '1':
        return 'OT24_NO_WEBVIEW2=1 is set'
    if read is None:
        if os.name != 'nt':
            return None
        read = _read
    net = read('HKEY_LOCAL_MACHINE', NET_KEY, 'Release')
    if not isinstance(net, int) or net < NET_462:
        return '.NET Framework 4.6.2 or newer is not on this PC (the window needs it; Windows Update brings it)'
    machine_key = r'SOFTWARE\Microsoft' if machine() == 'x86' else r'SOFTWARE\WOW6432Node\Microsoft'
    old = []
    for key, name in CHANNELS:
        for root, base in (('HKEY_CURRENT_USER', r'SOFTWARE\Microsoft'), ('HKEY_LOCAL_MACHINE', machine_key)):
            text = read(root, rf'{base}\EdgeUpdate\Clients\{key}', 'pv')
            major = _major(text)
            if major is None:
                return (f'Microsoft Edge WebView2 Runtime has a version that cannot be read ({name} "{text}"): '
                        f'repair or reinstall it at {DOWNLOAD}')
            if major >= OLDEST:
                return None
            if major:
                old.append(f'{name} {text}')
    if old:
        return (f'Microsoft Edge WebView2 Runtime is too old ({", ".join(old)}; the window needs 86 or newer): '
                f'update it at {DOWNLOAD}')
    return f'Microsoft Edge WebView2 Runtime is not installed: get it at {DOWNLOAD} for a window of its own'


def available():
    """True when the window can be drawn here (why_not)."""
    return why_not() is None


def message(title, text, ask=False, info=False):
    """A plain message box (no window toolkit needed). With `ask`: Yes / No, True for Yes."""
    if os.name != 'nt':
        print(f'{title}\n{text}')
        return False
    import ctypes
    if ask:
        flags = 0x00000004 | 0x00000030         # MB_YESNO | MB_ICONWARNING
    else:
        flags = 0x00000040 if info else 0x00000010      # MB_ICONINFORMATION, or MB_ICONERROR
    return ctypes.windll.user32.MessageBoxW(None, text, title, flags | 0x00010000) == 6     # MB_SETFOREGROUND; IDYES
