"""The window (overtime_roster/window): what is decided, without showing one."""
import pytest

from overtime_roster.window import main as app_main, webview2

SLASH = chr(92)


# --- WebView2 ---------------------------------------------------------------------------------------------------------
def test_why_no_window_is_said_in_words_by_pywebviews_own_rule(monkeypatch):
    """The same places and floors as pywebview's own check (its four WebView2 channels, per user or per
    machine, 86 or newer by its first number, .NET 4.6.2): if the two disagreed it would draw the page with Internet
    Explorer."""
    monkeypatch.delenv('OT24_NO_WEBVIEW2', raising=False)
    reg = {}

    def run(machine='AMD64'):
        return webview2.why_not(read=lambda root, key, value: reg.get((root, key, value)), machine=lambda: machine)
    net = ('HKEY_LOCAL_MACHINE', webview2.NET_KEY, 'Release')
    assert '.NET Framework 4.6.2' in run()
    reg[net] = 528372
    assert run().startswith('Microsoft Edge WebView2 Runtime is not installed') and webview2.DOWNLOAD in run()
    clients = SLASH.join(['SOFTWARE', 'WOW6432Node', 'Microsoft', 'EdgeUpdate', 'Clients', ''])
    runtime = ('HKEY_LOCAL_MACHINE', clients + '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv')
    reg[runtime] = '0.0.0.0'
    assert 'not installed' in run()
    reg[runtime] = '80.0.361.111'
    assert 'too old' in run() and '80.0.361.111' in run()
    reg[runtime] = '86.0.100.0'
    assert run() is None                        # pywebview's floor reads 86.0.622.0, but it compares the first number only
    reg[runtime] = '85.0.564.70'
    assert 'too old' in run()
    reg[runtime] = '131.0.2903.70'
    assert run() is None
    user_runtime = ('HKEY_CURRENT_USER', clients.replace(SLASH + 'WOW6432Node', '') +
                    '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv')
    reg[user_runtime] = ''
    assert 'cannot be read' in run()            # pywebview's int('') ends its look before the machine's good one
    del reg[user_runtime]
    assert 'not installed' in run('x86')        # a 32-bit Windows has no WOW6432Node
    del reg[runtime]
    beta = ('HKEY_CURRENT_USER', clients.replace(SLASH + 'WOW6432Node', '') + '{2CD8A007-E189-409D-A2C8-9AF4EF3C72AA}',
            'pv')
    reg[beta] = '132.0.2957.11'
    assert run() is None                        # the Beta channel, for this user only
    reg[net] = 394801
    assert '.NET Framework 4.6.2' in run()
    monkeypatch.setenv('OT24_NO_WEBVIEW2', '1')
    assert run() == 'OT24_NO_WEBVIEW2=1 is set' and not webview2.available()


# --- closing ---------------------------------------------------------------------------------------------------------
class Shell:
    def __init__(self):
        self.asked = []

    def ask(self, title, lines, buttons, answers=None, tone=''):
        self.asked.append((title, answers))

    def ask_unsaved(self, what, go):
        self.asked.append((what, {'go': go}))


class Ctl:
    def __init__(self, busy=None, unsaved=0):
        self.busy, self.shell = busy, Shell()
        self.parts = {'save': type('Save', (), {'unsaved': staticmethod(lambda: unsaved)})}


@pytest.mark.parametrize('ctl, asked', [(Ctl(), None), (Ctl(unsaved=2), 'close the program'),
                                        (Ctl(busy='Saving...', unsaved=2), 'Still working')])
def test_the_window_closes_at_once_only_when_nothing_is_lost(ctl, asked):
    import threading
    gone = threading.Event()
    closing = app_main.closing_guard(ctl, gone.set)
    assert closing() is (asked is None)
    assert [t for t, _ in ctl.shell.asked] == ([asked] if asked else [])
    if asked:
        next(iter(ctl.shell.asked[0][1].values()))()        # the player says go on
        assert gone.wait(2) and closing() is True


def test_the_window_fits_the_screen():
    assert app_main.fit((0, 0, 1366, 728)) == (1229, 728, 68, 0) or app_main.fit((0, 0, 1366, 728))[0] == 1229
    w, h, x, y = app_main.fit((0, 0, 3840, 2100))
    assert (w, h) == app_main.LARGEST and x > 0 and y > 0


def test_every_file_the_page_needs_is_there():
    assert app_main.missing_files() == []


def test_selftest_window_fails_in_words_without_a_toolkit(monkeypatch, capsys):
    monkeypatch.setattr(app_main, 'have_pywebview', lambda: False)
    monkeypatch.setattr(app_main, 'HEADLESS', False)
    assert app_main.selftest_window() == 1
    out = capsys.readouterr().out
    assert 'the window toolkit is not there' in out and out.strip().endswith('FAIL')
